"""
Prepare the available water capacity (AWC) raster aligned to the canonical SWB grid template.

Reads a MUKEY raster and a gNATSGO GeoPackage, reclassifies MUKEY values to
AWC (inches per foot), reprojects/aligns to the grid template, and writes
GeoTIFF and Arc ASCII outputs.

Usage:
    python -m swb2_prep.cli.prep_awc_input ^
        --project-options project_options.toml ^
        --input ..\\..\\data\\mukey__south_manitou.tif ^
        --gpkg ..\\..\\data\\gnatsgo__south_manitou.gpkg ^
        --output-dir output ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import gc
import logging
from pathlib import Path

import numpy as np
import rasterio.fill
import rioxarray as rxr
import xarray as xr
from rasterio.warp import Resampling

from swb2_prep.common.config import load_project_options
from swb2_prep.common.gnatsgo import (
    check_mukey_coverage,
    mukey_window_to_dataarray,
    read_muaggatt,
    read_mukey_window_for_template,
    report_mukey_coverage,
    unique_mukeys,
)
from swb2_prep.common.io import (
    ensure_dtype_and_nodata,
    write_arc_ascii,
    write_geotiff_xr,
)
from swb2_prep.common.log import (
    log_nodata_summary,
    log_value_distribution,
    setup_logging,
)
from swb2_prep.common.paths import build_output_filename
from swb2_prep.common.soil import (
    list_unmapped_awc_units,
    read_awc_lookup,
    reclassify_mukey_to_awc,
)

RESAMPLING_METHODS = {
    "nearest": Resampling.nearest,
    "bilinear": Resampling.bilinear,
    "cubic": Resampling.cubic,
}


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for AWC raster preparation."""
    parser = argparse.ArgumentParser(
        description="Prepare AWC raster (inches/foot) aligned to the SWB grid template."
    )
    parser.add_argument("--input", type=Path, required=True,
                        help="Path to input MUKEY raster (GeoTIFF). Only the part covering the grid "
                             "template is read, so the full CONUS raster can be used.")
    parser.add_argument("--gpkg", type=Path, required=True,
                        help="Path to gNATSGO GeoPackage containing muaggatt table.")
    parser.add_argument("--project-options", dest="project_options", type=Path,
                        default=Path.cwd() / "project_options.toml",
                        help="Path to project_options.toml (default: ./project_options.toml).")
    parser.add_argument("--output-dir", dest="output_dir", type=Path, default=Path.cwd(),
                        help="Output directory (default: current directory).")
    parser.add_argument("--dtype", type=str, default="float32",
                        help="Output dtype (default: float32).")
    parser.add_argument("--nodata", type=float, default=-1.0,
                        help="NoData value (default: -1.0).")
    parser.add_argument("--compress", type=str, default="lzw",
                        help="GeoTIFF compression (default: lzw).")
    parser.add_argument("--prefix", type=str, default="",
                        help="Optional filename prefix (e.g., project label).")
    parser.add_argument("--resampling", type=str, choices=list(RESAMPLING_METHODS.keys()),
                        default="bilinear",
                        help="Resampling method (default: bilinear).")
    parser.add_argument("--awc-default", dest="awc_default", type=float, default=None,
                        help="AWC (in/ft) assigned to map units whose AWC is null "
                             "(default: none; those cells become nodata).")
    parser.add_argument("--fill-nodata", dest="fill_nodata", action="store_true",
                        default=False,
                        help="Fill nodata holes in AWC grid (interpolated from nearby cells) after reprojection.")
    parser.add_argument("--fill-max-search-dist", dest="fill_max_search_dist", type=int,
                        default=250,
                        help="Max search distance in cells for fill (default: 250).")
    parser.add_argument("--awc-floor", dest="awc_floor", type=float, default=None,
                        help="Minimum AWC value; valid pixels below this are clamped upward.")
    parser.add_argument("--awc-ceiling", dest="awc_ceiling", type=float, default=None,
                        help="Maximum AWC value; valid pixels above this are clamped downward.")
    parser.add_argument("--num-digits-precision", dest="num_digits_precision", type=int,
                        default=3,
                        help="Decimal precision for Arc ASCII output (default: 3).")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def _log_truncation(
    log: logging.Logger,
    limit_name: str,
    limit_value: float,
    values: np.ndarray,
    truncated_cells: np.ndarray,
    valid_cell_count: int,
) -> None:
    """Log how many valid cells a floor or ceiling changes, and by how much.

    Args:
        log: Logger for the CLI.
        limit_name: ``"floor"`` or ``"ceiling"``.
        limit_value: The floor or ceiling value (in/ft).
        values: AWC array before the limit is applied.
        truncated_cells: Boolean mask of valid cells the limit will change.
        valid_cell_count: Number of valid (non-nodata) cells in ``values``.
    """
    truncated_count = int(truncated_cells.sum())
    percent_truncated = 100.0 * truncated_count / valid_cell_count if valid_cell_count else 0.0
    message = (f"AWC {limit_name} {limit_value}: {truncated_count} of {valid_cell_count} "
               f"valid cells changed ({percent_truncated:.1f}%)")
    if truncated_count > 0:
        change_amounts = np.abs(values[truncated_cells] - limit_value)
        message += (f"; mean change {change_amounts.mean():.3f}, "
                    f"max change {change_amounts.max():.3f} in/ft")
    log.info(message + ".")


def main() -> None:
    """Reclassify MUKEY raster to AWC values and align to the grid template."""
    args = parse_args()

    # Load project options and resolve template path
    opts = load_project_options(args.project_options)
    log = setup_logging("prep_awc_input", args.project_options.parent, no_log=args.no_log)
    log.info(f"CLI arguments: {vars(args)}")
    grid = opts["grid"]
    template_path = Path(grid["template_tif"])
    if not template_path.is_absolute():
        template_path = args.project_options.parent / template_path

    # Open template (authoritative CRS, transform, shape)
    template = rxr.open_rasterio(template_path, masked=False).squeeze("band", drop=True)

    # Read only the part of the MUKEY raster that covers the template (unmasked: we
    # need raw integer MUKEY values). Works for a small clipped raster and for the
    # full CONUS raster alike.
    mukey_window = read_mukey_window_for_template(args.input, template)
    mukey_da = mukey_window_to_dataarray(mukey_window)
    mukey_array = mukey_da.values
    window_mukeys = unique_mukeys(mukey_array, mukey_window.nodata)
    log.info(f"MUKEY window: {mukey_array.shape[0]} rows x {mukey_array.shape[1]} columns, "
             f"{window_mukeys.size} distinct MUKEYs.")
    mukey_coverage = check_mukey_coverage(
        window_mukeys, read_muaggatt(args.gpkg, mukeys=window_mukeys)["MUKEY"]
    )
    report_mukey_coverage(log, mukey_coverage)

    # Build MUKEY -> AWC lookup from GeoPackage
    lookup = read_awc_lookup(args.gpkg, default_value=args.awc_default, mukeys=window_mukeys)

    # Report map units with a null AWC value that appear in the raster
    unmapped_units = list_unmapped_awc_units(args.gpkg, mukeys=window_mukeys)
    unmapped_cell_total = 0
    for _, unit in unmapped_units.iterrows():
        cell_count = int((mukey_array == unit["MUKEY"]).sum())
        if cell_count == 0:
            continue
        unmapped_cell_total += cell_count
        log.warning(
            f"MUKEY {unit['MUKEY']} ({unit.get('musym', '?')}: {unit.get('muname', '?')}) has "
            f"a null AWC value; {cell_count} source cells"
        )
    if unmapped_cell_total > 0:
        if args.awc_default is None:
            log.warning(f"{unmapped_cell_total} source cells set to nodata ({args.nodata}); "
                        "use --fill-nodata to fill them or --awc-default to assign a value.")
        else:
            log.warning(f"{unmapped_cell_total} source cells assigned AWC {args.awc_default} "
                        "(--awc-default).")

    # Reclassify MUKEY values to AWC (inches/foot)
    awc_array = reclassify_mukey_to_awc(mukey_array, lookup, nodata_value=args.nodata)
    log_nodata_summary(
        log, "AWC after MUKEY reclassification (source grid)", awc_array, args.nodata
    )

    # Wrap result as xarray DataArray preserving spatial metadata
    awc_da = xr.DataArray(
        awc_array,
        dims=mukey_da.dims,
        coords=mukey_da.coords,
    )
    awc_da = awc_da.rio.write_crs(mukey_da.rio.crs)
    awc_da = awc_da.rio.write_transform(mukey_da.rio.transform())
    awc_da = awc_da.rio.write_nodata(args.nodata)

    # Align to template grid
    resampling = RESAMPLING_METHODS[args.resampling]
    awc_aligned = awc_da.rio.reproject_match(template, resampling=resampling, nodata=args.nodata)
    nodata_cells_before_fill = log_nodata_summary(
        log, "AWC after reprojection to template", awc_aligned.values, args.nodata
    )

    # Optionally fill nodata holes AFTER reprojection so that nodata introduced by
    # reproject_match (cells outside the source extent) is also filled. Nodata cells
    # are excluded from resampling because the source nodata value is declared.
    if args.fill_nodata:
        valid_cell_mask = (awc_aligned.values != args.nodata).astype(np.uint8)
        filled_array = rasterio.fill.fillnodata(
            image=awc_aligned.values.astype(np.float32),
            mask=valid_cell_mask,
            max_search_distance=args.fill_max_search_dist,
        ).astype(np.float32)
        awc_aligned = awc_aligned.copy(data=filled_array)
        nodata_cells_after_fill = log_nodata_summary(
            log, "AWC after fill", awc_aligned.values, args.nodata
        )
        log.info(f"Filled {nodata_cells_before_fill - nodata_cells_after_fill} cells "
                 f"(max search distance {args.fill_max_search_dist} cells).")

    # Report the distribution of valid AWC values before any clamping, so the
    # effect of a floor or ceiling can be judged against the data.
    log_value_distribution(
        log, "AWC before floor/ceiling (in/ft)", awc_aligned.values, args.nodata
    )

    # Clamp valid AWC values to floor/ceiling. Nodata cells are left alone, so a
    # nodata value below the floor (e.g., -1) is never turned into a valid value.
    if args.awc_floor is not None or args.awc_ceiling is not None:
        arr = awc_aligned.values.copy()
        is_valid = arr != args.nodata
        valid_cell_count = int(is_valid.sum())
        if args.awc_floor is not None:
            cells_to_raise = is_valid & (arr < args.awc_floor)
            _log_truncation(log, "floor", args.awc_floor, arr, cells_to_raise, valid_cell_count)
            arr[cells_to_raise] = args.awc_floor
        if args.awc_ceiling is not None:
            cells_to_lower = is_valid & (arr > args.awc_ceiling)
            _log_truncation(log, "ceiling", args.awc_ceiling, arr, cells_to_lower, valid_cell_count)
            arr[cells_to_lower] = args.awc_ceiling
        awc_aligned = awc_aligned.copy(data=arr)

    # Enforce dtype and nodata
    awc_typed = ensure_dtype_and_nodata(awc_aligned, dtype=args.dtype, nodata=args.nodata)
    log_nodata_summary(log, "AWC final output", awc_typed.values, args.nodata)

    # Build output filenames
    args.output_dir.mkdir(parents=True, exist_ok=True)
    resolution = float(abs(template.rio.transform().a))
    units = opts.get("project", {}).get("units", "m")

    tif_name = build_output_filename("awc", resolution, units, ".tif", args.prefix or None)
    asc_name = build_output_filename("awc", resolution, units, ".asc", args.prefix or None)

    # Write GeoTIFF
    tif_path = args.output_dir / tif_name
    write_geotiff_xr(tif_path, awc_typed, dtype=args.dtype, nodata=args.nodata,
                     compress=args.compress, tiled=True)
    log.info(f"Wrote: {tif_path}")

    # Write Arc ASCII
    asc_path = args.output_dir / asc_name
    write_arc_ascii(asc_path, awc_typed, dtype=args.dtype, nodata=args.nodata,
                    transform=template.rio.transform(), crs=str(template.rio.crs),
                    decimal_precision=args.num_digits_precision)
    log.info(f"Wrote: {asc_path}")

    # Cleanup to avoid shutdown errors
    template.close(); awc_da.close(); awc_aligned.close(); awc_typed.close()
    del template; del awc_da; del awc_aligned; del awc_typed
    gc.collect()


if __name__ == "__main__":
    main()
