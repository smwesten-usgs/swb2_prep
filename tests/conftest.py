# SPDX-License-Identifier: CC0-1.0
"""Shared pytest fixtures."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Callable, Optional, Sequence

import pandas as pd
import pytest

pyogrio = pytest.importorskip("pyogrio")

MakeMuaggattGpkg = Callable[..., Path]


@pytest.fixture
def make_muaggatt_gpkg(tmp_path: Path) -> MakeMuaggattGpkg:
    """Return a function that builds a tiny GeoPackage with a ``muaggatt`` table.

    The function takes ``mukeys`` (one per row), the ``musym``, ``muname``,
    ``hydgrpdcd`` and ``aws0150wta`` values (one per row), and
    ``mukey_column``. With ``mukey_column=True`` the MUKEYs are stored in an
    ordinary ``mukey`` attribute column (like the CONUS gNATSGO file) and the
    feature IDs are left as 1..n. With ``mukey_column=False`` the feature IDs
    are set equal to the MUKEYs (like a subset written with ``FID=MUKEY``).
    """

    def _make(
        mukeys: Sequence[int],
        musym: Sequence[str],
        muname: Sequence[str],
        hydgrpdcd: Sequence[Optional[str]],
        aws0150wta: Sequence[Optional[float]],
        mukey_column: bool = False,
        file_name: str = "small.gpkg",
    ) -> Path:
        gpkg_path = tmp_path / file_name
        table = pd.DataFrame({
            "musym": list(musym),
            "muname": list(muname),
            "hydgrpdcd": list(hydgrpdcd),
            "aws0150wta": list(aws0150wta),
        })
        if mukey_column:
            table["mukey"] = [str(value) for value in mukeys]  # CONUS file stores text
        pyogrio.write_dataframe(
            table, gpkg_path, layer="muaggatt", driver="GPKG", geometry_name=None
        )

        if not mukey_column:
            # pyogrio assigns FIDs 1..n; rewrite them so FID equals MUKEY.
            # Two passes avoid collisions between old and new FIDs.
            offset = 10_000_000
            with sqlite3.connect(gpkg_path) as connection:
                for old_fid, mukey in enumerate(mukeys, start=1):
                    connection.execute(
                        "UPDATE muaggatt SET fid = ? WHERE fid = ?", (mukey + offset, old_fid)
                    )
                for mukey in mukeys:
                    connection.execute(
                        "UPDATE muaggatt SET fid = ? WHERE fid = ?", (mukey, mukey + offset)
                    )
        return gpkg_path

    return _make


@pytest.fixture(scope="session")
def conus_files() -> tuple[Path, Path]:
    """Locate the full CONUS gNATSGO MUKEY raster and GeoPackage; skip if absent.

    The folder is taken from the ``SWB2_PREP_GNATSGO_DIR`` environment variable
    when it is set, otherwise from the repository's ``data`` folder. The folder
    must hold ``muraster_30m.tif`` and a ``gNATSGO_*.gpkg`` GeoPackage (when
    several match, the last in sorted order, i.e., the newest release, is used).
    """
    configured_dir = os.environ.get("SWB2_PREP_GNATSGO_DIR")
    search_dir = Path(configured_dir) if configured_dir else Path(__file__).resolve().parents[1] / "data"

    raster = search_dir / "muraster_30m.tif"
    geopackages = sorted(search_dir.glob("gNATSGO_*.gpkg")) if search_dir.is_dir() else []
    if not raster.exists() or not geopackages:
        pytest.skip(
            f"CONUS gNATSGO files (muraster_30m.tif and gNATSGO_*.gpkg) not found in {search_dir}; "
            "set SWB2_PREP_GNATSGO_DIR to run the tests that use them"
        )
    return raster, geopackages[-1]

