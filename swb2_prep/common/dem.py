"""Acquire a DEM from USGS 3DEP for the area of an SWB grid.

The functions here compute the area to request and fetch the data. They are used by
``swb2-prep-dem``. The ``py3dep`` package (and its network access) is imported only
when a DEM is actually fetched, so the other tools do not need it.

The request approach follows the DEM acquisition script of the synthetic_swmm project
(CC0): ask 3DEP for a bounding box given in a metric CRS (EPSG:5070). A metric box
avoids a ``py3dep`` failure on recent GEOS versions that happens when a degree-based
box is buffered internally.
"""

from __future__ import annotations

from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version

import xarray as xr
from rasterio.warp import transform_bounds

from swb2_prep.common.utils import CRSLike

# 3DEP data come back from py3dep in this CRS (CONUS Albers, meters).
DEM_REQUEST_EPSG = 5070
# 3DEP resolutions served by py3dep's fast static DEM service.
SUPPORTED_RESOLUTIONS_METERS = (10, 30, 60)
DEFAULT_RESOLUTION_METERS = 10
# Extra distance around the grid so that resampling and flow direction have data
# beyond the first and last cell.
DEFAULT_MARGIN_METERS = 500.0
# Points added along each edge when transforming a box between CRSs.
BOUNDS_DENSIFY_POINTS = 21
DEM_NODATA_VALUE = -9999.0
PROVENANCE_SOURCE_TEXT = "USGS 3D Elevation Program (3DEP), accessed with py3dep"


def expanded_bounds_in_request_crs(
    bounds: tuple[float, float, float, float],
    bounds_crs: CRSLike,
    margin_meters: float = DEFAULT_MARGIN_METERS,
    request_epsg: int = DEM_REQUEST_EPSG,
) -> tuple[float, float, float, float]:
    """Express a bounding box in the request CRS and widen it by a margin.

    The box is transformed first and widened afterwards, so the margin is always in
    meters whatever CRS the grid uses.

    Args:
        bounds: ``(xmin, ymin, xmax, ymax)`` of the grid, in ``bounds_crs``.
        bounds_crs: CRS of ``bounds`` (EPSG string, PROJ dict, or pyproj CRS).
        margin_meters: Distance added on every side, in meters. Must not be negative.
        request_epsg: EPSG code of the metric CRS used for the request.

    Returns:
        ``(xmin, ymin, xmax, ymax)`` in the request CRS, widened by the margin.

    Raises:
        ValueError: If ``margin_meters`` is negative.
    """
    if margin_meters < 0:
        raise ValueError("margin_meters must not be negative.")
    xmin, ymin, xmax, ymax = transform_bounds(
        bounds_crs, f"EPSG:{request_epsg}", *bounds, densify_pts=BOUNDS_DENSIFY_POINTS
    )
    return (
        float(xmin - margin_meters),
        float(ymin - margin_meters),
        float(xmax + margin_meters),
        float(ymax + margin_meters),
    )


def fetch_3dep_dem(
    request_bounds: tuple[float, float, float, float],
    resolution_meters: int = DEFAULT_RESOLUTION_METERS,
    request_epsg: int = DEM_REQUEST_EPSG,
) -> xr.DataArray:
    """Download a 3DEP DEM for a bounding box. Needs network access and ``py3dep``.

    Args:
        request_bounds: ``(xmin, ymin, xmax, ymax)`` in the request CRS (meters).
        resolution_meters: 3DEP resolution; one of ``SUPPORTED_RESOLUTIONS_METERS``.
        request_epsg: EPSG code of the CRS of ``request_bounds``.

    Returns:
        Elevations in meters as a DataArray in EPSG:5070. Cells without data are
        NaN, and ``DEM_NODATA_VALUE`` is recorded as the nodata value.

    Raises:
        ValueError: If ``resolution_meters`` is not supported.
        ImportError: If ``py3dep`` is not installed.
    """
    if resolution_meters not in SUPPORTED_RESOLUTIONS_METERS:
        raise ValueError(
            f"Resolution {resolution_meters} m is not supported; "
            f"choose from {SUPPORTED_RESOLUTIONS_METERS}."
        )
    try:
        import py3dep
    except ImportError as error:
        raise ImportError(
            "py3dep is required to download a DEM. Install it with "
            "'pip install py3dep' (or 'pip install swb2-prep[dem]')."
        ) from error

    elevations = py3dep.get_dem(request_bounds, resolution=resolution_meters, crs=request_epsg)
    return elevations.rio.write_nodata(DEM_NODATA_VALUE, encoded=False)


def build_provenance_record(
    request_bounds: tuple[float, float, float, float],
    resolution_meters: int,
    margin_meters: float,
    template_file_name: str,
    dem_file_name: str,
    request_epsg: int = DEM_REQUEST_EPSG,
) -> dict:
    """Describe what was requested, so the DEM can be reproduced or questioned later.

    3DEP data can change over time, so the date and the ``py3dep`` version are recorded.
    Only file names are stored, not folders.

    Args:
        request_bounds: Bounds that were requested, in the request CRS.
        resolution_meters: 3DEP resolution that was requested.
        margin_meters: Margin that was added around the grid.
        template_file_name: File name of the grid template the bounds came from.
        dem_file_name: File name of the DEM that was written.
        request_epsg: EPSG code of the request CRS.

    Returns:
        A dictionary that can be written as JSON.
    """
    try:
        py3dep_version = version("py3dep")
    except PackageNotFoundError:
        py3dep_version = "not installed"
    xmin, ymin, xmax, ymax = request_bounds
    return {
        "source": PROVENANCE_SOURCE_TEXT,
        "py3dep_version": py3dep_version,
        "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "resolution_meters": resolution_meters,
        "margin_meters": margin_meters,
        "request_crs": f"EPSG:{request_epsg}",
        "request_bounds": {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax},
        "grid_template": template_file_name,
        "dem_file": dem_file_name,
        "elevation_units": "meters",
    }
