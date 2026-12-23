@echo off
REM Download a USGS 3DEP DEM that covers the grid (needs network access and py3dep).
REM The DEM is written next to the other input data; swb2-prep-d8 can then use it.
setlocal

set SCRIPT=python -m swb2_prep.cli.acquire_dem
set PROJECT_OPTIONS=project_options.toml
set OUTPUT_DIR=..\..\data

%SCRIPT% ^
  --project-options "%PROJECT_OPTIONS%" ^
  --output-dir "%OUTPUT_DIR%" ^
  --resolution auto ^
  --margin 500 ^
  --prefix south_manitou

if errorlevel 1 (
  echo ERROR: the DEM download failed.
  exit /b 1
)

echo SUCCESS: DEM written to "%OUTPUT_DIR%".
endlocal