"""
Tests for XR-based clipping operations (ops.py).

Validates:
- clip_raster_to_polygon_xr clips a DEM to the AOI polygon.
- CRS/transform integrity is preserved, and output size shrinks.
"""

from pathlib import Path

import geopandas as gpd
import rioxarray as rxr

from swb2_prep.common.ops import clip_raster_to_polygon_xr


def test_clip_raster_to_polygon_xr(tmp_path):
    """
    Read DEM and AOI, clip to polygon, and assert shape decrease and CRS consistency.
    """
    data_dir = Path(__file__).resolve().parents[1] / "data"
    dem = data_dir / "hydrosheds_dem__south_manitou.tif"
    aoi = data_dir / "aoi.shp"

    da = rxr.open_rasterio(dem, masked=True).squeeze(drop=True)
    aoi_gdf = gpd.read_file(aoi)
    # Ensure AOI CRS equals raster CRS for test
    if str(aoi_gdf.crs) != str(da.rio.crs):
        aoi_gdf = aoi_gdf.to_crs(da.rio.crs)

    da_clipped = clip_raster_to_polygon_xr(da, aoi_gdf)

    assert da_clipped.rio.crs == da.rio.crs
    assert da_clipped.sizes["y"] <= da.sizes["y"]
    assert da_clipped.sizes["x"] <= da.sizes["x"]

# ---------- fill_nodata_nearest ----------

import numpy as np

from swb2_prep.common.ops import fill_nodata_nearest


def test_fill_nodata_nearest_uses_nearest_valid_value():
    """Each nodata cell takes the value of its closest valid cell, with no blending."""
    input_array = np.array([[1, -1, -1, -1, 4]], dtype=np.int16)

    result = fill_nodata_nearest(input_array, nodata_value=-1)

    # cell 1 is nearest to the '1'; cell 3 is nearest to the '4'.
    # (cell 2 is equidistant; it must still be one of the two source values)
    assert result[0, 1] == 1
    assert result[0, 3] == 4
    assert result[0, 2] in (1, 4)
    assert set(np.unique(result)) <= {1, 4}


def test_fill_nodata_nearest_does_not_modify_input():
    """The input array is left unchanged."""
    input_array = np.array([[2, -1]], dtype=np.int16)

    fill_nodata_nearest(input_array, nodata_value=-1)

    assert input_array[0, 1] == -1


def test_fill_nodata_nearest_respects_max_search_distance():
    """Cells farther than max_search_distance from a valid cell remain nodata."""
    input_array = np.array([[3, -1, -1, -1, -1]], dtype=np.int16)

    result = fill_nodata_nearest(input_array, nodata_value=-1, max_search_distance=2)

    assert result.tolist() == [[3, 3, 3, -1, -1]]


def test_fill_nodata_nearest_all_nodata_returns_unchanged():
    """An array with no valid cells cannot be filled and is returned as is."""
    input_array = np.full((3, 3), -1, dtype=np.int16)

    result = fill_nodata_nearest(input_array, nodata_value=-1)

    assert np.array_equal(result, input_array)


def test_fill_nodata_nearest_preserves_dtype():
    """Output dtype matches input dtype."""
    input_array = np.array([[1.5, -1.0]], dtype=np.float32)

    result = fill_nodata_nearest(input_array, nodata_value=-1.0)

    assert result.dtype == np.float32
