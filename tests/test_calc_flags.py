"""Readers of the results (calc) and flag files."""

import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gcwerks.io.calc import (
    GAS_FLAGS,
    GAS_VALUES,
    read_calc,
    read_calc_years,
    unique_names,
    write_calc,
)
from gcwerks.io.flags import read_flags, read_range_flags, run_flags
from gcwerks.io.peaks import read_peak_list
from gcwerks.paths import GCWerksPaths

CALC = Path(__file__).parent / "data" / "calc"


def test_read_real_record():
    """One record of a GCwerks calc file: the std run of 2026-01-12 20:04."""
    gases = read_peak_list(CALC / "peak.list")["name"].tolist()
    calc = read_calc(CALC / "calc.2026", gases)
    assert len(calc.meta) == 1
    run = calc.meta.iloc[0]
    assert run["time"] == pd.Timestamp("2026-01-12 20:04")
    assert run["sample_time"] == pd.Timestamp("2026-01-12 19:44")
    assert (run["run"], run["type"], run["port"]) == ("std.3", "std", 3)
    assert (run["tank"], run["stdtank"], run["regulator"]) == ("E-226", "E-226", "V-102544")
    assert run["volume"] == pytest.approx(2091.611)
    assert run["flag1"] == ""

    cf4 = calc.values.loc[0, "CF4"]
    assert cf4["rt"] == pytest.approx(404.5494)
    assert cf4["ht"] == pytest.approx(21895.865)
    assert cf4["area"] == pytest.approx(621368.2)
    assert cf4["Cstd"] == pytest.approx(91.145, abs=1e-3)  # the standard's value
    assert np.isnan(cf4["C"])
    assert calc.flags.loc[0, "CF4"].tolist() == ["", "", "", ""]
    # PFTEA is listed twice in this peak.list
    assert "PFTEA~2" in calc.gases and len(calc.gases) == len(gases)


def test_read_calc_size_mismatch():
    with pytest.raises(ValueError, match="does peak.list match"):
        read_calc(CALC / "calc.2026", ["CF4", "NF3"])


def test_write_read_calc(tmp_path):
    meta = pd.DataFrame(
        {
            "time": pd.to_datetime(["2025-01-01 00:13", "2025-01-01 01:23"]),
            "run": ["std.5", "air.7"],
            "type": ["std", "air"],
            "port": [5, 7],
            "tank": ["E-223", ""],
            "flag1": ["F", ""],
        }
    )
    values = np.full((2, 2, len(GAS_VALUES)), np.nan)
    values[0, 1, GAS_VALUES.index("area")] = 1500.0
    values[1, 0, GAS_VALUES.index("C")] = 530.5
    flags = np.full((2, 2, len(GAS_FLAGS)), "")
    flags[1, 0, GAS_FLAGS.index("flag")] = "H"
    write_calc(tmp_path / "calc.2025", meta, values, flags)

    calc = read_calc_years(tmp_path, [2024, 2025], ["CFC-12", "N2O"])
    assert calc.meta["tank"].tolist() == ["E-223", ""]
    assert calc.meta["flag1"].tolist() == ["F", ""]
    assert calc.meta["time"].tolist() == meta["time"].tolist()
    assert calc.values.loc[0, ("N2O", "area")] == 1500.0
    assert calc.values.loc[1, ("CFC-12", "C")] == 530.5
    assert calc.flags.loc[1, ("CFC-12", "flag")] == "H"
    assert calc.gases == ["CFC-12", "N2O"]

    air = calc.select(calc.meta["type"] == "air")
    assert air.meta["run"].tolist() == ["air.7"] and air.values.index.tolist() == [0]
    assert read_calc_years(tmp_path, [2020], ["CFC-12"]).meta.empty


def test_unique_names():
    assert unique_names(["a", "b", "a", "a"]) == ["a", "b", "a~2", "a~3"]


def test_paths(gcdir):
    paths = GCWerksPaths(gcdir)
    assert paths.calc(2026) == paths.root / "results" / "calc" / "calc.2026"
    assert paths.flags == paths.root / "data" / "flags"
    assert paths.range_flags == paths.root / "data" / "flags-range"


@pytest.fixture
def flag_dirs(tmp_path) -> tuple[Path, Path]:
    flags = tmp_path / "flags"
    flags.mkdir()
    (flags / "2501").write_text(
        "#Date  Time  Gas  Flag  Comment\n"
        "250101 0013  CFC-12  F  not integrated\n"
        "250101 0123  all     F  # valve not turned\n"
        "250101 0123  N2O     X\n"
        "2501x1 0123  N2O     X\n"
    )
    (flags / "2501%").write_text("250101 0013  all  F  backup, not read\n")
    ranges = tmp_path / "flags-range"
    ranges.mkdir()
    (ranges / "2025").write_text(
        "#Start       End          Type  Gas     Flag  Comment\n"
        "250101 0000  250101 0100  all   all     F     # filament\n"
        "250101 0123  -      -     air   N2O     F     # one run\n"
        "250101 0000  250102 0000  5     CFC-12  B\n"
        "250101 0000  250102 2400  all   all     F     # invalid end\n"
        "250105\n"
        "250105 1200\n"
    )
    (ranges / "multiyear_periods").write_text("240101 0000 260101 0000 std all F # long\n")
    return flags, ranges


def test_read_flags(flag_dirs, caplog):
    flags_dir, _ = flag_dirs
    with caplog.at_level(logging.WARNING):
        flags = read_flags(flags_dir)
    assert "2501x1" in caplog.text
    assert flags["gas"].tolist() == ["CFC-12", "all", "N2O"]
    assert flags["comment"].tolist()[:2] == ["not integrated", "valve not turned"]
    assert pd.isna(flags["comment"].iloc[2])
    assert flags["time"].iloc[1] == pd.Timestamp("2025-01-01 01:23")


def test_read_range_flags(flag_dirs, caplog):
    _, ranges_dir = flag_dirs
    with caplog.at_level(logging.WARNING):
        ranges = read_range_flags(ranges_dir)
    assert "invalid end" in caplog.text
    assert "'250105'" in caplog.text and "'250105 1200'" in caplog.text  # short lines skipped
    assert len(ranges) == 4
    one_run = ranges[ranges["comment"] == "one run"].iloc[0]
    assert one_run["start"] == one_run["end"] == pd.Timestamp("2025-01-01 01:23")
    assert ranges.iloc[0]["comment"] == "long"  # multiyear_periods, sorted by start


def test_run_flags(flag_dirs):
    flags_dir, ranges_dir = flag_dirs
    times = pd.to_datetime(["2025-01-01 00:13:40", "2025-01-01 01:23:00", "2025-03-01 00:00:00"])
    matched = run_flags(
        times, ["std", "air", "std"], [5, 7, 5], read_flags(flags_dir), read_range_flags(ranges_dir)
    )
    by_run = {
        run: sorted(zip(group["gas"], group["flag"], group["source"], strict=True))
        for run, group in matched.groupby("run")
    }
    assert by_run[0] == [
        ("CFC-12", "B", "range"),  # port 5
        ("CFC-12", "F", "flags"),  # to the minute
        ("all", "F", "range"),  # filament
        ("all", "F", "range"),  # std, multiyear
    ]
    assert by_run[1] == [
        ("N2O", "F", "range"),
        ("N2O", "X", "flags"),
        ("all", "F", "flags"),
    ]
    assert by_run[2] == [("all", "F", "range")]  # std, multiyear only
    assert run_flags(times, ["std"] * 3, [1] * 3).empty
    # float or text ports match a range flag typed by port like int ports
    for ports in ([5.0, 7.0, 5.0], ["5", "7", "5"], pd.array([5, None, 5], dtype="Int64")):
        again = run_flags(times, ["std", "air", "std"], ports, None, read_range_flags(ranges_dir))
        assert ((again["run"] == 0) & (again["gas"] == "CFC-12")).sum() == 1


def test_calc_texts_cut_at_nul_and_empty_calc(tmp_path):
    meta = pd.DataFrame({"time": [pd.Timestamp("2025-01-01 00:13")], "run": ["std.3\0junk"]})
    write_calc(tmp_path / "calc.2025", meta, np.zeros((1, 1, len(GAS_VALUES))), [[[""] * 4]])
    assert read_calc(tmp_path / "calc.2025", ["CFC-12"]).meta["run"].tolist() == ["std.3"]
    empty = read_calc_years(tmp_path, [2024], ["CFC-12"])
    assert len(empty.meta) == 0
    assert empty.meta["run"].dtype == object and empty.meta["tank"].dtype == object
