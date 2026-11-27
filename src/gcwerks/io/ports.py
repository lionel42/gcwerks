"""Reader of the ports log: which tank was on which inlet port, from when.

``logs/ports.log`` is a folder of files named ``yymm`` (the month they start,
e.g. ``0701``), or a single file. Each line is::

    #Date   Time  Port  Tank     Regulator  Type  Site  Fill_date  Comment
    240522  1015  5     E-223    V-102544   std   -     -          # ESX-3414 ...

Times are GMT. A line sets the tank of its port from its time until the next
line of the same port. ``-`` means no value (a tank ``-``: the port is
free). The lines need not be sorted.
"""

import logging
import re
from pathlib import Path

import numpy as np
import pandas as pd

from gcwerks.io.text import join_comment, yymmdd_hhmm_to_timestamp

logger = logging.getLogger(__name__)

PORTS_COLUMNS = ["time", "port", "tank", "regulator", "type", "site", "fill_date", "comment"]
_FILE_NAME_RE = re.compile(r"^\d{4}$")  # yymm; skips backups such as 0701% or 0701~


def _none(value: str) -> str | None:
    return None if value == "-" else value


def ports_log_files(path: Path) -> list[Path]:
    """The files of a ports log: ``path`` itself, or its ``yymm`` files in order."""
    path = Path(path)
    if not path.is_dir():
        return [path]
    return sorted(p for p in path.iterdir() if p.is_file() and _FILE_NAME_RE.match(p.name))


def read_ports_log(path: Path) -> pd.DataFrame:
    """Read a ports log (a folder of ``yymm`` files, or one file).

    Lines without the 8 columns or with an invalid date, time or port are
    skipped with a warning. An invalid fill date is set to NaT with a warning.

    :param path: The folder ``logs/ports.log`` or one of its files.
    :return: :data:`PORTS_COLUMNS`, ``time`` and ``fill_date`` as timestamps,
        ``port`` as int, the other columns as strings (None for ``-``,
        e.g. a tank ``-``: nothing on the port); a comment written without
        ``#`` is kept;
        sorted by time (lines of the same time keep their order).
    :raises FileNotFoundError: If ``path`` does not exist.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    rows = []
    for file in ports_log_files(path):
        for number, line in enumerate(file.read_text(errors="replace").splitlines(), 1):
            text, _, comment = line.partition("#")
            tokens = text.split()
            if not tokens:
                continue
            where = f"{file}:{number}"
            if len(tokens) < 8:
                logger.warning(f"{where}: expected 8 columns, skipped: {line.strip()!r}")
                continue
            date, time, port, tank, regulator, run_type, site, fill_date = tokens[:8]
            timestamp = yymmdd_hhmm_to_timestamp(date, time)
            if timestamp is None or not port.isdigit():
                logger.warning(f"{where}: invalid date, time or port, skipped: {line.strip()!r}")
                continue
            fill = None if fill_date == "-" else yymmdd_hhmm_to_timestamp(*fill_date.split(".", 1))
            if fill_date != "-" and fill is None:
                logger.warning(f"{where}: invalid fill date {fill_date!r} of {tank}, ignored")
            rows.append(
                (
                    timestamp,
                    int(port),
                    _none(tank),
                    _none(regulator),
                    _none(run_type),
                    _none(site),
                    fill,
                    join_comment(tokens[8:], comment),
                )
            )
    ports = pd.DataFrame(rows, columns=PORTS_COLUMNS)
    ports["time"] = pd.to_datetime(ports["time"])
    ports["fill_date"] = pd.to_datetime(ports["fill_date"])
    ports["port"] = ports["port"].astype(int)
    return ports.sort_values("time", kind="stable", ignore_index=True)


def tanks_on_ports(ports: pd.DataFrame, times, port_numbers) -> pd.Series:
    """The tank on each port at each time.

    :param ports: A ports log (:func:`read_ports_log`).
    :param times: Run times.
    :param port_numbers: The port of each run (same length as ``times``);
        missing ports give no tank.
    :return: The tank names, in the order of ``times``; NaN where the port
        had no tank yet, was set free (tank ``-``) or is missing.
    """
    runs = pd.DataFrame(
        {
            "time": pd.to_datetime(pd.Series(np.asarray(times))).astype("datetime64[ns]"),
            "port": pd.array(np.asarray(port_numbers, dtype=object), dtype="Int64"),
        }
    )
    runs["order"] = np.arange(len(runs))
    known = runs.dropna(subset=["port", "time"]).astype({"port": int})
    log = ports[["time", "port", "tank"]].astype({"port": int, "time": "datetime64[ns]"})
    # last entry with time <= run time; of several at the same time, the last one
    log = log.drop_duplicates(["time", "port"], keep="last")
    matched = pd.merge_asof(
        known.sort_values("time"), log.sort_values("time"), on="time", by="port"
    )
    tanks = pd.Series(np.nan, index=runs["order"], dtype=object)
    tanks.loc[matched["order"].to_numpy()] = matched["tank"].to_numpy()
    return tanks.reset_index(drop=True).rename("tank")
