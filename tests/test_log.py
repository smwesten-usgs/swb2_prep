# SPDX-License-Identifier: CC0-1.0
"""Tests for the nodata summary helpers in swb2_prep/common/log.py."""

from __future__ import annotations

import logging

import numpy as np

from swb2_prep.common.log import (
    RUN_SEPARATOR,
    count_nodata_cells,
    log_nodata_summary,
    log_value_distribution,
    setup_logging,
)


def test_count_nodata_cells_integer_array():
    """Cells equal to the nodata value are counted."""
    array = np.array([[1, -1], [-1, 3]], dtype=np.int16)

    assert count_nodata_cells(array, -1) == 2


def test_count_nodata_cells_counts_nan_in_float_array():
    """NaN cells count as nodata alongside cells equal to the nodata value."""
    array = np.array([[1.0, -9999.0], [np.nan, 3.0]], dtype=np.float32)

    assert count_nodata_cells(array, -9999.0) == 2


def test_count_nodata_cells_nan_nodata_value():
    """A NaN nodata value counts only the NaN cells."""
    array = np.array([[1.0, np.nan], [np.nan, -1.0]], dtype=np.float32)

    assert count_nodata_cells(array, np.nan) == 2


def test_log_nodata_summary_logs_counts_and_returns_count(caplog):
    """The summary message names the stage and the counts; the count is returned."""
    logger = logging.getLogger("test_log_nodata_summary")
    array = np.array([[1, -1], [-1, -1]], dtype=np.int16)

    with caplog.at_level(logging.INFO, logger="test_log_nodata_summary"):
        returned_count = log_nodata_summary(logger, "my stage", array, -1)

    assert returned_count == 3
    assert "my stage: 3 of 4 cells are nodata (75.0%)" in caplog.text


def test_log_value_distribution_reports_percentiles_of_valid_cells(caplog):
    """Nodata cells are excluded; min, percentiles, max and mean are reported."""
    logger = logging.getLogger("test_log_value_distribution")
    values = np.array([[-1.0, 1.0, 2.0], [3.0, 4.0, 5.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO, logger="test_log_value_distribution"):
        log_value_distribution(logger, "my values", values, -1.0)

    assert "my values (5 valid cells)" in caplog.text
    assert "min=1.000" in caplog.text
    assert "p50=3.000" in caplog.text
    assert "max=5.000" in caplog.text
    assert "mean=3.000" in caplog.text


def test_log_value_distribution_with_no_valid_cells(caplog):
    """An all-nodata array logs a 'no valid cells' message instead of failing."""
    logger = logging.getLogger("test_log_value_distribution_empty")
    values = np.full((2, 2), -1.0, dtype=np.float32)

    with caplog.at_level(logging.INFO, logger="test_log_value_distribution_empty"):
        log_value_distribution(logger, "empty", values, -1.0)

    assert "empty: no valid cells." in caplog.text


def test_setup_logging_writes_separator_line_first(tmp_path):
    """The log file starts with a plain separator line, then normal formatted records."""
    logger = setup_logging("test_separator_logger", tmp_path)
    logger.info("first real message")
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)

    lines = (tmp_path / "swb2_prep.log").read_text(encoding="utf-8").splitlines()

    assert lines[0] == RUN_SEPARATOR
    assert len(RUN_SEPARATOR) == 70
    assert "first real message" in lines[1]
    assert "INFO [test_separator_logger]" in lines[1]

