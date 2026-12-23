# Project Status — 22 May 2026

## What's Working (all tests pass on py313)

| CLI Tool | Status | Tests |
|----------|--------|-------|
| `swb2-prep-grid` | ✅ Complete | 10 tests (polygon/bbox AOI, snapping, errors) |
| `swb2-prep-landuse` | ✅ Complete | 3 tests (pipeline, error cases) |
| `swb2-prep-hsg` | ✅ Complete | 10 tests (pipeline variants, values, alignment, errors) |
| `swb2-prep-awc` | ✅ Complete | 11 tests (pipeline variants, values, alignment, errors) |
| `swb2-prep-d8` | ✅ Complete | 9 tests (pipeline, values, alignment, expected comparison, errors) |
| `swb2-prep-control` | ❌ Stub only | None |

**Total: 62 tests, all passing** (Python 3.13.12, mamba `py313` env).

## Environment Note

Must use the py313 Python (not the base env) for tests:
```
<py313-python> -m pytest tests/ -v
```
The base miniforge env lacks `pyarrow`. See `DEVELOPMENT.md` at project root.

## Today's Changes (22 May 2026)

1. **Code cleanup** — removed dead modules (`legacy.py`, `cli_args.py`),
   duplicate `create_polygon_from_bbox`, unused imports, phantom `__all__`
   entries. See `design/CHANGELOG.md`.

2. **D8 flow direction rewrite** — DEM is now resampled to the template grid
   *before* computing flow direction (was backwards). Default resampling is
   bilinear; dtype is int16/-9999; `resolve_flats` is on by default (needed
   because resampling introduces flats). 89% agreement with TauDEM/QGIS
   expected result.

## What's Next (priority order)

1. **`swb2-prep-control`** — Generate a basic SWB2 control file from processed
   outputs. Templates exist in the SWB2 repo. Low complexity; mostly string
   formatting with grid dimensions and filenames.

2. **Plotting module** — USGS-style publication figures for each grid type.
   Stubs are outlined in `design/refactoring_memo__6-may-2026.md` §6. Requires
   `usgs_matplotlib_tweaks.py` (font fallback needed for non-USGS machines).

3. **`griddef_to_polygon_gdf` consolidation** — Minor; could call
   `shapely.geometry.box` directly like everything else now does.

4. **Property-based tests (Hypothesis)** — Design doc specifies 12 correctness
   properties. None are implemented yet. Good candidates: snap_extent,
   reclassify_mukey_to_hsg, ensure_dtype_and_nodata.

5. **CI / static analysis** — Add GitHub Actions with micromamba, mypy/pyright,
   ruff, black. Low priority but would catch regressions.

## Key Architecture Decisions (for context)

- **Template-driven alignment**: `define_swb_grid` writes a 1-band template
  GeoTIFF. All downstream CLIs use `reproject_match(template)` — one call
  handles CRS + extent + resolution.
- **No separate grid_definition.toml**: Grid info lives in `[grid]` section of
  `project_options.toml`.
- **Soil lookup via FID=MUKEY**: The subset GeoPackage uses `fid_as_index=True`
  so the GeoDataFrame index equals MUKEY. See
  `design/notes_on_preparation_and_subsetting_of_USDA_gNATSGO_geopackage.md`.
- **D8 resolve_flats default=True**: Bilinear resampling introduces flats;
  pysheds needs resolve_flats to assign valid directions to ~43% of cells.

## Files Modified This Session

- `swb2_prep/cli/prep_d8_flowdir.py` (rewritten)
- `swb2_prep/cli/make_swb_control_file.py` (stub added)
- `swb2_prep/common/ops.py` (removed dead function + imports)
- `swb2_prep/common/grids.py` (removed dead function, Tuple→tuple)
- `swb2_prep/common/io.py` (removed unused imports, cleaned __all__)
- `tests/test_io.py` (rewired to use shapely directly)
- `tests/test_prep_d8_flowdir.py` (new, 9 tests)
- `examples/south_manitou/process_d8_flowdir_cli.cmd` (updated args)
- `design/CHANGELOG.md` (new)
- `DEVELOPMENT.md` (new, env notes)
- Deleted: `swb2_prep/common/legacy.py`, `swb2_prep/common/cli_args.py`
