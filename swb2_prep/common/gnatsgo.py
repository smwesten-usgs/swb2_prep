# -*- coding: utf-8 -*-
"""
Helpers for working with gNATSGO data: a MUKEY raster and the ``muaggatt``
table of a gNATSGO GeoPackage.

The MUKEY raster stores a map unit key (MUKEY) in every cell. The ``muaggatt``
table holds soil attributes for each MUKEY. The functions here read only the
part of the (very large) CONUS files that a project needs, and check that the
raster and the table agree about which MUKEYs exist.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Tuple

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import rasterio
import rioxarray  # noqa: F401  (registers the .rio accessor)
import xarray as xr
from rasterio.transform import Affine
from rasterio.warp import transform_bounds
from rasterio.windows import Window, WindowError

from swb2_prep.common.utils import CRSLike, PathLike, crs_equal

__all__ = [
    "MukeyWindow",
    "MukeyCoverage",
    "read_mukey_window",
    "read_mukey_window_for_template",
    "mukey_window_to_dataarray",
    "unique_mukeys",
    "read_muaggatt",
    "check_mukey_coverage",
    "report_mukey_coverage",
    "write_muaggatt_subset",
]

MukeyBounds = Tuple[float, float, float, float]


@dataclass(frozen=True)
class MukeyWindow:
    """A window of MUKEY values read from a MUKEY raster.

    Attributes:
        array: 2-D array of MUKEY values (same dtype as the raster).
        transform: Affine transform of the window.
        crs: Coordinate reference system of the raster.
        nodata: NoData value of the raster, or ``None`` if it has none.
    """

    array: np.ndarray
    transform: Affine
    crs: rasterio.crs.CRS
    nodata: Optional[float]


@dataclass(frozen=True)
class MukeyCoverage:
    """Result of comparing raster MUKEYs with the MUKEYs in a table.

    Attributes:
        raster_mukey_count: Number of distinct MUKEYs found in the raster window.
        matched_mukey_count: How many of those are present in the table.
        missing_mukeys: MUKEYs found in the raster but not in the table.
    """

    raster_mukey_count: int
    matched_mukey_count: int
    missing_mukeys: np.ndarray

    @property
    def matched_fraction(self) -> float:
        """Fraction of raster MUKEYs present in the table (1.0 if there are none)."""
        if self.raster_mukey_count == 0:
            return 1.0
        return self.matched_mukey_count / self.raster_mukey_count


def read_mukey_window(
    raster_path: PathLike,
    bounds: MukeyBounds,
    bounds_crs: CRSLike,
    *,
    pad_cells: int = 1,
) -> MukeyWindow:
    """Read the part of a MUKEY raster that covers a bounding box.

    The bounding box is converted to the raster's CRS when the two differ. The
    window is rounded outward to whole cells, padded by ``pad_cells`` cells on
    every side, and clipped to the raster extent.

    Args:
        raster_path: Path to the MUKEY raster (e.g., the CONUS ``muraster_30m.tif``).
        bounds: ``(xmin, ymin, xmax, ymax)`` in ``bounds_crs``.
        bounds_crs: CRS of ``bounds`` (EPSG string, PROJ dict, or pyproj CRS).
        pad_cells: Extra raster cells to include around the bounding box
            (default 1) so that reprojection and resampling have data at the edges.

    Returns:
        A :class:`MukeyWindow` with the MUKEY values and their georeferencing.

    Raises:
        FileNotFoundError: If ``raster_path`` does not exist.
        ValueError: If the bounding box does not overlap the raster.
    """
    raster_path = Path(raster_path)
    if not raster_path.exists():
        raise FileNotFoundError(f"MUKEY raster not found: {raster_path}")

    with rasterio.open(raster_path) as source:
        if crs_equal(bounds_crs, source.crs):
            bounds_in_raster_crs = bounds
        else:
            bounds_in_raster_crs = transform_bounds(
                bounds_crs, source.crs, *bounds, densify_pts=21
            )

        exact_window = rasterio.windows.from_bounds(
            *bounds_in_raster_crs, transform=source.transform
        )

        first_column = math.floor(exact_window.col_off) - pad_cells
        first_row = math.floor(exact_window.row_off) - pad_cells
        end_column = math.ceil(exact_window.col_off + exact_window.width) + pad_cells
        end_row = math.ceil(exact_window.row_off + exact_window.height) + pad_cells
        padded_window = Window(
            first_column, first_row, end_column - first_column, end_row - first_row
        )

        try:
            window = padded_window.intersection(Window(0, 0, source.width, source.height))
        except WindowError as error:
            raise ValueError(
                f"Bounding box {bounds} ({bounds_crs}) does not overlap MUKEY raster "
                f"{raster_path}."
            ) from error

        array = source.read(1, window=window)
        return MukeyWindow(
            array=array,
            transform=source.window_transform(window),
            crs=source.crs,
            nodata=source.nodata,
        )


def read_mukey_window_for_template(
    raster_path: PathLike,
    template: xr.DataArray,
    *,
    pad_cells: int = 1,
) -> MukeyWindow:
    """Read the part of a MUKEY raster that covers a grid template.

    Args:
        raster_path: Path to the MUKEY raster.
        template: Template grid (a DataArray with CRS and transform via ``.rio``),
            e.g., the ``swb_grid_template.tif`` written by ``swb2-prep-grid``.
        pad_cells: Extra raster cells to include on every side (default 1).

    Returns:
        A :class:`MukeyWindow` covering the template extent.

    Raises:
        FileNotFoundError: If ``raster_path`` does not exist.
        ValueError: If the template extent does not overlap the raster.
    """
    return read_mukey_window(
        raster_path, tuple(template.rio.bounds()), template.rio.crs, pad_cells=pad_cells
    )


def mukey_window_to_dataarray(window: MukeyWindow) -> xr.DataArray:
    """Wrap a :class:`MukeyWindow` as a DataArray with coordinates, CRS and nodata.

    The result can be reprojected with ``rio.reproject_match`` like any raster
    opened with rioxarray.

    Args:
        window: MUKEY window from :func:`read_mukey_window`.

    Returns:
        2-D DataArray with ``y`` and ``x`` coordinates (cell centers).
    """
    row_count, column_count = window.array.shape
    transform = window.transform
    x_centers = transform.c + (np.arange(column_count) + 0.5) * transform.a
    y_centers = transform.f + (np.arange(row_count) + 0.5) * transform.e

    mukey_da = xr.DataArray(
        window.array,
        dims=("y", "x"),
        coords={"y": y_centers, "x": x_centers},
    )
    mukey_da = mukey_da.rio.write_crs(window.crs)
    mukey_da = mukey_da.rio.write_transform(transform)
    if window.nodata is not None:
        mukey_da = mukey_da.rio.write_nodata(window.nodata)
    return mukey_da


def unique_mukeys(mukey_array: np.ndarray, nodata: Optional[float] = None) -> np.ndarray:
    """Return the sorted distinct MUKEYs in an array, leaving out the nodata value.

    Args:
        mukey_array: Array of MUKEY values.
        nodata: Value to leave out (the raster's nodata value, usually 0).
            ``None`` keeps every value.

    Returns:
        1-D array of distinct MUKEYs (same dtype as the input).
    """
    distinct_mukeys = np.unique(mukey_array)
    if nodata is not None:
        distinct_mukeys = distinct_mukeys[distinct_mukeys != nodata]
    return distinct_mukeys


def read_muaggatt(
    gpkg_path: PathLike,
    mukeys: Optional[Iterable[int]] = None,
) -> pd.DataFrame:
    """Read the ``muaggatt`` table of a gNATSGO GeoPackage with a ``MUKEY`` column.

    The MUKEY comes from an attribute column named ``mukey`` (any capitalization)
    when the table has one, as in the CONUS gNATSGO GeoPackage. Otherwise the
    GeoPackage feature ID is used, as in subset GeoPackages written with
    ``FID=MUKEY``.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.
        mukeys: If given, keep only rows with these MUKEYs.

    Returns:
        DataFrame with a ``MUKEY`` column (uint32) and all other muaggatt columns.
        Rows without a valid MUKEY are dropped.

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
    """
    gpkg_path = Path(gpkg_path)
    if not gpkg_path.exists():
        raise FileNotFoundError(f"GeoPackage not found: {gpkg_path}")

    muaggatt = gpd.read_file(
        gpkg_path,
        layer="muaggatt",
        fid_as_index=True,
        ignore_geometry=True,
        use_arrow=True,
    )

    mukey_columns = [name for name in muaggatt.columns if name.lower() == "mukey"]
    if mukey_columns:
        muaggatt = muaggatt.rename(columns={mukey_columns[0]: "MUKEY"})
        muaggatt["MUKEY"] = pd.to_numeric(muaggatt["MUKEY"], errors="coerce")
    else:
        muaggatt["MUKEY"] = pd.to_numeric(muaggatt.index, errors="coerce")

    muaggatt = muaggatt.dropna(subset=["MUKEY"]).copy()
    muaggatt["MUKEY"] = muaggatt["MUKEY"].astype(np.uint32)

    if mukeys is not None:
        muaggatt = muaggatt[muaggatt["MUKEY"].isin(list(mukeys))]

    return muaggatt.reset_index(drop=True)


def check_mukey_coverage(
    raster_mukeys: np.ndarray,
    table_mukeys: Iterable[int],
) -> MukeyCoverage:
    """Compare the MUKEYs found in a raster window with the MUKEYs in a table.

    Args:
        raster_mukeys: Distinct MUKEYs from the raster (see :func:`unique_mukeys`).
        table_mukeys: MUKEYs present in the ``muaggatt`` table.

    Returns:
        A :class:`MukeyCoverage` describing how many raster MUKEYs were matched.

    Raises:
        ValueError: If the raster has MUKEYs but none of them is in the table.
            That usually means the raster and the table come from different
            sources, or the table's MUKEY values are keyed differently.
    """
    table_mukey_values = np.asarray(list(table_mukeys))
    is_matched = np.isin(raster_mukeys, table_mukey_values)
    coverage = MukeyCoverage(
        raster_mukey_count=int(raster_mukeys.size),
        matched_mukey_count=int(is_matched.sum()),
        missing_mukeys=raster_mukeys[~is_matched],
    )
    if coverage.raster_mukey_count > 0 and coverage.matched_mukey_count == 0:
        raise ValueError(
            f"None of the {coverage.raster_mukey_count} MUKEYs in the raster were found "
            "in the muaggatt table. Check that the raster and the GeoPackage come from "
            "the same gNATSGO release."
        )
    return coverage


def report_mukey_coverage(logger: logging.Logger, coverage: MukeyCoverage) -> None:
    """Log how many raster MUKEYs were found in the muaggatt table.

    Args:
        logger: Logger returned by ``setup_logging``.
        coverage: Result of :func:`check_mukey_coverage`.
    """
    logger.info(
        f"MUKEYs in raster window: {coverage.raster_mukey_count}; found in muaggatt: "
        f"{coverage.matched_mukey_count} ({100.0 * coverage.matched_fraction:.1f}%)."
    )
    if coverage.missing_mukeys.size > 0:
        missing_text = ", ".join(str(value) for value in coverage.missing_mukeys[:20])
        logger.warning(
            f"{coverage.missing_mukeys.size} MUKEYs are not in the muaggatt table and will be "
            f"nodata: {missing_text}" + (" ..." if coverage.missing_mukeys.size > 20 else "")
        )


def write_muaggatt_subset(muaggatt: pd.DataFrame, gpkg_path: PathLike) -> Path:
    """Write a muaggatt table to a new GeoPackage with the MUKEY as an ordinary column.

    The MUKEY is stored in a column named ``mukey`` (the layout of the CONUS
    gNATSGO GeoPackage), so :func:`read_muaggatt` reads the subset the same way.
    An existing file at ``gpkg_path`` is replaced.

    Args:
        muaggatt: Table returned by :func:`read_muaggatt` (has a ``MUKEY`` column).
        gpkg_path: Path of the GeoPackage to write.

    Returns:
        The path written.

    Raises:
        KeyError: If ``muaggatt`` has no ``MUKEY`` column.
    """
    if "MUKEY" not in muaggatt.columns:
        raise KeyError("muaggatt table has no 'MUKEY' column.")

    gpkg_path = Path(gpkg_path)
    gpkg_path.unlink(missing_ok=True)

    table_to_write = muaggatt.rename(columns={"MUKEY": "mukey"}).copy()
    table_to_write["mukey"] = table_to_write["mukey"].astype("int64")
    pyogrio.write_dataframe(
        table_to_write, gpkg_path, layer="muaggatt", driver="GPKG", geometry_name=None
    )
    return gpkg_path
