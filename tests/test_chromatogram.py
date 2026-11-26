import numpy as np
import pandas as pd
import pytest
from binary_files import chromatogram_bytes, windowed_chromatogram_bytes

from gcwerks.io.chromatogram import read_chromatogram


def test_read_chromatogram(tmp_path):
    path = tmp_path / "run.cm"
    path.write_bytes(
        chromatogram_bytes(
            [0, 166, 333, 500],
            [5, 9, 7, 5],
            [(43.0, [1, 2], [4, 2]), (19.0, [0, 1, 2, 3], [5, 5, 5, 5])],
        )
    )
    chromatogram = read_chromatogram(path)
    assert chromatogram.start == pd.Timestamp("2026-10-04 10:54:24")
    np.testing.assert_array_equal(chromatogram.times, [0, 0.166, 0.333, 0.5])
    np.testing.assert_array_equal(chromatogram.tic, [5, 9, 7, 5])
    assert [ion.mass for ion in chromatogram.ions] == [43.0, 19.0]
    np.testing.assert_array_equal(chromatogram.ions[0].scans, [1, 2])

    channels = chromatogram.channels()
    assert list(channels) == ["tic", "43", "19"]
    assert list(channels["43"].index) == [0.166, 0.333]
    assert list(channels["43"]) == [4, 2]


def test_read_chromatogram_scans_as_times(tmp_path):
    # TOF files store the scan time instead of the scan index
    path = tmp_path / "run.cm"
    path.write_bytes(
        chromatogram_bytes([0, 17, 33, 50], [5, 9, 7, 5], [(28.0056, [17, 33], [4, 2])])
    )
    ion = read_chromatogram(path).ions[0]
    assert ion.mass == pytest.approx(28.0056)
    np.testing.assert_array_equal(ion.scans, [1, 2])


def test_read_chromatogram_duplicate_mass(tmp_path):
    path = tmp_path / "run.cm"
    path.write_bytes(chromatogram_bytes([0, 500], [5, 9], [(43.0, [0], [4]), (43.0, [1], [3])]))
    assert list(read_chromatogram(path).channels()) == ["tic", "43", "43_2"]


def test_read_chromatogram_truncated(tmp_path):
    path = tmp_path / "run.cm"
    path.write_bytes(chromatogram_bytes([0, 166], [5, 9], [(43.0, [1], [4])])[:-30])
    with pytest.raises(ValueError):
        read_chromatogram(path)


def test_read_chromatogram_quadrupole_example(data_dir):
    chromatogram = read_chromatogram(data_dir / "261004.1054.air.7.cm")
    assert chromatogram.start == pd.Timestamp("2026-10-04 10:54:24")
    assert chromatogram.times.size == chromatogram.tic.size == 14452
    assert chromatogram.times[-1] == pytest.approx(2399.898)
    assert len(chromatogram.ions) == 98
    ion = chromatogram.ions[0]
    assert ion.mass == 19.0
    assert ion.scans[0] == 6671
    assert ion.values.size == 362


def test_read_chromatogram_tof_example(data_dir):
    chromatogram = read_chromatogram(data_dir / "261022.1857.air.1.cm")
    assert chromatogram.start == pd.Timestamp("2026-10-22 18:57:00")
    assert chromatogram.times.size == chromatogram.tic.size == 18600
    assert len(chromatogram.ions) == 364
    ion = chromatogram.ions[0]
    assert ion.mass == pytest.approx(17.0022, abs=1e-4)
    assert chromatogram.times[ion.scans[0]] == pytest.approx(158.611)
    assert ion.values.size == 961


def test_read_windowed_chromatogram(tmp_path):
    """Layout B: the windows one after the other, each with its masses and scan time; a
    mass in two windows is one ion per window. Large values: beyond the clip of the
    compression once added to the bits of the mass."""
    path = tmp_path / "120328.2128.std.9"
    path.write_bytes(
        windowed_chromatogram_bytes(
            [
                (0.0, 0.5, [97, 99, 98], [(69.0, [48, 50, 49]), (50.0, [49, 49, 49])]),
                (1.6, 0.25, [10, 10**9], [(69.0, [5, 10**9 - 5]), (127.0, [5, 5])]),
            ]
        )
    )
    chromatogram = read_chromatogram(path)
    assert chromatogram.start == pd.Timestamp("2012-03-28 21:28:25")
    np.testing.assert_allclose(chromatogram.times, [0, 0.5, 1.0, 1.6, 1.85])
    np.testing.assert_array_equal(chromatogram.tic, [97, 99, 98, 10, 10**9])
    assert chromatogram.windows == [0, 3]
    assert chromatogram.kind == 0 and not chromatogram.is_scan
    assert [ion.mass for ion in chromatogram.ions] == [69.0, 50.0, 69.0, 127.0]
    np.testing.assert_array_equal(chromatogram.ions[2].scans, [3, 4])
    np.testing.assert_array_equal(chromatogram.ions[2].values, [5, 10**9 - 5])
    assert list(chromatogram.channels()) == ["tic", "69", "50", "69_2", "127"]


def test_read_scans_without_time_scale(tmp_path):
    """The scan runs before 2012-04: scan indices, times from the time between scans."""
    data = bytearray(chromatogram_bytes([0, 1, 2], [5, 9, 7], [(43.0, [1, 2], [4, 2])]))
    data[16:24] = np.array([1], "<i4").tobytes() + np.array([0.0], "<f4").tobytes()
    data[36:40] = np.array([0.25], "<f4").tobytes()
    path = tmp_path / "run.scan"
    path.write_bytes(bytes(data))
    chromatogram = read_chromatogram(path)
    np.testing.assert_allclose(chromatogram.times, [0, 0.25, 0.5])
    assert chromatogram.kind == 1 and chromatogram.is_scan
