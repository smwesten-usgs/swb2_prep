# Startup here - 23 December 2026

Read in this order: this file, `expectations_for_code_generation.md`, then
`status__22-dec-2026.md` (the current status and the open questions).

## Update, later on 23 December 2026

Code quality pass with ruff; behavior is unchanged except where noted.

* Design docs reviewed against the code. Moved to `design/archived_design_docs/`
  (out of date or superseded): `status_memo__6-may-2026.md`,
  `refactoring_memo__6-may-2026.md`, `status__22-may-2026.md`, and
  `notes_on_preparation_and_subsetting_of_USDA_gNATSGO_geopackage.md`.
* Typing standardized on the modern syntax (`X | None`, built-in `list`/`dict`/`tuple`,
  `collections.abc`); rule added to `expectations_for_code_generation.md`.
* Ruff: unused imports, import order, encoding lines, `__all__` order and unused
  unpacked test variables fixed. `ruff check` is clean. `PYI041` is ignored in
  `pyproject.toml` on purpose (`int | float` hints are kept explicit).
* `crs_equal` now raises `ValueError` for an unparseable CRS (it used to return
  False); new tests in `tests/test_utils.py`.
* `pyproject.toml`: added the missing dependencies (`pandas`, `pyarrow`, `pyogrio`,
  `xarray`, `rioxarray`, `pysheds`, `toml`; the lower bounds are conservative
  guesses, not tested) and set `requires-python >= 3.11`, because the code imports
  `tomllib`. The `tomli` fallback was removed.
* Full suite: 137 passed. Everything above was committed in one commit.
* Git history scrubbed and force-pushed (see `archived_design_docs/todo_scrub_paths_from_git_history.md`).
* Still untracked and not committed: `examples/south_manitou/output/` and
  `examples/south_manitou/subset_gnatsgo_cli__SMW.cmd` (personal; do not commit).
  `examples/south_manitou/project_options.toml` is still modified by every run.
## What happened in the first part of the session

Housekeeping, no processing code changed.

* Reviewed the `expectations_for_kiro.md` files in other projects and merged the
  useful parts into `expectations_for_code_generation.md`: PEP-8, named
  constants, f-strings, self-contained repo, no personal details, and a new
  "Expectations for CLI interactions" section (Windows/PowerShell rules,
  `ruff check` and `pytest` before calling work done, no commits unless asked).
* Left out on purpose: memory/breadcrumb and decision-record rules, the MODFLOW
  and local tool-folder lists, PyMuPDF notes, and the Virginia session-ritual and
  stances drafts (not adopted anywhere).
* Moved the `py313` interpreter location out of the repository into private
  Kiro steering (`~/.kiro/steering/python_environment.md`). Tracked files now
  say "the py313 env" or use the placeholder `<py313-python>`.
* Edited `DEVELOPMENT.md` (placeholders), `status__22-may-2026.md` (one path; this file is now in `archived_design_docs/`),
  and `swb2_prep/common/paths.py` (removed a personal SharePoint link from a
  docstring).

## Uncommitted changes (nothing has been committed)

* `DEVELOPMENT.md`
* `design/expectations_for_code_generation.md`
* `design/archived_design_docs/status__22-may-2026.md`
* `swb2_prep/common/paths.py`
* `design/startup_here_12-23-2026.md` (this file)
* `examples/south_manitou/project_options.toml` is also modified, but that is the
  known regeneration issue (the file is rewritten by every run), not part of this work.

Superseded by the update below: the full suite has since been run (137 passed).

## Open items from this session

1. Absolute local paths are still in git history. Removing them means rewriting
   history, which has not been done. Decide whether that matters, especially
   if the repository is already pushed or about to be.
2. `examples/south_manitou/project_options.toml` is tracked and holds absolute
   paths. Check whether it should be untracked or written with relative paths.
3. The `-n` versus `-p` difference: `usgs_names_review` uses its own env by name,
   the other projects use `py313` by prefix. No action needed unless you want a
   shared template.

## Where to pick up on the project

The open questions in `status__22-dec-2026.md` are the main work:

1. Landuse and open water (needs a design decision from you: size/edge rule,
   mask file, or a fixed negative code such as -111).
2. D8 gaps: 66 land cells without a direction. Suggested first step: locate the
   cells and check whether they fall on DEM nodata, pits, or flats.
3. AWC floor value, null-AWC/null-HSG handling, dual HSG classes.

Suggested order: items 1 and 2 above change which cells SWB2 treats as active,
so decide those before the packaging fixes and the control-file tool.
