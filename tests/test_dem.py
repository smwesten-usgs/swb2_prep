"""Tests for swb2_prep.common.dem (offline; nothing here uses the network)."""

from __future__ import annotations

import json
import sys

import pytest
from rasterio.warp import transform_bounds

from swb2_prep.common.dem import (
    DEM_REQUEST_EPSG,
    DOWNLOAD_AREA_PADDING_FACTOR,
    build_provenance_record,
    choose_dem_resolution,
    estimate_download_cells,
    expanded_bounds_in_request_crs,
    fetch_3dep_dem,
    grid_cell_size_in_meters,
)

# A 6.8 km square on South Manitou Island in EPSG:5070 (meters).
GRID_BOUNDS_5070 = (772980.0, 2484990.0, 779790.0, 2491800.0)
MARGIN_METERS = 500.0


def test_bounds_in_the_request_crs_are_widened_by_the_margin():
    xmin, ymin, xmax, ymax = GRID_BOUNDS_5070

    result = expanded_bounds_in_request_crs(
        GRID_BOUNDS_5070, f"EPSG:{DEM_REQUEST_EPSG}", MARGIN_METERS
    )

    assert result == pytest.approx(
        (xmin - MARGIN_METERS, ymin - MARGIN_METERS, xmax + MARGIN_METERS, ymax + MARGIN_METERS)
    )


def test_zero_margin_returns_the_bounds_unchanged():
    result = expanded_bounds_in_request_crs(GRID_BOUNDS_5070, "EPSG:5070", 0.0)

    assert result == pytest.approx(GRID_BOUNDS_5070)


def test_bounds_given_in_degrees_are_converted_to_meters_before_the_margin_is_added():
    bounds_in_degrees = transform_bounds("EPSG:5070", "EPSG:4326", *GRID_BOUNDS_5070)

    result = expanded_bounds_in_request_crs(bounds_in_degrees, "EPSG:4326", MARGIN_METERS)

    xmin, ymin, xmax, ymax = GRID_BOUNDS_5070
    # The lat/lon box is the outer box of the original, so the result must contain
    # the original box widened by the margin.
    assert result[0] <= xmin - MARGIN_METERS
    assert result[1] <= ymin - MARGIN_METERS
    assert result[2] >= xmax + MARGIN_METERS
    assert result[3] >= ymax + MARGIN_METERS
    # And the values are meters (thousands), not degrees.
    assert abs(result[0]) > 1000


def test_negative_margin_raises_value_error():
    with pytest.raises(ValueError, match="must not be negative"):
        expanded_bounds_in_request_crs(GRID_BOUNDS_5070, "EPSG:5070", -1.0)


def test_unsupported_resolution_raises_value_error_before_any_download():
    with pytest.raises(ValueError, match="not supported"):
        fetch_3dep_dem(GRID_BOUNDS_5070, resolution_meters=7)


def test_missing_py3dep_gives_a_helpful_import_error(monkeypatch: pytest.MonkeyPatch):
    # A None entry in sys.modules makes "import py3dep" raise ImportError.
    monkeypatch.setitem(sys.modules, "py3dep", None)

    with pytest.raises(ImportError, match="pip install py3dep"):
        fetch_3dep_dem(GRID_BOUNDS_5070, resolution_meters=10)


def test_provenance_record_describes_the_request_and_can_be_written_as_json():
    record = build_provenance_record(
        request_bounds=(1.0, 2.0, 3.0, 4.0),
        resolution_meters=10,
        margin_meters=MARGIN_METERS,
        template_file_name="swb_grid_template.tif",
        dem_file_name="demo__dem_3dep__10m.tif",
    )

    assert record["resolution_meters"] == 10
    assert record["margin_meters"] == MARGIN_METERS
    assert record["request_crs"] == "EPSG:5070"
    assert record["request_bounds"] == {"xmin": 1.0, "ymin": 2.0, "xmax": 3.0, "ymax": 4.0}
    assert record["grid_template"] == "swb_grid_template.tif"
    assert record["dem_file"] == "demo__dem_3dep__10m.tif"
    assert "3DEP" in record["source"]
    assert record["retrieved_utc"].endswith("+00:00")
    json.dumps(record)  # must not raise


def test_provenance_record_stores_file_names_only():
    record = build_provenance_record(
        (1.0, 2.0, 3.0, 4.0), 10, MARGIN_METERS, "template.tif", "dem.tif"
    )

    for key in ("grid_template", "dem_file"):
        assert "/" not in record[key]
        assert "\\" not in record[key]

@pytest.mark.parametrize(
    "grid_cell_size_meters, expected_resolution",
    [
        (5, 10),      # finer than any 3DEP product: use the finest
        (10, 10),
        (29.9, 10),
        (30, 30),
        (59.9, 30),
        (60, 60),
        (90, 60),     # coarser than 60 m: still the coarsest available
        (250, 60),
        (1000, 60),
    ],
)
def test_auto_resolution_is_the_coarsest_not_coarser_than_the_grid(
    grid_cell_size_meters, expected_resolution
):
    assert choose_dem_resolution(grid_cell_size_meters) == expected_resolution


def test_grid_cell_size_in_meters_for_a_metric_crs():
    assert grid_cell_size_in_meters("EPSG:5070", 30.0) == pytest.approx(30.0)


def test_grid_cell_size_in_meters_converts_feet():
    # EPSG:2253 (Michigan Central, international feet)
    assert grid_cell_size_in_meters("EPSG:2253", 100.0) == pytest.approx(30.48, abs=0.01)


def test_grid_cell_size_in_meters_rejects_a_geographic_crs():
    with pytest.raises(ValueError, match="geographic"):
        grid_cell_size_in_meters("EPSG:4326", 0.001)


def test_estimate_download_cells_includes_the_padding_factor():
    bounds = (0.0, 0.0, 3000.0, 6000.0)  # 100 x 200 cells at 30 m

    estimate = estimate_download_cells(bounds, 30)

    assert estimate == int(100 * 200 * DOWNLOAD_AREA_PADDING_FACTOR)


def test_estimate_download_cells_grows_with_finer_resolution():
    bounds = (0.0, 0.0, 6000.0, 6000.0)

    assert estimate_download_cells(bounds, 10) == pytest.approx(
        9 * estimate_download_cells(bounds, 30), rel=0.001
    )
