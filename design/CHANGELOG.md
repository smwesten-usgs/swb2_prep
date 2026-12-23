# Changelog

## 2026-12-23 - Inactive open water, typing and ruff cleanup, stricter crs_equal

### Added
- `swb2-prep-dem` (`cli/acquire_dem.py`): downloads a USGS 3DEP DEM (`--resolution auto` by default: the coarsest of 10, 30 or 60 m that is not coarser than the grid cells; estimates the download size and stops above `--max-cells`, default 100 million cells) for the grid template extent plus a margin, requested in EPSG:5070, written as GeoTIFF with a `.provenance.json` file (bounds, resolution, margin, `py3dep` version, date). Needs the optional `py3dep` package (`swb2-prep[dem]`), imported only when a download runs. Will not overwrite an existing DEM without `--overwrite`. Based on the DEM acquisition script of the synthetic_swmm project (CC0); the second reprojection in that script was dropped because `py3dep` already returns EPSG:5070.
- `common/dem.py`: `expanded_bounds_in_request_crs()`, `fetch_3dep_dem()`, `build_provenance_record()`. Tests in `tests/test_dem.py` and `tests/test_acquire_dem.py` (the download test runs only when `SWB2_PREP_RUN_NETWORK_TESTS=1`). Example `examples/south_manitou/download_dem_cli.cmd`.
- `swb2-prep-d8`: `--dem-resampling average` for DEMs finer than the grid.
- `swb2-prep-check` (`cli/check_active_cells.py`): reads the land use, HSG, AWC and D8 grids and reports, per grid, the cells it makes inactive in SWB2 and the cells the land use keeps that another grid removes. Writes a check GeoTIFF (0 active, 1 inactive by land use, 2+ lost beyond land use as summed flags HSG=2, AWC=4, D8=8). Exit code 0/1/2 (agree / cells lost / input error); `--report-only` and `--no-mask`. Warns about nodata values SWB2 would not treat as inactive.
- `common/active_cells.py`: `inactive_cells()`, `summarize_active_cells()`, `build_check_codes()`. Tests in `tests/test_active_cells.py` and `tests/test_check_active_cells.py`. Example `examples/south_manitou/check_active_cells_cli.cmd`.
- `swb2-prep-landuse`: `--water-code`, `--inactive-water {edge,all,none}`, `--inactive-water-min-cells` and `--inactive-water-code`. Connected bodies of water cells are found (8-connectivity). With the default `edge` rule, bodies that touch the grid edge become a negative code (default minus the water code, e.g. `-111`, which SWB2 treats as inactive) and interior bodies keep the water code. The log lists each body (size, edge contact, decision) and the number of cells SWB2 will treat as inactive (negative land use).
- `common/water.py`: `classify_water_bodies()`, `inactive_water_mask()`, `WaterBody`. Tests in `tests/test_water.py` and `tests/test_prep_landuse_input.py`.
- `tests/test_utils.py`: tests for `crs_equal`.
- `[tool.ruff.lint]` in `pyproject.toml`: `PYI041` ignored on purpose (`int | float` hints are kept explicit).

### Changed
- `swb2-prep-d8`: the DEM is now conditioned with pysheds `fill_pits`, `fill_depressions` and `resolve_flats` (before, only `resolve_flats`). On South Manitou this removes the 66 land cells that had no D8 direction; 171 cells are raised (mean 1 m, maximum 2 m) and about 1% of land cells change direction. Agreement with the TauDEM/QGIS reference moves from 88.8% to 88.0% (the reference has the same 64 gap cells as the old output, which used to count as agreement). New option `--no-fill-depressions` restores the old behavior, including closed basins. The log reports the cells raised. Tests added for the option and for `summarize_elevation_raise()`.
- `swb2-prep-landuse` and `swb2-prep-hsg`: `--resampling` accepts only `nearest` (default) or `mode` (most common class). `bilinear` and `cubic` are removed because they create class codes that do not exist. The allowed methods are defined once in `common/grids.py` (`CATEGORICAL_RESAMPLING_METHODS`).
- `swb2-prep-d8`: `--resampling` is renamed `--dem-resampling` (the old name is gone). It applies to the DEM elevations only; the D8 direction codes are computed afterwards and never resampled.
- `crs_equal()` raises `ValueError` for an unparseable CRS (naming the argument and value) instead of returning False.
- Typing uses the modern syntax everywhere: `X | None`, built-in `list`/`dict`/`tuple`, `collections.abc`. Unused imports, import order, encoding lines and unused unpacked test variables were cleaned up; `ruff check` is clean.
- `pyproject.toml`: added the missing dependencies (`pandas`, `pyarrow`, `pyogrio`, `xarray`, `rioxarray`, `pysheds`, `toml`) and set `requires-python >= 3.11` (the code imports `tomllib`; the `tomli` fallback was removed).
- The example script `process_landuse_cli.cmd` uses `--water-code 111` instead of `--exclude-codes 111`.
- Git history was rewritten to remove local paths and personal links; commit hashes changed.

### Removed
- `data/hydrosheds_dem__south_manitou.tif` and `data/expected_results/d8_flow_direction__south_manitou.tif` (+ `.aux.xml`). The DEM is a subset of HydroSHEDS version 1, whose terms allow non-commercial use only and forbid redistribution without written permission from the authors; the reference grid was computed from it. The example now uses a 30 m USGS 3DEP DEM (`data/south_manitou__dem_3dep__30m.tif` with its provenance file), fetched with `swb2-prep-dem`. The test that compared the D8 grid with the TauDEM reference is replaced by a test that flow paths have no loops. README has a new section, Third-party data and attribution. The files were also removed from all earlier commits by rewriting the git history (hashes changed; re-clone any older copy).

### Moved
- Out-of-date design documents to `design/archived_design_docs/`.
## 2026-12-22 - No silent defaults for soils, nodata logging, gNATSGO tools

Summary: soil grids no longer hide missing data behind default values; every
output CLI reports what it did to the data; the full CONUS gNATSGO files can be
used directly, and `swb2-prep-gnatsgo` writes a small subset for a project.

### Added
- `swb2-prep-gnatsgo` (`cli/subset_gnatsgo.py`): reads the part of a MUKEY raster that covers the grid template and the matching `muaggatt` rows from a gNATSGO GeoPackage; writes `mukey__<prefix>.tif` and `gnatsgo__<prefix>.gpkg` (MUKEY in an ordinary `mukey` column). Same options as the other CLIs; logs the window, MUKEY coverage and files written. Replaces the Windows batch/GDAL command-line workflow.
- `common/gnatsgo.py`: `read_mukey_window()`, `read_mukey_window_for_template()`, `mukey_window_to_dataarray()`, `unique_mukeys()`, `read_muaggatt()` (MUKEY from a `mukey` column, else the feature ID), `check_mukey_coverage()`, `report_mukey_coverage()`, `write_muaggatt_subset()`.
- `swb2-prep-hsg`: `--fill-nodata` (nearest valid cell, after reprojection), `--fill-max-search-dist` (default 250), `--hsg-default`.
- `swb2-prep-awc`: `--awc-default`; logs the AWC distribution and, for each `--awc-floor`/`--awc-ceiling`, how many valid cells change with the mean and max change.
- `common/ops.py`: `fill_nodata_nearest()` for categorical grids. `scipy` added to dependencies.
- `common/log.py`: `log_nodata_summary()`, `count_nodata_cells()` (NaN counts as nodata), `log_value_distribution()`, and a 70-character `-` separator line at the start of each CLI run (console and `swb2_prep.log`).
- Landuse, HSG, AWC and D8 log nodata counts at each stage; landuse also logs cells set to nodata per `--exclude-codes` code and warns when a code is absent.
- README: tool table, steps for all five tools, how SWB2 uses nodata values, data sources, and how to obtain and point the tools at a local copy of gNATSGO. `.gitattributes` (LF in the repository, CRLF for `.cmd`/`.bat`).
- Tests: `test_gnatsgo.py`, `test_soil.py`, `test_log.py`, `test_subset_gnatsgo.py`, shared `tests/conftest.py`, and logging/fill/default tests for each CLI.

### Changed
- `soil.py`: removed the silent defaults. A null or unrecognized HSG value is no longer assigned A (code 1) and a null AWC is no longer set to 0.0; both become nodata unless `--hsg-default`/`--awc-default` is given. HSG strings are stripped and upper-cased before matching. The lookup functions accept an optional `mukeys` filter and read `muaggatt` through `read_muaggatt()`.
- `swb2-prep-hsg` and `swb2-prep-awc` read only the part of `--input` that covers the grid template, so the full CONUS MUKEY raster and GeoPackage work directly. They log the window, how many MUKEYs were found in `muaggatt`, and a warning for any that are missing; a raster that does not overlap the template fails with a clear message.
- `swb2-prep-awc`: `--awc-floor` and `--awc-ceiling` adjust only valid cells (before, a nodata value below the floor was raised to the floor, which silently removed every nodata cell). `--fill-nodata` now fills after reprojection, as HSG does, so cells outside the source extent are filled; it still interpolates (`rasterio.fill.fillnodata`).
- Example data (`data/mukey__south_manitou.tif`, `data/gnatsgo__south_manitou.gpkg`) are subsets of the October 2026 gNATSGO release (`gNATSGO_10_01_2026`). The HSG grid is unchanged; about 1.5% of AWC cells differ from the February 2025 release.
- Tests that use the full CONUS files find them through the `SWB2_PREP_GNATSGO_DIR` environment variable (fallback `data/`); see `DEVELOPMENT.md`. `.kiro/` and the large raw gNATSGO/muraster files are git-ignored.

### Fixed
- `swb2-prep-grid`: re-running against a `project_options.toml` with a relative `template_tif` raised a false [grid] conflict; `template_tif` is a location, not part of the grid definition, and is no longer compared. The template GeoTIFF is now written after the conflict check (a failed check used to overwrite it).
- `swb2-prep-gnatsgo`: releases file handles before exit, which removes an `Error in sys.excepthook` message at shutdown.
- `process_awc_cli.cmd`: `::@echo off` (a comment) is now `@echo off`.

### Removed
- `data/data_prep_scripts` (batch file, windowed extract scripts, diagnostics), superseded by `swb2-prep-gnatsgo` and the HSG/AWC CLIs.
- `data/expected_results/awc__south_manitou.tif` and `hsg__south_manitou.tif`: an older grid (221 x 224 cells) from the retired scripts, unused by tests. The D8 expected grid stays (independent TauDEM/QGIS reference used by a test).
- Untracked leftovers in `data/`: the clipped DEM files, the old February 2025 CONUS files (copies remain on the D drive), and `.aux.xml` sidecars.

## 2026-06-18 — swb2-prep-grid: merge semantics and --input-dir

### Changed
- `swb2_prep/cli/define_swb_grid.py` — Replaced create-only behavior
  (`FileExistsError` if `project_options.toml` exists) with merge semantics:
  - If the TOML file already exists, load it and merge new content into it.
  - Sections not owned by `define_swb_grid` (e.g., `[landuse]`) are preserved.
  - If an existing `[grid]` section contains values that conflict with the
    current run's computed grid, raise `ValueError` listing the conflicts.
  - If existing `[grid]` values match the new values, merge proceeds without
    error.
- All paths (`input_dir`, `output_dir`, `template_tif`) are now stored as
  absolute paths via `.resolve()`, making the TOML self-contained regardless
  of the working directory at invocation time.

### Added
- `--input-dir` CLI argument (default: `./data`). Allows the user to specify
  the data directory when invoking the script from a directory separate from
  the data location.
- `check_grid_conflicts()` helper function for comparing existing vs. new
  `[grid]` key-value pairs.
- `tests/test_define_swb_grid.py` — New tests:
  - `TestErrors::test_merge_preserves_existing_sections`
  - `TestErrors::test_merge_no_conflict_same_grid`
  - `TestErrors::test_merge_conflict_different_resolution`
  - `TestInputDir::test_paths_stored_as_absolute`
  - `TestInputDir::test_input_dir_value`

### Removed
- `test_file_already_exists` test (replaced by merge-related tests above).

### Verified
- All 18 tests in `test_define_swb_grid.py` pass on Python 3.12.12.

---

## 2026-05-22 — D8 flow direction refactoring

### Changed
- `swb2_prep/cli/prep_d8_flowdir.py` — Rewrote the processing order:
  - **Before:** Computed D8 on the raw DEM (coarse resolution, geographic CRS),
    then resampled the categorical direction codes to the template grid. This
    produced blocky output.
  - **After:** Reprojects/resamples the DEM to the template grid first (bilinear),
    then computes D8 at the target resolution. No post-resampling of D8 codes.
  - Default resampling changed from `nearest` to `bilinear` (appropriate for
    continuous elevation data).
  - Default dtype changed from `uint8` to `int16`; default nodata from `0` to
    `-9999` (matches SWB2 conventions).
  - Added cleanup step to remap pysheds internal artifact values (254, 255) to
    nodata.
  - `resolve_flats` is on by default (needed because bilinear resampling
    introduces flat areas that pysheds cannot route). Opt out with
    `--no-resolve-flats`.
- `examples/south_manitou/process_d8_flowdir_cli.cmd` — Updated to reflect new
  defaults (int16, -9999, bilinear).

### Added
- `tests/test_prep_d8_flowdir.py` — 9 tests covering:
  - End-to-end pipeline (default options, prefix, cubic resampling)
  - Output value validation (only valid D8 codes + nodata, no artifacts)
  - Pixel alignment to template (shape, transform, CRS)
  - Threshold-based comparison with expected result (≥85% agreement)
  - Error cases (missing project_options, missing input DEM)

---

## 2026-05-22 — Code cleanup pass

### Removed
- `swb2_prep/common/legacy.py` — empty module, never imported.
- `swb2_prep/common/cli_args.py` — composable argparse helpers that were never
  wired into any CLI. Can be re-created when needed.
- `create_polygon_from_bbox()` from both `ops.py` and `grids.py` — duplicate
  implementations with no production callers. All existing code (CLIs, griddef)
  already calls `shapely.geometry.box` directly.

### Changed
- `swb2_prep/cli/make_swb_control_file.py` — replaced empty file with a minimal
  stub that prints "not implemented yet" and exits with code 1. Entry point in
  `pyproject.toml` remains valid.
- `swb2_prep/common/io.py` — removed unused `import os`; removed phantom names
  (`read_raster`, `write_geotiff`) from `__all__`; removed unused `Tuple` and
  `Dict` from typing imports.
- `swb2_prep/common/grids.py` — replaced `Tuple` (from `typing`) with built-in
  `tuple` in return annotations and docstrings; removed unused `box` import from
  shapely.
- `swb2_prep/common/ops.py` — removed unused `box` and `CRS as _CRS` imports
  after deleting `create_polygon_from_bbox`.
- `tests/test_io.py` — rewired `test_create_polygon_from_bbox` to use
  `shapely.geometry.box` + `gpd.GeoDataFrame` directly instead of importing the
  deleted helper.

### Verified
- All 53 tests pass on Python 3.13.12 (mamba `py313` environment).
