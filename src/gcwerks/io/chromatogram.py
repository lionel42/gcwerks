"""Reader of GCwerks mass-spectrometer chromatogram files (``*.cm``).

No GCwerks source reads these files here, so the layout was worked out from
the files: a Medusa GC-MS (quadrupole, unit masses; scans and SIM runs) and a TOF
(exact masses). There are two layouts, told apart by the header (little-endian
int32, float32 at offsets 20 and 36):

====== ==============================================================
offset content
====== ==============================================================
0      1 (format version?)
4      start of the run, unix seconds
8      unknown (0)
12     number of time windows (layout B); 1 (layout A)
16     kind of run: 0 SIM (layout B), 1 scan, 2 tune, 3 TOF, 4 SIM, 5 scan
20     time scale (float32, 1000: scan times are in ms); 0 before 2012-04
24-35  reserved (0)
36     time between scans, s (float32; layout B: of the first window); 0 for the
       newer files
40     number of channels: the total ion chromatogram plus each ion (layout B:
       of the first window)
44     number of scans (layout B: of the first window); 0 for the TOF
48     unknown (0)
52     number of scans (layout A only: the streams of layout B start here)
====== ==============================================================

Layout A (time scale 1000, or a scan run): the header is followed by compressed
streams (see :mod:`gcwerks.io.compress`):

1. the time of each scan, times the time scale (or the index of the scan, without
   a time scale: the time is then the index times the time between scans);
2. the total ion chromatogram (TIC), one value per scan;
3. for each ion, two streams:

   - its header and scans: the levels are ``m``, ``m + n`` and then
     ``m + n + scan`` for the ``n`` scans where the ion was measured,
     with ``m`` the bits of the mass as float32. ``scan`` is the index of
     the scan for the quadrupole, but the scan time (as in stream 1) for
     the TOF; a file whose ion scans are all scan times is read as such;
   - the ``n`` values of the ion.

Layout B (SIM runs before 2012-04: no time scale, kind 0): one time window after
the other, each with its own masses and time between scans. The first window starts
at 0 s and is described by the header; each next one by a stream whose levels are
``t``, ``t + dt``, ``+ channels``, ``+ scans``, ``+ 0`` and then that plus its TIC,
one value per scan (``t``, ``dt``: the bits of its start and of its time between
scans, s, as float32). The TIC of the first window is a stream of its own. Then the
ions of the window, one stream each: ``m`` and then ``m`` plus each value (``m``:
the bits of the mass). The values are differences wrapped around as int32.
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from gcwerks.io.compress import chromatogram_uncompress

_HEADER = np.dtype(
    [
        ("version", "<i4"),
        ("start", "<i4"),
        ("unknown", "<i4"),
        ("nwindows", "<i4"),
        ("kind", "<i4"),
        ("time_scale", "<f4"),
        ("reserved", "<i4", 3),
        ("scan_interval", "<f4"),
        ("nchannels", "<i4"),
        ("window_nscans", "<i4"),
        ("unknown2", "<i4"),
        ("nscans", "<i4"),
    ]
)
# Size of the header of layout B (no nscans at offset 52)
_HEADER_B_SIZE = 52
# Kind of the SIM runs of layout B (offset 16)
_KIND_WINDOWED = 0
SCAN_KINDS = frozenset({1, 5})
"""Kinds of run (header offset 16) of the scans: the whole mass range is swept at each
scan (1: before 2012-04, 5: after)."""


@dataclass
class IonChromatogram:
    """Signal of one ion, measured on a subset of the scans."""

    mass: float
    scans: np.ndarray
    """Index of the scans where the ion was measured."""
    values: np.ndarray


@dataclass
class Chromatogram:
    """A mass-spectrometer chromatogram: TIC and the signal of each ion."""

    start: pd.Timestamp
    times: np.ndarray
    """Time of each scan in seconds since the start of the run."""
    tic: np.ndarray
    """Total ion chromatogram, one value per scan."""
    ions: list[IonChromatogram] = field(default_factory=list)
    windows: list[int] = field(default_factory=lambda: [0])
    """First scan of each time window (layout B: a mass measured in several windows
    has one ion per window); ``[0]``: one window (layout A)."""
    kind: int | None = None
    """Kind of run (header offset 16): 0 SIM (layout B), 1 scan, 2 tune, 3 TOF, 4 SIM,
    5 scan; None: unknown."""

    @property
    def is_scan(self) -> bool:
        """A scan run: the whole mass range swept at each scan (:data:`SCAN_KINDS`). Each
        scan keeps, for each unit mass, one centroided peak (at its measured mass, e.g.
        69.4 or 69.5) above a threshold: a mass without a value in a scan was swept but
        not found there (no time windows as in SIM)."""
        return self.kind in SCAN_KINDS

    def channels(self) -> dict[str, pd.Series]:
        """The TIC (``"tic"``) and each ion (named after its mass), indexed by time.

        A mass measured in more than one window gets one channel per window
        (``"43"``, ``"43_2"``, ...).
        """
        index = pd.Index(self.times, name="time")
        channels = {"tic": pd.Series(self.tic, index=index, name="tic")}
        for ion in self.ions:
            name = base = f"{ion.mass:g}"
            count = 1
            while name in channels:
                count += 1
                name = f"{base}_{count}"
            channels[name] = pd.Series(ion.values, index=index[ion.scans], name=name)
        return channels


def read_chromatogram(path: Path) -> Chromatogram:
    """Read a mass-spectrometer chromatogram file.

    :param path: The ``*.cm`` file.
    :return: The chromatogram.
    :raises ValueError: If the file does not have the expected layout.
    """
    path = Path(path)
    data = path.read_bytes()
    if len(data) < _HEADER.itemsize:
        raise ValueError(f"{path}: too short for a chromatogram header")
    header = np.frombuffer(data, _HEADER, 1)[0]
    if header["time_scale"] == 0 and header["kind"] == _KIND_WINDOWED:
        return _read_windowed(path, data, header)
    pos = _HEADER.itemsize

    def next_stream() -> np.ndarray:
        nonlocal pos
        if pos >= len(data):
            raise ValueError(f"{path}: unexpected end of file")
        levels, pos = chromatogram_uncompress(data, pos, maxpoints=2**31 - 1)
        return levels

    stored_times = next_stream()
    tic = next_stream()
    if stored_times.size != header["nscans"] or tic.size != header["nscans"]:
        raise ValueError(
            f"{path}: {stored_times.size} times and {tic.size} TIC values, "
            f"expected {header['nscans']} scans"
        )

    ions = []
    for _ in range(header["nchannels"] - 1):
        scans, values = next_stream(), next_stream()
        mass = float(np.int32(scans[0]).view(np.float32))
        npoints = int(scans[1]) - int(scans[0])
        scans = scans[2:].astype(np.int64) - scans[1]
        if not npoints == scans.size == values.size:
            raise ValueError(f"{path}: inconsistent ion stream for mass {mass:g}")
        ions.append(IonChromatogram(mass, scans, values))
    if pos != len(data):
        raise ValueError(f"{path}: {len(data) - pos} unread bytes after the last ion")

    # stored times are increasing: an ion scan is a time if it is found there
    positions = [np.searchsorted(stored_times, ion.scans) for ion in ions]
    if ions and all(
        (found < stored_times.size).all()
        and (stored_times[np.minimum(found, stored_times.size - 1)] == ion.scans).all()
        for ion, found in zip(ions, positions, strict=True)
    ):
        for ion, found in zip(ions, positions, strict=True):
            ion.scans = found
    for ion in ions:
        if ion.scans.size and (ion.scans.min() < 0 or ion.scans.max() >= stored_times.size):
            raise ValueError(f"{path}: scans of mass {ion.mass:g} out of range")
    if header["time_scale"]:
        times = stored_times / np.float64(header["time_scale"])
    elif header["scan_interval"] > 0:  # the scan indices
        times = stored_times * np.float64(header["scan_interval"])
    else:
        raise ValueError(f"{path}: neither a time scale nor a time between scans")

    return Chromatogram(
        start=pd.Timestamp(int(header["start"]), unit="s"),
        times=times,
        tic=tic,
        ions=ions,
        kind=int(header["kind"]),
    )


def _float(bits: int) -> float:
    return float(np.int32(bits).view(np.float32))


def _relative(levels: np.ndarray, base: int) -> np.ndarray:
    """``levels - base``, wrapped around as int32."""
    return ((levels.astype(np.int64) - base + 2**31) % 2**32 - 2**31).astype(np.int64)


def _read_windowed(path: Path, data: bytes, header) -> Chromatogram:
    """A file of layout B (see the module): the windows one after the other."""
    pos = _HEADER_B_SIZE

    def next_stream() -> np.ndarray:
        nonlocal pos
        if pos >= len(data):
            raise ValueError(f"{path}: unexpected end of file")
        levels, pos = chromatogram_uncompress(data, pos, maxpoints=2**31 - 1, clip=False)
        return levels

    times, tic, ions, windows = [], [], [], []
    nscans_total = 0
    for window in range(int(header["nwindows"])):
        if window == 0:
            start, dt = 0.0, float(header["scan_interval"])
            nchannels, nscans = int(header["nchannels"]), int(header["window_nscans"])
            window_tic = next_stream()
        else:
            levels = next_stream()
            if levels.size < 5:
                raise ValueError(f"{path}: window {window} has no header")
            # dt, channels, scans, 0: the steps between the first levels
            steps = (np.diff(levels[:5].astype(np.int64)) + 2**31) % 2**32 - 2**31
            start, dt = _float(int(levels[0])), _float(int(steps[0]))
            nchannels, nscans = int(steps[1]), int(steps[2])
            window_tic = _relative(levels[5:], int(levels[4]))
        if window_tic.size != nscans or not dt > 0:
            raise ValueError(
                f"{path}: window {window}: {window_tic.size} TIC values for {nscans} scans,"
                f" {dt:g} s between scans"
            )
        windows.append(nscans_total)
        times.append(start + dt * np.arange(nscans))
        tic.append(window_tic)
        scans = nscans_total + np.arange(nscans)
        for _ in range(nchannels - 1):
            levels = next_stream()
            mass = _float(int(levels[0]))
            values = _relative(levels[1:], int(levels[0]))
            if values.size != nscans:
                raise ValueError(
                    f"{path}: window {window}: {values.size} values of mass {mass:g}"
                    f" for {nscans} scans"
                )
            ions.append(IonChromatogram(mass, scans, values))
        nscans_total += nscans
    if pos != len(data):
        raise ValueError(f"{path}: {len(data) - pos} unread bytes after the last window")
    times = np.concatenate(times) if times else np.zeros(0)
    if np.any(np.diff(times) <= 0):
        raise ValueError(f"{path}: the windows overlap in time")
    return Chromatogram(
        start=pd.Timestamp(int(header["start"]), unit="s"),
        times=times,
        tic=np.concatenate(tic) if tic else np.zeros(0, dtype=np.int64),
        ions=ions,
        windows=windows,
        kind=int(header["kind"]),
    )
