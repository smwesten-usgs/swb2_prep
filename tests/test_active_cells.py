"""Tests for swb2_prep.common.active_cells."""

from __future__ import annotations

import numpy as np
import pytest

from swb2_prep.common.active_cells import (
    CHECK_CODE_ACTIVE,
    CHECK_CODE_LANDUSE_INACTIVE,
    build_check_codes,
    describe_check_code,
    inactive_cells,
    nodata_value_is_ineffective,
    summarize_active_cells,
)


def _example_grids() -> dict[str, np.ndarray]:
    """4 x 3 grids with known problems.

    Land use: first row inactive (-111, expected water).
    HSG: cell (1, 0) is nodata (-1), a cell the land use keeps.
    AWC: all valid.
    D8: cell (1, 0) and cell (2, 2) are nodata (-9999); (0, 1) too, but that cell is
    already inactive in land use.
    """
    landuse = np.full((4, 3), 21.0)
    landuse[0, :] = -111
    hsg = np.full((4, 3), 2.0)
    hsg[1, 0] = -1
    awc = np.full((4, 3), 1.5)
    d8 = np.full((4, 3), 16.0)
    d8[1, 0] = -9999
    d8[2, 2] = -9999
    d8[0, 1] = -9999
    return {"landuse": landuse, "hsg": hsg, "awc": awc, "d8": d8}


def test_inactive_cells_uses_the_swb2_limit_of_each_grid():
    values = np.array([0.0, 1.0, -1.0, np.nan])

    assert inactive_cells("landuse", values).tolist() == [False, False, True, True]
    assert inactive_cells("hsg", values).tolist() == [True, False, True, True]


def test_inactive_cells_rejects_unknown_grid_name():
    with pytest.raises(ValueError, match="Unknown grid name"):
        inactive_cells("slope", np.zeros((2, 2)))


def test_summary_counts_cells_lost_beyond_land_use():
    summary = summarize_active_cells(_example_grids())

    assert summary.total_cells == 12
    assert summary.inactive_by_grid == {"landuse": 3, "hsg": 1, "awc": 0, "d8": 3}
    assert summary.lost_by_grid == {"hsg": 1, "awc": 0, "d8": 2}
    assert summary.lost_cell_count == 2
    assert summary.simulated_cell_count == 12 - 3 - 2


def test_summary_works_with_only_land_use():
    grids = {"landuse": np.array([[1.0, -1.0], [2.0, 3.0]])}

    summary = summarize_active_cells(grids)

    assert summary.lost_by_grid == {}
    assert summary.lost_cell_count == 0
    assert summary.simulated_cell_count == 3


def test_check_codes_mark_expected_and_unexpected_cells():
    codes = build_check_codes(_example_grids())

    assert codes.dtype == np.uint8
    assert (codes[0, :] == CHECK_CODE_LANDUSE_INACTIVE).all()
    assert codes[1, 0] == 2 + 8
    assert codes[2, 2] == 8
    assert codes[1, 1] == CHECK_CODE_ACTIVE


def test_describe_check_code_names_the_grids():
    assert describe_check_code(8) == "d8"
    assert describe_check_code(10) == "hsg+d8"
    assert describe_check_code(1) == ""


def test_missing_land_use_raises_value_error():
    with pytest.raises(ValueError, match="land use grid is required"):
        summarize_active_cells({"hsg": np.ones((2, 2))})


def test_shape_mismatch_raises_value_error():
    grids = {"landuse": np.ones((2, 2)), "hsg": np.ones((3, 3))}

    with pytest.raises(ValueError, match="differ in shape"):
        summarize_active_cells(grids)


def test_unknown_grid_name_in_dict_raises_value_error():
    grids = {"landuse": np.ones((2, 2)), "slope": np.ones((2, 2))}

    with pytest.raises(ValueError, match="Unknown grid names"):
        build_check_codes(grids)


@pytest.mark.parametrize(
    "grid_name, nodata_value, expected",
    [
        ("landuse", -1.0, False),
        ("landuse", 0.0, True),
        ("hsg", 0.0, False),
        ("hsg", 1.0, True),
        ("awc", -9999.0, False),
        ("awc", None, False),
        ("d8", np.nan, False),
    ],
)
def test_nodata_value_is_ineffective(grid_name, nodata_value, expected):
    assert nodata_value_is_ineffective(grid_name, nodata_value) is expected
