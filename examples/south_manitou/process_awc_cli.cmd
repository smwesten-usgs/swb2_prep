@echo off
REM Prepare AWC raster (inches/foot) aligned to the canonical grid from project_options.toml.
setlocal

REM NOTES ON AWC SETTINGS
REM   --awc-floor: guards against zero soil storage (SWB2 skips the Thornthwaite-Mather
REM     calculation when storage is near zero). The value is a modeling choice, not a
REM     sourced number; 0.6 in/ft is a placeholder. The log reports the AWC distribution
REM     and how many cells the floor changes - review it before settling on a value.
REM     For reference: Thornthwaite and Mather (1957) give 1.2 in/ft for fine sand;
REM     gNATSGO-derived values for the sandy soils here fall mostly between 0.3 and 0.7.
REM   --awc-default VALUE (not used here): assign one AWC to map units with a null AWC
REM     (dune land, beaches, bluffs, water) instead of copying neighboring soils via
REM     --fill-nodata.

set SCRIPT=python -m swb2_prep.cli.prep_awc_input
set PROJECT_OPTIONS=project_options.toml
set INPUT=..\..\data\mukey__south_manitou.tif
set GPKG=..\..\data\gnatsgo__south_manitou.gpkg
set OUTPUT_DIR=output

%SCRIPT% ^
  --project-options "%PROJECT_OPTIONS%" ^
  --input "%INPUT%" ^
  --gpkg "%GPKG%" ^
  --output-dir "%OUTPUT_DIR%" ^
  --dtype float32 ^
  --fill-nodata ^
  --awc-floor 0.6 ^
  --prefix south_manitou

if errorlevel 1 (
  echo ERROR: AWC prep failed.
  exit /b 1
)

echo SUCCESS: AWC outputs written to "%OUTPUT_DIR%".
endlocal
