# swb2_prep
[WIP] A Python package of command-line tools that prepare gridded input files for the USGS [SWB2](https://github.com/smwesten-usgs/swb2) soil-water-balance model.

Every tool writes a GeoTIFF and an Arc ASCII grid (`.asc` with `.prj`). All grids share one origin, cell size, number of rows and columns, and coordinate reference system (CRS), because each tool aligns its output to a template grid created in Step 1.

| Tool | Purpose | Status |
|------|---------|--------|
| `swb2-prep-grid` | Define the SWB grid (CRS, resolution, snapped extent) | working |
| `swb2-prep-landuse` | Land use / land cover grid (e.g., USDA Cropland Data Layer) | working |
| `swb2-prep-gnatsgo` | Optional: subset of gNATSGO data (MUKEY raster window and `muaggatt` rows) for the grid | working |
| `swb2-prep-dem` | Optional: download a USGS 3DEP elevation grid (DEM) that covers the grid | working |
| `swb2-prep-hsg` | Hydrologic soil group grid from gNATSGO | working |
| `swb2-prep-awc` | Available water capacity grid (inches/foot) from gNATSGO | working |
| `swb2-prep-d8` | D8 flow direction grid from a DEM | working |
| `swb2-prep-check` | Check that the land use, HSG, AWC and D8 grids agree on which cells are active | working |
| `swb2-prep-control` | SWB2 control file | not implemented |

## Requirements

The tools need `numpy`, `pandas`, `scipy`, `geopandas`, `shapely`, `pyproj`, `rasterio`, `xarray`, `rioxarray`, `pysheds`, `toml`, `pyogrio` and `pyarrow`, on Python 3.11 or newer. A conda/mamba environment is the easiest way to get the geospatial libraries. See `DEVELOPMENT.md` for notes on running the tests.

## Data sources

Soil data come from the USDA Natural Resources Conservation Service (NRCS) [Gridded National Soil Survey Geographic Database (gNATSGO)](https://www.nrcs.usda.gov/resources/data-and-reports/gridded-national-soil-survey-geographic-database-gnatsgo): a 30 m MUKEY raster (`muraster_30m.tif`) and a GeoPackage whose `muaggatt` table holds the soil attributes for each MUKEY. The example uses the October 2026 release (`gNATSGO_10_01_2026.gpkg`, the latest release at the time of writing). The tools were also run on the February 2025 release (`gNATSGO_02_03_2025.gpkg`), which has the same layout; the HSG grid for the South Manitou example is identical for the two releases, and the AWC grid differs in about 1.5% of cells.

### Using your own copy of gNATSGO

You do not need gNATSGO to run the examples below: the repository includes small subsets for the South Manitou example (`data/mukey__south_manitou.tif` and `data/gnatsgo__south_manitou.gpkg`). You need the full data only to work on a different area.

1. **Download gNATSGO** from the NRCS page linked above and extract it anywhere with enough disk space (the October 2026 release has a 55 GB GeoPackage and a 1.7 GB CONUS raster). NRCS publishes a new release each year, usually in January. The tools do not download the data.
2. **Find the two files you need** in the extracted folder:
   * the GeoPackage, e.g., `gNATSGO_10_01_2026.gpkg`. Its `muaggatt` table holds the soil properties for each map unit key (MUKEY).
   * the MUKEY raster covering your area. `muraster_30m.tif` covers the contiguous United States (EPSG:5070). The folder also holds regional rasters (for example `muraster_30m_Alaska.tif`, `_Hawaii.tif` and `_Puerto_Rico.tif`) in other coordinate systems. The tools convert the project extent to the raster's CRS, but only the CONUS raster has been tested.
3. **Point the tools at them with full paths.** Pass the raster as `--input` and the GeoPackage as `--gpkg` to `swb2-prep-hsg` and `swb2-prep-awc`. They read only the part of the raster that covers your grid, so the files do not need to be copied into this repository. Run `swb2-prep-grid` first, because the grid defines the area to read.
4. **Optionally, save a small subset** of the area with `swb2-prep-gnatsgo` (below) and use that subset in later runs or share it with the project.

The tests that compare the full files with the subset in `data/` look for the full files in the folder named by the `SWB2_PREP_GNATSGO_DIR` environment variable, and skip when it is not set. See `DEVELOPMENT.md`.

Land use comes from the USDA Cropland Data Layer (CDL), and the DEM for the flow direction grid from the USGS 3D Elevation Program (3DEP) in the South Manitou example. See [Third-party data and attribution](#third-party-data-and-attribution).

## Third-party data and attribution

The code in this repository is released under CC0 (see `LICENSE`). The data files in `data/` and the data the tools download belong to their producers and carry their own terms.

| Data | Producer | Used for | Terms |
|------|----------|----------|-------|
| 3D Elevation Program (3DEP) DEM | U.S. Geological Survey | D8 flow direction; downloaded by `swb2-prep-dem`; a 30 m subset for South Manitou is in `data/` | USGS-authored data are in the U.S. public domain; the USGS asks for credit ([USGS copyrights and credits](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits)). |
| Cropland Data Layer (CDL) | USDA National Agricultural Statistics Service | Land use; a subset for South Manitou is in `data/` | Described as public domain; acknowledgment of USDA NASS is requested. Check the [NASS CDL page](https://www.nass.usda.gov/Research_and_Science/Cropland/SARS1a.php) for the current wording. |
| gNATSGO | USDA Natural Resources Conservation Service | HSG and AWC; a subset for South Manitou is in `data/` | See the NRCS gNATSGO page linked under Data sources. Credit NRCS. |

The tools can also use other flow direction or elevation products if you supply them, for example HydroSHEDS. HydroSHEDS version 2 is distributed under CC BY 4.0, which requires attribution. HydroSHEDS version 1 has non-commercial and no-redistribution terms, so version 1 data are not included in this repository. Read the terms of any data you use.
## Running the examples

_The following examples assume that the command-line programs are run from inside the `swb2_prep\examples\south_manitou` directory. Each step has a matching `.cmd` file in that directory._

Every run starts with a line of 70 `-` characters, so the output of each tool is easy to find in the console and in `swb2_prep.log` (written next to `project_options.toml` unless `--no-log` is given). The log reports how many cells are nodata at each stage, how many cells a fill or a floor/ceiling changed, and which map units had no usable value.

### Step 1. Create the SWB grid.

```batch
swb2-prep-grid ^
  --project-options "project_options.toml" ^
  --input-dir "..\..\data" ^
  --polygon "..\..\data\aoi.shp" ^
  --resolution 30 ^
  --epsg EPSG:5070 ^
  --snap outward ^
  --output-shapefile swb_output_grid_extent.shp ^
  --output-dir "output"
```

This first script establishes the coordinate reference system, resolution, and extent for the desired swb2 application files. The grid details are written to a TOML file, and a one-band template GeoTIFF (`swb_grid_template.tif`) is written to the output directory. The remaining command-line utilities expect the TOML file and template to be present, and will return an error if they have not yet been created. In this example the TOML file is called `project_options.toml` and it looks like this:

```toml
#project_options.toml
[project]
crs = "EPSG:5070"
resolution = 30.0
units = "m"

[paths]
input_dir = "E:\\...\\swb2_prep\\data"
output_dir = "E:\\...\\swb2_prep\\examples\\south_manitou\\output"

[aoi]
bbox = []
polygon = "..\\..\\data\\aoi.shp"
polygon_name = ""
polygon_value = ""

[grid]
crs = "EPSG:5070"
proj4 = "+proj=aea +lat_0=23 +lon_0=-96 +lat_1=29.5 +lat_2=45.5 +x_0=0 +y_0=0 +datum=NAD83 +units=m +no_defs +type=crs"
resolution = 30.0
snap = "outward"
source = "aoi_polygon"
xmin_raw = 772994.6515829079
ymin_raw = 2485003.7135628797
xmax_raw = 779770.0854417123
ymax_raw = 2491779.147421684
xmin = 772980.0
ymin = 2484990.0
xmax = 779790.0
ymax = 2491800.0
nx = 227
ny = 227
template_tif = "E:\\...\\swb2_prep\\examples\\south_manitou\\output\\swb_grid_template.tif"

[provenance]
generated_by = "define_swb_grid.py"
generated_on = "2026-05-22T18:50:53+00:00"
version = "0.1.0"
```

Paths for `input_dir`, `output_dir` and `template_tif` are stored as absolute paths. `input_dir` is a record only; the other tools take their input files from `--input` and `--gpkg`.

Running `swb2-prep-grid` again against an existing `project_options.toml` merges into it. Sections written by other tools are kept, and the run stops with an error if the new `[grid]` values conflict with the existing ones.

![swb project area](images/swb_project_area__south_manitou.png)

### Step 2. Generate land use grid.

The code was developed with the USGS Cropland Data Layer (CDL) in mind. It may be applicable to other land use data sources.

```batch
swb2-prep-landuse ^
  --project-options "project_options.toml" ^
  --input "..\..\data\cdl__south_manitou.tif" ^
  --output-dir "output"  ^
  --dtype int16 ^
  --nodata -1 ^
  --water-code 111 ^
  --prefix south_manitou
```

**Open water.** `--water-code 111` (open water in the CDL) finds each connected body of water cells (cells that touch at a corner count as connected) and decides body by body whether it is inactive. SWB2 deactivates any cell with a negative land use value, so inactive water is written as a negative code, by default minus the water code (`-111`). Active water keeps its code (`111`), so you can tell the two apart in the grid.

* `--inactive-water edge` (the default) deactivates bodies that touch the edge of the grid, such as Lake Michigan, and keeps interior bodies, such as an inland lake. `--inactive-water all` deactivates every body, and `none` deactivates none.
* `--inactive-water-min-cells N` also deactivates interior bodies of at least N cells (with the `edge` rule).
* `--inactive-water-code CODE` changes the negative code written for inactive water.

The log lists the water bodies (largest first) with their size, whether they touch the grid edge, and the decision, followed by the number of cells SWB2 will treat as inactive. On the South Manitou example, Lake Michigan (27,115 cells) becomes `-111` and the 304-cell inland lake stays `111`. Check the list: a lake that a rectangular grid cuts off at the edge counts as touching the edge.

**Resampling.** `--resampling` takes `nearest` (default) or `mode` (the most common class under each output cell). Methods that average values, such as `bilinear` and `cubic`, are not offered, because they would create land use codes that do not exist. The HSG tool works the same way.

**Other codes.** `--exclude-codes` sets every cell with the listed codes to nodata (here `-1`), whatever shape they have. Use it for codes that should be inactive everywhere. The log reports how many cells each code affected.

![land use grid](images/landuse_grid__south_manitou.png)

### Optional: subset the gNATSGO data.

The full CONUS gNATSGO files are very large (about 2.7 GB for the MUKEY raster and 63 GB for the GeoPackage). The HSG and AWC tools read only the part that covers the grid, so they can use the full files directly. To keep a small copy of just the area you need (to share a project, or to keep it in a repository), run:

```batch
swb2-prep-gnatsgo ^
  --project-options "project_options.toml" ^
  --input "D:\path\to\muraster_30m.tif" ^
  --gpkg "D:\path\to\gNATSGO_10_01_2026.gpkg" ^
  --output-dir "..\..\data" ^
  --prefix south_manitou
```

This writes `mukey__south_manitou.tif` (the MUKEY raster window, in the source CRS) and `gnatsgo__south_manitou.gpkg` (a `muaggatt` layer with only the MUKEYs found in that window, stored in a `mukey` column). Use them as `--input` and `--gpkg` in Steps 3 and 4. The log reports how many MUKEYs were found in the table.

### Step 3. Generate hydrologic soil group grid.

```batch
swb2-prep-hsg ^
  --project-options "project_options.toml" ^
  --input "..\..\data\mukey__south_manitou.tif" ^
  --gpkg "..\..\data\gnatsgo__south_manitou.gpkg" ^
  --output-dir "output" ^
  --dtype int16 ^
  --nodata -1  ^
  --fill-nodata ^
  --prefix south_manitou
```

`--input` and `--gpkg` may be small files clipped to the project area (as in this example) or the full CONUS gNATSGO files (`muraster_30m.tif` and the gNATSGO GeoPackage). Only the part of the raster that covers the grid template is read, and the log reports how many of its MUKEYs were found in the `muaggatt` table.

HSG codes follow the SWB2 documentation: A=1, B=2, C=3, D=4, A/D=5, B/D=6, C/D=7. Dual-class groups are kept as their own codes, so the SWB2 lookup tables need a column for each code that appears.

Map units with a null or unrecognized HSG value become nodata. The log names each such map unit and its cell count. Two options handle them:

* `--fill-nodata` fills nodata cells with the HSG of the nearest valid cell (after reprojection). `--fill-max-search-dist` limits the search distance in cells (default 250).
* `--hsg-default CODE` assigns one code to those map units instead.

![hydrologic soil group grid](images/hydrologic_soil_group_grid__south_manitou.png)

### Step 4. Generate available water capacity grid.

```batch
swb2-prep-awc ^
  --project-options "project_options.toml" ^
  --input "..\..\data\mukey__south_manitou.tif" ^
  --gpkg "..\..\data\gnatsgo__south_manitou.gpkg" ^
  --output-dir "output" ^
  --dtype float32 ^
  --fill-nodata ^
  --awc-floor 0.6 ^
  --prefix south_manitou
```

AWC is computed in inches per foot from the gNATSGO `aws0150wta` column (150 cm depth), or from `aws0100wta` if that column is missing.

* Map units with a null AWC become nodata, as in the HSG tool. `--fill-nodata` fills them by interpolation from nearby cells (after reprojection, up to `--fill-max-search-dist` cells). `--awc-default VALUE` assigns one AWC to those map units instead.
* `--awc-floor` and `--awc-ceiling` limit valid values. Nodata cells are never changed. The log reports the distribution of AWC values before limiting, and how many cells each limit changes, with the mean and maximum change.
* The floor value of 0.6 in the example is a placeholder, not a sourced number. A floor is useful because SWB2 does not run its Thornthwaite-Mather calculation when soil storage is near zero. Check the logged distribution before choosing a value.

### Optional: download a DEM.

`swb2-prep-dem` downloads a USGS 3D Elevation Program (3DEP) DEM for the area of the grid, so you do not have to find and clip one by hand. It needs network access and the optional `py3dep` package (`pip install py3dep`, or `pip install swb2-prep[dem]`). 3DEP covers the United States; elsewhere, supply your own DEM.

```batch
swb2-prep-dem ^
  --project-options "project_options.toml" ^
  --output-dir "..\..\data" ^
  --resolution auto ^
  --margin 500 ^
  --prefix south_manitou
```

* The area comes from the grid template, widened by `--margin` meters on every side (default 500) so that resampling and flow direction have data past the edge. The request is made in EPSG:5070 (meters) whatever the grid CRS is.
* `--resolution` is `auto` (default), 10, 30 or 60 meters. `auto` picks the coarsest resolution that is not coarser than the grid cells (a 30 m grid gets 30 m, a 90 m or 1 km grid gets 60 m, a grid finer than 10 m gets 10 m). The DEM is written as `<prefix>__dem_3dep__30m.tif` (the number is the resolution) in EPSG:5070, with elevations in meters. It is not aligned to the grid; `swb2-prep-d8` does that.
* The tool estimates the size of the download first, logs it, and stops if it exceeds `--max-cells` (default 100 million cells, about 400 MB), listing the estimate at each resolution. The whole DEM is held in memory, so a state-sized area at 10 or 30 m will not fit; use a coarser resolution or a smaller grid. `py3dep` returns about 1.3 to 1.4 times the requested area, and the estimate allows for that.
* A file `<prefix>__dem_3dep__10m.provenance.json` next to the DEM records the request: bounds, resolution, margin, the `py3dep` version and the date. 3DEP data can change over time, so keep this file with the DEM.
* An existing DEM is not replaced unless you pass `--overwrite`.

The South Manitou example uses a 30 m 3DEP DEM downloaded with this tool (data/south_manitou__dem_3dep__30m.tif and its provenance file; 170 KB), which keeps the example small and the tests offline. A finer DEM resolves more terrain detail. When you give `swb2-prep-d8` a DEM that is finer than the grid, use `--dem-resampling average`, which averages the fine cells under each grid cell. On the example, the 10 m DEM resampled to 30 m leaves 14 land cells without a direction after depression filling, and the 30 m DEM leaves 3 to 4 (down from 415 and 66 without filling). Those cells lie on the shoreline, probably beach cells at lake level, and `swb2-prep-check` lists them.
### Step 5. Generate D8 flow direction grid.

```batch
swb2-prep-d8 ^
  --project-options "project_options.toml" ^
  --input "..\..\data\south_manitou__dem_3dep__30m.tif" ^
  --output-dir "output" ^
  --dtype int16 ^
  --nodata -9999 ^
  --dem-resampling bilinear ^
  --prefix south_manitou
```

The DEM is resampled to the template grid first, then conditioned and used to compute flow direction with `pysheds`, using the SWB2 D8 codes (1, 2, 4, 8, 16, 32, 64, 128). `--dem-resampling` (default `bilinear`) sets how the DEM elevations are resampled; it applies to the elevations only, and the D8 codes are never resampled. Conditioning fills pits, fills depressions and resolves flats, in that order. Cells for which no direction can be computed are written as nodata.

Pits and flats in the DEM (often created by resampling a coarse DEM to a finer grid) would otherwise leave land cells without a direction, which SWB2 would deactivate. On the South Manitou example the filling raises about 3,100 of 51,529 cells by 2.4 m on average (13.8 m at most); the log reports these numbers. Filling also removes real closed basins, such as an inland lake, so every cell drains toward the grid edge or toward nodata cells (water). `--no-fill-depressions` keeps the basins, and `--no-resolve-flats` skips the last step. Run `swb2-prep-check` afterwards to confirm that no land cell is left without a direction.

### Step 6. Check that the grids agree.

```batch
swb2-prep-check ^
  --project-options "project_options.toml" ^
  --output-dir "output" ^
  --prefix south_manitou
```

SWB2 deactivates a cell if any one grid says so, so a gap in the HSG, AWC or D8 grid removes a cell even where the land use is valid. This tool reads the grids by their standard names in `--output-dir` (or the files named with `--landuse`, `--hsg`, `--awc` and `--d8`) and compares them. The land use grid is required. A missing HSG, AWC or D8 grid is skipped with a warning.

The log reports, for each grid, how many cells it makes inactive and how many of those the land use grid keeps, lists the first such cells with their row, column and map coordinates, and gives the number of cells SWB2 will simulate. On the South Manitou example it reports the 66 land cells that have no D8 direction.

* The tool writes `<prefix>__active_cell_check__30m.tif` (skip with `--no-mask`) for use in a GIS. Cell values: `0` active in every grid, `1` inactive in the land use grid (expected, such as open water), `2` or more = a cell the land use keeps that other grids remove. The value is the sum of `2` (HSG), `4` (AWC) and `8` (D8), so `8` means only D8 removes the cell and `10` means HSG and D8.
* Exit code: `0` all grids agree, `1` cells were lost beyond land use, `2` the check could not run (missing or misaligned input). `--report-only` makes a result of `1` exit with `0`.
* The tool also warns when a grid declares a nodata value that SWB2 would not treat as inactive (SWB2 ignores the header and only looks at cell values; for example, a land use nodata value of `0` leaves those cells active).
## How SWB2 uses nodata values

SWB2 ignores the `NODATA_value` line in the header of an Arc ASCII grid. A cell is inactive if any of these is true:

* the land use value is less than 0
* the hydrologic soil group is less than 1
* the AWC is less than 0 (when an AWC grid is supplied)
* the D8 flow direction is less than 0 (when a flow direction grid is supplied)

For that reason, any negative nodata value works. The tools are designed so that the land use grid decides which cells are inactive (for example, open water such as Lake Michigan), while the HSG, AWC and D8 grids have a value in every cell the land use grid keeps. Check the logs and the grids after each run: a nodata cell in the HSG, AWC or D8 grid deactivates the cell in SWB2, even where the land use grid is valid.

## Not yet implemented

* `swb2-prep-control`: generation of an SWB2 control file.
* Plotting of the output grids. The images above were made by hand.
