# -*- coding: utf-8 -*-
"""Logging configuration for SWB2-prep CLI tools."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np


RUN_SEPARATOR = "-" * 70
"""Line written at the start of each CLI run."""


def setup_logging(
    script_name: str,
    log_dir: Path,
    *,
    no_log: bool = False,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure and return a named logger for a CLI tool.

    Logs to console (always) and appends to ``swb2_prep.log`` in *log_dir*
    unless *no_log* is True.

    Args:
        script_name: Logger name (e.g., ``"prep_hsg_input"``).
        log_dir: Directory for the log file (typically the project_options.toml parent).
        no_log: If True, suppress file logging; console output only.
        level: Logging level (default: INFO).

    Returns:
        Configured :class:`logging.Logger` instance.
    """
    logger = logging.getLogger(script_name)
    logger.setLevel(level)

    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    # Console handler
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    # File handler (append mode)
    if not no_log:
        log_path = log_dir / "swb2_prep.log"
        fh = logging.FileHandler(log_path, mode="a", encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    # Write a plain separator line (no timestamp prefix) so the output of each
    # CLI run is easy to spot in the console and in the shared log file.
    separator_format = logging.Formatter("%(message)s")
    for handler in logger.handlers:
        handler.setFormatter(separator_format)
    logger.info(RUN_SEPARATOR)
    for handler in logger.handlers:
        handler.setFormatter(fmt)

    return logger

def count_nodata_cells(array: np.ndarray, nodata_value: float) -> int:
    """Count cells equal to the nodata value; NaN cells count as nodata.

    Args:
        array: 2-D array to examine.
        nodata_value: Value that marks nodata cells. May be NaN.

    Returns:
        The number of nodata cells.
    """
    is_nodata = np.zeros(array.shape, dtype=bool)
    if not np.isnan(nodata_value):
        is_nodata |= array == nodata_value
    if np.issubdtype(array.dtype, np.floating):
        is_nodata |= np.isnan(array)
    return int(is_nodata.sum())


def log_nodata_summary(
    logger: logging.Logger,
    label: str,
    array: np.ndarray,
    nodata_value: float,
) -> int:
    """Log how many cells in an array equal the nodata value.

    Args:
        logger: Logger returned by :func:`setup_logging`.
        label: Short description of the processing stage (e.g., ``"after reprojection"``).
        array: 2-D array to summarize.
        nodata_value: Value that marks nodata cells.

    Returns:
        The number of nodata cells, so callers can compare stages.
    """
    total_cell_count = int(array.size)
    nodata_cell_count = count_nodata_cells(array, nodata_value)
    percent_nodata = 100.0 * nodata_cell_count / total_cell_count if total_cell_count else 0.0
    logger.info(
        f"{label}: {nodata_cell_count} of {total_cell_count} cells are nodata "
        f"({percent_nodata:.1f}%)"
    )
    return nodata_cell_count


def log_value_distribution(
    logger: logging.Logger,
    label: str,
    values: np.ndarray,
    nodata_value: float,
    percentiles: tuple[float, ...] = (5, 25, 50, 75, 95),
) -> None:
    """Log summary statistics for the valid (non-nodata) cells of an array.

    Args:
        logger: Logger returned by :func:`setup_logging`.
        label: Short description of the data (e.g., ``"AWC before floor/ceiling"``).
        values: 2-D array to summarize.
        nodata_value: Value that marks nodata cells; NaN cells are also skipped.
        percentiles: Percentiles to report (default: 5, 25, 50, 75, 95).
    """
    is_valid = ~np.isnan(values.astype(float))
    if not np.isnan(nodata_value):
        is_valid &= values != nodata_value
    valid_values = values[is_valid].astype(float)

    if valid_values.size == 0:
        logger.info(f"{label}: no valid cells.")
        return

    percentile_values = np.percentile(valid_values, percentiles)
    percentile_text = ", ".join(
        f"p{percentile:g}={value:.3f}" for percentile, value in zip(percentiles, percentile_values)
    )
    logger.info(
        f"{label} ({valid_values.size} valid cells): min={valid_values.min():.3f}, "
        f"{percentile_text}, max={valid_values.max():.3f}, mean={valid_values.mean():.3f}"
    )

