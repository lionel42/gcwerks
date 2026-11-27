"""Names of the runs of a GCwerks directory.

A run is named ``yymmdd.hhmm.<type>[.<port>]`` (e.g. ``250101.0013.std.5``):
its start time (GMT), its run type (``air``, ``std``, ``tert``, ``tank``,
``blank``, ..., see ``config/gcwerks-runtypes.conf``) and the inlet port the
sample came from (absent for runs without a sample, e.g. ``tune``).

Each year folder lists its runs in ``<yy>/run.log/``, one file per run.
"""

import re
from dataclasses import dataclass

import pandas as pd

from gcwerks.io.text import gcwerks_year
from gcwerks.paths import GCWerksPaths

RUN_NAME_RE = re.compile(r"^(?P<date>\d{6})\.(?P<time>\d{4})\.(?P<type>[^.]+)(?:\.(?P<port>\d+))?$")
RUN_COLUMNS = ["name", "time", "type", "port"]


@dataclass(frozen=True)
class RunName:
    name: str
    time: pd.Timestamp
    """Start of the run (GMT, naive)."""
    type: str
    port: int | None


def parse_run_name(name: str) -> RunName | None:
    """Split a run name into its parts, None if it is not a run name."""
    match = RUN_NAME_RE.match(name)
    if match is None:
        return None
    date = gcwerks_year(match["date"][:2]) + match["date"][2:]
    try:
        time = pd.Timestamp(pd.to_datetime(date + match["time"], format="%Y%m%d%H%M"))
    except ValueError:
        return None
    port = None if match["port"] is None else int(match["port"])
    return RunName(name=name, time=time, type=match["type"], port=port)


def runs_frame(names: list[str]) -> pd.DataFrame:
    """The parts of ``names`` (:data:`RUN_COLUMNS`), sorted by time; other names are left out."""
    parsed = [run for run in map(parse_run_name, names) if run is not None]
    runs = pd.DataFrame(
        [(r.name, r.time, r.type, r.port) for r in parsed], columns=RUN_COLUMNS
    ).astype({"port": "Int64", "time": "datetime64[ns]"})
    return runs.sort_values("time", kind="stable", ignore_index=True)


def list_runs(paths: GCWerksPaths, years: list[int] | None = None) -> pd.DataFrame:
    """The runs listed in the ``<yy>/run.log/`` folders.

    :param paths: The GCwerks directory.
    :param years: 4-digit years to list (default: every year folder).
    :return: :data:`RUN_COLUMNS`, sorted by time.
    """
    if years is None:
        folders = sorted(p for p in paths.root.glob("[0-9][0-9]/run.log") if p.is_dir())
    else:
        folders = [paths.run_log_dir(year) for year in years]
    names = [f.name for folder in folders if folder.is_dir() for f in folder.iterdir()]
    return runs_frame(names)
