"""Run names, ports log and gcexport output."""

import logging
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gcwerks.io.export import (
    INVALID_FLAGS,
    gcexport_columns,
    gcexport_command,
    read_gcexport,
    split_flag,
)
from gcwerks.io.ports import read_ports_log, tanks_on_ports
from gcwerks.io.runs import list_runs, parse_run_name
from gcwerks.paths import GCWerksPaths

GCEXPORT = Path(__file__).parent / "data" / "gcexport.txt"


def test_parse_run_name():
    run = parse_run_name("250101.0013.std.5")
    assert run.time == pd.Timestamp("2025-01-01 00:13")
    assert (run.type, run.port) == ("std", 5)
    tune = parse_run_name("990101.2359.tune")
    assert tune.time == pd.Timestamp("1999-01-01 23:59")
    assert tune.port is None
    assert parse_run_name("notarun") is None
    assert parse_run_name("251399.0000.air.1") is None  # invalid date


def test_list_runs(gcdir):
    paths = GCWerksPaths(gcdir)
    runs = list_runs(paths)
    assert list(runs["name"]) == [
        "250101.0013.std.5",
        "250101.0123.air.7",
        "250120.1100.tank.1",
        "250125.0000.tank.3",
        "250130.0300.tank.5",
        "250131.1200.std.9",
        "260112.1907.tune",
    ]
    assert runs["port"].isna().sum() == 1
    assert list_runs(paths, [2025]).equals(runs)
    assert list_runs(paths, [2024]).empty


def test_read_ports_log(gcdir, caplog):
    with caplog.at_level(logging.WARNING):
        ports = read_ports_log(GCWerksPaths(gcdir).ports_log)
    # sorted by time; the backup file 0701% is not read
    assert list(ports["tank"]) == [
        "14m_air",
        "E-223",
        "E-223-D2",
        "E-223-tank",
        "E-200",
        "E-223",
        "J-290",
    ]
    first = ports.iloc[0]
    assert first["time"] == pd.Timestamp("2007-11-01")
    assert (first["port"], first["regulator"], first["type"]) == (5, "ASM", "air")
    assert pd.isna(first["site"]) and pd.isna(first["fill_date"])
    assert first["comment"] == "through air sampling module"
    by_tank = ports.set_index("tank")
    assert by_tank.loc["E-223-D2", "fill_date"] == pd.Timestamp("2025-01-15 12:00")
    assert by_tank.loc["J-290", "site"] == "JFJ"
    assert pd.isna(by_tank.loc["J-290", "fill_date"])
    messages = caplog.text
    assert "expected 8 columns" in messages
    assert "invalid date, time or port" in messages
    assert "invalid fill date 'bad' of J-290" in messages


def test_read_ports_log_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_ports_log(tmp_path / "ports.log")


def test_tanks_on_ports(gcdir):
    ports = read_ports_log(GCWerksPaths(gcdir).ports_log)
    runs = list_runs(GCWerksPaths(gcdir))
    tanks = tanks_on_ports(ports, runs["time"], runs["port"])
    assert tanks.fillna("none").tolist() == [
        "E-223",  # port 5 since 241122
        "none",  # port 7: never set
        "E-223-D2",
        "E-223-tank",
        "E-223",  # port 5 set again on 250130, same tank
        "E-200",
        "none",  # no port
    ]
    # a run exactly at the time of a line gets that line's tank
    exact = tanks_on_ports(ports, [pd.Timestamp("2025-01-20 10:52")], [1])
    assert list(exact) == ["E-223-D2"]
    before = tanks_on_ports(ports, [pd.Timestamp("2025-01-20 10:51")], [1])
    assert pd.isna(before[0])


def test_split_flag():
    assert split_flag("1445250H") == (1445250.0, "H")
    assert split_flag("12.5*") == (12.5, "*")
    assert split_flag("410.5") == (410.5, "")
    assert np.isnan(split_flag("nan")[0]) and split_flag("nan")[1] == ""
    assert np.isnan(split_flag("inf")[0]) and split_flag("inf")[1] == ""
    assert np.isnan(split_flag("-infH")[0]) and split_flag("-infH")[1] == "H"
    assert np.isnan(split_flag("abc")[0])
    assert np.isnan(split_flag("-")[0])


def test_read_gcexport(caplog):
    with caplog.at_level(logging.WARNING):
        export = read_gcexport(GCEXPORT)
    assert "line 7 has 5 columns instead of 8, skipped" in caplog.text
    assert export.gases == ["CFC-12", "N2O"]
    assert list(export.meta.columns) == ["time", "type", "sample"]
    assert list(export.meta["time"]) == [
        pd.Timestamp("2025-01-01 00:13"),
        pd.Timestamp("2025-01-01 01:23"),
        pd.Timestamp("2025-01-20 11:00"),
        pd.Timestamp("1999-01-01 00:00"),
    ]
    assert list(export.meta["sample"]) == ["E-223", "-", "E-223-D2", "-"]
    assert export.values[("CFC-12", "area")].tolist() == [1506527, 1532954, 1445250, 123]
    assert export.flags[("CFC-12", "area")].tolist() == ["", "H", "F", ""]
    assert export.flags[("CFC-12", "ht")].tolist() == ["", "*", "", ""]
    assert np.isnan(export.values.at[1, ("N2O", "C")])
    assert export.values.at[2, ("N2O", "C")] == 331.5
    assert export.flags.at[2, ("N2O", "C")] == "B"
    assert {"*", "F"} == INVALID_FLAGS


def test_gcexport_long():
    long = read_gcexport(GCEXPORT).long()
    assert list(long.columns) == ["time", "type", "sample", "gas", "variable", "value", "flag"]
    assert len(long) == 4 * 4
    row = long[(long["sample"] == "E-223-D2") & (long["variable"] == "area")].iloc[0]
    assert (row["gas"], row["value"], row["flag"]) == ("CFC-12", 1445250, "F")


def test_read_gcexport_seconds_and_no_created_line(tmp_path):
    path = tmp_path / "export.txt"
    path.write_text("     -      -  CFC-11\n  date   time    area\n250101 001330   12.5\n")
    export = read_gcexport(path)
    assert export.meta["time"][0] == pd.Timestamp("2025-01-01 00:13:30")
    assert list(export.meta.columns) == ["time"]


def test_read_gcexport_errors(tmp_path):
    path = tmp_path / "export.txt"
    path.write_text("Created: today\n")
    with pytest.raises(ValueError, match="no gcexport header"):
        read_gcexport(path)
    path.write_text("   -  CFC-11\ntype  area\nair 1\n")
    with pytest.raises(ValueError, match="no date and time"):
        read_gcexport(path)
    path.write_text("   -  - CFC-11\ndate time area\n2025-01-01 00:13 1\n")
    with pytest.raises(ValueError, match="yymmdd"):
        read_gcexport(path)


def test_read_gcexport_empty(tmp_path):
    path = tmp_path / "export.txt"
    path.write_text("   -    -  CFC-11\ndate time area\n")
    export = read_gcexport(path)
    assert export.meta.empty and export.values.empty
    assert export.long().empty


def test_gcexport_command():
    columns = gcexport_columns(["CFC-12", "N2O"], ["area", "C"])
    assert columns == ["time", "type", "sample", "CFC-12.area", "CFC-12.C", "N2O.area", "N2O.C"]
    command = gcexport_command(
        Path("/agage/jfj"), columns, mindate=date(2025, 1, 1), maxdate=date(2025, 2, 1)
    )
    assert command[:7] == [
        "gcexport",
        "-gcdir",
        "/agage/jfj",
        "-mindate",
        "250101",
        "-maxdate",
        "250201",
    ]
    assert command[7:] == columns


def test_ports_log_free_port_and_comment_without_hash(tmp_path):
    log = tmp_path / "0701"
    log.write_text(
        "250101 0000 5 E-223 V-1 std - - quat as std\n250110 0000 5 - - - - - # port 5 free\n"
    )
    ports = read_ports_log(log)
    assert ports["comment"].tolist() == ["quat as std", "port 5 free"]
    assert pd.isna(ports["tank"].iloc[1])
    tanks = tanks_on_ports(ports, pd.to_datetime(["2025-01-05", "2025-01-15"]), [5, 5])
    assert tanks.iloc[0] == "E-223" and pd.isna(tanks.iloc[1])
