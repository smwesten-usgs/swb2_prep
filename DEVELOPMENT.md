# Development Notes

## Python environment

This project requires geospatial dependencies (`rioxarray`, `geopandas`,
`pyarrow`, `pysheds`, etc.) that are best managed via conda/mamba rather than
pip alone.

The correct environment on this machine is **`py313`**, located at:

```
<py313-python>
```

### Why the full path matters

The base miniforge environment (`<base-env>`)
is typically on `PATH` and will be picked up by default when running `python`
or `python -m pytest`. That environment is missing `pyarrow` (and possibly
other deps), causing the AWC/HSG soil tests to fail with:

```
RuntimeError: pyarrow required to read using 'read_arrow'
```

### Running tests

Always invoke pytest via the full path to the py313 Python:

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
`python.defaultInterpreterPath`), point it at the py313 environment path above.

### Tests that use the full CONUS gNATSGO files

A few tests compare results from the full CONUS files with results from the small
subset in `data/`. They need `muraster_30m.tif` and a `gNATSGO_*.gpkg` GeoPackage
**from the same release as the subset in `data/`** (currently October 2026,
`gNATSGO_10_01_2026`). Point the tests at the folder holding them with an
environment variable; the tests are skipped when the files are not found.

```powershell
$env:SWB2_PREP_GNATSGO_DIR = "<gnatsgo-folder>"
<py313-python> -m pytest tests/ -v
```

