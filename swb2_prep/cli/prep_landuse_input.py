"""
Prepare the landuse raster aligned to the canonical SWB grid template.

Assumes `define_swb_grid.py` has already been run and that a grid template
GeoTIFF (`swb_grid_template.tif`) exists. The template carries the authoritative
CRS, transform, and shape; `reproject_match` handles all alignment in one call.

Usage:
    python -m swb2_prep.cli.prep_landuse_input ^
        --project-options project_options.toml ^
        --input ..\\..\\data\\cdl__south_manitou.tif ^
        --output-dir output ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import gc
import logging
from pathlib import Path

import numpy as np
import rioxarray as rxr
import xarray as xr

from swb2_prep.common.config import load_project_options
from swb2_prep.common.grids import CATEGORICAL_RESAMPLING_METHODS
from swb2_prep.common.io import (
    ensure_dtype_and_nodata,
    write_arc_ascii,
    write_geotiff_xr,
)
from swb2_prep.common.log import log_nodata_summary, setup_logging
from swb2_prep.common.paths import build_output_filename
from swb2_prep.common.water import (
    INACTIVE_WATER_RULE_EDGE,
    INACTIVE_WATER_RULES,
    WaterBody,
    classify_water_bodies,
    inactive_water_mask,
)

MAX_WATER_BODIES_LOGGED = 10


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for landuse raster preparation."""
    parser = argparse.ArgumentParser(
        description="Prepare landuse raster aligned to the SWB grid template."
    )
    parser.add_argument("--input", type=Path, required=True, help="Path to input landuse raster.")
    parser.add_argument("--project-options", dest="project_options", type=Path,
                        default=Path.cwd() / "project_options.toml",
                        help="Path to project_options.toml (default: ./project_options.toml).")
    parser.add_argument("--output-dir", dest="output_dir", type=Path, default=Path.cwd(),
                        help="Output directory (default: current directory).")
    parser.add_argument("--dtype", type=str, default="int16",
                        help="Output dtype (default: int16).")
    parser.add_argument("--nodata", type=float, default=-1.0,
                        help="NoData value (default: -1).")
    parser.add_argument("--compress", type=str, default="lzw",
                        help="GeoTIFF compression (default: lzw).")
    parser.add_argument("--prefix", type=str, default="",
                        help="Optional filename prefix (e.g., project label).")
    parser.add_argument("--resampling", type=str, choices=list(CATEGORICAL_RESAMPLING_METHODS.keys()),
                        default="nearest",
                        help="Resampling method for class codes: nearest (default) or mode (most "
                             "common class). Averaging methods are not offered because they "
                             "create classes that do not exist.")
    parser.add_argument("--water-code", dest="water_code", type=int, default=None,
                        help="Landuse code for open water (e.g., 111 in the CDL). "
                             "Enables the inactive-water rule below.")
    parser.add_argument("--inactive-water", dest="inactive_water", choices=INACTIVE_WATER_RULES,
                        default=INACTIVE_WATER_RULE_EDGE,
                        help="Which water bodies become inactive: 'edge' = bodies touching the "
                             "grid edge (plus bodies of --inactive-water-min-cells or more), "
                             "'all', or 'none' (default: edge). Needs --water-code.")
    parser.add_argument("--inactive-water-min-cells", dest="inactive_water_min_cells", type=int,
                        default=None,
                        help="With the 'edge' rule, also deactivate water bodies of at least "
                             "this many cells (default: no size limit).")
    parser.add_argument("--inactive-water-code", dest="inactive_water_code", type=int,
                        default=None,
                        help="Negative code written for inactive water cells "
                             "(default: minus the water code, e.g., -111).")
    parser.add_argument("--exclude-codes", dest="exclude_codes", type=int, nargs="+",
                        default=None,
                        help="Landuse codes to replace with nodata (e.g., 111 for open water).")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def validate_water_args(args: argparse.Namespace) -> int:
    """Check the water options and return the code to write for inactive water.

    Args:
        args: Parsed CLI arguments.

    Returns:
        The negative landuse code to write for inactive water cells.

    Raises:
        SystemExit: If the water options are inconsistent or the inactive-water
            code is not negative.
    """
    if args.water_code is None:
        if args.inactive_water_min_cells is not None or args.inactive_water_code is not None:
            raise SystemExit("--inactive-water-min-cells and --inactive-water-code need --water-code.")
        return 0
    inactive_water_code = args.inactive_water_code
    if inactive_water_code is None:
        inactive_water_code = -abs(args.water_code)
    if inactive_water_code >= 0:
        raise SystemExit(
            f"--inactive-water-code must be negative (SWB2 deactivates cells with a "
            f"negative land use value); got {inactive_water_code}."
        )
    return inactive_water_code


def log_water_bodies(log: logging.Logger, water_code: int, rule: str, bodies: list[WaterBody]) -> None:
    """Write one line per water body (largest first) to the log.

    Args:
        log: Logger from ``setup_logging``.
        water_code: Landuse code of open water.
        rule: Inactive-water rule in use.
        bodies: Water bodies, largest first.
    """
    total_cells = sum(body.cell_count for body in bodies)
    log.info(f"Water code {water_code}: {len(bodies)} bodies, {total_cells} cells (rule: {rule}).")
    for body in bodies[:MAX_WATER_BODIES_LOGGED]:
        decision = "inactive" if body.inactive else "active"
        edge_text = "yes" if body.touches_grid_edge else "no"
        log.info(
            f"  Water body {body.label}: {body.cell_count} cells, touches grid edge: "
            f"{edge_text} -> {decision} ({body.reason})"
        )
    omitted = bodies[MAX_WATER_BODIES_LOGGED:]
    if omitted:
        inactive_count = sum(1 for body in omitted if body.inactive)
        log.info(
            f"  {len(omitted)} smaller bodies not listed ({inactive_count} inactive, "
            f"{len(omitted) - inactive_count} active; "
            f"{sum(body.cell_count for body in omitted)} cells)."
        )


def apply_inactive_water(
    lu_aligned: xr.DataArray, args: argparse.Namespace, log: logging.Logger
) -> xr.DataArray:
    """Write the inactive-water code into the cells of inactive water bodies.

    Active water bodies keep the water code. The input is not modified.

    Args:
        lu_aligned: Landuse DataArray aligned to the template grid.
        args: Parsed CLI arguments (water options already validated).
        log: Logger from ``setup_logging``.

    Returns:
        A copy of ``lu_aligned`` with inactive water cells set to the inactive-water code.
    """
    inactive_water_code = validate_water_args(args)
    values = lu_aligned.values.copy()
    labels, bodies = classify_water_bodies(
        values, args.water_code, args.inactive_water, args.inactive_water_min_cells
    )
    if not bodies:
        log.warning(f"--water-code: code {args.water_code} not found in aligned landuse grid.")
        return lu_aligned
    log_water_bodies(log, args.water_code, args.inactive_water, bodies)
    inactive_cells = inactive_water_mask(labels, bodies)
    values[inactive_cells] = inactive_water_code
    log.info(
        f"Inactive water: {int(inactive_cells.sum())} cells set to {inactive_water_code}; "
        f"{int((values == args.water_code).sum())} water cells stay active ({args.water_code})."
    )
    return lu_aligned.copy(data=values)

def main() -> None:
    """Align landuse raster to the grid template and write GeoTIFF + Arc ASCII."""
    args = parse_args()
    validate_water_args(args)

    # Load project options and resolve template path
    opts = load_project_options(args.project_options)
    log = setup_logging("prep_landuse_input", args.project_options.parent, no_log=args.no_log)
    log.info(f"CLI arguments: {vars(args)}")
    grid = opts["grid"]
    template_path = Path(grid["template_tif"])
    if not template_path.is_absolute():
        template_path = args.project_options.parent / template_path

    # Open template (carries authoritative CRS, transform, shape)
    template = rxr.open_rasterio(template_path, masked=False).squeeze("band", drop=True)

    # Open input landuse raster
    lu_da = rxr.open_rasterio(args.input, masked=True).squeeze("band", drop=True)

    # Align to template grid: CRS + extent + resolution in one call
    resampling = CATEGORICAL_RESAMPLING_METHODS[args.resampling]
    lu_aligned = lu_da.rio.reproject_match(template, resampling=resampling)
    log_nodata_summary(log, "Landuse after reprojection to template", lu_aligned.values, np.nan)

    # Deactivate water bodies (negative code triggers SWB2 cell inactivation)
    if args.water_code is not None:
        lu_aligned = apply_inactive_water(lu_aligned, args, log)
    # Replace excluded landuse codes with nodata (triggers SWB2 cell inactivation)
    if args.exclude_codes:
        arr = lu_aligned.values.copy()
        for code in args.exclude_codes:
            cells_with_code = int((arr == code).sum())
            if cells_with_code == 0:
                log.warning(f"--exclude-codes: code {code} not found in aligned landuse grid.")
            else:
                log.info(f"Excluded landuse code {code}: {cells_with_code} cells set to nodata ({args.nodata}).")
            arr[arr == code] = args.nodata
        lu_aligned = lu_aligned.copy(data=arr)

    # Enforce dtype and nodata
    lu_typed = ensure_dtype_and_nodata(lu_aligned, dtype=args.dtype, nodata=args.nodata)
    log_nodata_summary(log, "Landuse final output", lu_typed.values, args.nodata)
    inactive_cell_count = int((lu_typed.values < 0).sum())
    log.info(
        f"Landuse cells SWB2 will treat as inactive (negative value): {inactive_cell_count} "
        f"of {lu_typed.values.size}."
    )

    # Build output filenames
    args.output_dir.mkdir(parents=True, exist_ok=True)
    resolution = float(abs(template.rio.transform().a))
    units = opts.get("project", {}).get("units", "m")

    tif_name = build_output_filename("landuse", resolution, units, ".tif", args.prefix or None)
    asc_name = build_output_filename("landuse", resolution, units, ".asc", args.prefix or None)

    # Write GeoTIFF
    tif_path = args.output_dir / tif_name
    write_geotiff_xr(tif_path, lu_typed, dtype=args.dtype, nodata=args.nodata,
                     compress=args.compress, tiled=True)
    log.info(f"Wrote: {tif_path}")

    # Write Arc ASCII
    asc_path = args.output_dir / asc_name
    write_arc_ascii(asc_path, lu_typed, dtype=args.dtype, nodata=args.nodata,
                    transform=template.rio.transform(), crs=str(template.rio.crs))
    log.info(f"Wrote: {asc_path}")
    template.close(); lu_aligned.close(); lu_typed.close()
    del template; del lu_aligned; del lu_typed
    gc.collect()


if __name__ == "__main__":
    main()
