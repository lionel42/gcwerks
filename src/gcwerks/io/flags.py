"""Readers of the GCwerks flag files, set by hand in GCwerks.

``data/flags``: a folder of ``yymm`` files, one flag of one run per line::

    #Date  Time  Gas     Flag  Comment
    261002 1323  HFC-41  F     not captured by current integration parameters
    260114 1656  all     F     # spikes or valve not turned

``data/flags-range``: a folder of ``yyyy`` files (and ``multiyear_periods``),
one flag of the runs of a period per line::

    #Start       End          Type  Gas     Flag  Comment
    260212 2330  260227 0900  all   all     F     # mkv: very poor precision
    080806 2159  -      -     flask all     F     # a single run

The gas ``all`` flags the whole run. The type of a range flag is a run type
(``air``, ``std``, ...), a port number or ``all``. Times are GMT; the
comment may start with ``#`` or not. Backups (``2601%``, ``2026~``) are
skipped. The flag characters are GCwerks' own (``F``: rejected, ...).
"""

import logging
import re
from pathlib import Path

import numpy as np
import pandas as pd

from gcwerks.io.text import join_comment, yymmdd_hhmm_to_timestamp

logger = logging.getLogger(__name__)

ALL = "all"
FLAGS_COLUMNS = ["time", "gas", "flag", "comment"]
RANGE_FLAGS_COLUMNS = ["start", "end", "type", "gas", "flag", "comment"]
_POINT_FILE_RE = re.compile(r"^\d{4}$")  # yymm
_RANGE_FILE_RE = re.compile(r"^(\d{4}|multiyear_periods)$")


def _files(path: Path, pattern: re.Pattern) -> list[Path]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    if not path.is_dir():
        return [path]
    return sorted(p for p in path.iterdir() if p.is_file() and pattern.match(p.name))


def read_flags(path: Path) -> pd.DataFrame:
    """Read the flags of single runs (``data/flags``, or one of its files).

    Invalid lines are skipped with a warning.

    :return: :data:`FLAGS_COLUMNS`, ``time`` as timestamps; comments are None
        when empty. Sorted by time.
    """
    rows = []
    for file in _files(path, _POINT_FILE_RE):
        for number, line in enumerate(file.read_text(errors="replace").splitlines(), 1):
            text, _, comment = line.partition("#")
            tokens = text.split()
            if not tokens:
                continue
            time = yymmdd_hhmm_to_timestamp(*tokens[:2]) if len(tokens) >= 4 else None
            if time is None:
                logger.warning(f"{file}:{number}: invalid flag, skipped: {line.strip()!r}")
                continue
            rows.append((time, tokens[2], tokens[3], join_comment(tokens[4:], comment)))
    flags = pd.DataFrame(rows, columns=FLAGS_COLUMNS)
    flags["time"] = pd.to_datetime(flags["time"])
    return flags.sort_values("time", kind="stable", ignore_index=True)


def read_range_flags(path: Path) -> pd.DataFrame:
    """Read the flags of periods (``data/flags-range``, or one of its files).

    An end of ``- -`` is the start time (one run). Invalid lines are skipped
    with a warning.

    :return: :data:`RANGE_FLAGS_COLUMNS`, ``start`` and ``end`` as
        timestamps (inclusive), comments None when empty. Sorted by start.
    """
    rows = []
    for file in _files(path, _RANGE_FILE_RE):
        for number, line in enumerate(file.read_text(errors="replace").splitlines(), 1):
            text, _, comment = line.partition("#")
            tokens = text.split()
            if not tokens:
                continue
            if len(tokens) < 7:
                start = end = None
            else:
                start = yymmdd_hhmm_to_timestamp(*tokens[:2])
                end = start if tokens[2:4] == ["-", "-"] else yymmdd_hhmm_to_timestamp(*tokens[2:4])
            if start is None or end is None:
                logger.warning(f"{file}:{number}: invalid range flag, skipped: {line.strip()!r}")
                continue
            run_type, gas, flag = tokens[4:7]
            rows.append((start, end, run_type, gas, flag, join_comment(tokens[7:], comment)))
    flags = pd.DataFrame(rows, columns=RANGE_FLAGS_COLUMNS)
    for name in ("start", "end"):
        flags[name] = pd.to_datetime(flags[name])
    return flags.sort_values("start", kind="stable", ignore_index=True)


def run_flags(
    times,
    types,
    ports,
    flags: pd.DataFrame | None = None,
    range_flags: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """The flags that apply to each run.

    A flag of ``data/flags`` applies to the run at its time (to the minute).
    A range flag applies to the runs from its start to its end (inclusive,
    to the minute) whose type or port is its type, or to all runs (``all``).

    :param times: Run times. :param types: Run types. :param ports: Run ports.
    :param flags: :func:`read_flags`. :param range_flags: :func:`read_range_flags`.
    :return: Columns ``run`` (position in ``times``), ``gas`` (``all`` for
        the whole run), ``flag``, ``comment``, ``source`` (``flags`` or
        ``range``); sorted by run.
    """
    runs = pd.DataFrame(
        {
            "time": pd.to_datetime(pd.Series(np.asarray(times))).dt.floor("min"),
            "type": pd.Series(np.asarray(types, dtype=object)).astype(str),
            # as integers first, so that 5, 5.0 and "5" all match the type "5"
            "port": pd.to_numeric(pd.Series(np.asarray(ports, dtype=object)), errors="coerce")
            .astype("Int64")
            .astype(str),
        }
    )
    runs["run"] = np.arange(len(runs))
    parts = []
    if flags is not None and not flags.empty:
        point = flags.assign(time=flags["time"].dt.floor("min"))
        matched = runs[["time", "run"]].merge(point, on="time")
        parts.append(matched.assign(source="flags"))
    if range_flags is not None and not range_flags.empty:
        order = runs.sort_values("time")
        times_sorted = order["time"].to_numpy()
        for flag in range_flags.itertuples(index=False):
            first = np.searchsorted(times_sorted, np.datetime64(flag.start.floor("min")), "left")
            last = np.searchsorted(times_sorted, np.datetime64(flag.end.floor("min")), "right")
            selected = order.iloc[first:last]
            if flag.type != ALL:
                matches = (selected["type"] == flag.type) | (selected["port"] == flag.type)
                selected = selected[matches]
            if selected.empty:
                continue
            parts.append(
                pd.DataFrame(
                    {
                        "run": selected["run"].to_numpy(),
                        "gas": flag.gas,
                        "flag": flag.flag,
                        "comment": flag.comment,
                        "source": "range",
                    }
                )
            )
    columns = ["run", "gas", "flag", "comment", "source"]
    if not parts:
        return pd.DataFrame(columns=columns)
    result = pd.concat([p[columns] for p in parts], ignore_index=True)
    return result.sort_values("run", kind="stable", ignore_index=True)
