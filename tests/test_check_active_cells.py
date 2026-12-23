"""Tests for the swb2-prep-check CLI (swb2_prep.cli.check_active_cells)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin

GRID_ROWS = 4
GRID_COLUMNS = 5
CELL_SIZE = 30.0
GRID_CRS = "EPSG:5070"
GRID_ORIGIN_X = 500000.0
GRID_ORIGIN_Y = 2000000.0
PREFIX = "demo"

LANDUSE_ACTIVE = 21
LANDUSE_INACTIVE_WATER = -111
HSG_VALID = 2
AWC_VALID = 1.5
D8_VALID = 16
D8_NODATA = -9999

EXIT_ALL_GRIDS_AGREE = 0
EXIT_CELLS_LOST = 1
EXIT_INPUT_ERROR = 2


def _transform(origin_x: float = GRID_ORIGIN_X):
    return from_origin(origin_x, GRID_ORIGIN_Y, CELL_SIZE, CELL_SIZE)


def _write_grid(path: Path, values: np.ndarray, dtype: str, nodata: float | None,
                transform=None) -> None:
    with rasterio.open(
        path, "w", driver="GTiff", height=values.shape[0], width=values.shape[1], count=1,
        dtype=dtype, crs=GRID_CRS, transform=transform or _transform(), nodata=nodata,
    ) as dataset:
        dataset.write(values.astype(dtype), 1)


def _write_project(folder: Path) -> Path:
    """Write a template GeoTIFF and a minimal project_options.toml; return the toml path."""
    _write_grid(folder / "swb_grid_template.tif", np.zeros((GRID_ROWS, GRID_COLUMNS)),
                "uint16", 0)
    options_path = folder / "project_options.toml"
    options_path.write_text(
        '[project]\nunits = "m"\n\n[grid]\ntemplate_tif = "swb_grid_template.tif"\n',
        encoding="utf-8",
    )
    return options_path


def _write_good_grids(folder: Path) -> dict[str, np.ndarray]:
    """Write land use (top row inactive water), HSG, AWC and D8 grids that agree."""
    landuse = np.full((GRID_ROWS, GRID_COLUMNS), LANDUSE_ACTIVE)
    landuse[0, :] = LANDUSE_INACTIVE_WATER
    hsg = np.full((GRID_ROWS, GRID_COLUMNS), HSG_VALID)
    awc = np.full((GRID_ROWS, GRID_COLUMNS), AWC_VALID)
    d8 = np.full((GRID_ROWS, GRID_COLUMNS), D8_VALID)
    d8[0, :] = D8_NODATA  # nodata only where land use is already inactive
    _write_grid(folder / f"{PREFIX}__landuse__30m.tif", landuse, "int16", -1)
    _write_grid(folder / f"{PREFIX}__hsg__30m.tif", hsg, "int16", -1)
    _write_grid(folder / f"{PREFIX}__awc__30m.tif", awc, "float32", -1)
    _write_grid(folder / f"{PREFIX}__d8_flowdir__30m.tif", d8, "int16", D8_NODATA)
    return {"landuse": landuse, "hsg": hsg, "awc": awc, "d8": d8}


def _run_check(folder: Path, *extra: str) -> tuple[int, str]:
    args: Iterable[str] = [
        sys.executable, "-m", "swb2_prep.cli.check_active_cells", "--no-log",
        "--project-options", (folder / "project_options.toml").as_posix(),
        "--output-dir", folder.as_posix(),
        "--prefix", PREFIX,
        *extra,
    ]
    process = subprocess.run(list(args), check=False, capture_output=True, text=True)
    return process.returncode, process.stderr


@pytest.fixture
def project_folder(tmp_path: Path) -> Path:
    _write_project(tmp_path)
    return tmp_path


def _read_check_raster(folder: Path) -> np.ndarray:
    with rasterio.open(folder / f"{PREFIX}__active_cell_check__30m.tif") as dataset:
        return dataset.read(1)


def test_grids_that_agree_exit_zero_and_write_the_check_raster(project_folder: Path):
    _write_good_grids(project_folder)

    return_code, log_text = _run_check(project_folder)

    assert return_code == EXIT_ALL_GRIDS_AGREE, log_text
    assert "No cells are removed beyond the land use grid." in log_text
    codes = _read_check_raster(project_folder)
    assert (codes[0, :] == 1).all()
    assert (codes[1:, :] == 0).all()


def test_cells_lost_beyond_land_use_exit_one_and_are_coded(project_folder: Path):
    grids = _write_good_grids(project_folder)
    d8 = grids["d8"].copy()
    d8[2, 3] = D8_NODATA
    _write_grid(project_folder / f"{PREFIX}__d8_flowdir__30m.tif", d8, "int16", D8_NODATA)
    hsg = grids["hsg"].copy()
    hsg[2, 3] = -1
    hsg[3, 0] = -1
    _write_grid(project_folder / f"{PREFIX}__hsg__30m.tif", hsg, "int16", -1)

    return_code, log_text = _run_check(project_folder)

    assert return_code == EXIT_CELLS_LOST, log_text
    assert "2 cells are active in land use but removed by another grid." in log_text
    assert "row 2, column 3" in log_text
    assert "removed by hsg+d8" in log_text
    codes = _read_check_raster(project_folder)
    assert codes[2, 3] == 2 + 8
    assert codes[3, 0] == 2


def test_report_only_exits_zero_even_with_lost_cells(project_folder: Path):
    grids = _write_good_grids(project_folder)
    d8 = grids["d8"].copy()
    d8[2, 3] = D8_NODATA
    _write_grid(project_folder / f"{PREFIX}__d8_flowdir__30m.tif", d8, "int16", D8_NODATA)

    return_code, _log_text = _run_check(project_folder, "--report-only")

    assert return_code == EXIT_ALL_GRIDS_AGREE


def test_no_mask_option_skips_the_check_raster(project_folder: Path):
    _write_good_grids(project_folder)

    return_code, log_text = _run_check(project_folder, "--no-mask")

    assert return_code == EXIT_ALL_GRIDS_AGREE, log_text
    assert not (project_folder / f"{PREFIX}__active_cell_check__30m.tif").exists()


def test_missing_optional_grid_is_skipped_with_a_warning(project_folder: Path):
    _write_good_grids(project_folder)
    (project_folder / f"{PREFIX}__awc__30m.tif").unlink()

    return_code, log_text = _run_check(project_folder)

    assert return_code == EXIT_ALL_GRIDS_AGREE, log_text
    assert "AWC grid not found" in log_text


def test_missing_land_use_grid_is_an_input_error(project_folder: Path):
    _write_good_grids(project_folder)
    (project_folder / f"{PREFIX}__landuse__30m.tif").unlink()

    return_code, log_text = _run_check(project_folder)

    assert return_code == EXIT_INPUT_ERROR
    assert "Land use grid not found" in log_text


def test_explicit_file_that_does_not_exist_is_an_input_error(project_folder: Path):
    _write_good_grids(project_folder)

    return_code, log_text = _run_check(project_folder, "--d8", (project_folder / "nope.tif").as_posix())

    assert return_code == EXIT_INPUT_ERROR
    assert "D8 flow direction grid not found" in log_text


def test_grid_that_does_not_line_up_is_an_input_error(project_folder: Path):
    grids = _write_good_grids(project_folder)
    shifted_transform = _transform(origin_x=GRID_ORIGIN_X + CELL_SIZE)
    _write_grid(project_folder / f"{PREFIX}__hsg__30m.tif", grids["hsg"], "int16", -1,
                transform=shifted_transform)

    return_code, log_text = _run_check(project_folder)

    assert return_code == EXIT_INPUT_ERROR
    assert "does not line up" in log_text


def test_ineffective_nodata_value_is_warned_about(project_folder: Path):
    grids = _write_good_grids(project_folder)
    _write_grid(project_folder / f"{PREFIX}__landuse__30m.tif", grids["landuse"], "int16", 0)

    return_code, log_text = _run_check(project_folder)

    assert return_code == EXIT_ALL_GRIDS_AGREE, log_text
    assert "does not deactivate cells in SWB2" in log_text
