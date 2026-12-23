# Development Notes

## Python environment

This project requires geospatial dependencies (`rioxarray`, `geopandas`,
`pyarrow`, `pysheds`, etc.) that are best managed via conda/mamba rather than
pip alone.

The development environment is a mamba environment named **`py313`**
(Python 3.13). In the commands below, `<py313-python>` stands for the
`python.exe` inside that environment (find it with
`mamba run -n py313 python -c "import sys; print(sys.executable)"`, or
`mamba env list` if the environment is not in mamba's default location).

### Why the full path matters

The base conda/miniforge environment is typically on `PATH` and will be picked
up by default when running `python` or `python -m pytest`. That environment may
be missing `pyarrow` (and possibly other deps), causing the AWC/HSG soil tests
to fail with:

```
RuntimeError: pyarrow required to read using 'read_arrow'
```

### Running tests

Always invoke pytest through the py313 Python:

```powershell
<py313-python> -m pytest tests/ -v
```

Or activate the environment first:

```powershell
mamba activate py313
python -m pytest tests/ -v
```

### IDE / editor configuration

If your editor uses a Python interpreter setting (e.g., VS Code
`python.defaultInterpreterPath`), point it at the py313 environment's
`python.exe`.

### Tests that use the full CONUS gNATSGO files

A few tests compare results from the full CONUS files with results from the small
subset in `data/`. They need `muraster_30m.tif` and a `gNATSGO_*.gpkg` GeoPackage
**from the same release as the subset in `data/`** (currently October 2026,
`gNATSGO_10_01_2026`). Point the tests at the folder holding them with an
environment variable; the tests are skipped when the files are not found.

```powershell
$env:SWB2_PREP_GNATSGO_DIR = "<folder holding the gNATSGO files>"
<py313-python> -m pytest tests/ -v
```

### Tests that use the network

The download test for `swb2-prep-dem` (`tests/test_acquire_dem.py`) asks the USGS 3DEP service for a small area. It is skipped unless the environment variable `SWB2_PREP_RUN_NETWORK_TESTS` is set to `1` and `py3dep` is installed.
