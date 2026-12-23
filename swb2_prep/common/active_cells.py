"""Compare which cells each processed grid leaves active in SWB2.

SWB2 treats a cell as inactive if any input grid says so:

* land use value less than 0
* hydrologic soil group less than 1
* available water capacity less than 0 (when an AWC grid is supplied)
* D8 flow direction less than 0 (when a flow direction grid is supplied)

The land use grid is meant to decide which cells are inactive (for example open
water). The other grids should have a valid value wherever land use does. The
functions here find the cells where that is not true. They work on plain NumPy
arrays and know nothing about files or command lines.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

GRID_LANDUSE = "landuse"
GRID_HSG = "hsg"
GRID_AWC = "awc"
GRID_D8 = "d8"

# A cell is inactive in SWB2 when the grid value is below this limit.
INACTIVE_BELOW_VALUE = {
    GRID_LANDUSE: 0,
    GRID_HSG: 1,
    GRID_AWC: 0,
    GRID_D8: 0,
}

# Codes written to the check raster.
CHECK_CODE_ACTIVE = 0
CHECK_CODE_LANDUSE_INACTIVE = 1
# A cell the land use keeps but another grid removes gets the sum of these flags.
CHECK_FLAG_BY_GRID = {
    GRID_HSG: 2,
    GRID_AWC: 4,
    GRID_D8: 8,
}


@dataclass(frozen=True)
class ActiveCellSummary:
    """Counts of active and inactive cells for a set of grids.

    Attributes:
        total_cells: Number of cells in each grid.
        inactive_by_grid: Cells each grid makes inactive (NaN counts as inactive).
        lost_by_grid: Cells the land use keeps that this grid makes inactive.
            The land use grid itself is not listed.
        lost_cell_count: Cells the land use keeps that at least one other grid
            makes inactive. These are the cells to investigate.
        simulated_cell_count: Cells active in every grid, which SWB2 will simulate.
    """

    total_cells: int
    inactive_by_grid: dict[str, int]
    lost_by_grid: dict[str, int]
    lost_cell_count: int
    simulated_cell_count: int


def inactive_cells(grid_name: str, values: np.ndarray) -> np.ndarray:
    """Return a mask of the cells SWB2 treats as inactive for one grid.

    Args:
        grid_name: One of ``'landuse'``, ``'hsg'``, ``'awc'``, ``'d8'``.
        values: 2-D array of grid values. NaN cells count as inactive.

    Returns:
        Boolean array, True where the cell is inactive.

    Raises:
        ValueError: If ``grid_name`` is not a known grid.
    """
    if grid_name not in INACTIVE_BELOW_VALUE:
        raise ValueError(
            f"Unknown grid name {grid_name!r}; choose from {tuple(INACTIVE_BELOW_VALUE)}."
        )
    return np.isnan(values) | (values < INACTIVE_BELOW_VALUE[grid_name])


def nodata_value_is_ineffective(grid_name: str, nodata_value: float | None) -> bool:
    """Tell whether a declared nodata value would NOT deactivate a cell in SWB2.

    SWB2 ignores the nodata value in the file header and only looks at the cell
    value, so a nodata value such as 0 in a land use grid leaves those cells active.

    Args:
        grid_name: One of ``'landuse'``, ``'hsg'``, ``'awc'``, ``'d8'``.
        nodata_value: Nodata value declared in the file, or None.

    Returns:
        True if cells holding ``nodata_value`` would stay active in SWB2.
        False if there is no nodata value or it deactivates cells.
    """
    if nodata_value is None or np.isnan(nodata_value):
        return False
    return not nodata_value < INACTIVE_BELOW_VALUE[grid_name]


def _validate_grids(grids: dict[str, np.ndarray]) -> None:
    """Check that the land use grid is present and all grids have one shape.

    Args:
        grids: Grid arrays keyed by grid name.

    Raises:
        ValueError: If land use is missing, a name is unknown, or shapes differ.
    """
    if GRID_LANDUSE not in grids:
        raise ValueError("The land use grid is required.")
    unknown_names = set(grids) - set(INACTIVE_BELOW_VALUE)
    if unknown_names:
        raise ValueError(f"Unknown grid names: {sorted(unknown_names)}.")
    shapes = {name: values.shape for name, values in grids.items()}
    if len(set(shapes.values())) != 1:
        raise ValueError(f"Grids differ in shape: {shapes}.")


def summarize_active_cells(grids: dict[str, np.ndarray]) -> ActiveCellSummary:
    """Count inactive cells per grid and the cells lost beyond land use.

    Args:
        grids: 2-D arrays keyed by grid name. ``'landuse'`` is required; ``'hsg'``,
            ``'awc'`` and ``'d8'`` are optional. All arrays must have the same shape.

    Returns:
        An :class:`ActiveCellSummary`.

    Raises:
        ValueError: If land use is missing, a grid name is unknown, or shapes differ.
    """
    _validate_grids(grids)
    masks = {name: inactive_cells(name, values) for name, values in grids.items()}
    landuse_active = ~masks[GRID_LANDUSE]

    lost_by_grid = {
        name: int((landuse_active & mask).sum())
        for name, mask in masks.items()
        if name != GRID_LANDUSE
    }
    any_inactive = np.logical_or.reduce(list(masks.values()))
    lost_any = landuse_active & any_inactive

    return ActiveCellSummary(
        total_cells=int(grids[GRID_LANDUSE].size),
        inactive_by_grid={name: int(mask.sum()) for name, mask in masks.items()},
        lost_by_grid=lost_by_grid,
        lost_cell_count=int(lost_any.sum()),
        simulated_cell_count=int((~any_inactive).sum()),
    )


def build_check_codes(grids: dict[str, np.ndarray]) -> np.ndarray:
    """Build a raster that shows where the grids disagree about active cells.

    Cell codes:

    * 0: active in every grid.
    * 1: inactive in the land use grid (the expected reason, such as open water).
    * 2 or more: the land use keeps the cell but other grids remove it. The code
      is the sum of ``2`` (HSG), ``4`` (AWC) and ``8`` (D8) for each grid that
      removes it, so ``8`` means only D8 removes the cell and ``10`` means HSG and D8.

    Args:
        grids: 2-D arrays keyed by grid name, as for :func:`summarize_active_cells`.

    Returns:
        ``uint8`` array with the shape of the grids.

    Raises:
        ValueError: If land use is missing, a grid name is unknown, or shapes differ.
    """
    _validate_grids(grids)
    landuse_inactive = inactive_cells(GRID_LANDUSE, grids[GRID_LANDUSE])
    codes = np.full(grids[GRID_LANDUSE].shape, CHECK_CODE_ACTIVE, dtype=np.uint8)
    for name, flag in CHECK_FLAG_BY_GRID.items():
        if name in grids:
            removes_cell = inactive_cells(name, grids[name]) & ~landuse_inactive
            codes[removes_cell] += flag
    codes[landuse_inactive] = CHECK_CODE_LANDUSE_INACTIVE
    return codes


def describe_check_code(code: int) -> str:
    """Name the grids that remove a cell, for a check code of 2 or more.

    Args:
        code: Check code from :func:`build_check_codes`.

    Returns:
        Text such as ``'d8'`` or ``'hsg+d8'``. Empty if no flag is set.
    """
    names = [name for name, flag in CHECK_FLAG_BY_GRID.items() if code & flag]
    return "+".join(names)
