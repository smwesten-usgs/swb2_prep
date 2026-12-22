# SPDX-License-Identifier: CC0-1.0
"""
Tests for the swb2_prep/cli/subset_gnatsgo.py tool (swb2-prep-gnatsgo).

Synthetic tests use a small MUKEY raster, a small muaggatt GeoPackage and a
hand-built grid template. A real-data test compares a subset made from the
CONUS files with the CONUS files themselves; it is skipped when those files
are absent.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Iterable, Tuple

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin

from swb2_prep.cli.subset_gnatsgo import build_subset_filenames
from swb2_prep.common.gnatsgo import read_muaggatt
from swb2_prep.common.soil import read_hsg_lookup


# ---------- Helpers ----------

def _run_cli(args: Iterable[str]) -> Tuple[int, str, str]:
    """Run the subset_gnatsgo CLI as a subprocess and return (returncode, stdout, stderr)."""
    cmd = [sys.executable, "-m", "swb2_prep.cli.subset_gnatsgo", "--no-log", *list(args)]
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


# ---------- Fixtures ----------

@pytest.fixture
def mukey_raster(tmp_path: Path) -> Path:
    """10 x 10 MUKEY raster, 30 m cells, EPSG:5070, upper-left at (1000, 2000).

    Cell (row, col) holds MUKEY 100 + 10 * row + col; column 0 is nodata (0).
    """
    path = tmp_path / "mukey_source.tif"
    values = (100 + 10 * np.arange(10)[:, None] + np.arange(10)[None, :]).astype(np.uint32)
    values[:, 0] = 0
    with rasterio.open(
        path, "w", driver="GTiff", height=10, width=10, count=1, dtype="uint32",
        crs="EPSG:5070", transform=from_origin(1000.0, 2000.0, 30.0, 30.0), nodata=0,
    ) as destination:
        destination.write(values, 1)
    return path


@pytest.fixture
def project_options(tmp_path: Path) -> Path:
    """project_options.toml and template covering raster rows 2-4, columns 2-5."""
    template_path = tmp_path / "template.tif"
    with rasterio.open(
        template_path, "w", driver="GTiff", height=3, width=4, count=1, dtype="uint8",
        crs="EPSG:5070", transform=from_origin(1060.0, 1940.0, 30.0, 30.0),
    ) as destination:
        destination.write(np.zeros((3, 4), dtype="uint8"), 1)

    toml_path = tmp_path / "project_options.toml"
    template_text = template_path.as_posix()
    toml_path.write_text(
        '[project]\ncrs = "EPSG:5070"\nresolution = 30.0\nunits = "m"\n\n'
        f'[grid]\ntemplate_tif = "{template_text}"\n',
        encoding="utf-8",
    )
    return toml_path


@pytest.fixture
def source_gpkg(make_muaggatt_gpkg) -> Path:
    """muaggatt in the CONUS layout for every MUKEY in the raster, plus MUKEY 999 (not in raster)."""
    raster_mukeys = [100 + 10 * row + col for row in range(10) for col in range(1, 10)]
    mukeys = raster_mukeys + [999]
    return make_muaggatt_gpkg(
        mukeys=mukeys,
        musym=[f"s{m}" for m in mukeys],
        muname=[f"name {m}" for m in mukeys],
        hydgrpdcd=["A"] * len(mukeys),
        aws0150wta=[75.0] * len(mukeys),
        mukey_column=True,
        file_name="source.gpkg",
    )


def _base_args(mukey_raster: Path, source_gpkg: Path, project_options: Path, out_dir: Path) -> list[str]:
    return [
        "--input", mukey_raster.as_posix(),
        "--gpkg", source_gpkg.as_posix(),
        "--project-options", project_options.as_posix(),
        "--output-dir", out_dir.as_posix(),
    ]


# ---------- build_subset_filenames ----------

def test_build_subset_filenames_with_prefix():
    """A prefix is appended after a double underscore."""
    assert build_subset_filenames("south_manitou") == (
        "mukey__south_manitou.tif", "gnatsgo__south_manitou.gpkg"
    )


def test_build_subset_filenames_without_prefix():
    """Without a prefix, the names have no suffix."""
    assert build_subset_filenames("") == ("mukey.tif", "gnatsgo.gpkg")


# ---------- CLI (synthetic data) ----------

def test_subset_writes_window_and_matching_muaggatt_rows(
    tmp_path: Path, mukey_raster: Path, source_gpkg: Path, project_options: Path
):
    """The subset raster covers the template plus a one-cell pad; the table holds only its MUKEYs.

    Expected outcome:
        - CLI exits with return code 0 and writes mukey__p.tif and gnatsgo__p.gpkg.
        - The raster is rows 1-5 by columns 1-6 of the source (5 x 6 cells), values unchanged.
        - The table has the 30 MUKEYs in that window and not MUKEY 999.
        - The log reports the window and 100% MUKEY coverage.
    """
    out_dir = tmp_path / "out"

    rc, _, err = _run_cli(_base_args(mukey_raster, source_gpkg, project_options, out_dir)
                          + ["--prefix", "p"])
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    with rasterio.open(out_dir / "mukey__p.tif") as dataset:
        subset_raster = dataset.read(1)
        assert dataset.dtypes[0] == "uint32"
        assert dataset.nodata == 0
        assert dataset.crs.to_string() == "EPSG:5070"
        assert dataset.transform.c == pytest.approx(1030.0)   # column 1
        assert dataset.transform.f == pytest.approx(1970.0)   # row 1 (2000 - 30)
    assert subset_raster.shape == (5, 6)
    assert subset_raster[0, 0] == 111                          # row 1, column 1
    assert subset_raster[4, 5] == 156                          # row 5, column 6

    table = read_muaggatt(out_dir / "gnatsgo__p.gpkg")
    assert len(table) == 30
    assert 999 not in table["MUKEY"].tolist()
    assert set(table["MUKEY"]) == set(subset_raster.ravel().tolist())

    assert "MUKEY window: 5 rows x 6 columns, 30 distinct MUKEYs." in err
    assert "(100.0%)" in err
    assert "excepthook" not in err  # no error messages at interpreter shutdown


def test_subset_can_be_used_by_soil_lookup(
    tmp_path: Path, mukey_raster: Path, source_gpkg: Path, project_options: Path
):
    """The written GeoPackage gives the same HSG lookup as the source for the window's MUKEYs."""
    out_dir = tmp_path / "out"
    rc, _, err = _run_cli(_base_args(mukey_raster, source_gpkg, project_options, out_dir))
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    subset_lookup = read_hsg_lookup(out_dir / "gnatsgo.gpkg")
    source_lookup = read_hsg_lookup(source_gpkg, mukeys=list(subset_lookup))

    assert subset_lookup == source_lookup


def test_subset_run_twice_replaces_existing_files(
    tmp_path: Path, mukey_raster: Path, source_gpkg: Path, project_options: Path
):
    """A second run overwrites the outputs; rows are not appended."""
    out_dir = tmp_path / "out"
    args = _base_args(mukey_raster, source_gpkg, project_options, out_dir)

    assert _run_cli(args)[0] == 0
    assert _run_cli(args)[0] == 0

    assert len(read_muaggatt(out_dir / "gnatsgo.gpkg")) == 30


def test_subset_warns_about_mukeys_missing_from_table(
    tmp_path: Path, mukey_raster: Path, project_options: Path, make_muaggatt_gpkg
):
    """MUKEYs in the raster but not in the table are reported as a warning, not an error."""
    mukeys = [111, 112, 113]  # only a few of the window's MUKEYs
    sparse_gpkg = make_muaggatt_gpkg(
        mukeys=mukeys, musym=["a", "b", "c"], muname=["x", "y", "z"],
        hydgrpdcd=["A", "A", "A"], aws0150wta=[1.0, 1.0, 1.0],
        mukey_column=True, file_name="sparse.gpkg",
    )

    rc, _, err = _run_cli(_base_args(mukey_raster, sparse_gpkg, project_options, tmp_path / "out"))

    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"
    assert "not in the muaggatt table" in err
    assert "found in muaggatt: 3" in err


def test_subset_raster_without_valid_mukeys_errors(
    tmp_path: Path, source_gpkg: Path, project_options: Path
):
    """A window containing only nodata cells fails with a clear message."""
    empty_raster = tmp_path / "all_nodata.tif"
    with rasterio.open(
        empty_raster, "w", driver="GTiff", height=10, width=10, count=1, dtype="uint32",
        crs="EPSG:5070", transform=from_origin(1000.0, 2000.0, 30.0, 30.0), nodata=0,
    ) as destination:
        destination.write(np.zeros((10, 10), dtype="uint32"), 1)

    rc, _, err = _run_cli(_base_args(empty_raster, source_gpkg, project_options, tmp_path / "out"))

    assert rc != 0
    assert "no valid MUKEYs" in err


def test_subset_missing_project_options_errors(tmp_path: Path, mukey_raster: Path, source_gpkg: Path):
    """A missing project_options.toml fails with a non-zero exit code."""
    rc, _, err = _run_cli(_base_args(mukey_raster, source_gpkg, tmp_path / "missing.toml", tmp_path / "out"))

    assert rc != 0


# ---------- CLI (real CONUS data) ----------

def test_subset_from_conus_files_gives_same_hsg_lookup(tmp_path: Path):
    """A subset made from the CONUS files holds exactly the window's MUKEYs, with the CONUS values."""
    project_root = Path(__file__).resolve().parents[1]
    data_dir = project_root / "data"
    example_dir = project_root / "examples" / "south_manitou"
    conus_raster = data_dir / "muraster_30m.tif"
    conus_gpkg = data_dir / "gNATSGO_02_03_2025.gpkg"
    options = example_dir / "project_options.toml"
    if not (conus_raster.exists() and conus_gpkg.exists() and options.exists()
            and (example_dir / "output" / "swb_grid_template.tif").exists()):
        pytest.skip("CONUS gNATSGO files or the example grid template are not present")

    out_dir = tmp_path / "out"
    rc, _, err = _run_cli(["--input", conus_raster.as_posix(), "--gpkg", conus_gpkg.as_posix(),
                           "--project-options", options.as_posix(), "--output-dir", out_dir.as_posix()])
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    with rasterio.open(out_dir / "mukey.tif") as dataset:
        subset_raster = dataset.read(1)
    window_mukeys = sorted(set(subset_raster.ravel().tolist()) - {0})

    subset_lookup = read_hsg_lookup(out_dir / "gnatsgo.gpkg")
    conus_lookup = read_hsg_lookup(conus_gpkg, mukeys=window_mukeys)
    assert subset_lookup == conus_lookup
    assert len(read_muaggatt(out_dir / "gnatsgo.gpkg")) == len(window_mukeys)