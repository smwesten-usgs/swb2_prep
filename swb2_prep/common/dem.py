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
from pyproj import CRS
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

RESOLUTION_AUTO = "auto"
BYTES_PER_CELL = 4  # float32 elevations
# The DEM that py3dep returns covers more than the box requested, because its source
# grid is rotated relative to EPSG:5070. The area was 1.33 to 1.43 times the request in
# the three cases measured (6.8 km at 10 m and 30 m, 60 km at 30 m), so estimates use 1.5.
DOWNLOAD_AREA_PADDING_FACTOR = 1.5
# About 400 MB of float32 elevations; larger requests need an explicit --max-cells.
DEFAULT_MAX_CELLS = 100_000_000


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


def grid_cell_size_in_meters(grid_crs: CRSLike, cell_size_in_crs_units: float) -> float:
    """Convert a grid cell size from CRS units to meters.

    Args:
        grid_crs: CRS of the grid (EPSG string, PROJ dict, or pyproj CRS).
        cell_size_in_crs_units: Cell size in the units of ``grid_crs``.

    Returns:
        Cell size in meters.

    Raises:
        ValueError: If the CRS is geographic (cell size in degrees), where the size
            in meters depends on latitude.
    """
    crs = CRS.from_user_input(grid_crs)
    if crs.is_geographic:
        raise ValueError(
            "The grid CRS is geographic (cell size in degrees); give --resolution "
            "explicitly instead of 'auto'."
        )
    meters_per_unit = crs.axis_info[0].unit_conversion_factor
    return float(cell_size_in_crs_units * meters_per_unit)


def choose_dem_resolution(grid_cell_size_meters: float) -> int:
    """Pick the 3DEP resolution for a grid: the coarsest one not coarser than the grid.

    The DEM is averaged onto the grid, so each grid cell should contain at least one DEM
    cell. A coarser DEM keeps downloads small; the finest (10 m) is used for grids of
    10 m or finer.

    Args:
        grid_cell_size_meters: Grid cell size in meters.

    Returns:
        One of ``SUPPORTED_RESOLUTIONS_METERS``.
    """
    candidates = [r for r in SUPPORTED_RESOLUTIONS_METERS if r <= grid_cell_size_meters]
    return max(candidates) if candidates else min(SUPPORTED_RESOLUTIONS_METERS)


def estimate_download_cells(
    request_bounds: tuple[float, float, float, float], resolution_meters: int
) -> int:
    """Estimate how many cells the downloaded DEM will have.

    Args:
        request_bounds: ``(xmin, ymin, xmax, ymax)`` in meters.
        resolution_meters: 3DEP resolution.

    Returns:
        Estimated number of cells, including the extra area py3dep returns
        (``DOWNLOAD_AREA_PADDING_FACTOR``).
    """
    xmin, ymin, xmax, ymax = request_bounds
    request_cells = ((xmax - xmin) / resolution_meters) * ((ymax - ymin) / resolution_meters)
    return int(request_cells * DOWNLOAD_AREA_PADDING_FACTOR)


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
    resolution_choice: str = "explicit",
    estimated_cells: int | None = None,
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
        resolution_choice: ``'auto'`` if the resolution was chosen from the grid cell
            size, otherwise ``'explicit'``.
        estimated_cells: Cell count estimated before the download, if known.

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
        "resolution_choice": resolution_choice,
        "estimated_cells": estimated_cells,
        "margin_meters": margin_meters,
        "request_crs": f"EPSG:{request_epsg}",
        "request_bounds": {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax},
        "grid_template": template_file_name,
        "dem_file": dem_file_name,
        "elevation_units": "meters",
    }
