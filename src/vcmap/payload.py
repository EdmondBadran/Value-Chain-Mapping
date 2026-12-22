"""Compact JSON for the animated views. The website and the HTML report use the same format."""

from __future__ import annotations

import numpy as np
import pandas as pd

from vcmap.chain import Chain
from vcmap.reference import CAVEAT, DIMENSIONS, PRESSURES, SECTORS, SHORT_NAMES, SOURCES
from vcmap.table import Table
from vcmap.worldmap import layout

SCALE = 100_000  # values are whole numbers of 1/100,000 of the industry's output
TOP_SECTORS = 4
TOP_ECONOMIES = 8


def _whole(value: float) -> int:
    return int(round(float(value) * SCALE))


def index(table: Table, scores: pd.DataFrame) -> dict:
    """What every chain refers to: names, map positions and the ENCORE scores."""
    return {
        "year": table.year,
        "scale": SCALE,
        "economies": layout(table),
        "sectors": [[code, name, SHORT_NAMES[code]] for code, name in SECTORS.items()],
        "pressures": len(PRESSURES),
        "dimensions": list(DIMENSIONS.values()),
        "scores": scores.to_numpy().tolist(),
        "caveat": CAVEAT,
        "sources": list(SOURCES),
    }


def _grouped(links: np.ndarray, rows: list[int], columns: list[int]) -> np.ndarray:
    """Links between the kept sectors, with everything else added up in a last row and column."""
    out = np.zeros((len(rows) + 1, len(columns) + 1))
    out[:-1, :-1] = links[np.ix_(rows, columns)]
    out[:-1, -1] = links[rows].sum(axis=1) - out[:-1, :-1].sum(axis=1)
    out[-1, :-1] = links[:, columns].sum(axis=0) - out[:-1, :-1].sum(axis=0)
    out[-1, -1] = links.sum() - out.sum()
    return np.maximum(out, 0)


def chain_payload(chain: Chain) -> dict:
    """Per tier: `v` total, `n` nodes [sector, value, home part], `l` links to the tier below,
    `f` home part of the total, `c` largest economies [economy, value], `p` largest cross-border flows.

    The last node has sector -1 and stands for all other sectors.
    """
    tiers = []
    below: list[int] = []
    for tier in chain.tiers:
        kept = chain.kept(tier, TOP_SECTORS)
        rest = tier.total - tier.by_sector[kept].sum()
        rest_home = tier.home_by_sector.sum() - tier.home_by_sector[kept].sum()
        nodes = [[i, _whole(tier.by_sector[i]), _whole(tier.home_by_sector[i])] for i in kept]
        nodes.append([-1, _whole(max(rest, 0)), _whole(max(rest_home, 0))])
        economies = np.argsort(-tier.by_economy, kind="stable")[:TOP_ECONOMIES]
        abroad = tier.economy_links.copy()
        np.fill_diagonal(abroad, 0)
        largest = np.argsort(-abroad, axis=None, kind="stable")[:TOP_ECONOMIES]
        pairs = [divmod(int(i), abroad.shape[1]) for i in largest]
        entry = {
            "v": _whole(tier.total),
            "f": _whole(tier.home_by_sector.sum()),
            "n": nodes,
            "c": [[int(i), _whole(tier.by_economy[i])] for i in economies if _whole(tier.by_economy[i])],
            "p": [[i, j, _whole(abroad[i, j])] for i, j in pairs if _whole(abroad[i, j])],
        }
        if tier.number > 1:
            entry["l"] = [_whole(x) for x in _grouped(tier.sector_links, kept, below).ravel()]
        tiers.append(entry)
        below = kept
    return {"e": chain.economy, "s": chain.sector, "t": tiers}
