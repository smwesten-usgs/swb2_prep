"""
Prepare the hydrologic soil group (HSG) raster aligned to the canonical SWB grid template.

Reads a MUKEY raster and a gNATSGO GeoPackage, reclassifies MUKEY values to
numeric HSG codes, reprojects/aligns to the grid template, and writes GeoTIFF
and Arc ASCII outputs.

Usage:
    python -m swb2_prep.cli.prep_hsg_input ^
        --project-options project_options.toml ^
        --input ..\\..\\data\\mukey__south_manitou.tif ^
        --gpkg ..\\..\\data\\gnatsgo__south_manitou.gpkg ^
        --output-dir output ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import gc
from pathlib import Path

import rioxarray as rxr
import xarray as xr

from swb2_prep.common.config import load_project_options
from swb2_prep.common.gnatsgo import (
    check_mukey_coverage,
    mukey_window_to_dataarray,
    read_muaggatt,
    read_mukey_window_for_template,
    report_mukey_coverage,
    unique_mukeys,
)
from swb2_prep.common.grids import CATEGORICAL_RESAMPLING_METHODS
from swb2_prep.common.io import (
    ensure_dtype_and_nodata,
    write_arc_ascii,
    write_geotiff_xr,
)
from swb2_prep.common.log import log_nodata_summary, setup_logging
from swb2_prep.common.ops import fill_nodata_nearest
from swb2_prep.common.paths import build_output_filename
from swb2_prep.common.soil import (
    list_unmapped_hsg_units,
    read_hsg_lookup,
    reclassify_mukey_to_hsg,
)


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for HSG raster preparation."""
    parser = argparse.ArgumentParser(
        description="Prepare HSG raster aligned to the SWB grid template."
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
    parser.add_argument("--dtype", type=str, default="int16",
                        help="Output dtype (default: int16).")
    parser.add_argument("--nodata", type=int, default=-1,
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
    parser.add_argument("--hsg-default", dest="hsg_default", type=int, default=None,
                        help="HSG code assigned to map units whose HSG is null or unrecognized "
                             "(default: none; those cells become nodata).")
    parser.add_argument("--fill-nodata", dest="fill_nodata", action="store_true",
                        default=False,
                        help="Fill nodata holes in HSG grid with the nearest valid cell after reprojection.")
    parser.add_argument("--fill-max-search-dist", dest="fill_max_search_dist", type=int,
                        default=250,
                        help="Max search distance in pixels for fill (default: 250).")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def main() -> None:
    """Reclassify MUKEY raster to HSG codes and align to the grid template."""
    args = parse_args()

    # Load project options and resolve template path
    opts = load_project_options(args.project_options)
    log = setup_logging("prep_hsg_input", args.project_options.parent, no_log=args.no_log)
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

    # Build MUKEY -> HSG lookup from GeoPackage
    lookup = read_hsg_lookup(args.gpkg, default_code=args.hsg_default, mukeys=window_mukeys)

    # Report map units with a null or unrecognized HSG value that appear in the raster
    unmapped_units = list_unmapped_hsg_units(args.gpkg, mukeys=window_mukeys)
    unmapped_cell_total = 0
    for _, unit in unmapped_units.iterrows():
        cell_count = int((mukey_array == unit["MUKEY"]).sum())
        if cell_count == 0:
            continue
        unmapped_cell_total += cell_count
        log.warning(
            f"MUKEY {unit['MUKEY']} ({unit.get('musym', '?')}: {unit.get('muname', '?')}) has "
            f"null/unrecognized HSG value {unit['hsg_raw']!r}; {cell_count} source cells"
        )
    if unmapped_cell_total > 0:
        if args.hsg_default is None:
            log.warning(f"{unmapped_cell_total} source cells set to nodata ({args.nodata}); "
                        "use --fill-nodata to fill them or --hsg-default to assign a code.")
        else:
            log.warning(f"{unmapped_cell_total} source cells assigned HSG code "
                        f"{args.hsg_default} (--hsg-default).")

    # Reclassify MUKEY values to HSG codes
    hsg_array = reclassify_mukey_to_hsg(mukey_array, lookup, nodata_value=args.nodata)
    log_nodata_summary(log, "HSG after MUKEY reclassification (source grid)", hsg_array, args.nodata)


    # Wrap result as xarray DataArray preserving spatial metadata
    hsg_da = xr.DataArray(
        hsg_array,
        dims=mukey_da.dims,
        coords=mukey_da.coords,
    )
    hsg_da = hsg_da.rio.write_crs(mukey_da.rio.crs)
    hsg_da = hsg_da.rio.write_transform(mukey_da.rio.transform())
    hsg_da = hsg_da.rio.write_nodata(args.nodata)

    # Align to template grid
    resampling = CATEGORICAL_RESAMPLING_METHODS[args.resampling]
    hsg_aligned = hsg_da.rio.reproject_match(template, resampling=resampling, nodata=args.nodata)

    # Optionally fill nodata holes AFTER reprojection so that nodata introduced
    # by reproject_match (cells outside the source extent) is also filled. The
    # fill uses the nearest valid cell; interpolation is not meaningful for
    # categorical HSG codes.
    nodata_cells_before_fill = log_nodata_summary(
        log, "HSG after reprojection to template", hsg_aligned.values, args.nodata
    )
    if args.fill_nodata:
        filled_array = fill_nodata_nearest(
            hsg_aligned.values,
            nodata_value=args.nodata,
            max_search_distance=args.fill_max_search_dist,
        )
        hsg_aligned = hsg_aligned.copy(data=filled_array)
        nodata_cells_after_fill = log_nodata_summary(
            log, "HSG after nearest-neighbor fill", hsg_aligned.values, args.nodata
        )
        log.info(f"Filled {nodata_cells_before_fill - nodata_cells_after_fill} cells "
                 f"(max search distance {args.fill_max_search_dist} cells).")    # Enforce dtype and nodata
    hsg_typed = ensure_dtype_and_nodata(hsg_aligned, dtype=args.dtype, nodata=args.nodata)

    # Build output filenames
    args.output_dir.mkdir(parents=True, exist_ok=True)
    resolution = float(abs(template.rio.transform().a))
    units = opts.get("project", {}).get("units", "m")

    tif_name = build_output_filename("hsg", resolution, units, ".tif", args.prefix or None)
    asc_name = build_output_filename("hsg", resolution, units, ".asc", args.prefix or None)

    # Write GeoTIFF
    tif_path = args.output_dir / tif_name
    write_geotiff_xr(tif_path, hsg_typed, dtype=args.dtype, nodata=args.nodata,
                     compress=args.compress, tiled=True)
    log.info(f"Wrote: {tif_path}")

    # Write Arc ASCII
    asc_path = args.output_dir / asc_name
    write_arc_ascii(asc_path, hsg_typed, dtype=args.dtype, nodata=args.nodata,
                    transform=template.rio.transform(), crs=str(template.rio.crs))
    log.info(f"Wrote: {asc_path}")
    template.close(); hsg_da.close(); hsg_aligned.close(); hsg_typed.close()
    del template; del hsg_da; del hsg_aligned; del hsg_typed
    gc.collect()

if __name__ == "__main__":
    main()
