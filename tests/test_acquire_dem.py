"""Tests for the swb2-prep-dem CLI (swb2_prep.cli.acquire_dem).

The offline tests stop before any download. The network test is skipped unless the
environment variable ``SWB2_PREP_RUN_NETWORK_TESTS`` is set to ``1``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin

PREFIX = "demo"
CELL_SIZE_METERS = 30.0
GRID_CRS = "EPSG:5070"
# A 6.8 km square on South Manitou Island, as in the example project.
GRID_XMIN = 772980.0
GRID_YMAX = 2491800.0
GRID_CELLS = 227
EXIT_OK = 0
EXIT_ERROR = 1
NETWORK_TEST_VARIABLE = "SWB2_PREP_RUN_NETWORK_TESTS"


@pytest.fixture
def project_folder(tmp_path: Path) -> Path:
    """Write a grid template and a minimal project_options.toml."""
    transform = from_origin(GRID_XMIN, GRID_YMAX, CELL_SIZE_METERS, CELL_SIZE_METERS)
    with rasterio.open(
        tmp_path / "swb_grid_template.tif", "w", driver="GTiff",
        height=GRID_CELLS, width=GRID_CELLS, count=1, dtype="uint16",
        crs=GRID_CRS, transform=transform, nodata=0,
    ) as dataset:
        dataset.write(np.zeros((GRID_CELLS, GRID_CELLS), dtype="uint16"), 1)
    (tmp_path / "project_options.toml").write_text(
        '[project]\nunits = "m"\n\n[grid]\ntemplate_tif = "swb_grid_template.tif"\n',
        encoding="utf-8",
    )
    return tmp_path


def _run_cli(folder: Path, *extra: str) -> tuple[int, str]:
    command = [
        sys.executable, "-m", "swb2_prep.cli.acquire_dem", "--no-log",
        "--project-options", (folder / "project_options.toml").as_posix(),
        "--output-dir", (folder / "dem_out").as_posix(),
        "--prefix", PREFIX,
        *extra,
    ]
    process = subprocess.run(command, check=False, capture_output=True, text=True)
    return process.returncode, process.stderr


def test_existing_dem_is_not_overwritten_without_the_overwrite_option(project_folder: Path):
    output_folder = project_folder / "dem_out"
    output_folder.mkdir()
    existing_dem = output_folder / f"{PREFIX}__dem_3dep__10m.tif"
    existing_dem.write_bytes(b"not a real raster")

    return_code, log_text = _run_cli(project_folder, "--resolution", "10")

    assert return_code == EXIT_ERROR
    assert "already exists" in log_text
    assert existing_dem.read_bytes() == b"not a real raster"


def test_negative_margin_is_an_error(project_folder: Path):
    return_code, log_text = _run_cli(project_folder, "--margin", "-5")

    assert return_code == EXIT_ERROR
    assert "must not be negative" in log_text


def test_unsupported_resolution_is_rejected_by_the_parser(project_folder: Path):
    return_code, _log_text = _run_cli(project_folder, "--resolution", "7")

    assert return_code != EXIT_OK


@pytest.mark.skipif(
    os.environ.get(NETWORK_TEST_VARIABLE) != "1",
    reason=f"needs network access; set {NETWORK_TEST_VARIABLE}=1 to run",
)
def test_download_writes_a_dem_that_covers_the_grid_and_a_provenance_file(project_folder: Path):
    pytest.importorskip("py3dep")

    return_code, log_text = _run_cli(project_folder, "--resolution", "30")

    assert return_code == EXIT_OK, log_text
    dem_path = project_folder / "dem_out" / f"{PREFIX}__dem_3dep__30m.tif"
    provenance_path = dem_path.with_name(dem_path.stem + ".provenance.json")
    assert dem_path.exists()
    assert provenance_path.exists()

    grid_xmax = GRID_XMIN + GRID_CELLS * CELL_SIZE_METERS
    grid_ymin = GRID_YMAX - GRID_CELLS * CELL_SIZE_METERS
    with rasterio.open(dem_path) as dem:
        assert dem.crs.to_epsg() == 5070
        assert dem.bounds.left <= GRID_XMIN
        assert dem.bounds.bottom <= grid_ymin
        assert dem.bounds.right >= grid_xmax
        assert dem.bounds.top >= GRID_YMAX
        elevations = dem.read(1, masked=True)
        assert elevations.count() > 0
        assert 100 < float(elevations.mean()) < 400  # meters, Lake Michigan region

    record = json.loads(provenance_path.read_text(encoding="utf-8"))
    assert record["resolution_meters"] == 30
    assert record["dem_file"] == dem_path.name

def test_auto_resolution_follows_the_grid_cell_size_and_is_logged(project_folder: Path):
    """A 30 m grid gets the 30 m DEM; a tiny --max-cells stops the run before any download."""
    return_code, log_text = _run_cli(project_folder, "--max-cells", "10")

    assert return_code == EXIT_ERROR
    assert "using 3DEP resolution 30 m (auto)" in log_text


def test_request_larger_than_max_cells_stops_with_alternatives(project_folder: Path):
    return_code, log_text = _run_cli(project_folder, "--resolution", "10", "--max-cells", "1000")

    assert return_code == EXIT_ERROR
    assert "too large" in log_text
    assert "10 m:" in log_text
    assert "60 m:" in log_text
    assert "--max-cells" in log_text
    assert not (project_folder / "dem_out").exists()
