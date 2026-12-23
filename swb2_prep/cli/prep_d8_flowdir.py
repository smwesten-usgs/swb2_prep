"""
Compute D8 flow direction from a DEM aligned to the canonical SWB grid template.

Workflow:
1. Reproject/resample the input DEM to match the grid template (CRS, extent,
   resolution) using bilinear interpolation (appropriate for continuous data).
2. Condition the aligned DEM with pysheds (fill pits, fill depressions, resolve flats),
   then compute flow direction.
3. Write the D8 result directly — no post-resampling of categorical codes.

Uses pysheds to condition the DEM and compute flow direction with the dirmap
encoding expected by SWB2: (64, 128, 1, 2, 4, 8, 16, 32). Filling depressions removes
closed basins, so every cell drains to the grid edge or to nodata (water); this is on
by default (see `--no-fill-depressions`). Without it, pits and depressions left by
resampling leave cells without a direction.

Usage:
    python -m swb2_prep.cli.prep_d8_flowdir ^
        --project-options project_options.toml ^
        --input ..\\..\\data\\hydrosheds_dem__south_manitou.tif ^
        --output-dir output ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import gc
import logging
import tempfile
from pathlib import Path

import numpy as np
import rioxarray as rxr
import xarray as xr
from pysheds.grid import Grid
from rasterio.warp import Resampling

from swb2_prep.common.config import load_project_options
from swb2_prep.common.io import (
    ensure_dtype_and_nodata,
    write_arc_ascii,
    write_geotiff_xr,
)
from swb2_prep.common.log import log_nodata_summary, setup_logging
from swb2_prep.common.paths import build_output_filename

# SWB2-compatible D8 dirmap: N, NE, E, SE, S, SW, W, NW
DIRMAP = (64, 128, 1, 2, 4, 8, 16, 32)

RESAMPLING_METHODS = {
    "nearest": Resampling.nearest,
    "bilinear": Resampling.bilinear,
    "cubic": Resampling.cubic,
    "average": Resampling.average,
}


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for D8 flow direction computation."""
    parser = argparse.ArgumentParser(
        description="Compute D8 flow direction aligned to the SWB grid template."
    )
    parser.add_argument("--input", type=Path, required=True,
                        help="Path to input DEM raster (GeoTIFF).")
    parser.add_argument("--project-options", dest="project_options", type=Path,
                        default=Path.cwd() / "project_options.toml",
                        help="Path to project_options.toml (default: ./project_options.toml).")
    parser.add_argument("--output-dir", dest="output_dir", type=Path, default=Path.cwd(),
                        help="Output directory (default: current directory).")
    parser.add_argument("--dtype", type=str, default="int16",
                        help="Output dtype (default: int16).")
    parser.add_argument("--nodata", type=int, default=-9999,
                        help="NoData value for D8 output (default: -9999).")
    parser.add_argument("--compress", type=str, default="lzw",
                        help="GeoTIFF compression (default: lzw).")
    parser.add_argument("--prefix", type=str, default="",
                        help="Optional filename prefix (e.g., project label).")
    parser.add_argument("--dem-resampling", dest="dem_resampling", type=str,
                        choices=list(RESAMPLING_METHODS.keys()),
                        default="bilinear",
                        help="Resampling method for the DEM elevations (continuous data), applied "
                             "before flow direction is computed. The D8 direction codes are never "
                             "resampled (default: bilinear).")
    parser.add_argument("--no-resolve-flats", dest="resolve_flats", action="store_false",
                        default=True,
                        help="Skip pysheds resolve_flats before computing flow direction. "
                             "Not recommended — resampling typically introduces flats that "
                             "pysheds cannot route without this step.")
    parser.add_argument("--no-fill-depressions", dest="fill_depressions", action="store_false",
                        default=True,
                        help="Skip pysheds fill_pits and fill_depressions. Closed basins "
                             "(including real ones, such as an inland lake) are then kept, and "
                             "cells in them may get no flow direction.")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def summarize_elevation_raise(
    elevation_before: np.ndarray, elevation_after: np.ndarray
) -> tuple[int, float, float]:
    """Summarize how much depression filling raised the elevations.

    Args:
        elevation_before: DEM elevations before filling. NaN cells are ignored.
        elevation_after: DEM elevations after filling, same shape.

    Returns:
        A tuple ``(raised_cell_count, mean_raise, max_raise)`` over the cells whose
        elevation increased. The mean and maximum are 0.0 when no cell was raised.

    Raises:
        ValueError: If the two arrays differ in shape.
    """
    if elevation_before.shape != elevation_after.shape:
        raise ValueError("elevation_before and elevation_after must have the same shape.")
    with np.errstate(invalid="ignore"):
        raise_amount = elevation_after - elevation_before
        raised = raise_amount > 0
    raised_cell_count = int(raised.sum())
    if raised_cell_count == 0:
        return 0, 0.0, 0.0
    return raised_cell_count, float(raise_amount[raised].mean()), float(raise_amount[raised].max())


def log_elevation_raise(
    log: logging.Logger, elevation_before: np.ndarray, elevation_after: np.ndarray
) -> None:
    """Log how many cells depression filling raised and by how much.

    Args:
        log: Logger from ``setup_logging``.
        elevation_before: DEM elevations before filling.
        elevation_after: DEM elevations after filling.
    """
    raised_cell_count, mean_raise, max_raise = summarize_elevation_raise(
        elevation_before, elevation_after
    )
    total_cells = elevation_before.size
    log.info(
        f"Depression filling raised {raised_cell_count} of {total_cells} cells "
        f"(mean raise {mean_raise:.2f}, maximum raise {max_raise:.2f} DEM elevation units)."
    )

def main() -> None:
    """Resample DEM to grid template, then compute D8 flow direction."""
    args = parse_args()

    # Load project options and resolve template path
    opts = load_project_options(args.project_options)
    log = setup_logging("prep_d8_flowdir", args.project_options.parent, no_log=args.no_log)
    log.info(f"CLI arguments: {vars(args)}")
    grid_opts = opts["grid"]
    template_path = Path(grid_opts["template_tif"])
    if not template_path.is_absolute():
        template_path = args.project_options.parent / template_path

    # Open template (authoritative CRS, transform, shape)
    template = rxr.open_rasterio(template_path, masked=False).squeeze("band", drop=True)

    # Read input DEM and reproject/resample to match template grid
    log.info(f"Loading DEM from: {args.input}")
    dem_da = rxr.open_rasterio(args.input, masked=True).squeeze("band", drop=True)

    dem_resampling = RESAMPLING_METHODS[args.dem_resampling]
    log.info(f"Reprojecting DEM to template grid ({args.dem_resampling} resampling)...")
    dem_aligned = dem_da.rio.reproject_match(template, resampling=dem_resampling)
    log_nodata_summary(log, "DEM after reprojection to template", dem_aligned.values, np.nan)

    # Write aligned DEM to a temporary GeoTIFF for pysheds
    with tempfile.NamedTemporaryFile(suffix=".tif", delete=False) as tmp:
        tmp_dem_path = Path(tmp.name)

    dem_aligned.rio.to_raster(tmp_dem_path, driver="GTiff")
    log.info(f"Wrote temporary aligned DEM: {tmp_dem_path}")

    # Run pysheds on the aligned DEM
    log.info("Loading aligned DEM into pysheds...")
    pysheds_grid = Grid.from_raster(str(tmp_dem_path))
    dem_pysheds = pysheds_grid.read_raster(str(tmp_dem_path))

    if args.fill_depressions:
        log.info("Filling pits and depressions in resampled DEM...")
        dem_before_filling = np.array(dem_pysheds, dtype=np.float64)
        dem_pysheds = pysheds_grid.fill_pits(dem_pysheds)
        dem_pysheds = pysheds_grid.fill_depressions(dem_pysheds)
        log_elevation_raise(log, dem_before_filling, np.asarray(dem_pysheds, dtype=np.float64))
    else:
        log.info("Skipping fill_pits and fill_depressions (--no-fill-depressions specified).")
    if args.resolve_flats:
        log.info("Resolving flats in resampled DEM...")
        dem_pysheds = pysheds_grid.resolve_flats(dem_pysheds)
    else:
        log.info("Skipping resolve_flats (--no-resolve-flats specified).")

    log.info(f"Computing D8 flow direction with dirmap={DIRMAP}...")
    fdir = pysheds_grid.flowdir(dem_pysheds, dirmap=DIRMAP)

    # Clean up temporary file
    tmp_dem_path.unlink(missing_ok=True)

    # Wrap flow direction result as xarray DataArray with template spatial metadata
    fdir_array = np.asarray(fdir, dtype=np.int16)

    # Remap pysheds internal values (not valid D8 codes) to nodata
    valid_codes = set(DIRMAP)
    invalid_mask = ~np.isin(fdir_array, list(valid_codes))
    fdir_array[invalid_mask] = args.nodata
    log_nodata_summary(log, "D8 flow direction (no valid direction from pysheds)",
                       fdir_array, args.nodata)
    fdir_da = xr.DataArray(
        fdir_array,
        dims=dem_aligned.dims,
        coords=dem_aligned.coords,
    )
    fdir_da = fdir_da.rio.write_crs(dem_aligned.rio.crs)
    fdir_da = fdir_da.rio.write_transform(dem_aligned.rio.transform())
    fdir_da = fdir_da.rio.write_nodata(args.nodata)

    # Enforce dtype and nodata
    fdir_typed = ensure_dtype_and_nodata(fdir_da, dtype=args.dtype, nodata=args.nodata)

    # Build output filenames
    args.output_dir.mkdir(parents=True, exist_ok=True)
    resolution = float(abs(template.rio.transform().a))
    units = opts.get("project", {}).get("units", "m")

    tif_name = build_output_filename("d8_flowdir", resolution, units, ".tif", args.prefix or None)
    asc_name = build_output_filename("d8_flowdir", resolution, units, ".asc", args.prefix or None)

    # Write GeoTIFF
    tif_path = args.output_dir / tif_name
    write_geotiff_xr(tif_path, fdir_typed, dtype=args.dtype, nodata=args.nodata,
                     compress=args.compress, tiled=True)
    log.info(f"Wrote: {tif_path}")

    # Write Arc ASCII
    asc_path = args.output_dir / asc_name
    write_arc_ascii(asc_path, fdir_typed, dtype=args.dtype, nodata=args.nodata,
                    transform=template.rio.transform(), crs=str(template.rio.crs))
    log.info(f"Wrote: {asc_path}")

    # Cleanup
    template.close(); dem_aligned.close(); fdir_da.close(); fdir_typed.close()
    del template; del dem_aligned; del fdir_da; del fdir_typed
    gc.collect()


if __name__ == "__main__":
    main()
