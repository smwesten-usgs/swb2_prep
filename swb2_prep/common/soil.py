# -*- coding: utf-8 -*-
"""
Soil utilities for SWB2-prep: hydrologic soil group (HSG) and available water
capacity (AWC) lookup and reclassification.

This module provides reusable functions for reading the muaggatt table from a
gNATSGO GeoPackage and mapping MUKEY values to numeric HSG codes or continuous
AWC values (inches per foot).
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Union

import geopandas as gpd
import numpy as np
import pandas as pd

from swb2_prep.common.utils import PathLike

__all__ = [
    "HSG_MAPPING",
    "read_hsg_lookup",
    "list_unmapped_hsg_units",
    "reclassify_mukey_to_hsg",
    "read_awc_lookup",
    "list_unmapped_awc_units",
    "reclassify_mukey_to_awc",
]

HSG_MAPPING: Dict[str, int] = {
    "A": 1,
    "B": 2,
    "C": 3,
    "D": 4,
    "A/D": 5,
    "B/D": 6,
    "C/D": 7,
}
"""Mapping of HSG string codes to integer values used in SWB2 grids."""

def _read_hsg_table(gpkg_path: PathLike) -> pd.DataFrame:
    """Read the muaggatt table and attach a numeric HSG code to each MUKEY.

    Raw HSG strings are stripped of whitespace and upper-cased before they are
    matched against :data:`HSG_MAPPING`. Null or unrecognized strings get a
    numeric code of NaN; no default code is assumed here.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.
            The GeoPackage FID is expected to equal the MUKEY value.

    Returns:
        DataFrame with columns ``MUKEY`` (uint32), ``musym`` and ``muname``
        (when present in the table), ``hsg_raw`` (original value) and
        ``hsg_numeric`` (float; NaN when the raw value is null or unrecognized).

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
        KeyError: If no recognized HSG column is found in muaggatt.
    """
    gpkg_path = Path(gpkg_path)
    if not gpkg_path.exists():
        raise FileNotFoundError(f"GeoPackage not found: {gpkg_path}")

    muaggatt = gpd.read_file(
        gpkg_path,
        layer="muaggatt",
        fid_as_index=True,
        ignore_geometry=True,
        use_arrow=True,
    )

    # Derive MUKEY from the FID index
    muaggatt["MUKEY"] = pd.to_numeric(muaggatt.index, errors="coerce")
    muaggatt = muaggatt.dropna(subset=["MUKEY"])
    muaggatt["MUKEY"] = muaggatt["MUKEY"].astype(np.uint32)

    # Locate HSG column (case-insensitive)
    hsg_col = _find_hsg_column(muaggatt.columns)
    if hsg_col is None:
        raise KeyError(
            "Could not find a hydrologic soil group column in muaggatt "
            "(expected one of: hydgrpdcd, hydrolgrp)."
        )

    muaggatt["hsg_raw"] = muaggatt[hsg_col]
    normalized_strings = muaggatt["hsg_raw"].astype("string").str.strip().str.upper()
    muaggatt["hsg_numeric"] = pd.to_numeric(
        normalized_strings.map(HSG_MAPPING), errors="coerce"
    )

    columns_to_keep = ["MUKEY", "musym", "muname", "hsg_raw", "hsg_numeric"]
    return muaggatt[[c for c in columns_to_keep if c in muaggatt.columns]].reset_index(drop=True)


def read_hsg_lookup(
    gpkg_path: PathLike,
    default_code: Optional[int] = None,
) -> Dict[int, int]:
    """Read the muaggatt table from a gNATSGO GeoPackage and build a MUKEY-to-HSG lookup.

    Map units whose HSG value is null or not in :data:`HSG_MAPPING` are left
    out of the lookup, so :func:`reclassify_mukey_to_hsg` assigns them the
    nodata value. Pass ``default_code`` to assign a specific code to them
    instead. Use :func:`list_unmapped_hsg_units` to see which map units are
    affected.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.
            The GeoPackage FID is expected to equal the MUKEY value.
        default_code: HSG code to assign to map units with a null or
            unrecognized HSG value. ``None`` (the default) leaves them out.

    Returns:
        Dictionary mapping MUKEY (uint32) to numeric HSG code (int).

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
        KeyError: If no recognized HSG column is found in muaggatt.
    """
    hsg_table = _read_hsg_table(gpkg_path)

    numeric_codes = hsg_table["hsg_numeric"]
    if default_code is not None:
        numeric_codes = numeric_codes.fillna(default_code)

    has_code = numeric_codes.notna()
    return dict(
        zip(hsg_table.loc[has_code, "MUKEY"], numeric_codes[has_code].astype(int))
    )


def list_unmapped_hsg_units(gpkg_path: PathLike) -> pd.DataFrame:
    """List map units whose HSG value is null or not in :data:`HSG_MAPPING`.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.

    Returns:
        DataFrame with columns ``MUKEY``, ``musym`` and ``muname`` (when
        present in the table) and ``hsg_raw``, one row per unmapped map unit.

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
        KeyError: If no recognized HSG column is found in muaggatt.
    """
    hsg_table = _read_hsg_table(gpkg_path)
    unmapped = hsg_table[hsg_table["hsg_numeric"].isna()]
    return unmapped.drop(columns=["hsg_numeric"]).reset_index(drop=True)

def reclassify_mukey_to_hsg(
    mukey_array: np.ndarray,
    lookup: Dict[int, int],
    nodata_value: int = -1,
) -> np.ndarray:
    """Reclassify a MUKEY array to HSG integer codes using a lookup dictionary.

    Args:
        mukey_array: 2-D numpy array of MUKEY values (typically uint32).
        lookup: Dictionary mapping MUKEY to HSG code, as returned by
            :func:`read_hsg_lookup`.
        nodata_value: Value assigned to pixels with no matching MUKEY in the
            lookup (default ``-1``).

    Returns:
        2-D numpy array (int16) of HSG codes with the same shape as the input.
    """
    output = np.full(mukey_array.shape, nodata_value, dtype=np.int16)

    for mukey in np.unique(mukey_array):
        code = lookup.get(int(mukey))
        if code is not None:
            output[mukey_array == mukey] = code

    return output


def _find_hsg_column(columns: pd.Index) -> Union[str, None]:
    """Return the first matching HSG column name (case-insensitive).

    Args:
        columns: Column index from a DataFrame.

    Returns:
        The matched column name, or ``None`` if no match is found.
    """
    candidates = {"hydgrpdcd", "hydrolgrp"}
    lower_map = {c.lower(): c for c in columns}
    for name in candidates:
        if name in lower_map:
            return lower_map[name]
    return None



def _read_awc_table(gpkg_path: PathLike) -> pd.DataFrame:
    """Read the muaggatt table and compute AWC (inches per foot) for each MUKEY.

    AWC is computed from ``aws0150wta`` (total inches over 150 cm depth); if
    that column is unavailable, ``aws0100wta`` (100 cm) is used. Map units with
    a null value get an AWC of NaN; no default value is assumed here.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.
            The GeoPackage FID is expected to equal the MUKEY value.

    Returns:
        DataFrame with columns ``MUKEY`` (uint32), ``musym`` and ``muname``
        (when present in the table) and ``awc_in_per_ft`` (float32; NaN when
        the source value is null).

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
        KeyError: If neither ``aws0150wta`` nor ``aws0100wta`` is found in muaggatt.
    """
    gpkg_path = Path(gpkg_path)
    if not gpkg_path.exists():
        raise FileNotFoundError(f"GeoPackage not found: {gpkg_path}")

    muaggatt = gpd.read_file(
        gpkg_path,
        layer="muaggatt",
        fid_as_index=True,
        ignore_geometry=True,
        use_arrow=True,
    )

    # Derive MUKEY from the FID index
    muaggatt["MUKEY"] = pd.to_numeric(muaggatt.index, errors="coerce")
    muaggatt = muaggatt.dropna(subset=["MUKEY"]).copy()
    muaggatt["MUKEY"] = muaggatt["MUKEY"].astype(np.uint32)

    # Compute AWC (inches per foot)
    if "aws0150wta" in muaggatt.columns:
        muaggatt["awc_in_per_ft"] = (
            muaggatt["aws0150wta"].astype(float) / 150.0
        ) * 12.0
    elif "aws0100wta" in muaggatt.columns:
        muaggatt["awc_in_per_ft"] = (
            muaggatt["aws0100wta"].astype(float) / 100.0
        ) * 12.0
    else:
        raise KeyError(
            "Could not find AWS columns in muaggatt "
            "(expected one of: aws0150wta, aws0100wta)."
        )

    muaggatt["awc_in_per_ft"] = muaggatt["awc_in_per_ft"].astype(np.float32)

    columns_to_keep = ["MUKEY", "musym", "muname", "awc_in_per_ft"]
    return muaggatt[[c for c in columns_to_keep if c in muaggatt.columns]].reset_index(drop=True)


def read_awc_lookup(
    gpkg_path: PathLike,
    default_value: Optional[float] = None,
) -> Dict[int, float]:
    """Read the muaggatt table from a gNATSGO GeoPackage and build a MUKEY-to-AWC lookup.

    AWC is computed as inches per foot. The function prefers ``aws0150wta``
    (total inches over 150 cm depth); if unavailable, falls back to
    ``aws0100wta`` (total inches over 100 cm depth).

    Map units whose AWC is null are left out of the lookup, so
    :func:`reclassify_mukey_to_awc` assigns them the nodata value. Pass
    ``default_value`` to assign a specific AWC to them instead. Use
    :func:`list_unmapped_awc_units` to see which map units are affected.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.
            The GeoPackage FID is expected to equal the MUKEY value.
        default_value: AWC (inches/foot) to assign to map units with a null
            AWC. ``None`` (the default) leaves them out.

    Returns:
        Dictionary mapping MUKEY (uint32) to AWC in inches/foot (float32).

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
        KeyError: If neither ``aws0150wta`` nor ``aws0100wta`` is found in muaggatt.
    """
    awc_table = _read_awc_table(gpkg_path)

    awc_values = awc_table["awc_in_per_ft"]
    if default_value is not None:
        awc_values = awc_values.fillna(np.float32(default_value))

    has_value = awc_values.notna()
    return dict(zip(awc_table.loc[has_value, "MUKEY"], awc_values[has_value].astype(np.float32)))


def list_unmapped_awc_units(gpkg_path: PathLike) -> pd.DataFrame:
    """List map units whose AWC value is null.

    Args:
        gpkg_path: Path to a GeoPackage containing a ``muaggatt`` layer.

    Returns:
        DataFrame with columns ``MUKEY`` and, when present in the table,
        ``musym`` and ``muname``; one row per map unit with a null AWC.

    Raises:
        FileNotFoundError: If ``gpkg_path`` does not exist.
        KeyError: If neither ``aws0150wta`` nor ``aws0100wta`` is found in muaggatt.
    """
    awc_table = _read_awc_table(gpkg_path)
    unmapped = awc_table[awc_table["awc_in_per_ft"].isna()]
    return unmapped.drop(columns=["awc_in_per_ft"]).reset_index(drop=True)


def reclassify_mukey_to_awc(
    mukey_array: np.ndarray,
    lookup: Dict[int, float],
    nodata_value: float = -1.0,
) -> np.ndarray:
    """Reclassify a MUKEY array to AWC values (inches/foot) using a lookup dictionary.

    Args:
        mukey_array: 2-D numpy array of MUKEY values (typically uint32).
        lookup: Dictionary mapping MUKEY to AWC value, as returned by
            :func:`read_awc_lookup`.
        nodata_value: Value assigned to pixels with no matching MUKEY in the
            lookup (default ``-1.0``).

    Returns:
        2-D numpy array (float32) of AWC values with the same shape as the input.
    """
    output = np.full(mukey_array.shape, nodata_value, dtype=np.float32)

    for mukey in np.unique(mukey_array):
        val = lookup.get(int(mukey))
        if val is not None:
            output[mukey_array == mukey] = val

    return output
