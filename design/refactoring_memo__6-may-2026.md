# Status & Refactoring Memo — *swb2-prep*

## 1) Current Project State (concise)

- **Purpose confirmed:** XR‑first pipelines to reproject/resample/clip raw grids (e.g., **gNATSGO**, **CDL**) into SWB‑ready rasters, with **Arc ASCII** outputs. ✔  
  (Confirmed from CLI and common modules’ responsibilities and tests.) 
- **Core modules:**  
  - `config.py` – TOML loader.   
  - `griddef.py` – grid definition read/write + bbox→polygon.   
  - `grids.py` – reprojection/resampling for `xarray.DataArray` and polygon GDF.   
  - `ops.py` – clipping to polygon, bbox→polygon, CRS equals helper.   
  - `io.py` – XR‑first I/O: read, write GeoTIFF / Arc ASCII, dtype/nodata control.   
  - `paths.py` – output directory handling + standardized filenames.   
  - `utils.py` – CRS equality helper. 
- **CLIs:**  
  - `define_swb_grid.py` – grid definition from AOI or bbox (no snapping yet).   
  - `prep_landuse_input.py` – end‑to‑end landuse pipeline (reproject, resample, clip, write GeoTIFF + Arc ASCII). 
- **Tests:** Strong coverage across config/paths/ops/grids/io and the landuse CLI; all **18 tests pass on Python 3.13.12**. 
- **Packaging:** Clean `pyproject.toml` with modern deps, CLI entry points, and dev tools. 

---

## 2) Alignment with Your Style

- **pytest:** ✓ (All tests written in pytest.)   
- **typing:** Present in many places, could be expanded consistently across modules.   
- **Google‑style docstrings:** Mixed—some modules have good docstrings, others could be standardized with Args/Returns/Raises.   
- **Pathlib `Path`:** Widely used (config, paths, I/O, CLI). ✔   
- **Explicitness and longer variable names:** Generally explicit; a few places use typical geospatial abbreviations (`da`, `gdf`) that could be expanded where readability helps. 
- **small steps** Prefer step-by-step approach to development; suggest small steps to try, with expectation that pytest will be run after each change.

---

## 3) Quick Wins (Refactor & Quality)

### A) **Unify CRS utilities**
- Consolidate `utils.crs_equal` and `ops._crs_equal` into one canonical function (e.g., `utils.crs_equal`) and use it everywhere. 

### B) **Type hints & aliases**
- Add consistent type hints in public functions:
  - `CRSLike = str | dict | pyproj.CRS`
  - `PathLike = str | pathlib.Path`
- Expand hints for `resolution`, `units`, `nodata`, etc., across IO/ops/grids. 

### C) **Docstring standardization (Google‑style)**
- Convert module/function docstrings to include **Args / Returns / Raises** uniformly.
- Add 1‑line **usage examples** for key entry points (`prep_landuse_input.main`, `io.write_arc_ascii`, `grids.reproject_raster_xr`). 

### D) **Filename conventions & options**
- `paths.build_output_filename`: confirm formatting for integer vs float resolutions (e.g., `30m` vs `30.0m`) and units normalization; tests already check extension normalization. 

### E) **Nodata/dtype behavior tests**
- Add tests around `ensure_dtype_and_nodata` covering:
  - float→int casts with nodata preservation
  - `auto_cast_float32=True` flows
  - ASCII writer nodata integrity. 

### F) **CLI contract**
- Consider `--project-options PATH` (still support CWD file for back‑compat). Tests enforce CWD now; we can add additive support. 

### G) **Grid snapping**
- Implement optional snapping in **`define_swb_grid`**:
  - `--snap {corner, center, origin}` with `--origin-x/--origin-y` for custom alignment.
  - Persist snapped extents into TOML (`griddef.write_grid_definition`). 

---

## 4) Code Organization Tweaks

- **Geometry helpers:** Move `create_polygon_from_bbox` to a dedicated `geometry.py` or keep in `ops.py` but ensure it’s the single canonical implementation (it appears in both `ops.py` and `grids.py`). 
- **Schemas:** Consider `TypedDict` or `pydantic` models for project options and grid definitions to formalize validation. (Your current TOML reader/writer is clean; this adds explicit types and validation.) 

---

## 5) Packaging & Tooling

- `pyproject.toml` is solid; keep `ruff` + `black`. Add:
  - **mypy/pyright** (static typing CI).
  - A simple **GitHub Actions** workflow (mamba/micromamba for geo deps), running pytest + ruff + black + mypy. 

---

## 6) USGS‑Style Plotting — Roadmap & Stubs

You want **publication‑ready, USGS‑style** plots produced at the time grids are generated (so you never have to revisit years later). You also have a small helper to set Matplotlib parameters:

- `usgs_matplotlib_tweaks.set_matplotlib_params_for_usgs_style()` sets tick sizes/padding, inward ticks, top/right ticks, line defaults, and **sets Univers 57 Condensed** as the sans‑serif font, plus fonttype settings for editable text export. (We’ll add a sane fallback when Univers isn’t available.) 

### Design principles
- **One plotting entry per data type:** `plot_awc_grid`, `plot_cdl_grid`, `plot_d8_flowdir_grid`, `plot_hsg_grid`.
- **Common utilities:** `apply_usgs_style`, `add_explanation_legend`, `add_title_subtitle_credits`, `save_figure`.
- **Inputs:** `xarray.DataArray` (post‑processing), AOI polygon GDF (optional overlay), Project CRS, Output directory.  
  (Fits the XR‑first architecture; avoids re‑opening files.) 
- **Legends:** USGS uses “**EXPLANATION**” as the legend heading (we’ll adopt that in all plots). (From your guidance.)
- **Color handling:**
  - **AWC (continuous):** sequential colormap (e.g., `viridis`), labeled colorbar, units in label.  
  - **CDL (categorical):** discrete colormap with integer → text category mapping (EXPLANATION lists categories).  
  - **D8 flow direction:** fixed discrete set `[1, 2, 4, 8, 16, 32, 64, 128]` with EXPLANATION attached.  
  - **HSG (categorical):** integer codes mapped to `[A, B, C, D, A/D, B/D, C/D]` and displayed textually.

### Minimal stubs (Google‑style docstrings, explicit types)

```python
# swb2_prep/plotting/usgs_style.py
from pathlib import Path
from typing import Optional, Mapping, Sequence
import matplotlib.pyplot as plt
import xarray as xr
import geopandas as gpd

from swb2_prep.common.io import read_raster_xr  # if needed
from swb2_prep.common.ops import create_polygon_from_bbox  # if needed
from swb2_prep.common.paths import ensure_dir, build_output_filename
from usgs_matplotlib_tweaks import set_matplotlib_params_for_usgs_style  # 

def apply_usgs_style() -> None:
    """Apply USGS matplotlib defaults (ticks, fonts, etc.)."""
    set_matplotlib_params_for_usgs_style()  # 

def plot_awc_grid(
    data_array: xr.DataArray,
    *,
    aoi_polygon: Optional[gpd.GeoDataFrame] = None,
    title: str = "Available Water Capacity",
    units: str = "cm/cm",
    output_dir: Path,
    output_name: str = "awc",
) -> Path:
    """Render a publication-ready AWC grid (continuous colormap) with USGS style.

    Args:
        data_array: The prepared AWC raster (in project CRS/resolution).
        aoi_polygon: Optional AOI polygon to overlay.
        title: Figure title.
        units: Units string for colorbar labeling.
        output_dir: Directory to write the PNG/PDF.
        output_name: Base name for the output file (without extension).

    Returns:
        Path to the saved figure.
    """
    apply_usgs_style()
    ensure_dir(output_dir)  # 
    fig, ax = plt.subplots(figsize=(7.5, 6.5), dpi=300)  # default journal size, tweak later

    # NOTE: Keep simple initial plotting; refine later (grids/extent/AOI overlay)
    # Using xarray's plot attaches extent automatically when georeferenced via rioxarray
    im = data_array.plot.imshow(ax=ax, cmap="viridis")  # 
    cbar = plt.colorbar(im, ax=ax)
    cbar.set_label(f"AWC ({units})")

    ax.set_title(title)
    ax.set_xlabel("")  # USGS often omits axes labels for map panels
    ax.set_ylabel("")

    # Legend heading 'EXPLANATION' typically used for categorical; for continuous, rely on colorbar.
    # AOI overlay (optional)
    if aoi_polygon is not None:
        aoi_polygon.boundary.plot(ax=ax, color="k", linewidth=0.8)

    out_png = output_dir / f"{output_name}__plot.png"
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)
    return out_png
```

```python
def plot_cdl_grid(
    data_array: xr.DataArray,
    *,
    class_map: Mapping[int, str],
    colors: Optional[Mapping[int, str]] = None,
    aoi_polygon: Optional[gpd.GeoDataFrame] = None,
    title: str = "Cropland Data Layer",
    output_dir: Path,
    output_name: str = "cdl",
) -> Path:
    """Render CDL categorical grid with 'EXPLANATION' legend."""
    apply_usgs_style()
    ensure_dir(output_dir)  # 
    fig, ax = plt.subplots(figsize=(7.5, 6.5), dpi=300)

    # Build discrete colormap from integer classes (stub)
    # Later: enforce sorted categories, custom legend entries, and USGS 'EXPLANATION' heading.
    im = data_array.plot.imshow(ax=ax, cmap="tab20")  # placeholder; will map integer→color later
    ax.set_title(title)
    ax.set_xlabel(""); ax.set_ylabel("")

    # Build categorical legend titled 'EXPLANATION' (stub)
    # TODO: generate patches with labels from class_map and colors mapping
    # ax.legend(handles=handles, title="EXPLANATION", loc="lower left", frameon=True)

    if aoi_polygon is not None:
        aoi_polygon.boundary.plot(ax=ax, color="k", linewidth=0.8)

    out_png = output_dir / f"{output_name}__plot.png"
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)
    return out_png
```

```python
def plot_d8_flowdir_grid(
    data_array: xr.DataArray,
    *,
    aoi_polygon: Optional[gpd.GeoDataFrame] = None,
    title: str = "Flow Direction (D8)",
    output_dir: Path,
    output_name: str = "flowdir",
    classes: Sequence[int] = (1, 2, 4, 8, 16, 32, 64, 128),
) -> Path:
    """Render D8 flow direction grid with discrete classes and 'EXPLANATION'."""
    # Similar structure to CDL; classes fixed; legend uses 'EXPLANATION'.
    ...
```

```python
def plot_hsg_grid(
    data_array: xr.DataArray,
    *,
    code_map: Mapping[int, str] = None,  # {1: "A", 2: "B", 3: "C", 4: "D", 5: "A/D", 6: "B/D", 7: "C/D"}
    aoi_polygon: Optional[gpd.GeoDataFrame] = None,
    title: str = "Hydrologic Soil Group",
    output_dir: Path,
    output_name: str = "hsg",
) -> Path:
    """Render HSG categorical grid with 'EXPLANATION' legend."""
    ...
```

**Notes & guardrails:**
- The `usgs_matplotlib_tweaks.py` sets **Univers 57 Condensed**. We’ll add a **font fallback** (e.g., DejaVu Sans) so plots render on systems lacking Univers. 
- We’ll keep plots minimal at first (no basemap/cartopy); the goal is **consistent, export‑ready figures** saved alongside outputs.
- The **EXPLANATION** legend will be implemented with `matplotlib.patches.Patch`/`Line2D` lists and a titled legend box on the figure.

---

## 7) Where to Start (Order of Work)

1. **Refactor pass 1 (low risk):**
   - Unify CRS utility; fix imports; add type aliases; expand docstrings. 
2. **Refactor pass 2 (tests added):**
   - Add nodata/dtype tests around IO; finalize filename/resolution formatting. 
3. **Feature: Grid snapping (targeted):**
   - Implement snapping in `define_swb_grid.py` + extend griddef TOML; add tests. 
4. **Feature: Plotting MVP (stub to usable):**
   - Implement `usgs_style.py` module with AWC + CDL plots first; legends titled **EXPLANATION**; font fallback; write PNG + optional PDF. 
5. **Tooling:**
   - Add `mypy` or `pyright` to dev deps and CI; enforce ruff + black + pytest on PR. 

---

## 8) Deliverables we can draft next
- **Refactor PR checklist** (items A–G with test additions).
- **Plotting module skeleton** files and a small **usage example** in `examples/south_manitou`.
- **README additions** documenting plotting flags or a post‑step plotting script.
- **CI workflow** (GitHub Actions) using micromamba for geo deps; run tests and linting.

---

If this plan matches your priorities, I’ll start with **Refactor pass 1** (CRS consolidation, typing/docstrings), then scaffold the **plotting module** with AWC/CDL stubs and the **USGS style** application.