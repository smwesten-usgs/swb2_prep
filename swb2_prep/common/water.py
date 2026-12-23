"""Classify connected bodies of open water in a landuse grid.

SWB2 deactivates every cell whose land use value is negative. For a coastal
project the open ocean or lake should be inactive, while a small inland lake
may need to stay active. The functions here separate the water cells of a
landuse grid into connected bodies and decide, body by body, which are inactive.
They work on plain NumPy arrays and know nothing about files or command lines.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

# Cells that touch at a corner belong to the same water body (8-connectivity).
WATER_CONNECTIVITY_STRUCTURE = np.ones((3, 3), dtype=bool)

INACTIVE_WATER_RULE_EDGE = "edge"
INACTIVE_WATER_RULE_ALL = "all"
INACTIVE_WATER_RULE_NONE = "none"
INACTIVE_WATER_RULES = (
    INACTIVE_WATER_RULE_EDGE,
    INACTIVE_WATER_RULE_ALL,
    INACTIVE_WATER_RULE_NONE,
)

REASON_TOUCHES_EDGE = "touches the grid edge"
REASON_LARGE_BODY = "at or above the size limit"
REASON_RULE_ALL = "rule 'all'"
REASON_KEPT_INTERIOR = "kept active: interior body below the size limit"
REASON_KEPT_RULE_NONE = "kept active: rule 'none'"


@dataclass(frozen=True)
class WaterBody:
    """One connected body of water cells.

    Attributes:
        label: Integer label of the body in the label array (1, 2, 3, ...).
        cell_count: Number of cells in the body.
        touches_grid_edge: True if any cell of the body is in the first or last
            row or column of the grid.
        inactive: True if the cells of this body should be deactivated.
        reason: Short text that explains the decision, for the log.
    """

    label: int
    cell_count: int
    touches_grid_edge: bool
    inactive: bool
    reason: str


def classify_water_bodies(
    landuse: np.ndarray,
    water_code: int,
    rule: str = INACTIVE_WATER_RULE_EDGE,
    min_inactive_cells: int | None = None,
) -> tuple[np.ndarray, list[WaterBody]]:
    """Find the connected bodies of water cells and decide which are inactive.

    Args:
        landuse: 2-D landuse grid. NaN cells are never water.
        water_code: Landuse code that marks open water (for example 111 in the CDL).
        rule: ``'edge'`` deactivates bodies that touch the grid edge, plus bodies
            of at least ``min_inactive_cells`` cells if that limit is given.
            ``'all'`` deactivates every body. ``'none'`` deactivates nothing.
        min_inactive_cells: Size limit for the ``'edge'`` rule. Ignored by the
            other rules.

    Returns:
        A tuple ``(labels, bodies)``. ``labels`` has the shape of ``landuse``
        and holds 0 for non-water cells and the body label for water cells.
        ``bodies`` lists the bodies from largest to smallest.

    Raises:
        ValueError: If ``landuse`` is not 2-D, ``rule`` is unknown, or
            ``min_inactive_cells`` is less than 1.
    """
    if landuse.ndim != 2:
        raise ValueError(f"landuse must be a 2-D array, got {landuse.ndim} dimensions.")
    if rule not in INACTIVE_WATER_RULES:
        raise ValueError(f"Unknown inactive-water rule {rule!r}; choose from {INACTIVE_WATER_RULES}.")
    if min_inactive_cells is not None and min_inactive_cells < 1:
        raise ValueError("min_inactive_cells must be at least 1.")

    water_mask = landuse == water_code
    labels, body_count = ndimage.label(water_mask, structure=WATER_CONNECTIVITY_STRUCTURE)
    if body_count == 0:
        return labels, []

    cells_per_label = np.bincount(labels.ravel(), minlength=body_count + 1)
    border_values = np.concatenate(
        [labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]
    )
    labels_on_edge = set(np.unique(border_values).tolist()) - {0}

    bodies: list[WaterBody] = []
    for label in range(1, body_count + 1):
        cell_count = int(cells_per_label[label])
        touches_edge = label in labels_on_edge
        inactive, reason = _decide_inactive(rule, touches_edge, cell_count, min_inactive_cells)
        bodies.append(WaterBody(label, cell_count, touches_edge, inactive, reason))

    bodies.sort(key=lambda body: body.cell_count, reverse=True)
    return labels, bodies


def _decide_inactive(
    rule: str,
    touches_edge: bool,
    cell_count: int,
    min_inactive_cells: int | None,
) -> tuple[bool, str]:
    """Apply the inactive-water rule to one body.

    Args:
        rule: One of ``INACTIVE_WATER_RULES``.
        touches_edge: Whether the body touches the grid edge.
        cell_count: Number of cells in the body.
        min_inactive_cells: Size limit for the ``'edge'`` rule, or None.

    Returns:
        ``(inactive, reason)`` for the body.
    """
    if rule == INACTIVE_WATER_RULE_ALL:
        return True, REASON_RULE_ALL
    if rule == INACTIVE_WATER_RULE_NONE:
        return False, REASON_KEPT_RULE_NONE
    if touches_edge:
        return True, REASON_TOUCHES_EDGE
    if min_inactive_cells is not None and cell_count >= min_inactive_cells:
        return True, REASON_LARGE_BODY
    return False, REASON_KEPT_INTERIOR


def inactive_water_mask(labels: np.ndarray, bodies: list[WaterBody]) -> np.ndarray:
    """Build a boolean mask of the cells in inactive water bodies.

    Args:
        labels: Label array returned by :func:`classify_water_bodies`.
        bodies: Body list returned by :func:`classify_water_bodies`.

    Returns:
        Boolean array, True where the cell belongs to an inactive body.
    """
    inactive_labels = [body.label for body in bodies if body.inactive]
    return np.isin(labels, inactive_labels)
