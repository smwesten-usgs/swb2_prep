# Changelog

## Unreleased -- README: using your own copy of gNATSGO

### Added
- README section on obtaining gNATSGO, which files to use (GeoPackage and the regional MUKEY raster), and how to point the tools at them.

## Unreleased -- move example data to the October 2026 gNATSGO release

### Changed
- `data/mukey__south_manitou.tif` and `data/gnatsgo__south_manitou.gpkg` are now subsets of the October 2026 release (`gNATSGO_10_01_2026`), made with `swb2-prep-gnatsgo`. The HSG grid is unchanged; about 1.5% of AWC cells differ from the February 2025 release.
- Tests that use the full CONUS files find them through the `SWB2_PREP_GNATSGO_DIR` environment variable (falling back to `data/`) via a shared `conus_files` fixture in `tests/conftest.py`; see `DEVELOPMENT.md`.
- README and `subset_gnatsgo_cli.cmd` describe the October 2026 release; the subset is written to `data/`.

### Removed
- `data/expected_results/awc__south_manitou.tif` and `hsg__south_manitou.tif`: they were on an older, different grid (221 x 224 cells) made by the retired windowed extraction scripts, and no test used them. `d8_flow_direction__south_manitou.tif` stays (independent TauDEM/QGIS reference used by a test).

## Unreleased -- swb2-prep-gnatsgo

### Added
- `swb2-prep-gnatsgo` (`swb2_prep/cli/subset_gnatsgo.py`): reads the part of a MUKEY raster that covers the grid template and the matching `muaggatt` rows from a gNATSGO GeoPackage, and writes `mukey__<prefix>.tif` and `gnatsgo__<prefix>.gpkg`. Same options as the other CLIs (`--project-options`, `--output-dir`, `--prefix`, `--compress`, `--no-log`); logs the window, MUKEY coverage and files written. Replaces the Windows batch/GDAL command-line workflow.
- `write_muaggatt_subset()` in `common/gnatsgo.py`: writes the table with the MUKEY in an ordinary `mukey` column (no `FID=MUKEY`).
- `examples/south_manitou/subset_gnatsgo_cli.cmd`, README section, `tests/test_subset_gnatsgo.py`.

## Unreleased -- HSG/AWC read a window of the MUKEY raster

### Changed
- `swb2-prep-hsg` and `swb2-prep-awc` read only the part of `--input` that covers the grid template (via `read_mukey_window_for_template()`), so the full CONUS MUKEY raster and GeoPackage can be used directly. The soil lookups are limited to the MUKEYs in the window.
- Both log the MUKEY window size, the number of distinct MUKEYs, how many were found in `muaggatt`, and a warning listing any that are missing.
- `--input` now raises a clear error when the raster does not overlap the template.

### Added
- `mukey_window_to_dataarray()` and `report_mukey_coverage()` in `common/gnatsgo.py`.
- Tests: CONUS-direct output matches subset-file output (skipped when the CONUS files are absent); non-overlapping raster errors.

## Unreleased -- gNATSGO helpers (common/gnatsgo.py)

### Added
- `swb2_prep/common/gnatsgo.py`: `read_mukey_window()` (reads only the part of a MUKEY raster that covers a bounding box, converting the bounds to the raster CRS, padding and clipping to the raster), `unique_mukeys()`, `read_muaggatt()` and `check_mukey_coverage()` (raises if no raster MUKEY is in the table).
- `read_muaggatt()` takes the MUKEY from a `mukey` attribute column when present (CONUS gNATSGO layout) and from the feature ID otherwise (subset layout).
- `tests/test_gnatsgo.py` and a shared `tests/conftest.py` factory for small muaggatt GeoPackages.

### Changed
- `soil.py` reads `muaggatt` through `read_muaggatt()`. The lookup and unmapped-unit functions accept an optional `mukeys` filter.

## Unreleased -- run separator in logs

### Added
- `setup_logging()` writes a 70-character `-` line (`RUN_SEPARATOR`) at the start of each CLI run, to the console and `swb2_prep.log`.

## Unreleased -- swb2-prep-awc: distribution and truncation logging

### Added
- `log_value_distribution()` in `common/log.py`: min, percentiles, max and mean of valid cells.
- `swb2-prep-awc` logs the AWC distribution before any floor/ceiling, and for each limit: cells changed (count and percent of valid cells) with mean and max change.
- Example `process_awc_cli.cmd` documents the floor rationale and `--awc-default`.

## Unreleased -- swb2-prep-awc: null AWC is no longer silently 0.0

### Changed
- `soil.py`: `read_awc_lookup()` no longer fills null AWC with 0.0. Map units with a null AWC are left out of the lookup, so they become nodata (and are filled with `--fill-nodata`). New optional `default_value` argument; new `list_unmapped_awc_units()`.
- `swb2-prep-awc`: new `--awc-default` option (counterpart of `--hsg-default`); logs a warning per affected map unit with its cell count.
- Tests: AWC cases added to `tests/test_soil.py`; two CLI tests.

## Unreleased -- swb2-prep-awc: floor/ceiling skip nodata; fill after reprojection

### Changed
- `--awc-floor` and `--awc-ceiling` now adjust only valid cells. Before, a nodata value below the floor (-1) was raised to the floor, which silently removed every nodata cell.
- `--fill-nodata` now fills after reprojection (as `swb2-prep-hsg` does), so cells outside the source extent are filled too. It still uses `rasterio.fill.fillnodata` (interpolation), which suits continuous AWC. The source-resolution fill was removed.
- Log: removed the 'nodata cells replaced by floor' warning (can no longer happen).
- Tests: floor/ceiling leave nodata alone; fill plus floor leaves no nodata cells.
## Unreleased -- swb2-prep-grid: false conflict on template_tif

### Fixed
- `define_swb_grid.py`: re-running against a `project_options.toml` written before the absolute-path change (relative `template_tif`) raised a false [grid] conflict. `template_tif` is a location, not part of the grid definition, so it is no longer compared; the merge replaces it.
- The template GeoTIFF is now written after the conflict check. Before, a run that failed the check had already overwritten the template.
- Tests: `test_merge_relative_template_path_is_not_a_conflict`, `test_conflict_does_not_overwrite_existing_template`.

## Unreleased -- swb2-prep-hsg: --fill-nodata

### Added
- `fill_nodata_nearest()` in `swb2_prep/common/ops.py`: nearest-valid-cell fill for categorical grids, with optional max search distance.
- `--fill-nodata` and `--fill-max-search-dist` (default 250) options for `swb2-prep-hsg`, same names as `swb2-prep-awc`. HSG fills after reprojection (AWC fills before) so cells outside the source extent are also filled.
- `scipy` added to dependencies.
- Tests in `tests/test_ops.py` and `tests/test_prep_hsg_input.py`.

### Changed
- `soil.py`: removed `_HSG_DEFAULT = 1`. Map units with a null or unrecognized HSG value are no longer silently assigned A; they become nodata (and are filled when `--fill-nodata` is used). HSG strings are stripped and upper-cased before matching.
- `read_hsg_lookup()` takes an optional `default_code`; new `list_unmapped_hsg_units()`.
- `swb2-prep-hsg`: new `--hsg-default` option; logs a warning per affected map unit with its cell count, and logs nodata counts after reclassification, reprojection and fill.
- `common/log.py`: new `log_nodata_summary()` helper.
- New `tests/test_soil.py`.

### Logging added to the other output CLIs
- `common/log.py`: `count_nodata_cells()` (NaN counts as nodata); `log_nodata_summary()` now uses it.
- `swb2-prep-landuse`: nodata count after reprojection and in the final grid; cells set to nodata per `--exclude-codes` code; warning when a code is not found.
- `swb2-prep-awc`: nodata counts after reclassification, fill, reprojection and in the final grid; cells filled; cells raised by `--awc-floor` and lowered by `--awc-ceiling`; warning when nodata cells are replaced by the floor value (a nodata value below the floor is raised to the floor).
- `swb2-prep-d8`: nodata count of the reprojected DEM and of the D8 result.
- Tests: `tests/test_log.py` and one logging test per CLI.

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
