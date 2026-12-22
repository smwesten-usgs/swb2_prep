@echo off
REM Write a small subset of the CONUS gNATSGO data (MUKEY raster window + matching muaggatt rows)
REM for the grid defined in project_options.toml. Run swb2-prep-grid first.
REM The two outputs can then be used as --input and --gpkg for swb2-prep-hsg and swb2-prep-awc.
REM Set the two source paths below to your CONUS MUKEY raster and gNATSGO GeoPackage.
setlocal

set SCRIPT=python -m swb2_prep.cli.subset_gnatsgo
set PROJECT_OPTIONS=project_options.toml
set INPUT=..\..\data\muraster_30m.tif
set GPKG=..\..\data\gNATSGO_02_03_2025.gpkg
set OUTPUT_DIR=output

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