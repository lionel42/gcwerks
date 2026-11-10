"""Reader of the GCwerks peak identification files of the mass spectrometers.

``integrator/<channel>/peakid/`` has one file per version of the
identification, named after the date from which it applies
(``yymmdd.hhmm``, ``yymmdd`` or ``yymm``). Each line identifies a compound::

    # Species  Retention  Window   Target   Qualifier  Qualifier
    # Name      Time       Size     Ion      Ion 1      Ion 2
    CFC-12      1220.6     16.0    85.0     87.0       101.0     10.0 35.0 10.0 25.0 0.0 0.0

The retention time and the window (its full width) are in seconds; an ion of
0 means none. ``#`` starts a comment. The newer files have six more numbers
whose meaning is not documented in the files; they are kept as ``extra_1`` to
``extra_6``.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd

ION_COLUMNS = ["target_ion", "qualifier_ion_1", "qualifier_ion_2"]
N_EXTRA = 6
EXTRA_COLUMNS = [f"extra_{i}" for i in range(1, N_EXTRA + 1)]
COLUMNS = ["name", "rt", "window", *ION_COLUMNS, *EXTRA_COLUMNS]

_VERSION_RE = re.compile(r"^(\d{2})(\d{2})(\d{2})?(?:\.(\d{2})(\d{2}))?$")


def version_start(name: str) -> pd.Timestamp | None:
    """The time from which a peakid file applies, from its name, None if not a version.

    ``yymm`` is the first day of the month; years starting with ``9`` are in
    the 1900s.
    """
    match = _VERSION_RE.match(name)
    if match is None:
        return None
    yy, mm, dd, hh, mi = match.groups()
    year = (1900 if yy[0] == "9" else 2000) + int(yy)
    try:
        return pd.Timestamp(year, int(mm), int(dd or 1), int(hh or 0), int(mi or 0))
    except ValueError:  # not a date
        return None


def read_peakid(path: Path) -> pd.DataFrame:
    """Read a peak identification file.

    :param path: The file.
    :return: :data:`COLUMNS`, one row per line in file order (a name can
        appear twice), the numbers as floats, ions of 0 and missing numbers as
        NaN.
    :raises ValueError: If a line has fewer than the name, retention time,
        window and target ion, or a number cannot be read.
    """
    path = Path(path)
    rows = []
    for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
        tokens = line.split("#", 1)[0].split()
        if not tokens:
            continue
        if len(tokens) < 4:
            raise ValueError(f"{path}:{number}: expected at least 4 columns: {line!r}")
        try:
            values = [float(v) for v in tokens[1 : len(COLUMNS)]]
        except ValueError as e:
            raise ValueError(f"{path}:{number}: {e}") from None
        rows.append([tokens[0], *values, *[np.nan] * (len(COLUMNS) - len(tokens))])
    table = pd.DataFrame(rows, columns=COLUMNS)
    table[ION_COLUMNS] = table[ION_COLUMNS].replace(0.0, np.nan)
    return table


def peakid_versions(directory: Path) -> pd.Series:
    """The versions of a peakid directory.

    :param directory: ``integrator/<channel>/peakid``.
    :return: The files, indexed by the time from which they apply, sorted. The
        files whose name is not a version are left out.
    """
    files = {}
    for path in Path(directory).iterdir():
        start = version_start(path.name)
        if start is not None and path.is_file():
            if start in files:
                raise ValueError(f"{files[start].name} and {path.name} start at the same time")
            files[start] = path
    return pd.Series(files, dtype=object).sort_index().rename_axis("valid_from")


def read_peakid_versions(directory: Path) -> pd.DataFrame:
    """All the versions of a peakid directory in one table.

    :return: :data:`COLUMNS` with ``valid_from`` and ``file`` first, by
        version then file order.
    """
    tables = [
        read_peakid(path).assign(valid_from=start, file=path.name)
        for start, path in peakid_versions(directory).items()
    ]
    if not tables:
        return pd.DataFrame(columns=["valid_from", "file", *COLUMNS])
    return pd.concat(tables, ignore_index=True)[["valid_from", "file", *COLUMNS]]
