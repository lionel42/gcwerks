"""The text output of ``gcexport``: one line per run, values per gas.

``gcexport`` (a GCwerks program) prints the columns asked for on its command
line, e.g.::

    gcexport -gcdir /agage/jungfraujoch-medusa -mindate 250101 \\
        time type sample CFC-12.area CFC-12.ht CFC-12.rt CFC-12.C

which gives::

    Created:  6 May 21 07:53 GMT
         -    -      -       -     CFC-12    CFC-12
      date time   type  sample       area        ht ...
    250101 0013    std   E-223    1506527    187333 ...

The first header line has the gas of each column (``-``: not a gas), the
second the variable (``date``, ``time``, ``type``, ``sample``, ``volume``,
``area``, ``ht``, ``rt``, ``w``, ``C``, ``norm_a``, ...). A value can end with
a flag character, e.g. ``1445250H``:

* ``*``: flagged automatically as an outlier, ``F``: flagged by the user.
  Both mean the value should not be used (:data:`INVALID_FLAGS`).
* ``H``: the gas is reported by height, ``B``: change of sensitivity,
  ``X``: an automatic flag undone. The value is valid.

Times are GMT. Only the ``yymmdd hhmm`` and ``yymmdd hhmmss`` time formats
(3 and 4 of ``report.conf``, ``time`` on the command line) are read.
"""

import logging
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from gcwerks.io.text import gcwerks_year

logger = logging.getLogger(__name__)

META = "-"
"""The gas of the columns that are not values of a gas."""
INVALID_FLAGS = frozenset("*F")
"""Flags of values that should not be used."""
_NOT_FLAGS = set("0123456789.")


@dataclass
class GCExport:
    """A ``gcexport`` table.

    :param meta: One row per run: ``time`` (timestamp, GMT) and the other
        non-gas columns as strings (``type``, ``sample``, ...).
    :param values: Same rows, columns ``(gas, variable)``, floats (NaN for
        ``nan``, ``inf`` or a value that is not a number).
    :param flags: Same shape as ``values``: the flag character of each value,
        ``""`` when none.
    """

    meta: pd.DataFrame
    values: pd.DataFrame
    flags: pd.DataFrame

    @property
    def gases(self) -> list[str]:
        """The gases, in the order of the file."""
        return list(dict.fromkeys(self.values.columns.get_level_values(0)))

    def long(self) -> pd.DataFrame:
        """One row per run, gas and variable: the meta columns, ``gas``,
        ``variable``, ``value`` and ``flag``."""
        if self.values.empty:
            return pd.DataFrame(columns=[*self.meta.columns, "gas", "variable", "value", "flag"])
        values = self.values.stack([0, 1], future_stack=True).rename("value")
        flags = self.flags.stack([0, 1], future_stack=True).rename("flag")
        long = pd.concat([values, flags], axis=1)
        long.index = long.index.set_names(["row", "gas", "variable"])
        long = long.reset_index(["gas", "variable"])
        return self.meta.join(long).reset_index(drop=True)


def split_flag(token: str) -> tuple[float, str]:
    """Split a value token into its value and flag (``""`` when none).

    ``1445250H`` -> (1445250.0, "H"); ``nan`` and ``inf`` -> (nan, ""); a
    token that is not a number gives NaN.
    """
    value, flag = np.nan, ""
    try:
        value = float(token)
    except ValueError:
        if len(token) > 1 and token[-1] not in _NOT_FLAGS:
            try:
                value, flag = float(token[:-1]), token[-1]
            except ValueError:
                pass
    return (value if np.isfinite(value) else np.nan), flag


def _run_times(meta: pd.DataFrame, path: Path) -> pd.Series:
    if "date" not in meta or "time" not in meta:
        raise ValueError(
            f"{path}: no date and time columns; export the 'time' column"
            " (time format yymmdd hhmm or yymmdd hhmmss)"
        )
    dates, times = meta["date"].astype(str), meta["time"].astype(str)
    if not (dates.str.fullmatch(r"\d{6}").all() and times.str.fullmatch(r"\d{4}|\d{6}").all()):
        raise ValueError(f"{path}: dates must be yymmdd and times hhmm or hhmmss")
    years = dates.str[:2].map(gcwerks_year)
    text = years + dates.str[2:] + times.str.ljust(6, "0")
    return pd.to_datetime(text, format="%Y%m%d%H%M%S")


def read_gcexport(path: Path) -> GCExport:
    """Read the output of ``gcexport``.

    Lines whose number of columns differs from the header are skipped with a
    warning (e.g. a line cut while gcexport was writing).

    :param path: The file.
    :return: The table; ``meta`` has ``time`` instead of ``date`` and ``time``.
    :raises ValueError: If the file has no header or no date and time columns.
    """
    path = Path(path)
    lines = [line for line in path.read_text(errors="replace").splitlines() if line.strip()]
    start = 1 if lines and lines[0].startswith("Created") else 0
    if len(lines) < start + 2:
        raise ValueError(f"{path}: no gcexport header")
    gases, variables = lines[start].split(), lines[start + 1].split()
    if len(gases) != len(variables):
        raise ValueError(f"{path}: the two header lines have different numbers of columns")
    columns = list(zip(gases, variables, strict=True))
    if len(set(columns)) != len(columns):
        raise ValueError(f"{path}: duplicated columns in the header")

    rows = []
    for number, line in enumerate(lines[start + 2 :], start + 3):
        tokens = line.split()
        if len(tokens) != len(columns):
            logger.warning(
                f"{path}: line {number} has {len(tokens)} columns instead of"
                f" {len(columns)}, skipped"
            )
            continue
        rows.append(tokens)

    is_meta = [gas == META for gas, _ in columns]
    meta = pd.DataFrame(
        [[t for t, m in zip(row, is_meta, strict=True) if m] for row in rows],
        columns=[v for (_, v), m in zip(columns, is_meta, strict=True) if m],
        dtype=object,
    )
    gas_columns = pd.MultiIndex.from_tuples(
        [c for c, m in zip(columns, is_meta, strict=True) if not m], names=["gas", "variable"]
    )
    split = [[split_flag(t) for t, m in zip(row, is_meta, strict=True) if not m] for row in rows]
    values = pd.DataFrame([[v for v, _ in row] for row in split], columns=gas_columns, dtype=float)
    flags = pd.DataFrame([[f for _, f in row] for row in split], columns=gas_columns, dtype=object)

    time = _run_times(meta, path) if rows else pd.Series(dtype="datetime64[ns]")
    meta = meta.drop(columns=["date", "time"], errors="ignore")
    meta.insert(0, "time", time)
    return GCExport(meta=meta, values=values, flags=flags)


def gcexport_columns(
    gases: list[str],
    variables: list[str],
    meta: tuple[str, ...] = ("time", "type", "sample"),
) -> list[str]:
    """The columns argument of ``gcexport``: ``meta`` then ``<gas>.<variable>``."""
    return [*meta, *(f"{gas}.{variable}" for gas in gases for variable in variables)]


def gcexport_command(
    gcdir: Path,
    columns: list[str],
    mindate: date | None = None,
    maxdate: date | None = None,
    executable: str = "gcexport",
) -> list[str]:
    """The ``gcexport`` command line (see :func:`gcexport_columns`)."""
    command = [executable, "-gcdir", str(gcdir)]
    if mindate is not None:
        command += ["-mindate", mindate.strftime("%y%m%d")]
    if maxdate is not None:
        command += ["-maxdate", maxdate.strftime("%y%m%d")]
    return [*command, *columns]


def run_gcexport(command: list[str], output: Path) -> Path:
    """Run a :func:`gcexport_command`, writing its output to ``output``.

    :raises subprocess.CalledProcessError: If gcexport fails.
    """
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    logger.info(f"running {' '.join(command)} > {output}")
    with output.open("w") as out:
        subprocess.run(command, stdout=out, check=True)
    return output
