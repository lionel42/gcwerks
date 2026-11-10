"""Helpers shared by the readers of GCwerks whitespace-separated text files."""

from pathlib import Path

import numpy as np
import pandas as pd


def read_table(
    path: Path,
    names: list[str],
    required: int | None = None,
) -> pd.DataFrame:
    """Read a whitespace-separated file without header into string columns.

    ``#`` starts a comment (whole line or end of line), extra tokens on a line
    are dropped and missing trailing tokens become NaN, also when no line of
    the file has all the columns (e.g. a ``peak.list`` with names only).

    :param path: File to read.
    :param names: Names of the leading columns to keep.
    :param required: Number of leading columns that must be present for a
        row to be kept (default: all of ``names``).
    :return: The table, all columns as strings.
    :raises FileNotFoundError: If the file does not exist.
    """
    required = len(names) if required is None else required
    rows = []
    for line in Path(path).read_text(errors="replace").splitlines():
        tokens = line.split("#", 1)[0].split()[: len(names)]
        if len(tokens) >= max(required, 1):
            rows.append(tokens + [None] * (len(names) - len(tokens)))
    table = pd.DataFrame(rows, columns=names, dtype=object)
    return table.fillna(np.nan)


def is_number(value: object) -> bool:
    """Whether ``value`` is a number or text that :func:`float` can parse.

    Missing values (NaN) count as numbers.
    """
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def yymmdd_to_datetime(dates: pd.Series | str) -> pd.Series | pd.Timestamp:
    """Convert GCwerks ``yymmdd`` dates to timestamps.

    Years starting with ``9`` are in the 1900s, all others in the 2000s.

    :param dates: One date or a series of dates.
    :return: Timestamps at 00:00.
    """
    if isinstance(dates, str):
        return yymmdd_to_datetime(pd.Series([dates])).iloc[0]
    dates = dates.astype(str)
    century = dates.str[0].eq("9").map({True: "19", False: "20"})
    return pd.to_datetime(century + dates, format="%Y%m%d")


def pad(text: str, width: int) -> str:
    """Left-justify ``text`` to ``width`` characters, like GCwerks ``pad()``."""
    return f"{text:<{width}}"
