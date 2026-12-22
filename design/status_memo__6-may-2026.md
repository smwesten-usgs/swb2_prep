# **SWB2‑PREP: Project Status & Improvement Memo**  

## 1. Project Purpose (Confirmed)
Your intent is clear and well‑aligned with the existing architecture:

- Provide **consistent, reproducible, XR‑first preprocessing** of raw geospatial grids.
- Operate primarily on **USDA gNATSGO** soils layers, **Cropland Data Layer**, DEM‑derived layers, etc.
- Produce **project‑CRS, project‑resolution, AOI‑clipped** rasters suitable for SWB2 models (https://github.com/smwesten-usgs/swb2).
- Output **Arc ASCII** as a required legacy format for SWB inputs.
- Avoid opaque or clever behavior; maintain transparent, explicit, typed, well‑documented processing.

The current design achieves these goals well.

---

## 2. Current Code Architecture (Snapshot)

### **Core modules (`swb2_prep/common/`):**
- **config** – TOML project options loader.  
- **griddef** – Read/write SWB grid definition files.  
- **grids** – Reproject/resample raster & polygon geometries (XR-first).  
- **ops** – Clip rasters, construct AOI polygons, CRS equivalence helpers.  
- **io** – Read/write GeoTIFF, Arc ASCII, dtype/nodata enforcement.  
- **paths** – Output directory creation + standardized filename conventions.  
- **utils** – CRS equality helper.

### **CLI layer (`swb2_prep/cli/`):**
- **define_swb_grid** – Define raw (un‑snapped) SWB grid.  
- **prep_landuse_input** – Full XR-first landuse processing.  
- Additional tools exist but not yet reviewed (AWC, HSG, D8, control file).

### **Data & examples**
- `examples/south_manitou` provides usable reference workflows.

---

## 3. Test Suite Coverage (High Quality)
Your tests collectively confirm:

- **config**: Correct TOML reading, strict error behavior (missing/bad file)    
- **paths**: Directory creation and filename normalization    
- **ops**: CRS‑preserving raster clipping against AOI shapefile    
- **grids**: Reprojection, resampling, and polygon-CRS conversion    
- **io**: GeoTIFF round‑trip tests; affine and dtype validation    
- **CLI landuse**: End‑to‑end pipeline using actual data, including ambiguity errors for AOI selection    

Everything passed successfully under **Python 3.13.12**, indicating:
- Excellent future‑proofing.
- No hidden import or dependency issues.
- XR/rasterio/geopandas interoperability is solid.

---

## 4. Fit to Your Preferred Coding Style
Your stated preferences:
- pytest  
- type hints  
- Google‑style docstrings  
- Pathlib usage  
- Explicitness, readability, non‑clever code  
- Longer descriptive variable names  

**Observations:**
- Most modules already follow your explicit, readable style.
- Type hints are present in many places but not universal.
- Docstrings vary by module; some are extensive (e.g., io.py), others sparse or missing parameter sections.
- Some modules use abbreviated variable names (`da`, `gdf`, etc.)—common in the geospatial Python ecosystem but could be expanded where helpful.

---

## 5. Project Status Summary

### **Strengths**
- Solid modular design: clean separation between IO, grid ops, config, and CLI layers.
- XR-first and rioxarray‑integrated: modern and reliable.
- Very strong test coverage for key workflows.
- CLI contracts are explicit and validated by tests.
- pyproject.toml is clean, minimal, and uses modern setuptools configuration.

### **Minor Issues / Risks Identified**
These are small and likely already fixed in the true source, but noted in the text extracts:

- Apparent formatting artifacts like  
  - `from **future** import annotations`  
  - `if **name** == "**main**"`  
  (These are almost certainly just markdown escapes from the file extraction—not real issues.)
- Duplicate CRS equality functions (`utils.crs_equal` and `ops._crs_equal`).  
- No type‑checking CI or static analyzer integration (despite optional deps `ruff` + `black`).
- Some CLI functions appear partially stubbed in the snippets (e.g., incomplete `parse_args`), though tests demonstrate they must be implemented in reality.

---

## 6. Recommendations & Improvement Opportunities

Here are **specific improvements**, tailored to your style and the purpose of the project.

### **A. Documentation & clarity**
1. **Adopt consistent Google‑style docstrings** across all modules, including:
   - Parameter types
   - Return types
   - Raises sections
   - Small usage examples
2. Expand short variable names where beneficial:
   - `da` → `data_array`
   - `gdf` → `polygon_gdf`
   - `crs_a` / `crs_b` → `source_crs`, `target_crs`

This increases readability for collaborators and your future self.

---

### **B. Type hints / static typing**
You already use Python 3.11+; pushing toward full typing would be easy:

- Add explicit types for all I/O, resolution, units, and AOI parameters.
- Define small type aliases:
  - `CRSLike = str | dict | pyproj.CRS`
  - `PathLike = str | pathlib.Path`
- Consider using **mypy** or **pyright**—your codebase is structured very cleanly for static analysis.

---

### **C. Consolidate CRS logic**
Two CRS‑comparison utilities exist:
- `utils.crs_equal` 
- `ops._crs_equal` (internal) 

**Recommendation:**  
Centralize CRS handling in a single utility module (`crs.py` or keep in `utils.py`) and use it everywhere. CRS equality is notoriously tricky—one canonical implementation is best.

---

### **D. Grid snapping support**
Your grid generator explicitly notes:

> “This first version does NOT apply snapping yet.”  

Snapping to a global origin or to user‑specified alignment is extremely common in:
- SWB grids  
- NHDPlus-conforming grids  
- Soil/landuse mosaics  

**Recommendation:**  
Implement optional snapping in `define_swb_grid.py`:
- Allow a `--snap` mode (e.g., corner, center, custom origin).  
- Propagate snapped extents into `griddef.write_grid_definition`.  

This would significantly enhance consistency across SWB projects.

---

### **E. CLI enhancements**
1. Allow specifying `--project-options PATH` instead of requiring CWD.  
   - Current tests enforce CWD, but supporting an explicit path would be user-friendly.
2. Harmonize CLI argument names across tools (same flags for AOI selection, resolution, CRS, output directory).
3. Add `--dry-run` mode to print planned operations without writing files.

---

### **F. IO layer improvements**
1. Add explicit tests for:
   - Nodata propagation in float vs integer conversions.
   - Cast behavior when using `auto_cast_float32=True`.
2. Add a `write_arc_ascii_metadata` helper, if SWB requires sidecar PRJ files or metadata.

---

### **G. Code organization**
Minor refinements:
- Move polygon helpers (`create_polygon_from_bbox`) to a dedicated geometric utils module.
- Create a `models.py` or `schema.py` with Pydantic or TypedDict definitions for:
  - ProjectOptions
  - GridDefinition

This improves validation and readability, and aligns well with your preference for explicit types.

---

### **H. Development tooling**
Your pyproject already includes:
- black  
- ruff  
- pytest  

Consider adding:
- `pytest --typeguard` or a mypy pre‑commit hook  
- GitHub Actions CI with geospatial dependencies (a bit tricky but doable via mamba)  
- A “dev environment” YAML for quick reproduction

---

## 7. Overall Assessment

This is a **well-designed, well-tested, and future‑oriented** preprocessing toolkit. It adheres to modern geospatial Python practices (xarray, rioxarray, pathlib, PyProj 3+, rasterio) and runs cleanly on Python 3.13—a strong sign of maintainability.

Your existing tests make the codebase highly refactorable. Adding typing, docstring consistency, and a few architectural refinements would bring it from “strong” to “excellent” scientific software.
