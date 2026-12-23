# Windowed HSG Extraction & gNATSGO Subset — Iterations, Pitfalls, and Final Approach

**Author:** Stephen M. Westenbroek  
**Context:** Hydrologic Soil Group (HSG) raster creation by mapping MUKEYs from a MUKEY raster to HSG attributes in a gNATSGO GeoPackage, using a small, repo‑friendly subset of the original CONUS data.

---

## Overview

We worked through a series of iterations to ensure the **same Python extraction script** works with:
1. The **original CONUS gNATSGO** GeoPackage and MUKEY raster, and
2. A **tiny, subsetted GeoPackage** created via DOS Batch (for use in a public Git repo).

The principal challenge was ensuring the **MUKEY domain alignment** between:
- the window of MUKEY pixel values from the raster, and
- the `muaggatt` table in the GeoPackage.

We learned that some subsetting workflows introduced mismatches (e.g., **FID renumbering**, **missing MUKEY columns**, or **SQL gotchas** in Windows CMD). The final approach is simple, robust, and keeps your Python script **unchanged**.

---

## Symptoms We Saw

- The extraction worked fine with the original CONUS files but returned **mostly NoData** for subset files created early on.
- Diagnostic checks revealed:
  - **Zero overlap** between raster MUKEYs and MUKEYs present in the subset GPKG (initial attempts).
  - **Correct overlap** when reading the **CONUS** GPKG (28 MUKEYs overlapped in the test window).

---

## Key Diagnostics We Used

### 1) Raster metadata & window inspection
We compared the subset and CONUS rasters: both had `CRS=EPSG:5070`, `dtype=uint32`, and `nodata=0.0`. Fractional window offsets were expected when AOI bounds didn’t align with pixel edges. The AOI window contained **valid MUKEYs**, not just nodata.

### 2) MUKEY overlap checks
We tested overlap between MUKEYs found in the raster window and MUKEYs present in `muaggatt`:

- **Subset pair (before fix):** `Overlap count: 0`  
- **CONUS pair:** `Overlap count: 28`  
- **Subset pair (after fix):** `Overlap count: 28`  ✅

These checks were decisive in pinpointing the misalignment source.

---

## What Went Wrong (and Why)

1. **Assuming FID = MUKEY in the subset:**  
   Many subsetting tools **renumber FIDs**, so `fid_as_index=True` won’t retrieve MUKEY unless **FID was explicitly set to MUKEY**.

2. **Missing MUKEY column in `muaggatt`:**  
   In gNATSGO, **MUKEY is in `mapunit`**, while `muaggatt` stores attributes keyed by `musym`. Relying on a non-existent MUKEY column in `muaggatt` led to zero overlap.

3. **Windows CMD line continuation pitfalls:**  
   Splitting `-sql` across lines caused **`FROM`/`JOIN`** to be executed by the shell rather than passed to `ogr2ogr`, producing odd errors (e.g., “no such table” or commands not recognized).

---

## Iterations We Tried (and Lessons Learned)

### Iteration A: Use `fid_as_index=True` in Python (works with CONUS, failed with early subset)
- **Takeaway:** Works only if the subset GPKG has **FID explicitly set to MUKEY**.

### Iteration B: Join `mapunit` to `muaggatt` (complicated)
- **Pros:** Logically correct; `mapunit.mukey` + `muaggatt.hydgrpdcd`.
- **Cons:** Duplicates per `musym` caused **UNIQUE constraint** failures when setting `FID=MUKEY`. Needed deduplication. Also, **SQL must be one line** in CMD.

### Iteration C (Final): **Derive MUKEY from `rowid` in the CONUS `muaggatt`** and **filter in the same SQL**, then **set `FID=MUKEY`** in the subset
- **Why it works:** In your source GPKG, `muaggatt.rowid` aligns with raster MUKEYs. By doing `rowid AS MUKEY` **in the original table** while filtering by the AOI MUKEY list, we ensured a **stable, correct MUKEY column** in the subset without joins.
- **Result:** Overlap restored (`28`) for both CONUS and subset pairs, and the **Python script remained unchanged**.

> ⚠️ **Caveat:** `rowid` alignment depends on the specific gNATSGO build you’re using. If the upstream GPKG structure changes in a future release, re-check overlap using the same diagnostic. For this repo snapshot, it’s stable and valid.

---

## Gotchas to Remember

- **Windows CMD & SQL:** Keep `-sql` **on a single line**. Line breaks can cause `FROM`, `WHERE`, `JOIN` to be treated as separate commands, leading to confusing failures.
- **Categorical rasters:** Use nearest-neighbor resampling (`-r near`) and **do not** reproject or resample with bilinear/cubic for MUKEY rasters. Preserve integer dtype (e.g., `UInt32`), and set `-dstnodata` appropriately.
- **Nodata:** Verify `src.nodata` with `rasterio` and treat it consistently (you used `nodata=0` and `uint32`, which matched your rasters).
- **Bounds snapping:** Fractional window offsets from raster bounds are expected; you can use `from_bounds` if you want exact pixel alignment, but it’s not required.

---

## Final Files

Below are the final **Python extraction script** and the **DOS Batch subsetter**, exactly as they worked for you.

### `extract_hsg_from_gnatsgo_windowed.py`

```python
import geopandas as gpd
import rasterio
import numpy as np
import pandas as pd
from typing import Tuple, Optional


def extract_hsg_from_gnatsgo_windowed(
    raster_path: str,
    output_path: str,
    gpkg_path: str,
    lower_left: Tuple[float, float],
    upper_right: Tuple[float, float],
    nodata_mukey: Optional[int] = 0
):
    """
    Build a windowed HSG raster by mapping MUKEY values (from a window of a large MUKEY raster)
    to hydrologic soil group codes stored in muaggatt (GeoPackage).

    Parameters
    ----------
    raster_path : str
        Path to the CONUS MUKEY raster (e.g., 'muraster_30m.tif').
    output_path : str
        Path to write the windowed HSG raster (GeoTIFF).
    gpkg_path : str
        Path to the GeoPackage containing the 'muaggatt' table. Works with either:
          - the original CONUS GPKG, or
          - your subset GPKG rebuilt with FID=mukey.
    lower_left : (x, y)
        Lower-left corner of the area of interest in the raster's CRS.
    upper_right : (x, y)
        Upper-right corner of the area of interest in the raster's CRS.
    nodata_mukey : int, optional
        MUKEY value in the raster that should be treated as NoData (default 0).

    Notes
    -----
    - The function reads muaggatt with fid_as_index=True, so the GeoPackage FID (primary key)
      becomes the GeoDataFrame index. In schemas where FID=mukey, the index equals MUKEY.
    - Hydrologic group column is detected case-insensitively among common names:
      ['hydgrpdcd', 'HYDGRPDCD', 'hydrolgrp', 'HYDROLGRP'].
    """

    # 1) Read muaggatt; use feature id (FID) as index -> MUKEY
    muaggatt = gpd.read_file(
        gpkg_path,
        layer='muaggatt',
        fid_as_index=True,         # make FID the index (often equals MUKEY)
        ignore_geometry=True,
        use_arrow=True             # fast path if pyarrow is available
    )

    # Treat index as MUKEY and cast to uint32 to match raster pixel values
    muaggatt['MUKEY'] = pd.to_numeric(muaggatt.index, errors='coerce')
    muaggatt = muaggatt.dropna(subset=['MUKEY'])
    muaggatt['MUKEY'] = muaggatt['MUKEY'].astype(np.uint32)

    # Find HSG column (case-insensitive)
    def find_hsg_col(cols):
        candidates = ['hydgrpdcd', 'HYDGRPDCD', 'hydrolgrp', 'HYDROLGRP']
        lower = {c.lower(): c for c in cols}
        for name in candidates:
            if name.lower() in lower:
                return lower[name.lower()]
        return None

    hsg_col = find_hsg_col(muaggatt.columns)
    if hsg_col is None:
        raise KeyError(
            "Could not find a hydrologic soil group column in muaggatt "
            "(expected one of: hydgrpdcd, HYDGRPDCD, hydrolgrp, HYDROLGRP)."
        )

    # Map HSG strings to integer codes
    hsg_mapping = {'A': 1, 'B': 2, 'C': 3, 'D': 4, 'A/D': 5, 'B/D': 6, 'C/D': 7, None: 1}
    muaggatt['hsg_numeric'] = muaggatt[hsg_col].map(hsg_mapping).fillna(1).astype(np.int32)

    # 2) Read only the requested window from the big raster
    with rasterio.open(raster_path) as src:
        # Create a window using raster coordinates: (left, bottom, right, top)
        window = src.window(lower_left[0], lower_left[1], upper_right[0], upper_right[1])

        # Read MUKEYs in the window
        data = src.read(1, window=window)

        # Get the affine transform for the windowed subset
        transform = src.window_transform(window)
        crs = src.crs

    # 3) Reduce muaggatt to MUKEYs actually present in the window (speed/memory)
    window_mukeys = np.unique(data)

    # Drop NoData MUKEY if provided
    if nodata_mukey is not None:
        window_mukeys = window_mukeys[window_mukeys != np.uint32(nodata_mukey)]

    muaggatt_sub = muaggatt[muaggatt['MUKEY'].isin(window_mukeys)]

    # Build lookup dict: MUKEY -> HSG code
    mukey_to_hsg = dict(zip(muaggatt_sub['MUKEY'], muaggatt_sub['hsg_numeric']))

    # 4) Vectorized mapping to output raster
    default_val = -1
    output = np.full(data.shape, default_val, dtype=np.int32)

    # Assign by unique MUKEY values
    for mk in window_mukeys:
        val = mukey_to_hsg.get(np.uint32(mk))
        if val is not None:
            output[data == mk] = val

    # 5) Write the windowed HSG raster
    with rasterio.open(
        output_path, 'w', driver='GTiff',
        height=output.shape[0], width=output.shape[1],
        count=1, dtype=output.dtype,
        crs=crs, transform=transform,
        nodata=default_val
    ) as dst:
        dst.write(output, 1)


if __name__ == "__main__":
    # Operate directly on the large CONUS raster and the original GPKG
    raster_path = r"mukey__south_manitou.tif"
    gpkg_path   = r"gnatsgo__south_manitou.gpkg"

#    raster_path = r"muraster_30m.tif"
#    gpkg_path   = r"gNATSGO_02_03_2025.gpkg"

    # Output windowed HSG raster
    output_path = r"output_hsg_windowed.tif"

    # Area of interest (in the raster's CRS)
    lower_left  = (773040, 2485074)
    upper_right = (779784, 2491710)

    # If your MUKEY raster uses a different NoData than 0, adjust nodata_mukey
    extract_hsg_from_gnatsgo_windowed(
        raster_path=raster_path,
        output_path=output_path,
        gpkg_path=gpkg_path,
        lower_left=lower_left,
        upper_right=upper_right,
        nodata_mukey=0
    )
```

---

### `subset_gpkg_and_raster.bat` (DOS Batch subsetter)

```bat
@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM ========= USER SETTINGS =========
set "SRC_GPKG=gNATSGO_02_03_2025.gpkg"
set "AOI=aoi.shp"
set "MUKEY_RASTER=muraster_30m.tif"

REM Final outputs
set "OUT_GPKG=gnatsgo__south_manitou.gpkg"
set "OUT_TIF=mukey__south_manitou.tif"

REM Tables to copy (MUKEY-keyed)
set "TBL_MUAGGATT=muaggatt"
set "TBL_MAPUNIT=mapunit"   REM comment out the MAPUNIT section if not needed

REM If your raster uses a different NoData, change this:
set "NODATA=0"
REM ================================

REM Working folder
set "WORK=tmp_south_manitou"

rmdir /S /Q "%WORK%"
mkdir "%WORK%"

REM Clean previous outputs to avoid schema conflicts
::if exist "%OUT_GPKG%" del /f /q "%OUT_GPKG%"
if exist "%OUT_TIF%"  del /f /q "%OUT_TIF%"

echo [STEP 1/5] Clip MUKEY raster to AOI (nearest-neighbor, categorical safe)...
gdalwarp -cutline "%AOI%" -crop_to_cutline -r near -dstnodata %NODATA% -multi -wo NUM_THREADS=ALL_CPUS -of GTiff "%MUKEY_RASTER%" "%WORK%\mukey_clip.tif" || goto :fail_warp

echo [STEP 2/5] Polygonize clipped raster to derive MUKEY classes (DN)...
gdal_polygonize "%WORK%\mukey_clip.tif" "%WORK%\mukey_clip_polys.gpkg" -f GPKG mukey_polys || goto :fail_poly

echo [STEP 3/5] Export DISTINCT MUKEYs (DN) to CSV...
ogr2ogr -f CSV "%WORK%\mukeys.csv" "%WORK%\mukey_clip_polys.gpkg" -sql "SELECT DISTINCT DN AS MUKEY FROM mukey_polys WHERE DN IS NOT NULL" || goto :fail_csv

REM Build comma-separated single-quoted MUKEY list for SQL IN(...)
set "MULIST="
for /f "usebackq skip=1 tokens=1 delims=, " %%A in ("%WORK%\mukeys.csv") do (
  if not defined MULIST (set "MULIST='%%~A'") else (set "MULIST=!MULIST!,'%%~A'")
)

if not defined MULIST (
  echo [WARN] No MUKEYs found in AOI. Check CRS/overlap. Proceeding to raster-only packaging.
  goto :raster_only
)

echo [INFO] MUKEYs: !MULIST!

echo [STEP 4/5] Write the clipped raster externally as "%OUT_TIF%"...
copy /y "%WORK%\mukey_clip.tif" "%OUT_TIF%" >nul || echo [WARN] Could not copy clipped raster; it remains at "%WORK%\mukey_clip.tif".

REM ============================
REM 5) Create muaggatt subset by taking rowid as MUKEY from the ORIGINAL GPKG
REM    and filtering by raster MUKEY list in the same SQL. FID=MUKEY.
REM ============================
echo [STEP 5/5] Subsetting muaggatt (CONUS) with rowid -> MUKEY and MUKEY IN (!MULIST!)...
ogr2ogr -f GPKG "%OUT_GPKG%" "%SRC_GPKG%" -dialect SQLITE -overwrite -nln muaggatt -lco FID=MUKEY -sql "SELECT *, rowid AS MUKEY FROM %TBL_MUAGGATT% WHERE rowid IN (!MULIST!)" || goto :fail_muaggatt

REM ============================
REM 5b) OPTIONAL: subset MAPUNIT (keeps original mukey and musym)
REM ============================
echo [STEP 5b] Subsetting mapunit by MUKEY (optional)...
ogr2ogr -f GPKG "%OUT_GPKG%" "%SRC_GPKG%" -dialect SQLITE -overwrite -nln mapunit -sql "SELECT * FROM %TBL_MAPUNIT% WHERE mukey IN (!MULIST!)" || echo [WARN] MAPUNIT not copied (missing or different name).

:raster_only
echo [STEP] Saving raster only (no MUKEYs found; skipping table filters)...
copy /y "%WORK%\mukey_clip.tif" "%OUT_TIF%" >nul
goto :done

:fail_warp
echo [ERROR] gdalwarp failed. Double-check AOI path and raster CRS.
goto :abort

:fail_poly
echo [ERROR] Polygonization failed. Ensure GDAL Python bindings are available:
echo         python -c "from osgeo import gdal; print(gdal.VersionInfo())"
goto :abort

:fail_csv
echo [ERROR] Failed to export MUKEYs CSV from mukey_polys.
goto :abort

:fail_muaggatt
echo [ERROR] Failed to copy muaggatt from "%SRC_GPKG%". Verify table name and MUKEY field.
goto :abort

:abort
echo [ABORT] Script stopped due to errors.
exit /b 1

:done
echo.
echo [DONE] Outputs:
echo   - GeoPackage: "%OUT_GPKG%" (contains MUKEY-filtered muaggatt [+ mapunit, if present])
echo   - Raster:     "%OUT_TIF%"   (clipped MUKEY GeoTIFF kept external)
echo.
echo [TIP] Load both in QGIS: style the raster by MUKEY; use muaggatt for labels/joins.
echo [TIP] If your raster NoData is not %NODATA%, edit the NODATA variable.
echo.
endlocal
```

---

## Quick Validation Checklist

- ✅ **Overlap check**: Run your `check_mukey_overlap.py` — expect **non-zero overlap** for both CONUS and subset pairs (we saw `28`).
- ✅ **Schema check**: `muaggatt` in the subset GPKG has a **`MUKEY`** column and you set `FID=MUKEY`.
- ✅ **Raster settings**: `-r near`, integer dtype, `nodata=0`, consistent CRS.
- ✅ **Extraction script**: No changes needed; `fid_as_index=True` uses MUKEY as index.

---

## Final Thoughts

That was a marathon, but we landed on a **clean minimal solution**:
- Keep the Python simple and unchanged.
- Subset the GPKG with a single `ogr2ogr` statement that **derives MUKEY from `rowid` at CONUS scope** and filters by the AOI list **in the same SQL**.
- Avoid Windows CMD pitfalls by keeping `-sql` **on one line**.

If you decide to make the GPKG even smaller later, you can trim columns in the `SELECT` (e.g., `MUKEY`, `hydgrpdcd`) and skip copying `mapunit`. And if a future gNATSGO build changes the internal `rowid` alignment, you already have the diagnostic tools to verify and adjust.

Want me to drop this into a `README_hsg_windowed.md` template for your repo?