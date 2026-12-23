"""Download a USGS 3DEP elevation grid that covers the SWB grid.

Reads the grid template written by ``swb2-prep-grid``, widens its extent by a margin,
requests that area from the USGS 3D Elevation Program (through ``py3dep``) and writes
a GeoTIFF in EPSG:5070 with elevations in meters. A small JSON file next to the DEM
records what was requested and when, because 3DEP data can change over time.

The DEM is an input for ``swb2-prep-d8``; this tool does not align it to the grid.
It needs network access and the optional ``py3dep`` package. 3DEP covers the United
States; use another DEM source elsewhere.

Usage:
    python -m swb2_prep.cli.acquire_dem ^
        --project-options project_options.toml ^
        --output-dir ..\\..\\data ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import rasterio

from swb2_prep.common.config import load_project_options
from swb2_prep.common.dem import (
    BYTES_PER_CELL,
    DEFAULT_MARGIN_METERS,
    DEFAULT_MAX_CELLS,
    DEM_REQUEST_EPSG,
    RESOLUTION_AUTO,
    SUPPORTED_RESOLUTIONS_METERS,
    build_provenance_record,
    choose_dem_resolution,
    estimate_download_cells,
    expanded_bounds_in_request_crs,
    fetch_3dep_dem,
    grid_cell_size_in_meters,
)
from swb2_prep.common.log import log_nodata_summary, setup_logging
from swb2_prep.common.paths import build_output_filename

EXIT_OK = 0
EXIT_ERROR = 1

DEM_FILE_BASE = "dem_3dep"
PROVENANCE_SUFFIX = ".provenance.json"


class DemRequestError(Exception):
    """The DEM could not be requested, for example because the output already exists."""


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the 3DEP DEM download."""
    parser = argparse.ArgumentParser(
        description="Download a USGS 3DEP DEM that covers the SWB grid."
    )
    parser.add_argument("--project-options", dest="project_options", type=Path,
                        default=Path.cwd() / "project_options.toml",
                        help="Path to project_options.toml (default: ./project_options.toml).")
    parser.add_argument("--output-dir", dest="output_dir", type=Path, default=Path.cwd(),
                        help="Folder for the DEM and its provenance file "
                             "(default: current directory).")
    parser.add_argument("--resolution", type=str, default=RESOLUTION_AUTO,
                        choices=[RESOLUTION_AUTO, *(str(r) for r in SUPPORTED_RESOLUTIONS_METERS)],
                        help="3DEP resolution in meters, or 'auto' (default): the coarsest "
                             "resolution that is not coarser than the grid cells.")
    parser.add_argument("--max-cells", dest="max_cells", type=int, default=DEFAULT_MAX_CELLS,
                        help="Stop if the estimated download has more cells than this "
                             f"(default: {DEFAULT_MAX_CELLS:,}, about 400 MB of elevations).")
    parser.add_argument("--margin", type=float, default=DEFAULT_MARGIN_METERS,
                        help="Distance in meters added around the grid so that resampling and "
                             f"flow direction have data past the edge (default: "
                             f"{DEFAULT_MARGIN_METERS:g}).")
    parser.add_argument("--prefix", type=str, default="",
                        help="Optional filename prefix (e.g., project label).")
    parser.add_argument("--overwrite", action="store_true", default=False,
                        help="Replace an existing DEM file (default: stop with an error).")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def run_download(args: argparse.Namespace, log: logging.Logger) -> Path:
    """Request the DEM and write it with its provenance file.

    Args:
        args: Parsed CLI arguments.
        log: Logger from ``setup_logging``.

    Returns:
        Path of the DEM GeoTIFF.

    Raises:
        DemRequestError: If the output file exists and ``--overwrite`` was not given.
        ValueError: If the margin is negative.
        ImportError: If ``py3dep`` is not installed.
    """
    options = load_project_options(args.project_options)
    template_path = Path(options["grid"]["template_tif"])
    if not template_path.is_absolute():
        template_path = args.project_options.parent / template_path
    with rasterio.open(template_path) as template:
        grid_bounds = tuple(template.bounds)
        grid_crs = template.crs
        grid_cell_size = float(abs(template.transform.a))

    if args.resolution == RESOLUTION_AUTO:
        cell_size_meters = grid_cell_size_in_meters(grid_crs, grid_cell_size)
        resolution = choose_dem_resolution(cell_size_meters)
        log.info(
            f"Grid cells are {cell_size_meters:g} m; using 3DEP resolution {resolution} m (auto)."
        )
    else:
        resolution = int(args.resolution)
        log.info(f"Using 3DEP resolution {resolution} m (--resolution).")

    dem_name = build_output_filename(
        DEM_FILE_BASE, resolution, "m", ".tif", args.prefix or None
    )
    dem_path = args.output_dir / dem_name
    provenance_path = dem_path.with_name(dem_path.stem + PROVENANCE_SUFFIX)
    if dem_path.exists() and not args.overwrite:
        raise DemRequestError(
            f"{dem_path} already exists; use --overwrite to replace it."
        )

    request_bounds = expanded_bounds_in_request_crs(grid_bounds, grid_crs, args.margin)
    log.info(
        f"Grid CRS: {grid_crs}. Request bounds in EPSG:{DEM_REQUEST_EPSG} (m), "
        f"margin {args.margin:g} m: " + ", ".join(f"{value:.0f}" for value in request_bounds)
    )
    estimated_cells = estimate_download_cells(request_bounds, resolution)
    log.info(
        f"Estimated download: {estimated_cells:,} cells, "
        f"{estimated_cells * BYTES_PER_CELL / 1e9:.2f} GB of elevations in memory."
    )
    if estimated_cells > args.max_cells:
        alternatives = ", ".join(
            f"{r} m: {estimate_download_cells(request_bounds, r):,} cells"
            for r in SUPPORTED_RESOLUTIONS_METERS
        )
        raise DemRequestError(
            f"The request is too large ({estimated_cells:,} cells; limit {args.max_cells:,}). "
            f"Estimates by resolution: {alternatives}. Use a coarser --resolution, a smaller "
            f"grid, or raise --max-cells if you have the memory."
        )
    log.info(f"Requesting 3DEP {resolution} m DEM (needs network access)...")
    elevations = fetch_3dep_dem(request_bounds, resolution)
    log.info(f"Received DEM with {elevations.shape[-2]} rows and {elevations.shape[-1]} columns.")
    log_nodata_summary(log, "3DEP DEM", elevations.values, float("nan"))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    elevations.rio.to_raster(dem_path, compress="lzw")
    log.info(f"Wrote: {dem_path}")

    record = build_provenance_record(
        request_bounds, resolution, args.margin, template_path.name, dem_name,
        resolution_choice=RESOLUTION_AUTO if args.resolution == RESOLUTION_AUTO else "explicit",
        estimated_cells=estimated_cells,
    )
    provenance_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    log.info(f"Wrote: {provenance_path}")
    return dem_path


def main() -> None:
    """Download the DEM and exit with 0 on success or 1 on an error."""
    args = parse_args()
    log = setup_logging("acquire_dem", args.project_options.parent, no_log=args.no_log)
    log.info(f"CLI arguments: {vars(args)}")
    try:
        run_download(args, log)
    except (DemRequestError, ValueError, ImportError, FileNotFoundError) as error:
        log.error(str(error))
        raise SystemExit(EXIT_ERROR) from error
    raise SystemExit(EXIT_OK)


if __name__ == "__main__":
    main()
