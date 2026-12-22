# SPDX-License-Identifier: CC0-1.0
"""Tests for the HSG lookup functions in swb2_prep/common/soil.py."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pyogrio = pytest.importorskip("pyogrio")

from swb2_prep.common.soil import (
    list_unmapped_awc_units,
    list_unmapped_hsg_units,
    read_awc_lookup,
    read_hsg_lookup,
    reclassify_mukey_to_awc,
    reclassify_mukey_to_hsg,
)


@pytest.fixture
def small_gpkg(tmp_path: Path) -> Path:
    """Build a tiny GeoPackage with a muaggatt table whose FIDs equal the MUKEYs.

    MUKEY 100: 'A'           -> recognized
    MUKEY 200: None          -> null
    MUKEY 300: ' b/d '       -> recognized after whitespace/case normalization
    MUKEY 400: 'X'           -> unrecognized string

    The aws0150wta column (inches over 150 cm) gives AWC in/ft of
    6.0, null, 3.0 and 0.8 for MUKEYs 100, 200, 300 and 400.
    """
    gpkg_path = tmp_path / "small.gpkg"
    table = pd.DataFrame({
        "musym": ["a", "b", "c", "d"],
        "muname": ["Alpha", "Bravo", "Charlie", "Delta"],
        "hydgrpdcd": ["A", None, " b/d ", "X"],
        "aws0150wta": [75.0, None, 37.5, 10.0],
    })
    pyogrio.write_dataframe(table, gpkg_path, layer="muaggatt", driver="GPKG", geometry_name=None)

    # pyogrio assigns FIDs 1..n; rewrite them so FID equals MUKEY
    with sqlite3.connect(gpkg_path) as connection:
        for old_fid, mukey in zip([1, 2, 3, 4], [100, 200, 300, 400]):
            connection.execute("UPDATE muaggatt SET fid = ? WHERE fid = ?", (mukey + 1000, old_fid))
        for mukey in [100, 200, 300, 400]:
            connection.execute("UPDATE muaggatt SET fid = ? WHERE fid = ?", (mukey, mukey + 1000))
    return gpkg_path


def test_read_hsg_lookup_omits_null_and_unrecognized(small_gpkg: Path):
    """Null and unrecognized HSG strings are left out of the lookup; no default is assumed."""
    lookup = read_hsg_lookup(small_gpkg)

    assert lookup == {100: 1, 300: 6}


def test_read_hsg_lookup_normalizes_whitespace_and_case(small_gpkg: Path):
    """' b/d ' is recognized as B/D (code 6)."""
    assert read_hsg_lookup(small_gpkg)[300] == 6


def test_read_hsg_lookup_default_code_fills_unmapped(small_gpkg: Path):
    """An explicit default_code is assigned to null and unrecognized map units."""
    lookup = read_hsg_lookup(small_gpkg, default_code=1)

    assert lookup == {100: 1, 200: 1, 300: 6, 400: 1}


def test_list_unmapped_hsg_units_reports_null_and_unrecognized(small_gpkg: Path):
    """The unmapped list contains MUKEYs 200 and 400 with their raw values and names."""
    unmapped = list_unmapped_hsg_units(small_gpkg)

    assert sorted(unmapped["MUKEY"].tolist()) == [200, 400]
    assert set(unmapped["muname"]) == {"Bravo", "Delta"}
    assert "hsg_raw" in unmapped.columns


def test_reclassify_gives_nodata_for_unmapped_mukey(small_gpkg: Path):
    """Raster cells with an unmapped MUKEY become nodata, not a default HSG code."""
    mukey_array = np.array([[100, 200, 300, 400, 0]], dtype=np.uint32)

    hsg_array = reclassify_mukey_to_hsg(mukey_array, read_hsg_lookup(small_gpkg), nodata_value=-1)

    assert hsg_array.tolist() == [[1, -1, 6, -1, -1]]


def test_read_hsg_lookup_missing_file_raises(tmp_path: Path):
    """A missing GeoPackage raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        read_hsg_lookup(tmp_path / "does_not_exist.gpkg")

# ---------- AWC ----------

def test_read_awc_lookup_converts_to_inches_per_foot_and_omits_null(small_gpkg: Path):
    """AWC = aws0150wta / 150 * 12; null map units are left out of the lookup."""
    lookup = read_awc_lookup(small_gpkg)

    assert set(lookup) == {100, 300, 400}
    assert lookup[100] == pytest.approx(6.0)
    assert lookup[300] == pytest.approx(3.0)
    assert lookup[400] == pytest.approx(0.8)


def test_read_awc_lookup_default_value_fills_null(small_gpkg: Path):
    """An explicit default_value is assigned to map units with a null AWC."""
    lookup = read_awc_lookup(small_gpkg, default_value=0.6)

    assert lookup[200] == pytest.approx(0.6)
    assert lookup[100] == pytest.approx(6.0)


def test_list_unmapped_awc_units_reports_null_awc(small_gpkg: Path):
    """Only MUKEY 200 has a null AWC."""
    unmapped = list_unmapped_awc_units(small_gpkg)

    assert unmapped["MUKEY"].tolist() == [200]
    assert unmapped["muname"].tolist() == ["Bravo"]


def test_reclassify_awc_gives_nodata_for_null_awc_mukey(small_gpkg: Path):
    """Raster cells of a null-AWC map unit become nodata, not 0.0."""
    mukey_array = np.array([[100, 200, 0]], dtype=np.uint32)

    awc_array = reclassify_mukey_to_awc(mukey_array, read_awc_lookup(small_gpkg), nodata_value=-1.0)

    assert awc_array[0, 0] == pytest.approx(6.0)
    assert awc_array[0, 1] == -1.0
    assert awc_array[0, 2] == -1.0
