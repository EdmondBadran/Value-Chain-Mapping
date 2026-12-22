"""A map with one circle per economy: area follows output, position follows geography.

Circles that would overlap push each other apart (a Dorling cartogram), so crowded regions such as Europe
stay readable and no coastline data is needed.
"""

from __future__ import annotations

import numpy as np

from vcmap.reference import ECONOMIES
from vcmap.table import Table

WIDTH, HEIGHT = 1000, 560
_GAP = 2.0


def layout(table: Table) -> list[list]:
    """[code, name, x, y, radius] per economy of the table, in table order."""
    codes = table.economies
    known = [ECONOMIES.get(code, (code, -38, 72)) for code in codes]
    output = np.bincount(table.economy_at, table.output, len(codes))
    radius = np.maximum(np.sqrt(output / max(output.max(), 1)) * 56, 4)
    home = np.array([[(lon + 128) / 300 * WIDTH, (72 - lat) / 122 * HEIGHT] for _, lat, lon in known])
    at = home.copy()
    for step in range(600):
        at += (home - at) * (0.03 if step < 500 else 0)
        for i in range(len(at)):
            apart = at[i] - at
            distance = np.hypot(*apart.T)
            overlap = radius[i] + radius + _GAP - distance
            overlap[i] = 0
            for j in np.flatnonzero(overlap > 0):
                direction = apart[j] / distance[j] if distance[j] > 0 else np.array([1.0, 0.0])
                # the smaller circle moves more
                weight = radius[j] ** 2 / (radius[i] ** 2 + radius[j] ** 2)
                at[i] += direction * overlap[j] * weight
                at[j] -= direction * overlap[j] * (1 - weight)
                apart = at[i] - at
                distance = np.hypot(*apart.T)
        at[:, 0] = np.clip(at[:, 0], radius, WIDTH - radius)
        at[:, 1] = np.clip(at[:, 1], radius, HEIGHT - radius)
    return [
        [code, name, round(float(x), 1), round(float(y), 1), round(float(r), 1)]
        for code, (name, _, _), (x, y), r in zip(codes, known, at, radius, strict=True)
    ]
