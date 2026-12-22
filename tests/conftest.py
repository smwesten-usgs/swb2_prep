# SPDX-License-Identifier: CC0-1.0
"""Shared pytest fixtures."""

from __future__ import annotations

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
