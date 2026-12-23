"""Tests for swb2_prep.common.utils."""

from __future__ import annotations

import pytest
from pyproj import CRS

from swb2_prep.common.utils import crs_equal


def test_crs_equal_true_for_same_crs_in_different_forms():
    """An EPSG string and the equivalent pyproj.CRS compare as equal."""
    assert crs_equal("EPSG:5070", CRS.from_epsg(5070))


def test_crs_equal_false_for_different_valid_crs():
    """Two valid but different CRS give False, not an error."""
    assert crs_equal("EPSG:5070", "EPSG:4326") is False


def test_crs_equal_raises_value_error_for_unparseable_first_crs():
    """An unparseable first CRS raises ValueError naming the argument and value."""
    with pytest.raises(ValueError, match=r"first CRS.*not a crs"):
        crs_equal("not a crs", "EPSG:5070")


def test_crs_equal_raises_value_error_for_unparseable_second_crs():
    """An unparseable second CRS raises ValueError naming the argument and value."""
    with pytest.raises(ValueError, match=r"second CRS.*EPSG:12345678"):
        crs_equal("EPSG:5070", "EPSG:12345678")


def test_crs_equal_raises_value_error_for_missing_crs():
    """A missing CRS (None), such as a raster without georeferencing, raises ValueError."""
    with pytest.raises(ValueError, match="second CRS"):
        crs_equal("EPSG:5070", None)
