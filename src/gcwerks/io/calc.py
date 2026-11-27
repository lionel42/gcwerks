"""Reader of the GCwerks results files ``results/calc/calc.<yyyy>``.

One file per year, one fixed-size binary record per run (little endian), in
run order. The layout follows ``gcwerks-results.key`` (see ``config/Old``):

* a header of 248 bytes: the run times (unix seconds), the run (``std.3``),
  run type, port, the tank, the standard tank and regulator, instrument
  readings (``volume``, ``pamb``, ...) and four run flags;
* one block of 128 bytes per gas of ``peak.list``, in its order: 31 float32
  (the peak, two qualifier ions, the calculated results) and four flag
  characters (``flag_ht``, ``flag_a``, ``flag``, ``flag_pollution``).

So a record has ``248 + 128 * len(peak.list)`` bytes. Values not set are NaN.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

HEADER = [
    ("time", "<i4"),  # run time, unix seconds (GMT)
    ("sample_time", "<i4"),  # start of the sampling
    ("run", "S60"),  # run type and port, e.g. "std.3"
    ("type", "S24"),
    ("port", "<i4"),
    ("portindex", "<i4"),
    ("unknown", "<i4"),  # not in gcwerks-results.key, always 0
    ("tank", "S24"),
    ("stdtank", "S24"),
    ("regulator", "S24"),
    ("site", "S24"),
    ("volume", "<f4"),
    ("pamb", "<f4"),
    ("trap1_p0", "<f4"),
    ("trap1_p1", "<f4"),
    ("trap1", "<f4"),
    ("trap2", "<f4"),
    ("base", "<f4"),
    ("lab_temp", "<f4"),
    ("ups_vout", "<f4"),
    ("ups_vbat", "<f4"),
    ("ups_temp", "<f4"),
    ("flag1", "S1"),
    ("flag2", "S1"),
    ("flag3", "S1"),
    ("flag4", "S1"),
]
HEADER_SIZE = 248

GAS_VALUES = [
    "rt",
    "w",
    "ht",
    "area",
    "skew",
    "noise",
    "start_time",
    "end_time",
    "start_level",
    "end_level",
    "q1_rt",
    "q1_w",
    "q1_ht",
    "q1_area",
    "q2_rt",
    "q2_w",
    "q2_ht",
    "q2_area",
    "rl_ht",
    "rl_a",
    "rl",
    "norm_ht",
    "norm_a",
    "norm_w",
    "C_ht",
    "C_a",
    "C",
    "C_blank",
    "std_stdev",
    "std_rep",
    "Cstd",
]
"""The float32 of a gas block. ``C`` is the reported concentration: from the
height (``C_ht``) when ``flag`` is ``H``, else from the area (``C_a``)."""
GAS_FLAGS = ["flag_ht", "flag_a", "flag", "flag_pollution"]
"""The flag characters of a gas block ("" when not set)."""
GAS_SIZE = 4 * len(GAS_VALUES) + len(GAS_FLAGS)

META_TEXT = ["run", "type", "tank", "stdtank", "regulator", "site"]
META_TEXT += ["flag1", "flag2", "flag3", "flag4"]


def record_dtype(n_gases: int) -> np.dtype:
    """The numpy dtype of a record for ``n_gases`` gases."""
    gas = np.dtype([("values", "<f4", (len(GAS_VALUES),)), ("flags", "S1", (len(GAS_FLAGS),))])
    dtype = np.dtype([*HEADER, ("gases", gas, (n_gases,))])
    assert dtype.itemsize == HEADER_SIZE + GAS_SIZE * n_gases
    return dtype


@dataclass
class Calc:
    """The runs of a calc file.

    :ivar meta: One row per run: the header fields, ``time`` and
        ``sample_time`` as naive GMT timestamps, texts as str ("" if empty).
    :ivar values: Rows like ``meta``, columns (gas, :data:`GAS_VALUES`).
    :ivar flags: Rows like ``meta``, columns (gas, :data:`GAS_FLAGS`), "" if
        not set.
    """

    meta: pd.DataFrame
    values: pd.DataFrame
    flags: pd.DataFrame

    @property
    def gases(self) -> list[str]:
        return list(self.values.columns.get_level_values(0).unique())

    def select(self, rows) -> "Calc":
        """The runs where the boolean ``rows`` (aligned on ``meta``) is true."""
        rows = np.asarray(rows, dtype=bool)
        return Calc(
            self.meta[rows].reset_index(drop=True),
            self.values[rows].reset_index(drop=True),
            self.flags[rows].reset_index(drop=True),
        )


def unique_names(names: list[str]) -> list[str]:
    """``names`` with the repeated ones renamed ``name~2``, ``name~3``, ..."""
    seen: dict[str, int] = {}
    unique = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        unique.append(name if seen[name] == 1 else f"{name}~{seen[name]}")
    return unique


_CUT_AT_NUL = np.frompyfunc(lambda text: text.split("\0", 1)[0], 1, 1)


def _text(array: np.ndarray) -> np.ndarray:
    """Fixed-size C strings as str: cut at the first NUL (bytes after it are not text)."""
    text = np.char.decode(array, "latin-1").astype(object)
    return _CUT_AT_NUL(text).astype(object) if text.size else text


def read_calc(path: Path, gases: list[str]) -> Calc:
    """Read a calc file.

    :param path: ``results/calc/calc.<yyyy>``.
    :param gases: The gases of ``peak.list``, in its order
        (:func:`gcwerks.io.peaks.read_peak_list`): they set the record size.
        A name listed again (``PFTEA`` twice) is renamed ``PFTEA~2``.
    :raises FileNotFoundError: If the file does not exist.
    :raises ValueError: If the file size is not a multiple of the record
        size (``peak.list`` does not match the file).
    """
    path = Path(path)
    gases = unique_names(gases)
    dtype = record_dtype(len(gases))
    size = path.stat().st_size
    if size % dtype.itemsize:
        raise ValueError(
            f"{path}: {size} bytes is not a multiple of the record size {dtype.itemsize}"
            f" ({len(gases)} gases): does peak.list match the file?"
        )
    records = np.fromfile(path, dtype=dtype)

    meta = pd.DataFrame(
        {
            name: _text(records[name]) if name in META_TEXT else records[name]
            for name in records.dtype.names
            if name not in ("gases", "unknown")
        }
    )
    for name in ("time", "sample_time"):
        meta[name] = pd.to_datetime(meta[name].astype("int64"), unit="s")
    values = pd.DataFrame(
        records["gases"]["values"].reshape(len(records), -1).astype(float),
        columns=pd.MultiIndex.from_product([gases, GAS_VALUES], names=["gas", "variable"]),
    )
    flags = pd.DataFrame(
        _text(records["gases"]["flags"].reshape(len(records), -1)),
        columns=pd.MultiIndex.from_product([gases, GAS_FLAGS], names=["gas", "variable"]),
    )
    return Calc(meta, values, flags)


def read_calc_years(directory: Path, years: list[int], gases: list[str]) -> Calc:
    """Read the calc files of ``years`` (missing years are skipped) into one :class:`Calc`."""
    parts = [
        read_calc(Path(directory) / f"calc.{year}", gases)
        for year in sorted(years)
        if (Path(directory) / f"calc.{year}").is_file()
    ]
    if not parts:
        return read_calc_empty(gases)
    return Calc(
        pd.concat([p.meta for p in parts], ignore_index=True),
        pd.concat([p.values for p in parts], ignore_index=True),
        pd.concat([p.flags for p in parts], ignore_index=True),
    )


def read_calc_empty(gases: list[str]) -> Calc:
    """A :class:`Calc` without runs."""
    gases = unique_names(gases)
    records = np.zeros(0, dtype=record_dtype(len(gases)))
    names = [n for n in records.dtype.names if n not in ("gases", "unknown")]
    meta = pd.DataFrame({n: _text(records[n]) if n in META_TEXT else records[n] for n in names})
    for name in ("time", "sample_time"):
        meta[name] = pd.to_datetime(meta[name].astype("int64"), unit="s")
    values = pd.DataFrame(
        columns=pd.MultiIndex.from_product([gases, GAS_VALUES], names=["gas", "variable"]),
        dtype=float,
    )
    flags = pd.DataFrame(
        columns=pd.MultiIndex.from_product([gases, GAS_FLAGS], names=["gas", "variable"]),
        dtype=object,
    )
    return Calc(meta, values, flags)


def write_calc(path: Path, meta: pd.DataFrame, values: np.ndarray, flags: np.ndarray) -> None:
    """Write a calc file (for tests and tools).

    :param meta: Header fields per run (missing fields are 0 or empty),
        ``time``/``sample_time`` as timestamps.
    :param values: Shape (runs, gases, :data:`GAS_VALUES`).
    :param flags: Shape (runs, gases, :data:`GAS_FLAGS`), one-character strings.
    """
    values = np.asarray(values, dtype="<f4")
    records = np.zeros(len(meta), dtype=record_dtype(values.shape[1]))
    for name in meta.columns:
        column = meta[name]
        if name in ("time", "sample_time"):
            column = (pd.to_datetime(column) - pd.Timestamp(0)) // pd.Timedelta(seconds=1)
        elif name in META_TEXT:
            column = column.fillna("").astype(str).str.encode("latin-1")
        records[name] = np.asarray(column)
    records["gases"]["values"] = values
    records["gases"]["flags"] = np.asarray(flags, dtype="S1")
    records.tofile(path)
