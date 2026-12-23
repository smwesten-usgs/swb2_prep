"""Check that the processed grids agree on which cells are active in SWB2.

SWB2 deactivates a cell if the land use is negative, the hydrologic soil group is
below 1, or the AWC or D8 flow direction (when supplied) is negative. The land use
grid is meant to decide which cells are inactive (for example open water). This tool
finds the cells that the land use keeps but another grid removes, which usually mean
a gap in the soils or flow direction data.

The grids are found by their standard output names in ``--output-dir``. The land use
grid is required. A missing HSG, AWC or D8 grid is skipped with a warning, because
SWB2 can run without an AWC or D8 grid. Pass ``--hsg``, ``--awc``, ``--d8`` or
``--landuse`` to name a file explicitly; an explicit file that does not exist is an error.

Exit codes: 0 = all grids agree, 1 = cells were lost beyond land use (see the log and
the check raster), 2 = the check could not run (missing or misaligned input).
``--report-only`` makes problem cells exit 0.

Usage:
    python -m swb2_prep.cli.check_active_cells ^
        --project-options project_options.toml ^
        --output-dir output ^
        --prefix south_manitou
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS

from swb2_prep.common.active_cells import (
    CHECK_CODE_ACTIVE,
    CHECK_CODE_LANDUSE_INACTIVE,
    GRID_AWC,
    GRID_D8,
    GRID_HSG,
    GRID_LANDUSE,
    build_check_codes,
    describe_check_code,
    nodata_value_is_ineffective,
    summarize_active_cells,
)
from swb2_prep.common.config import load_project_options
from swb2_prep.common.log import setup_logging
from swb2_prep.common.paths import build_output_filename

EXIT_ALL_GRIDS_AGREE = 0
EXIT_CELLS_LOST = 1
EXIT_INPUT_ERROR = 2

MAX_EXAMPLE_CELLS_LOGGED = 10
CHECK_RASTER_NODATA = 255

# Base name used in the standard output file name of each grid.
STANDARD_FILE_BASE = {
    GRID_LANDUSE: "landuse",
    GRID_HSG: "hsg",
    GRID_AWC: "awc",
    GRID_D8: "d8_flowdir",
}
GRID_LABEL = {
    GRID_LANDUSE: "Land use",
    GRID_HSG: "HSG",
    GRID_AWC: "AWC",
    GRID_D8: "D8 flow direction",
}


class InputError(Exception):
    """The check could not run because an input is missing or does not line up."""


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the active-cell check."""
    parser = argparse.ArgumentParser(
        description="Check that the land use, HSG, AWC and D8 grids agree on active cells."
    )
    parser.add_argument("--project-options", dest="project_options", type=Path,
                        default=Path.cwd() / "project_options.toml",
                        help="Path to project_options.toml (default: ./project_options.toml).")
    parser.add_argument("--output-dir", dest="output_dir", type=Path, default=Path.cwd(),
                        help="Folder with the processed grids; the check raster is written "
                             "here too (default: current directory).")
    parser.add_argument("--prefix", type=str, default="",
                        help="Prefix used when the grids were written (e.g., project label).")
    for grid_name in (GRID_LANDUSE, GRID_HSG, GRID_AWC, GRID_D8):
        parser.add_argument(f"--{grid_name}", dest=grid_name, type=Path, default=None,
                            help=f"{GRID_LABEL[grid_name]} grid file "
                                 "(default: standard name in --output-dir).")
    parser.add_argument("--no-mask", dest="no_mask", action="store_true", default=False,
                        help="Do not write the check raster.")
    parser.add_argument("--report-only", dest="report_only", action="store_true", default=False,
                        help="Exit with 0 even when cells are lost beyond land use.")
    parser.add_argument("--no-log", dest="no_log", action="store_true", default=False,
                        help="Suppress logging to file.")
    return parser.parse_args()


def find_grid_files(
    args: argparse.Namespace,
    resolution: float,
    units: str,
    log: logging.Logger,
) -> dict[str, Path]:
    """Decide which grid files to check.

    Args:
        args: Parsed CLI arguments.
        resolution: Cell size of the grid template.
        units: Units of the cell size (e.g., ``'m'``).
        log: Logger from ``setup_logging``.

    Returns:
        Paths keyed by grid name. Optional grids that cannot be found are left out.

    Raises:
        InputError: If the land use grid is missing, or an explicitly named file
            does not exist.
    """
    grid_files: dict[str, Path] = {}
    for grid_name, base in STANDARD_FILE_BASE.items():
        explicit_path = getattr(args, grid_name)
        if explicit_path is not None:
            if not explicit_path.exists():
                raise InputError(f"{GRID_LABEL[grid_name]} grid not found: {explicit_path}")
            grid_files[grid_name] = explicit_path
            continue

        file_name = build_output_filename(base, resolution, units, ".tif", args.prefix or None)
        standard_path = args.output_dir / file_name
        if standard_path.exists():
            grid_files[grid_name] = standard_path
        elif grid_name == GRID_LANDUSE:
            raise InputError(f"Land use grid not found: {standard_path}")
        else:
            log.warning(
                f"{GRID_LABEL[grid_name]} grid not found ({standard_path.name}); "
                f"it is not part of this check. SWB2 will not see it either unless "
                f"you supply it."
            )
    return grid_files


def read_grids(
    grid_files: dict[str, Path], log: logging.Logger
) -> tuple[dict[str, np.ndarray], rasterio.Affine, CRS]:
    """Read the grids and make sure they line up.

    Args:
        grid_files: Paths keyed by grid name; must include the land use grid.
        log: Logger from ``setup_logging``.

    Returns:
        A tuple ``(arrays, transform, crs)`` where ``arrays`` holds the first band of
        each grid as float64, and ``transform`` and ``crs`` come from the land use grid.

    Raises:
        InputError: If a grid differs from the land use grid in shape, transform or CRS.
    """
    arrays: dict[str, np.ndarray] = {}
    reference_transform = None
    reference_crs = None
    for grid_name, path in grid_files.items():
        with rasterio.open(path) as dataset:
            if reference_transform is None:
                reference_transform = dataset.transform
                reference_crs = dataset.crs
            elif (dataset.transform != reference_transform or dataset.crs != reference_crs
                  or dataset.width != arrays[GRID_LANDUSE].shape[1]
                  or dataset.height != arrays[GRID_LANDUSE].shape[0]):
                raise InputError(
                    f"{GRID_LABEL[grid_name]} grid {path.name} does not line up with the "
                    f"land use grid (shape, transform or CRS differ)."
                )
            if nodata_value_is_ineffective(grid_name, dataset.nodata):
                log.warning(
                    f"{GRID_LABEL[grid_name]} grid {path.name}: nodata value {dataset.nodata} "
                    f"does not deactivate cells in SWB2 (only negative values do; for HSG, "
                    f"values below 1). Cells holding it stay active."
                )
            arrays[grid_name] = dataset.read(1).astype(np.float64)
    return arrays, reference_transform, reference_crs


def log_summary(grids: dict[str, np.ndarray], log: logging.Logger) -> int:
    """Write the active-cell summary to the log.

    Args:
        grids: Grid arrays keyed by grid name.
        log: Logger from ``setup_logging``.

    Returns:
        Number of cells the land use keeps but another grid removes.
    """
    summary = summarize_active_cells(grids)
    log.info(f"Grid size: {summary.total_cells} cells; checking: {', '.join(grids)}.")
    landuse_inactive = summary.inactive_by_grid[GRID_LANDUSE]
    log.info(f"Land use: {landuse_inactive} cells inactive (negative value), "
             f"{summary.total_cells - landuse_inactive} active.")
    for grid_name, lost_count in summary.lost_by_grid.items():
        log.info(
            f"{GRID_LABEL[grid_name]}: {summary.inactive_by_grid[grid_name]} cells inactive, "
            f"{lost_count} of them cells the land use keeps."
        )
    if summary.lost_cell_count:
        log.warning(
            f"{summary.lost_cell_count} cells are active in land use but removed by another grid."
        )
    else:
        log.info("No cells are removed beyond the land use grid.")
    log.info(f"SWB2 will simulate {summary.simulated_cell_count} of {summary.total_cells} cells.")
    return summary.lost_cell_count


def log_example_cells(
    codes: np.ndarray, transform: rasterio.Affine, log: logging.Logger
) -> None:
    """List the first problem cells with their row, column and map coordinates.

    Args:
        codes: Check raster from :func:`build_check_codes`.
        transform: Affine transform of the grids.
        log: Logger from ``setup_logging``.
    """
    rows, columns = np.where(codes > CHECK_CODE_LANDUSE_INACTIVE)
    for row, column in list(zip(rows, columns, strict=True))[:MAX_EXAMPLE_CELLS_LOGGED]:
        x_center, y_center = transform * (column + 0.5, row + 0.5)
        removed_by = describe_check_code(int(codes[row, column]))
        log.warning(
            f"  Lost cell: row {row}, column {column}, x={x_center:.1f}, y={y_center:.1f}, "
            f"removed by {removed_by}"
        )
    if len(rows) > MAX_EXAMPLE_CELLS_LOGGED:
        log.warning(f"  ... and {len(rows) - MAX_EXAMPLE_CELLS_LOGGED} more (see the check raster).")


def write_check_raster(
    path: Path, codes: np.ndarray, transform: rasterio.Affine, crs: CRS
) -> None:
    """Write the check raster as a GeoTIFF.

    Args:
        path: Output file.
        codes: Check raster from :func:`build_check_codes`.
        transform: Affine transform of the grids.
        crs: CRS of the grids.
    """
    with rasterio.open(
        path, "w", driver="GTiff", height=codes.shape[0], width=codes.shape[1], count=1,
        dtype="uint8", crs=crs, transform=transform, nodata=CHECK_RASTER_NODATA, compress="lzw",
    ) as dataset:
        dataset.write(codes, 1)


def run_check(args: argparse.Namespace, log: logging.Logger) -> int:
    """Run the check and return the exit code.

    Args:
        args: Parsed CLI arguments.
        log: Logger from ``setup_logging``.

    Returns:
        ``EXIT_ALL_GRIDS_AGREE`` or ``EXIT_CELLS_LOST``.

    Raises:
        InputError: If an input is missing or does not line up.
    """
    options = load_project_options(args.project_options)
    template_path = Path(options["grid"]["template_tif"])
    if not template_path.is_absolute():
        template_path = args.project_options.parent / template_path
    with rasterio.open(template_path) as template:
        resolution = float(abs(template.transform.a))
    units = options.get("project", {}).get("units", "m")

    grid_files = find_grid_files(args, resolution, units, log)
    arrays, transform, crs = read_grids(grid_files, log)
    lost_cell_count = log_summary(arrays, log)

    codes = build_check_codes(arrays)
    if lost_cell_count:
        log_example_cells(codes, transform, log)
    if not args.no_mask:
        mask_name = build_output_filename(
            "active_cell_check", resolution, units, ".tif", args.prefix or None
        )
        mask_path = args.output_dir / mask_name
        write_check_raster(mask_path, codes, transform, crs)
        log.info(
            f"Wrote: {mask_path} (codes: {CHECK_CODE_ACTIVE} active everywhere, "
            f"{CHECK_CODE_LANDUSE_INACTIVE} inactive in land use, 2+ lost beyond land use: "
            f"2=HSG, 4=AWC, 8=D8, summed)."
        )
    return EXIT_CELLS_LOST if lost_cell_count else EXIT_ALL_GRIDS_AGREE


def main() -> None:
    """Run the active-cell check and exit with a code that reflects the result."""
    args = parse_args()
    log = setup_logging("check_active_cells", args.project_options.parent, no_log=args.no_log)
    log.info(f"CLI arguments: {vars(args)}")
    try:
        exit_code = run_check(args, log)
    except (InputError, FileNotFoundError) as error:
        log.error(str(error))
        raise SystemExit(EXIT_INPUT_ERROR) from error
    if args.report_only:
        exit_code = EXIT_ALL_GRIDS_AGREE
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
