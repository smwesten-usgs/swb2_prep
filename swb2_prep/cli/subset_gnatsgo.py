# -*- coding: utf-8 -*-
"""
Write a small, portable subset of gNATSGO data for the SWB grid.

Reads the part of a MUKEY raster (for example, the CONUS ``muraster_30m.tif``)
that covers the grid template, and the matching rows of the ``muaggatt`` table
from a gNATSGO GeoPackage. Writes:

* ``mukey__<prefix>.tif``    -- the MUKEY window, in the source raster's CRS and cell grid
* ``gnatsgo__<prefix>.gpkg`` -- a ``muaggatt`` layer with only the MUKEYs found in that window

The two files can be passed to ``swb2-prep-hsg`` and ``swb2-prep-awc`` in place of
the full CONUS files. Assumes ``swb2-prep-grid`` has already been run.

Usage:
    python -m swb2_prep.cli.subset_gnatsgo ^
        --project-options project_options.toml ^
        --input ..\\..\\data\\muraster_30m.tif ^
        --gpkg ..\\..\\data\\gNATSGO_02_03_2025.gpkg ^
        --output-dir output ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import gc
from pathlib import Path
from typing import Tuple

import rioxarray as rxr

from swb2_prep.common.config import load_project_options
from swb2_prep.common.gnatsgo import (
    check_mukey_coverage,
    mukey_window_to_dataarray,
    read_muaggatt,
    read_mukey_window_for_template,
    report_mukey_coverage,
    unique_mukeys,
    write_muaggatt_subset,
)
from swb2_prep.common.io import write_geotiff_xr
from swb2_prep.common.log import log_nodata_summary, setup_logging


def build_subset_filenames(prefix: str) -> Tuple[str, str]:
    """Return the MUKEY raster and GeoPackage file names for a subset.

    Args:
        prefix: Optional project label (e.g., ``"south_manitou"``). May be empty.

    Returns:
        ``(raster_name, gpkg_name)``, e.g., ``("mukey__south_manitou.tif",
        "gnatsgo__south_manitou.gpkg")``, or ``("mukey.tif", "gnatsgo.gpkg")``
        when no prefix is given.
    """
    suffix = f"__{prefix}" if prefix else ""
    return f"mukey{suffix}.tif", f"gnatsgo{suffix}.gpkg"


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the gNATSGO subset tool."""
    parser = argparse.ArgumentParser(
        description="Write a subset of gNATSGO MUKEY raster and muaggatt data for the SWB grid."
    )
    parser.add_argument("--input", type=Path, required=True,
                        help="Path to the source MUKEY raster (GeoTIFF), e.g., the CONUS raster.")
    parser.add_argument("--gpkg", type=Path, required=True,
                        help="Path to the source gNATSGO GeoPackage containing the muaggatt table.")
    parser.add_argument("--project-options", dest="project_options", type=Path,
                        default=Path.cwd() / "project_options.toml",
                        help="Path to project_options.toml (default: ./project_options.toml).")
    parser.add_argument("--output-dir", dest="output_dir", type=Path, default=Path.cwd(),
                        help="Output directory (default: current directory).")
    parser.add_argument("--compress", type=str, default="lzw",
                        help="GeoTIFF compression (default: lzw).")
    parser.add_argument("--prefix", type=str, default="",
                        help="Optional filename prefix (e.g., project label).")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def main() -> None:
    """Write the MUKEY window and the matching muaggatt rows for the grid template."""
    args = parse_args()

    # Load project options and resolve template path
    opts = load_project_options(args.project_options)
    log = setup_logging("subset_gnatsgo", args.project_options.parent, no_log=args.no_log)
    log.info(f"CLI arguments: {vars(args)}")
    grid = opts["grid"]
    template_path = Path(grid["template_tif"])
    if not template_path.is_absolute():
        template_path = args.project_options.parent / template_path

    # Open template (authoritative CRS, transform, shape)
    template = rxr.open_rasterio(template_path, masked=False).squeeze("band", drop=True)

    # Read only the part of the MUKEY raster that covers the template
    mukey_window = read_mukey_window_for_template(args.input, template)
    mukey_da = mukey_window_to_dataarray(mukey_window)
    window_mukeys = unique_mukeys(mukey_window.array, mukey_window.nodata)
    log.info(f"MUKEY window: {mukey_window.array.shape[0]} rows x "
             f"{mukey_window.array.shape[1]} columns, {window_mukeys.size} distinct MUKEYs.")
    if window_mukeys.size == 0:
        raise ValueError("The MUKEY raster has no valid MUKEYs inside the grid extent.")
    nodata_value = mukey_window.nodata if mukey_window.nodata is not None else 0
    log_nodata_summary(log, "MUKEY window", mukey_window.array, nodata_value)

    # Read the matching muaggatt rows and check that the raster and table agree
    muaggatt_subset = read_muaggatt(args.gpkg, mukeys=window_mukeys)
    report_mukey_coverage(
        log, check_mukey_coverage(window_mukeys, muaggatt_subset["MUKEY"])
    )

    # Write outputs
    args.output_dir.mkdir(parents=True, exist_ok=True)
    raster_name, gpkg_name = build_subset_filenames(args.prefix)

    raster_path = args.output_dir / raster_name
    write_geotiff_xr(raster_path, mukey_da, dtype=str(mukey_window.array.dtype),
                     nodata=nodata_value, compress=args.compress, tiled=True)
    log.info(f"Wrote: {raster_path}")

    gpkg_path = args.output_dir / gpkg_name
    write_muaggatt_subset(muaggatt_subset, gpkg_path)
    log.info(f"Wrote: {gpkg_path} ({len(muaggatt_subset)} muaggatt rows)")

    # Cleanup to avoid shutdown errors
    template.close(); mukey_da.close()
    del template; del mukey_da
    gc.collect()


if __name__ == "__main__":
    main()