@echo off
REM Check that the land use, HSG, AWC and D8 grids agree on which cells are active.
REM Exit code: 0 = agree, 1 = cells lost beyond land use, 2 = check could not run.
setlocal

set SCRIPT=python -m swb2_prep.cli.check_active_cells
set PROJECT_OPTIONS=project_options.toml
set OUTPUT_DIR=output

%SCRIPT% ^
  --project-options "%PROJECT_OPTIONS%" ^
  --output-dir "%OUTPUT_DIR%" ^
  --prefix south_manitou

if errorlevel 2 (
  echo ERROR: the active-cell check could not run.
  exit /b 2
)
if errorlevel 1 (
  echo WARNING: some cells are active in land use but removed by another grid. See the log.
  exit /b 1
)

echo SUCCESS: all grids agree on active cells.
endlocal