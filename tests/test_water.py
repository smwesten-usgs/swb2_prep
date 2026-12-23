"""Tests for swb2_prep.common.water."""

from __future__ import annotations

import numpy as np
import pytest

from swb2_prep.common.water import (
    INACTIVE_WATER_RULE_ALL,
    INACTIVE_WATER_RULE_EDGE,
    INACTIVE_WATER_RULE_NONE,
    REASON_KEPT_INTERIOR,
    REASON_LARGE_BODY,
    REASON_TOUCHES_EDGE,
    classify_water_bodies,
    inactive_water_mask,
)

WATER_CODE = 111
LAND_CODE = 1


def _grid_with_lake_and_pond() -> np.ndarray:
    """10 x 10 land grid with a 'lake' on the left edge and an interior 'pond'.

    The lake is columns 0-2 of rows 0-9 (30 cells). The pond is a 2 x 2 block
    at rows 4-5, columns 6-7 (4 cells).
    """
    grid = np.full((10, 10), LAND_CODE, dtype=float)
    grid[:, 0:3] = WATER_CODE
    grid[4:6, 6:8] = WATER_CODE
    return grid


def test_edge_rule_deactivates_only_the_body_touching_the_edge():
    grid = _grid_with_lake_and_pond()

    labels, bodies = classify_water_bodies(grid, WATER_CODE, INACTIVE_WATER_RULE_EDGE)

    assert [body.cell_count for body in bodies] == [30, 4]
    lake, pond = bodies
    assert lake.inactive and lake.touches_grid_edge and lake.reason == REASON_TOUCHES_EDGE
    assert not pond.inactive and not pond.touches_grid_edge and pond.reason == REASON_KEPT_INTERIOR
    mask = inactive_water_mask(labels, bodies)
    assert int(mask.sum()) == 30
    assert not mask[4, 6]


def test_size_limit_deactivates_a_large_interior_body():
    grid = _grid_with_lake_and_pond()

    _labels, bodies = classify_water_bodies(
        grid, WATER_CODE, INACTIVE_WATER_RULE_EDGE, min_inactive_cells=4
    )

    pond = bodies[1]
    assert pond.inactive
    assert pond.reason == REASON_LARGE_BODY


def test_size_limit_above_body_size_keeps_the_pond():
    grid = _grid_with_lake_and_pond()

    _labels, bodies = classify_water_bodies(
        grid, WATER_CODE, INACTIVE_WATER_RULE_EDGE, min_inactive_cells=5
    )

    assert not bodies[1].inactive


def test_rule_all_deactivates_every_body():
    grid = _grid_with_lake_and_pond()

    labels, bodies = classify_water_bodies(grid, WATER_CODE, INACTIVE_WATER_RULE_ALL)

    assert all(body.inactive for body in bodies)
    assert int(inactive_water_mask(labels, bodies).sum()) == 34


def test_rule_none_deactivates_nothing():
    grid = _grid_with_lake_and_pond()

    labels, bodies = classify_water_bodies(grid, WATER_CODE, INACTIVE_WATER_RULE_NONE)

    assert not any(body.inactive for body in bodies)
    assert int(inactive_water_mask(labels, bodies).sum()) == 0


def test_diagonal_water_cells_form_one_body():
    grid = np.full((5, 5), LAND_CODE, dtype=float)
    grid[1, 1] = WATER_CODE
    grid[2, 2] = WATER_CODE

    _labels, bodies = classify_water_bodies(grid, WATER_CODE)

    assert len(bodies) == 1
    assert bodies[0].cell_count == 2


def test_nan_cells_are_not_water():
    grid = np.full((4, 4), np.nan)
    grid[1, 1] = WATER_CODE

    _labels, bodies = classify_water_bodies(grid, WATER_CODE)

    assert [body.cell_count for body in bodies] == [1]


def test_grid_without_water_gives_no_bodies():
    grid = np.full((4, 4), LAND_CODE, dtype=float)

    labels, bodies = classify_water_bodies(grid, WATER_CODE)

    assert bodies == []
    assert int(labels.sum()) == 0


def test_unknown_rule_raises_value_error():
    with pytest.raises(ValueError, match="Unknown inactive-water rule"):
        classify_water_bodies(np.zeros((3, 3)), WATER_CODE, rule="coast")


def test_non_2d_input_raises_value_error():
    with pytest.raises(ValueError, match="2-D"):
        classify_water_bodies(np.zeros(5), WATER_CODE)


def test_min_inactive_cells_below_one_raises_value_error():
    with pytest.raises(ValueError, match="at least 1"):
        classify_water_bodies(np.zeros((3, 3)), WATER_CODE, min_inactive_cells=0)
