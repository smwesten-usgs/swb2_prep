# Project Status - 22 December 2026

Supersedes `status__22-may-2026.md` (now in `archived_design_docs/`). Dates come from the machine clock.

## Where things stand

All five processing tools work end to end on the South Manitou example, and the
full CONUS gNATSGO files can be used directly. **137 tests pass** (132 on 22 December, plus 5 for `crs_equal`) (Python 3.13,
mamba `py313` env, with `SWB2_PREP_GNATSGO_DIR` set; three tests skip without it).
See `DEVELOPMENT.md` for the interpreter path and the variable.

| Tool | Status | Notes |
|------|--------|-------|
| `swb2-prep-grid` | working | merges into an existing `project_options.toml`; false conflict on `template_tif` fixed |
| `swb2-prep-landuse` | working | `--exclude-codes` removes all cells with a code (see open question 1) |
| `swb2-prep-hsg` | working | nearest-neighbor `--fill-nodata`; null/unrecognized HSG is nodata unless `--hsg-default` |
| `swb2-prep-awc` | working | floor/ceiling skip nodata; fill after reprojection; `--awc-default`; logs distribution and truncation |
| `swb2-prep-d8` | working | 66 land cells still come out as nodata (open question 2) |
| `swb2-prep-gnatsgo` | working | subset of MUKEY raster window and `muaggatt` rows for the grid |
| `swb2-prep-check` | working (added 23 Dec) | compares landuse/HSG/AWC/D8 active cells; reports the 66 D8 gap cells; exit code 1 if cells are lost |
| `swb2-prep-control` | **stub** | exits with an error; needs templates from the SWB2 repo |

How close to the original goal: the preparation pipeline for one project area is
essentially done and the data handling is now explicit and logged. What stands
between this and a general tool is mostly (a) decisions about modeling rules,
(b) testing on other places and projects, (c) the control file, and (d) packaging
and documentation housekeeping.

## Done since the last status memo

* No silent defaults: HSG null/unrecognized no longer becomes A; AWC null no longer becomes 0.0.
* Every output CLI logs nodata counts per stage; AWC logs its value distribution and the effect of the floor/ceiling; a 70-dash separator starts each run.
* AWC floor no longer converts nodata to valid values.
* `common/gnatsgo.py` and `swb2-prep-gnatsgo`; HSG/AWC read only a window of `--input`.
* Example data moved to the October 2026 gNATSGO release; stale expected AWC/HSG grids and the old data-prep scripts removed.
* README rewritten (all tools, nodata rules, data sources, how to use a local gNATSGO copy).

## Open questions (modeling decisions that need you)

1. **Landuse and open water. Implemented 23 December (`--water-code`, edge rule); the example now keeps the inland lake.** Original problem: `--exclude-codes 111` sets *every* water cell to nodata, including inland water (a 304-cell body on the island). Wanted: keep inland water as an active class and make Lake Michigan negative. Options: water bodies larger than N cells or touching the grid edge become negative; a polygon/mask file; a fixed negative code (e.g. -111) so masked cells are recognizable.
2. **D8 gaps. Fixed 23 December by conditioning the DEM (fill pits and depressions, then resolve flats); `swb2-prep-check` confirms. Original text:** 66 land cells have no D8 direction, so SWB2 would deactivate them even though landuse is valid. Cause not investigated (pits/flats pysheds could not resolve, or DEM nodata). Needs a fill or at least a warning.
3. **AWC floor value.** `--awc-floor 0.6` in the example is a placeholder, not a sourced number (SWB2 only needs storage > 0; Thornthwaite and Mather give 1.2 in/ft for fine sand; gNATSGO values for the sandy soils here are about 0.3 to 0.7). Review the logged distribution and decide.
4. **Null-AWC map units** (dune land, beaches, bluffs, water): neighbor fill (current example) or one `--awc-default` value. Likewise `--hsg-default` for null-HSG units.
5. **Dual HSG classes** (A/D=5, B/D=6, C/D=7): passed through as their own codes. SWB2 treats them as D unless drained, so the user's lookup tables need columns for them. An option such as `--dual-hsg-as-d` was considered, not built.

## Next steps, in suggested order

1. **Push** the commit made on 23 December (see `startup_here_12-23-2026.md`).
2. **Decide open questions 1 and 2**, then implement: the landuse water rule (with tests and README text), and the D8 gap investigation. These two change what SWB2 treats as active cells.
3. **Packaging**: done on 23 December (dependencies added, `requires-python >= 3.11`). Reinstall with `pip install -e .` so the `swb2-prep-gnatsgo` command exists (`python -m ...` works now).
4. **Spec and requirements.** `.kiro/` is now git-ignored, so `.kiro/specs/swb2-prep-package/` (requirements, design) will never be committed. Decide whether to move the spec into `design/` and update it: no separate grid-definition file (`--project-options` replaced `--grid-def`), a `--crs` option for `--bbox` mode, fallback to `./project_options.toml`, the new gNATSGO tool, the nodata rules.
5. **`swb2-prep-control`.** Bring the SWB2 control-file templates; implementation is mostly string templating with grid dimensions and file names (requirement 7). Consider an `[inputs]` section in `project_options.toml` that names the processed grids, which the control tool could read.
6. **Test on other places.** A second project area, a different CRS and resolution, a geographic-CRS input, a larger AOI (memory), and the regional MUKEY rasters (Alaska EPSG:3338, Hawaii EPSG:4326 in degrees, Puerto Rico EPSG:32161), which are untested. This is the real test of "general tool".
7b. **HydroSHEDS licensing (23 December).** The version 1 DEM that was bundled in `data/` allows non-commercial use only and forbids redistribution; it was removed from the working tree and the example now uses a 3DEP DEM. Done 23 December: the history was rewritten with `git filter-repo` to remove `data/hydrosheds_dem__south_manitou.tif` (+ `.aux.xml`) and `data/expected_results/d8_flow_direction__south_manitou.tif` (+ `.aux.xml`) from every commit, and force-pushed (`main` went from `8868a89` to `ad63965`; the tip's files are unchanged). Still open: GitHub may show the old commits by hash for a while, and support can purge cached views; a mirror backup of the old history exists outside the repository and still contains the files, so delete it when it is no longer needed. HydroSHEDS version 2 (CC BY 4.0) is being downloaded as a possible fine D8 source: it provides flow direction, not a DEM, so the workflow would be flow direction to grid (resampling by outlet tracing) instead of DEM, conditioning, flow direction.
7a. **Coarse grids (statewide, 250 m to 1 km).** See `coarse_d8_upscaling_experiment__23-dec-2026.md`: tracing the dominant outlet of each block preserves the fine flow network; the mode of D8 codes makes loops; D8 on a block-averaged DEM loses the streams. Not yet built.
7. **Input data for CDL and DEM.** gNATSGO will not be downloaded by script (decision). DEM: `swb2-prep-dem` (23 December) downloads 3DEP through `py3dep`. CDL acquisition is still undecided. Open: with the 10 m 3DEP DEM, 14 land cells on the shoreline still have no D8 direction after depression filling (probably beach cells at lake level); decide whether to route them into the adjacent water or leave them for `swb2-prep-check` to report.
8. **Quality work**: Hypothesis property tests (12 properties in the design doc, none implemented), CI with ruff/mypy, an audit of type hints and Google-style docstrings against `expectations_for_code_generation.md`, and the USGS-style plotting module (README images are still hand-made).

## Small known issues

* `setup_logging()` adds duplicate handlers if called twice in one process.
* The D8 tests do not pass `--no-log`, so they can append to `examples/south_manitou/swb2_prep.log`.
* HSG/AWC read `muaggatt` three times per run (lookup, unmapped list, coverage); about 1.4 s each on the CONUS file. Read it once if it ever matters.
* `[paths].input_dir` and `output_dir` in `project_options.toml` are recorded but not used by any tool.
* `examples/south_manitou/project_options.toml` is tracked but regenerated by every run, so it shows as modified (it holds absolute paths).
* About 777 AWC cells differ between the February 2025 and October 2026 gNATSGO releases; which map units changed has not been looked at.

## Environment reminder

Run tests with the py313 interpreter, and set `SWB2_PREP_GNATSGO_DIR` to
`<gnatsgo-folder>` to include the tests that
compare the full CONUS files with the subset in `data/`.
