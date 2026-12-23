# SPDX-License-Identifier: CC0-1.0
"""Tests for swb2_prep/common/gnatsgo.py."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from swb2_prep.common.gnatsgo import (
    check_mukey_coverage,
    read_muaggatt,
    read_mukey_window,
    unique_mukeys,
)
from swb2_prep.common.soil import read_hsg_lookup

# ---------- Fixtures ----------

@pytest.fixture
def mukey_raster(tmp_path: Path) -> Path:
    """A 10 x 10 MUKEY raster, 30 m cells, EPSG:5070, upper-left at (1000, 2000).

    Cell (row, col) holds MUKEY 100 + 10 * row + col, except that column 0 is
    nodata (0). So the MUKEY at the cell in row 3, column 4 is 134.
    """
    path = tmp_path / "mukey.tif"
    values = (100 + 10 * np.arange(10)[:, None] + np.arange(10)[None, :]).astype(np.uint32)
    values[:, 0] = 0
    with rasterio.open(
        path, "w", driver="GTiff", height=10, width=10, count=1, dtype="uint32",
        crs="EPSG:5070", transform=from_origin(1000.0, 2000.0, 30.0, 30.0), nodata=0,
    ) as destination:
        destination.write(values, 1)
    return path


# ---------- read_mukey_window ----------

def test_read_mukey_window_reads_requested_cells(mukey_raster: Path):
    """A bounding box on cell edges returns exactly those cells when pad_cells=0."""
    # Cells rows 2-3, columns 4-6: x 1120..1210, y 1880..1940
    window = read_mukey_window(
        mukey_raster, (1120.0, 1880.0, 1210.0, 1940.0), "EPSG:5070", pad_cells=0
    )

    assert window.array.shape == (2, 3)
    assert window.array[0, 0] == 124   # row 2, column 4
    assert window.array[1, 2] == 136   # row 3, column 6
    assert window.transform.c == pytest.approx(1120.0)
    assert window.transform.f == pytest.approx(1940.0)


def test_read_mukey_window_pads_and_clips_to_raster(mukey_raster: Path):
    """Padding adds cells on each side but never reaches outside the raster."""
    window = read_mukey_window(
        mukey_raster, (1120.0, 1880.0, 1210.0, 1940.0), "EPSG:5070", pad_cells=1
    )
    assert window.array.shape == (4, 5)

    corner_window = read_mukey_window(
        mukey_raster, (1000.0, 1940.0, 1060.0, 2000.0), "EPSG:5070", pad_cells=3
    )
    assert corner_window.array.shape == (5, 5)  # clipped at the top and left edges


def test_read_mukey_window_rounds_partial_cells_outward(mukey_raster: Path):
    """A box that cuts through cells includes the whole of each touched cell."""
    window = read_mukey_window(
        mukey_raster, (1125.0, 1885.0, 1205.0, 1935.0), "EPSG:5070", pad_cells=0
    )

    assert window.array.shape == (2, 3)


def test_read_mukey_window_converts_bounds_from_other_crs(mukey_raster: Path):
    """Bounds given in another CRS (WGS84) are converted to the raster CRS."""
    from rasterio.warp import transform_bounds

    bounds_wgs84 = transform_bounds("EPSG:5070", "EPSG:4326", 1100.0, 1800.0, 1300.0, 1900.0)

    window = read_mukey_window(mukey_raster, bounds_wgs84, "EPSG:4326", pad_cells=0)

    assert window.array.size > 0
    assert window.crs.to_string() == "EPSG:5070"


def test_read_mukey_window_no_overlap_raises(mukey_raster: Path):
    """A bounding box away from the raster raises a clear ValueError."""
    with pytest.raises(ValueError, match="does not overlap"):
        read_mukey_window(mukey_raster, (5000.0, 5000.0, 5100.0, 5100.0), "EPSG:5070")


def test_read_mukey_window_missing_file_raises(tmp_path: Path):
    """A missing raster raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        read_mukey_window(tmp_path / "missing.tif", (0, 0, 1, 1), "EPSG:5070")


# ---------- unique_mukeys ----------

def test_unique_mukeys_drops_nodata_and_sorts():
    """Distinct MUKEYs are returned sorted, without the nodata value."""
    array = np.array([[5, 0, 3], [3, 5, 9]], dtype=np.uint32)

    assert unique_mukeys(array, nodata=0).tolist() == [3, 5, 9]


def test_unique_mukeys_keeps_everything_without_nodata():
    """With nodata=None every distinct value is kept."""
    array = np.array([[5, 0]], dtype=np.uint32)

    assert unique_mukeys(array, nodata=None).tolist() == [0, 5]


# ---------- read_muaggatt ----------

def test_read_muaggatt_uses_fid_when_no_mukey_column(make_muaggatt_gpkg):
    """In a FID=MUKEY subset, the MUKEY comes from the feature ID."""
    gpkg_path = make_muaggatt_gpkg(
        mukeys=[190786, 190824], musym=["Du", "Lb"], muname=["Dune land", "Lake beaches"],
        hydgrpdcd=[None, None], aws0150wta=[None, None], mukey_column=False,
    )

    table = read_muaggatt(gpkg_path)

    assert sorted(table["MUKEY"].tolist()) == [190786, 190824]
    assert table["MUKEY"].dtype == np.uint32


def test_read_muaggatt_uses_mukey_column_when_present(make_muaggatt_gpkg):
    """In the CONUS layout, the MUKEY comes from the 'mukey' attribute (stored as text)."""
    gpkg_path = make_muaggatt_gpkg(
        mukeys=[190786, 190824], musym=["Du", "Lb"], muname=["Dune land", "Lake beaches"],
        hydgrpdcd=["A", "B"], aws0150wta=[75.0, 30.0], mukey_column=True,
    )

    table = read_muaggatt(gpkg_path)

    assert table["MUKEY"].tolist() == [190786, 190824]
    assert "mukey" not in table.columns  # renamed to MUKEY, not duplicated


def test_read_muaggatt_filters_by_mukeys(make_muaggatt_gpkg):
    """Only the requested MUKEYs are returned."""
    gpkg_path = make_muaggatt_gpkg(
        mukeys=[1, 2, 3], musym=["a", "b", "c"], muname=["x", "y", "z"],
        hydgrpdcd=["A", "B", "C"], aws0150wta=[1.0, 2.0, 3.0], mukey_column=True,
    )

    table = read_muaggatt(gpkg_path, mukeys=[2, 3, 99])

    assert sorted(table["MUKEY"].tolist()) == [2, 3]


def test_read_muaggatt_missing_file_raises(tmp_path: Path):
    """A missing GeoPackage raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        read_muaggatt(tmp_path / "missing.gpkg")


def test_soil_lookup_works_with_both_gpkg_layouts(make_muaggatt_gpkg):
    """The HSG lookup gives the same result from a FID layout and a mukey-column layout."""
    # dict(...) with keyword arguments reads more clearly here than a dict literal
    # with quoted keys; the dict is passed on as **common.
    common = dict(  # noqa: C408
        mukeys=[11, 22], musym=["a", "b"], muname=["x", "y"],
        hydgrpdcd=["A", "C/D"], aws0150wta=[1.0, 2.0],
    )
    fid_layout = make_muaggatt_gpkg(**common, mukey_column=False, file_name="fid.gpkg")
    column_layout = make_muaggatt_gpkg(**common, mukey_column=True, file_name="column.gpkg")

    assert read_hsg_lookup(fid_layout) == read_hsg_lookup(column_layout) == {11: 1, 22: 7}


def test_soil_lookup_can_be_limited_to_mukeys(make_muaggatt_gpkg):
    """read_hsg_lookup(mukeys=...) builds the lookup only for those MUKEYs."""
    gpkg_path = make_muaggatt_gpkg(
        mukeys=[11, 22, 33], musym=["a", "b", "c"], muname=["x", "y", "z"],
        hydgrpdcd=["A", "B", "C"], aws0150wta=[1.0, 2.0, 3.0], mukey_column=True,
    )

    assert read_hsg_lookup(gpkg_path, mukeys=[22]) == {22: 2}


# ---------- check_mukey_coverage ----------

def test_check_mukey_coverage_reports_matches_and_missing():
    """The result counts matched MUKEYs and lists the ones missing from the table."""
    coverage = check_mukey_coverage(np.array([1, 2, 3, 4], dtype=np.uint32), [2, 3, 99])

    assert coverage.raster_mukey_count == 4
    assert coverage.matched_mukey_count == 2
    assert coverage.missing_mukeys.tolist() == [1, 4]
    assert coverage.matched_fraction == pytest.approx(0.5)


def test_check_mukey_coverage_no_match_raises():
    """If no raster MUKEY is in the table, the check raises a ValueError."""
    with pytest.raises(ValueError, match="None of the 2 MUKEYs"):
        check_mukey_coverage(np.array([1, 2], dtype=np.uint32), [10, 20])


def test_check_mukey_coverage_empty_raster_is_not_an_error():
    """A window with no valid MUKEYs gives a coverage fraction of 1.0 and no error."""
    coverage = check_mukey_coverage(np.array([], dtype=np.uint32), [10])

    assert coverage.raster_mukey_count == 0
    assert coverage.matched_fraction == 1.0