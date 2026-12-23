# SPDX-License-Identifier: CC0-1.0
"""
Tests for the swb2_prep/cli/prep_landuse_input.py tool.

Validates end-to-end landuse preprocessing using the template-driven workflow:
- CLI requires 'project_options.toml' with a [grid] section containing template_tif.
- CLI accepts: --input, --output-dir, --project-options
- Outputs: GeoTIFF + ArcASCII
- Raster sanity checks (shape, dtype, CRS, alignment to template)

Directory expectation:
  <project_root>/
    data/                     <-- contains aoi.shp and cdl__south_manitou.tif
    examples/south_manitou/   <-- contains project_options.toml and output/swb_grid_template.tif
    swb2_prep/
    tests/
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

rasterio = pytest.importorskip("rasterio")
geopandas = pytest.importorskip("geopandas")
shapely = pytest.importorskip("shapely")


# ---------- Fixtures ----------

@pytest.fixture(scope="session")
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def data_dir(project_root: Path) -> Path:
    candidate = project_root / "data"
    aoi = candidate / "aoi.shp"
    cdl = candidate / "cdl__south_manitou.tif"
    if not aoi.exists() or not cdl.exists():
        pytest.skip(f"Missing test inputs in {candidate}")
    return candidate


@pytest.fixture(scope="session")
def example_dir(project_root: Path) -> Path:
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
    p = tmp_path / "out"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------- Helpers ----------

def _run_cli(args: Iterable[str], cwd: Path | None = None) -> tuple[int, str, str]:
    cmd = [sys.executable, "-m", "swb2_prep.cli.prep_landuse_input", "--no-log", *list(args)]
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True,
                          cwd=str(cwd) if cwd else None)
    return proc.returncode, proc.stdout, proc.stderr


# ---------- Tests ----------

def test_landuse_pipeline_template_driven(tmp_out: Path, data_dir: Path, example_dir: Path):
    """End-to-end landuse preprocessing using the template-driven workflow.

    Validates:
      - CLI completes successfully
      - Outputs exist: GeoTIFF + ArcASCII
      - Output matches template dimensions, CRS, and transform
      - Integer dtype (categorical landuse)
    """
    args = [
        "--input", (data_dir / "cdl__south_manitou.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
        "--prefix", "test",
    ]

    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    # Find outputs
    tif_list = list(tmp_out.glob("*.tif"))
    asc_list = list(tmp_out.glob("*.asc"))
    assert len(tif_list) == 1, f"Expected 1 GeoTIFF, found {len(tif_list)}"
    assert len(asc_list) == 1, f"Expected 1 ArcASCII, found {len(asc_list)}"

    # Verify GeoTIFF matches template
    template_path = example_dir / "output" / "swb_grid_template.tif"
    with rasterio.open(template_path) as tmpl, rasterio.open(tif_list[0]) as out_ds:
        assert out_ds.width == tmpl.width, "Width mismatch with template"
        assert out_ds.height == tmpl.height, "Height mismatch with template"
        assert out_ds.crs == tmpl.crs, "CRS mismatch with template"
        assert out_ds.transform == tmpl.transform, "Transform mismatch with template"
        assert out_ds.dtypes[0].startswith(("int", "uint")), f"Expected integer dtype, got {out_ds.dtypes[0]}"

    # ArcASCII header sanity
    with asc_list[0].open("r", encoding="utf-8") as f:
        header = "".join(f.readline() for _ in range(6)).lower()
    assert "ncols" in header and "nrows" in header and "cellsize" in header


def test_missing_project_options_errors(tmp_out: Path, data_dir: Path, tmp_path: Path):
    """CLI errors when project_options.toml does not exist."""
    fake_toml = tmp_path / "nonexistent.toml"
    args = [
        "--input", (data_dir / "cdl__south_manitou.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", fake_toml.as_posix(),
    ]

    rc, _out, _err = _run_cli(args)
    assert rc != 0, "CLI should fail when project_options.toml is missing"


def test_missing_input_raster_errors(tmp_out: Path, example_dir: Path, tmp_path: Path):
    """CLI errors when input raster does not exist."""
    args = [
        "--input", (tmp_path / "nonexistent.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
    ]

    rc, _out, _err = _run_cli(args)
    assert rc != 0, "CLI should fail when input raster is missing"


def test_landuse_logs_nodata_summaries_and_excluded_codes(tmp_out: Path, data_dir: Path, example_dir: Path):
    """The log reports nodata counts and the cells set to nodata by --exclude-codes."""
    args = [
        "--input", (data_dir / "cdl__south_manitou.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
        "--exclude-codes", "111", "999",
    ]

    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    assert "Landuse after reprojection to template" in err
    assert "Excluded landuse code 111:" in err
    assert "code 999 not found" in err
    assert "Landuse final output" in err


# ---------- Inactive-water tests ----------

# Cell counts for the South Manitou example (CDL open water code 111): Lake Michigan
# is one body that touches the grid edge; the inland lake is a separate 304-cell body.
LAKE_MICHIGAN_CELL_COUNT = 27115
INLAND_LAKE_CELL_COUNT = 304
OPEN_WATER_CODE = 111


def _water_args(data_dir: Path, example_dir: Path, tmp_out: Path, *extra: str) -> list[str]:
    return [
        "--input", (data_dir / "cdl__south_manitou.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
        "--water-code", str(OPEN_WATER_CODE),
        *extra,
    ]


def _read_output_values(tmp_out: Path):
    tif_path = next(tmp_out.glob("*.tif"))
    with rasterio.open(tif_path) as dataset:
        return dataset.read(1)


def test_edge_rule_deactivates_lake_michigan_and_keeps_inland_lake(
    tmp_out: Path, data_dir: Path, example_dir: Path
):
    """Edge rule: the body touching the grid edge becomes -111, the inland lake stays 111."""
    rc, _out, err = _run_cli(_water_args(data_dir, example_dir, tmp_out))
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    values = _read_output_values(tmp_out)
    assert int((values == -OPEN_WATER_CODE).sum()) == LAKE_MICHIGAN_CELL_COUNT
    assert int((values == OPEN_WATER_CODE).sum()) == INLAND_LAKE_CELL_COUNT
    assert "touches grid edge: yes -> inactive" in err
    assert "touches grid edge: no -> active" in err
    assert "Landuse cells SWB2 will treat as inactive (negative value): 27115" in err


def test_size_limit_also_deactivates_the_inland_lake(
    tmp_out: Path, data_dir: Path, example_dir: Path
):
    """A size limit at or below the inland lake size deactivates it too."""
    args = _water_args(data_dir, example_dir, tmp_out, "--inactive-water-min-cells", "300")
    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    values = _read_output_values(tmp_out)
    assert int((values == OPEN_WATER_CODE).sum()) == 0
    assert int((values == -OPEN_WATER_CODE).sum()) == LAKE_MICHIGAN_CELL_COUNT + INLAND_LAKE_CELL_COUNT


def test_rule_none_keeps_all_water_active(tmp_out: Path, data_dir: Path, example_dir: Path):
    args = _water_args(data_dir, example_dir, tmp_out, "--inactive-water", "none")
    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    values = _read_output_values(tmp_out)
    assert int((values == OPEN_WATER_CODE).sum()) == LAKE_MICHIGAN_CELL_COUNT + INLAND_LAKE_CELL_COUNT
    assert int((values < 0).sum()) == 0


def test_custom_inactive_water_code(tmp_out: Path, data_dir: Path, example_dir: Path):
    args = _water_args(data_dir, example_dir, tmp_out, "--inactive-water-code", "-7")
    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    values = _read_output_values(tmp_out)
    assert int((values == -7).sum()) == LAKE_MICHIGAN_CELL_COUNT


def test_non_negative_inactive_water_code_is_rejected(
    tmp_out: Path, data_dir: Path, example_dir: Path
):
    args = _water_args(data_dir, example_dir, tmp_out, "--inactive-water-code", "5")
    rc, _out, err = _run_cli(args)
    assert rc != 0
    assert "must be negative" in err


def test_water_options_without_water_code_are_rejected(
    tmp_out: Path, data_dir: Path, example_dir: Path
):
    args = [
        "--input", (data_dir / "cdl__south_manitou.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
        "--inactive-water-min-cells", "10",
    ]
    rc, _out, err = _run_cli(args)
    assert rc != 0
    assert "need --water-code" in err


def test_absent_water_code_logs_a_warning(tmp_out: Path, data_dir: Path, example_dir: Path):
    args = _water_args(data_dir, example_dir, tmp_out)
    args[args.index("--water-code") + 1] = "999"
    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"
    assert "code 999 not found" in err


def test_mode_resampling_creates_no_new_landuse_classes(
    tmp_out: Path, data_dir: Path, example_dir: Path
):
    """--resampling mode runs and every output value already exists in the source grid."""
    args = [
        "--input", (data_dir / "cdl__south_manitou.tif").as_posix(),
        "--output-dir", tmp_out.as_posix(),
        "--project-options", (example_dir / "project_options.toml").as_posix(),
        "--resampling", "mode",
    ]
    rc, _out, err = _run_cli(args)
    assert rc == 0, f"CLI failed (rc={rc}). stderr:\n{err}"

    with rasterio.open(data_dir / "cdl__south_manitou.tif") as source:
        source_classes = {int(value) for value in set(source.read(1).ravel().tolist())}
    output_values = {int(value) for value in set(_read_output_values(tmp_out).ravel().tolist())}
    assert output_values <= source_classes | {-1}