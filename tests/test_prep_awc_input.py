# SPDX-License-Identifier: CC0-1.0
"""
Tests for the swb2_prep/cli/prep_awc_input.py tool.

Validates end-to-end AWC preprocessing using the template-driven workflow:
- CLI requires 'project_options.toml' with a [grid] section containing template_tif.
- CLI accepts: --input, --gpkg, --output-dir, --project-options, --prefix, --dtype,
  --nodata, --compress, --resampling
- Outputs: GeoTIFF + ArcASCII
- Raster sanity checks (shape, dtype, CRS, alignment to template, valid pixel values)

Directory expectation:
  <project_root>/
    data/                     <-- contains mukey__south_manitou.tif, gnatsgo__south_manitou.gpkg
    examples/south_manitou/   <-- contains project_options.toml and output/swb_grid_template.tif
    swb2_prep/
    tests/
"""

from __future__ import annotations

import sys
import subprocess
from pathlib import Path
from typing import Iterable, Tuple

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")


# ---------- Fixtures ----------

@pytest.fixture(scope="session")
def project_root() -> Path:
    """Resolve the project root directory (parent of tests/)."""
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def data_dir(project_root: Path) -> Path:
    """Locate the data directory; skip if required AWC inputs are missing."""
    candidate = project_root / "data"
    mukey = candidate / "mukey__south_manitou.tif"
    gpkg = candidate / "gnatsgo__south_manitou.gpkg"
    if not mukey.exists() or not gpkg.exists():
        pytest.skip(
            f"Missing AWC test inputs in {candidate} "
            "(need mukey__south_manitou.tif and gnatsgo__south_manitou.gpkg)"
        )
    return candidate


@pytest.fixture(scope="session")
def example_dir(project_root: Path) -> Path:
    """Locate the example directory; skip if project_options.toml or template are missing."""
    candidate = project_root / "examples" / "south_manitou"
    toml = candidate / "project_options.toml"
    template = candidate / "output" / "swb_grid_template.tif"
    if not toml.exists() or not template.exists():
        pytest.skip(
            f"Missing example files in {candidate}. "
            "Run define_swb_grid first to create project_options.toml and template."
        )
    return candidate


@pytest.fixture
def tmp_out(tmp_path: Path) -> Path:
    """Create a temporary output directory for each test."""
    p = tmp_path / "out"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------- Helpers ----------

def _run_cli(args: Iterable[str], cwd: Path | None = None) -> Tuple[int, str, str]:
    """Run the prep_awc_input CLI as a subprocess and return (returncode, stdout, stderr)."""
    cmd = [sys.executable, "-m", "swb2_prep.cli.prep_awc_input", "--no-log", *list(args)]
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True,
                          cwd=str(cwd) if cwd else None)
    return proc.returncode, proc.stdout, proc.stderr


def _base_args(data_dir: Path, example_dir: Path, tmp_out: Path) -> list[str]:
    """Return the minimal required CLI arguments."""
    return [
        "--input", (data_dir / "mukey__south_manitou.tif").as_posix(),
        "--gpkg", (data_dir / "gnatsgo__south_manitou.gpkg").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
    ]


# ---------- Tests ----------

def test_awc_pipeline_default_options(tmp_out: Path, data_dir: Path, example_dir: Path):
    """End-to-end AWC preprocessing with default CLI options.

    Summary:
        Runs the CLI with only the required arguments (--input, --gpkg,
        --project-options, --output-dir), relying on defaults for dtype (float32),
        nodata (-1.0), compression (lzw), and resampling (bilinear).

    Expected outcome:
        - CLI exits with return code 0.
        - One GeoTIFF and one Arc ASCII file are produced.
        - Output GeoTIFF has dtype float32.
    """
    args = _base_args(data_dir, example_dir, tmp_out)

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    asc_list = list(tmp_out.glob("*.asc"))
    assert len(tif_list) == 1, f"Expected 1 GeoTIFF, found {len(tif_list)}"
    assert len(asc_list) == 1, f"Expected 1 ArcASCII, found {len(asc_list)}"

    with rasterio.open(tif_list[0]) as ds:
        assert ds.dtypes[0] == "float32", f"Expected float32, got {ds.dtypes[0]}"


def test_awc_pipeline_with_prefix(tmp_out: Path, data_dir: Path, example_dir: Path):
    """AWC preprocessing with a filename prefix.

    Summary:
        Adds --prefix south_manitou to verify the prefix appears in output filenames.

    Expected outcome:
        - CLI exits with return code 0.
        - Output filenames contain 'south_manitou'.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--prefix", "south_manitou"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    asc_list = list(tmp_out.glob("*.asc"))
    assert len(tif_list) == 1
    assert "south_manitou" in tif_list[0].name
    assert "south_manitou" in asc_list[0].name


def test_awc_pipeline_custom_nodata(tmp_out: Path, data_dir: Path, example_dir: Path):
    """AWC preprocessing with custom nodata value.

    Summary:
        Runs with --nodata -9999.0 to verify non-default nodata is honored.

    Expected outcome:
        - CLI exits with return code 0.
        - Output GeoTIFF has nodata value of -9999.0.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--nodata", "-9999.0"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    with rasterio.open(tif_list[0]) as ds:
        assert ds.nodata == -9999.0, f"Expected nodata=-9999.0, got {ds.nodata}"


def test_awc_pipeline_float64_dtype(tmp_out: Path, data_dir: Path, example_dir: Path):
    """AWC preprocessing with float64 dtype.

    Summary:
        Runs with --dtype float64 to verify the tool handles double-precision output.

    Expected outcome:
        - CLI exits with return code 0.
        - Output GeoTIFF has dtype float64.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--dtype", "float64"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    with rasterio.open(tif_list[0]) as ds:
        assert ds.dtypes[0] == "float64", f"Expected float64, got {ds.dtypes[0]}"


def test_awc_pipeline_nearest_resampling(tmp_out: Path, data_dir: Path, example_dir: Path):
    """AWC preprocessing with nearest-neighbor resampling.

    Summary:
        Runs with --resampling nearest to verify the tool accepts alternate
        resampling methods.

    Expected outcome:
        - CLI exits with return code 0.
        - A valid GeoTIFF is produced.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--resampling", "nearest"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    assert len(tif_list) == 1
    with rasterio.open(tif_list[0]) as ds:
        assert ds.width > 0 and ds.height > 0


def test_awc_pipeline_compress_deflate(tmp_out: Path, data_dir: Path, example_dir: Path):
    """AWC preprocessing with deflate compression.

    Summary:
        Runs with --compress deflate to verify the tool accepts alternate
        compression options without error.

    Expected outcome:
        - CLI exits with return code 0.
        - A valid GeoTIFF is produced.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--compress", "deflate"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    assert len(tif_list) == 1


def test_awc_pixel_values_valid(tmp_out: Path, data_dir: Path, example_dir: Path):
    """Verify all AWC pixel values are non-negative or nodata.

    Summary:
        Runs the default pipeline and reads the output GeoTIFF. Checks that
        all non-nodata pixel values are >= 0 (AWC cannot be negative).

    Expected outcome:
        - No pixel values less than 0 except the nodata sentinel (-1.0).
    """
    args = _base_args(data_dir, example_dir, tmp_out)

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    tif_list = list(tmp_out.glob("*.tif"))
    with rasterio.open(tif_list[0]) as ds:
        data = ds.read(1)
        nodata = ds.nodata

    # Mask out nodata pixels
    valid = data[data != nodata]
    assert np.all(valid >= 0.0), f"Found negative AWC values: min={valid.min()}"


def test_awc_output_aligned_to_template(tmp_out: Path, data_dir: Path, example_dir: Path):
    """Verify output raster is pixel-aligned to the grid template.

    Summary:
        Compares the output GeoTIFF dimensions, CRS, and transform against the
        canonical grid template to confirm exact alignment.

    Expected outcome:
        - Width, height, CRS, and affine transform all match the template.
    """
    args = _base_args(data_dir, example_dir, tmp_out)

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    template_path = example_dir / "output" / "swb_grid_template.tif"
    tif_list = list(tmp_out.glob("*.tif"))

    with rasterio.open(template_path) as tmpl, rasterio.open(tif_list[0]) as out_ds:
        assert out_ds.width == tmpl.width, "Width mismatch with template"
        assert out_ds.height == tmpl.height, "Height mismatch with template"
        assert out_ds.crs == tmpl.crs, "CRS mismatch with template"
        assert out_ds.transform == tmpl.transform, "Transform mismatch with template"


def test_missing_project_options_errors(tmp_out: Path, data_dir: Path, tmp_path: Path):
    """CLI errors when project_options.toml does not exist.

    Summary:
        Points --project-options at a nonexistent file path.

    Expected outcome:
        - CLI exits with a non-zero return code.
    """
    fake_toml = tmp_path / "nonexistent.toml"
    args = [
        "--input", (data_dir / "mukey__south_manitou.tif").as_posix(),
        "--gpkg", (data_dir / "gnatsgo__south_manitou.gpkg").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", fake_toml.as_posix(),
    ]

    rc, out, err = _run_cli(args)
    assert rc != 0, "CLI should fail when project_options.toml is missing"


def test_missing_input_raster_errors(tmp_out: Path, data_dir: Path, example_dir: Path, tmp_path: Path):
    """CLI errors when input MUKEY raster does not exist.

    Summary:
        Points --input at a nonexistent .tif file path.

    Expected outcome:
        - CLI exits with a non-zero return code.
    """
    args = [
        "--input", (tmp_path / "nonexistent.tif").as_posix(),
        "--gpkg", (data_dir / "gnatsgo__south_manitou.gpkg").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
    ]

    rc, out, err = _run_cli(args)
    assert rc != 0, "CLI should fail when input raster is missing"


def test_missing_gpkg_errors(tmp_out: Path, data_dir: Path, example_dir: Path, tmp_path: Path):
    """CLI errors when GeoPackage does not exist.

    Summary:
        Points --gpkg at a nonexistent .gpkg file path.

    Expected outcome:
        - CLI exits with a non-zero return code.
    """
    args = [
        "--input", (data_dir / "mukey__south_manitou.tif").as_posix(),
        "--gpkg", (tmp_path / "nonexistent.gpkg").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
    ]

    rc, out, err = _run_cli(args)
    assert rc != 0, "CLI should fail when GeoPackage is missing"


def test_awc_floor_leaves_nodata_cells_alone(tmp_out: Path, data_dir: Path, example_dir: Path):
    """Without --fill-nodata, --awc-floor must not turn nodata cells into valid values.

    Expected outcome:
        - CLI exits with return code 0.
        - The output still contains nodata cells.
        - Every valid (non-nodata) cell is at or above the floor.
        - The log reports the number of valid cells changed.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--awc-floor", "0.6"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    with rasterio.open(next(tmp_out.glob("*.tif"))) as ds:
        values = ds.read(1)
        nodata = ds.nodata
    is_nodata = values == nodata
    assert is_nodata.any()
    assert values[~is_nodata].min() >= 0.6 - 1e-6
    assert "valid cells changed" in err
    assert "nodata cells were replaced" not in err


def test_awc_fill_and_floor_leave_no_nodata(tmp_out: Path, data_dir: Path, example_dir: Path):
    """--fill-nodata fills gaps (including the edge strip created by reprojection).

    Expected outcome:
        - No nodata cells remain.
        - The log reports the fill, with a count after reprojection.
    """
    args = _base_args(data_dir, example_dir, tmp_out) + ["--fill-nodata", "--awc-floor", "0.6"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    with rasterio.open(next(tmp_out.glob("*.tif"))) as ds:
        values = ds.read(1)
        nodata = ds.nodata
    assert not (values == nodata).any()
    assert values.min() >= 0.6 - 1e-6
    assert "AWC after reprojection to template" in err
    assert "AWC after fill" in err
    assert "Filled " in err


def test_awc_ceiling_leaves_nodata_cells_alone(tmp_out: Path, data_dir: Path, example_dir: Path):
    """--awc-ceiling lowers only valid cells and the log reports how many."""
    args = _base_args(data_dir, example_dir, tmp_out) + ["--awc-ceiling", "1.0"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    with rasterio.open(next(tmp_out.glob("*.tif"))) as ds:
        values = ds.read(1)
        nodata = ds.nodata
    assert values.max() <= 1.0 + 1e-6
    assert (values == nodata).any()
    assert "valid cells changed" in err


def test_awc_null_map_units_logged_and_set_to_nodata(tmp_out: Path, data_dir: Path, example_dir: Path):
    """Map units with a null AWC are reported and become nodata by default."""
    rc, out, err = _run_cli(_base_args(data_dir, example_dir, tmp_out))
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    assert "Dune land" in err
    assert "null AWC value" in err
    assert "set to nodata" in err


def test_awc_default_option_assigns_value_to_null_map_units(tmp_out: Path, data_dir: Path, example_dir: Path):
    """--awc-default assigns the value and the log says so."""
    args = _base_args(data_dir, example_dir, tmp_out) + ["--awc-default", "0.6"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    assert "assigned AWC 0.6" in err
    assert "set to nodata" not in err


def test_awc_logs_value_distribution_and_truncation_amounts(tmp_out: Path, data_dir: Path, example_dir: Path):
    """The log reports the AWC distribution and how much a floor changes the data."""
    args = _base_args(data_dir, example_dir, tmp_out) + ["--fill-nodata", "--awc-floor", "0.6"]

    rc, out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    assert "AWC before floor/ceiling (in/ft)" in err
    assert "p50=" in err
    assert "mean change" in err
    assert "max change" in err


@pytest.fixture(scope="session")
def conus_files(data_dir: Path) -> tuple[Path, Path]:
    """Locate the full CONUS gNATSGO MUKEY raster and GeoPackage; skip if absent."""
    raster = data_dir / "muraster_30m.tif"
    gpkg = data_dir / "gNATSGO_02_03_2025.gpkg"
    if not raster.exists() or not gpkg.exists():
        pytest.skip("CONUS gNATSGO files (muraster_30m.tif, gNATSGO_02_03_2025.gpkg) not present")
    return raster, gpkg


def test_awc_from_conus_files_matches_subset_files(
    tmp_out: Path, data_dir: Path, example_dir: Path, conus_files: tuple[Path, Path]
):
    """Reading a window of the CONUS raster/GeoPackage gives the same grid as the subset files.

    Expected outcome:
        - Both runs exit with return code 0.
        - The log of the CONUS run reports a MUKEY window and that every MUKEY was found.
        - Away from the outer cells (where the small subset raster ends), the two grids agree.
    """
    conus_raster, conus_gpkg = conus_files
    out_subset = tmp_out / "subset"
    out_conus = tmp_out / "conus"
    out_subset.mkdir()
    out_conus.mkdir()

    rc, _, err = _run_cli(_base_args(data_dir, example_dir, out_subset))
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    conus_args = [
        "--input", conus_raster.as_posix(),
        "--gpkg", conus_gpkg.as_posix(),
        "--output-dir", out_conus.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
    ]
    rc, _, err = _run_cli(conus_args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"
    assert "MUKEY window:" in err
    assert "(100.0%)" in err

    with rasterio.open(next(out_subset.glob("*.tif"))) as dataset:
        subset_grid = dataset.read(1)
    with rasterio.open(next(out_conus.glob("*.tif"))) as dataset:
        conus_grid = dataset.read(1)

    assert conus_grid.shape == subset_grid.shape
    subset_interior = subset_grid[3:-3, 3:-3]
    conus_interior = conus_grid[3:-3, 3:-3]
    np.testing.assert_allclose(conus_interior, subset_interior, rtol=0, atol=1e-4)


def test_awc_mukey_raster_not_overlapping_template_errors(
    tmp_out: Path, data_dir: Path, example_dir: Path, tmp_path: Path
):
    """A MUKEY raster that does not cover the grid template fails with a clear message."""
    from rasterio.transform import from_origin

    far_away_raster = tmp_path / "far_away_mukey.tif"
    with rasterio.open(
        far_away_raster, "w", driver="GTiff", height=5, width=5, count=1, dtype="uint32",
        crs="EPSG:5070", transform=from_origin(0.0, 0.0, 30.0, 30.0), nodata=0,
    ) as dataset:
        dataset.write(np.ones((5, 5), dtype="uint32"), 1)

    args = [
        "--input", far_away_raster.as_posix(),
        "--gpkg", (data_dir / "gnatsgo__south_manitou.gpkg").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
    ]
    rc, _, err = _run_cli(args)

    assert rc != 0
    assert "does not overlap" in err

