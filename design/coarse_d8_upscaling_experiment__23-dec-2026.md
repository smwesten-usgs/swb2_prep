# Coarse-grid flow direction: experiment, 23 December 2026

Question: for statewide SWB models (grid cells of 250 m to 1 km), is it better to compute
D8 flow direction at fine resolution and resample it, or to compute it directly on a
coarse DEM?

## Method

* Area: a 60 km square of inland southwest Michigan (St. Joseph River basin), 2000 x 2000
  cells at 30 m, 3DEP 30 m DEM fetched with `swb2-prep-dem`.
* Fine D8: pysheds, fill pits, fill depressions, resolve flats, SWB2 direction codes.
* Three ways to make a coarse D8 grid at 270 m, 510 m and 990 m (blocks of 9, 17, 33 cells):
  * **A. Mode:** the most common fine direction code inside each block.
  * **B. Outlet tracing:** take the fine cell with the largest drainage area in the block,
    follow the fine flow directions until the path leaves the block, and use the
    direction of the neighboring block it enters.
  * **C. Direct:** average the DEM over each block, then condition it and compute D8 at the
    coarse resolution.
* Reference ("truth"): for each coarse cell, the largest fine drainage area inside its block.
* Scores: cells that are part of a loop (never reached when accumulating; the cells that drain
  into a loop are additional and are not counted), rank correlation of
  predicted and reference drainage area, and the overlap of the top 5% of cells (the main streams).

## Results

| Grid | Method | Cells in loops | Rank correlation | Median abs. log10 ratio | Top-5% overlap |
|---|---|---|---|---|---|
| 270 m | A mode | 5,715 | 0.639 | 0.285 | 0.189 |
| 270 m | B outlet tracing | 0 | 0.916 | 0.116 | 0.910 |
| 270 m | C direct | 0 | 0.598 | 0.315 | 0.335 |
| 510 m | A mode | 2,096 | 0.611 | 0.287 | 0.158 |
| 510 m | B outlet tracing | 0 | 0.910 | 0.117 | 0.791 |
| 510 m | C direct | 0 | 0.598 | 0.306 | 0.330 |
| 990 m | A mode | 618 | 0.569 | 0.301 | 0.169 |
| 990 m | B outlet tracing | 0 | 0.893 | 0.131 | 0.825 |
| 990 m | C direct | 0 | 0.582 | 0.309 | 0.288 |

## What it suggests

* **Do not use the mode of the direction codes.** It makes loops (cells that drain in
  circles), thousands of them at 270 m, so water would never leave those areas.
* **Outlet tracing keeps the fine network** (no loops, rank correlation about 0.9, main
  streams largely preserved). Computing D8 directly on a block-averaged DEM does not
  (correlation about 0.6, main streams mostly lost).
* So "compute D8 at fine resolution, then upscale" is better than "compute D8 on a coarse
  DEM", provided the upscaling follows the flow paths (method B) and does not vote on codes.

## Limits of the experiment

* The reference comes from the same fine network that method B is built from, so the scores
  measure fidelity to the 30 m network, not agreement with real streams (NHD flowlines would
  be an independent check).
* One area, one region, 3DEP 30 m only. Rank correlation is computed over about 49,000
  (270 m) to 3,600 (990 m) coarse cells.
* Cells with no direction in B (521 at 270 m) include blocks whose outlet leaves the area
  and blocks that end in a sink; they were not separated.
* The fine step is expensive: pysheds at 30 m over a state is about 640 million cells. A
  statewide run would need to work in tiles or start from an existing flow-direction product.
* The experiment script lived in a temporary folder and is not part of the repository.

## Open decisions

* Build an upscaling step (method B) into `swb2-prep-d8`, or a separate tool?
* Fine-resolution source for states: compute it, or use a published flow-direction grid
  (to be checked: NHDPlus and HydroSHEDS products; not verified in this session).