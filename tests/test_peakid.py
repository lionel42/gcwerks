import numpy as np
import pandas as pd
import pytest

from gcwerks.io.peakid import peakid_versions, read_peakid, read_peakid_versions, version_start
from gcwerks.io.peaks import read_peak_list
from gcwerks.io.text import read_table
from gcwerks.paths import GCWerksPaths

NEW = """\
# Species  Retention  Window   Target  Qualifier  Qualifier
CFC-12   1220.6  16.0  85.00000 87.00000 101.00000  10.0 35.0  10.0 25.0   0.0  0.0
ethyne   1064.3   4.0  26.00000 0.00000 0.00000   8.0 15.0   8.0 15.0   0.0  0.0
"""
OLD = """\
 O2          202       200       32.5
 CO2	     1000	 20       44 #guess on new column
"""


def test_version_start():
    assert version_start("260522.0000") == pd.Timestamp("2026-05-22")
    assert version_start("140416.1336") == pd.Timestamp("2014-04-16 13:36")
    assert version_start("071201") == pd.Timestamp("2007-12-01")
    assert version_start("0701") == pd.Timestamp("2007-01-01")
    assert version_start("990101") == pd.Timestamp("1999-01-01")
    assert version_start("initial") is None
    assert version_start("261399") is None


def test_read_peakid(tmp_path):
    path = tmp_path / "260522.0000"
    path.write_text(NEW)
    table = read_peakid(path)
    assert table["name"].tolist() == ["CFC-12", "ethyne"]
    cfc12 = table.iloc[0]
    assert (cfc12["rt"], cfc12["window"]) == (1220.6, 16.0)
    assert cfc12[["target_ion", "qualifier_ion_1", "qualifier_ion_2"]].tolist() == [85, 87, 101]
    assert cfc12["extra_2"] == 35.0
    # ion 0: none
    assert np.isnan(table.iloc[1]["qualifier_ion_1"])

    old = tmp_path / "080115"
    old.write_text(OLD)
    table = read_peakid(old)
    assert table["name"].tolist() == ["O2", "CO2"]
    assert table.iloc[0]["target_ion"] == 32.5
    assert table[["qualifier_ion_1", "extra_6"]].isna().all().all()

    bad = tmp_path / "bad"
    bad.write_text("CFC-12 1220.6 16.0\n")
    with pytest.raises(ValueError, match="at least 4"):
        read_peakid(bad)


def test_peakid_versions(tmp_path):
    for name, text in [("260522.0000", NEW), ("0701", OLD), ("initial", OLD)]:
        (tmp_path / name).write_text(text)
    versions = peakid_versions(tmp_path)
    assert versions.index.tolist() == [pd.Timestamp("2007-01-01"), pd.Timestamp("2026-05-22")]
    table = read_peakid_versions(tmp_path)
    assert table["file"].tolist() == ["0701", "0701", "260522.0000", "260522.0000"]
    (tmp_path / "070101").write_text(OLD)  # same start as 0701
    with pytest.raises(ValueError, match="same time"):
        peakid_versions(tmp_path)


def test_peak_list_names_only(tmp_path):
    path = tmp_path / "peak.list"
    path.write_text("NF3\nCF4   \n#1-3butdiene\nCFC-12  H-001 # comment\n")
    table = read_peak_list(path)
    assert table["name"].tolist() == ["NF3", "CF4", "CFC-12"]
    assert table["scale"].isna().tolist() == [True, True, False]


def test_read_table_without_any_full_line(tmp_path):
    path = tmp_path / "table"
    path.write_text("a\nb\n")
    assert read_table(path, ["x", "y"], required=1)["x"].tolist() == ["a", "b"]
    assert read_table(path, ["x", "y"]).empty


def test_peakid_dir():
    paths = GCWerksPaths("/gc")
    assert paths.peakid_dir() == paths.root / "integrator" / "channel0" / "peakid"
