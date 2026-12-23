"""Common utilities for SWB2-prep."""

from __future__ import annotations

from pathlib import Path

from pyproj import CRS
from pyproj.exceptions import CRSError

# ---- Type aliases (used across modules) ----
CRSLike = str | dict | CRS
PathLike = str | Path


def crs_equal(a: CRSLike, b: CRSLike) -> bool:
    """Return True if two CRS definitions are equivalent.

    An unparseable CRS is an error, not a "not equal" result, so that a typo in
    a CRS string or a raster with no CRS is reported instead of being treated as
    a different CRS.

    Args:
        a: First CRS (EPSG string, PROJ dict, or pyproj.CRS).
        b: Second CRS (EPSG string, PROJ dict, or pyproj.CRS).

    Returns:
        True if the CRS are equal according to pyproj.CRS.equals; False if both
        are valid but different.

    Raises:
        ValueError: If either CRS cannot be parsed. The message names the
            argument and shows the value that failed; the original pyproj error
            is chained as the cause.
    """
    first_crs = _parse_crs(a, argument_name="first CRS")
    second_crs = _parse_crs(b, argument_name="second CRS")
    return first_crs.equals(second_crs)


def _parse_crs(crs_definition: CRSLike, argument_name: str) -> CRS:
    """Convert a CRS definition to a pyproj.CRS, with a clear error on failure.

    Args:
        crs_definition: EPSG string, PROJ dict, or pyproj.CRS.
        argument_name: Description of the argument, used in the error message.

    Returns:
        The parsed pyproj.CRS.

    Raises:
        ValueError: If ``crs_definition`` cannot be parsed.
    """
    try:
        return CRS.from_user_input(crs_definition)
    except CRSError as error:
        raise ValueError(
            f"Could not parse the {argument_name}: {crs_definition!r} ({error})"
        ) from error