@echo off
REM Write a small subset of the CONUS gNATSGO data (MUKEY raster window + matching muaggatt rows)
REM for the grid defined in project_options.toml. Run swb2-prep-grid first.
REM The two outputs can then be used as --input and --gpkg for swb2-prep-hsg and swb2-prep-awc.
REM Set GNATSGO_DIR to the folder holding the CONUS MUKEY raster and gNATSGO GeoPackage
REM (the October 2026 release is assumed; change the GeoPackage name for another release).
REM The outputs go to ..\..\data, where the HSG and AWC example scripts look for them.
setlocal

set SCRIPT=python -m swb2_prep.cli.subset_gnatsgo
set PROJECT_OPTIONS=project_options.toml
set GNATSGO_DIR=D:\path\to\gNATSGO_10_01_2026
set INPUT=%GNATSGO_DIR%\muraster_30m.tif
set GPKG=%GNATSGO_DIR%\gNATSGO_10_01_2026.gpkg
set OUTPUT_DIR=..\..\data

%SCRIPT% ^
  --project-options "%PROJECT_OPTIONS%" ^
  --input "%INPUT%" ^
  --gpkg "%GPKG%" ^
  --output-dir "%OUTPUT_DIR%" ^
  --prefix south_manitou

if errorlevel 1 (
  echo ERROR: gNATSGO subset failed.
  exit /b 1
)

echo SUCCESS: gNATSGO subset written to "%OUTPUT_DIR%".
endlocal