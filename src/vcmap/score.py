"""Combine the main suppliers of a chain with the ENCORE score of their sectors.

For supplier rows i with share s(i) of their tier and sector score r(i, d) on dimension d:

    cumulative = sum of r          how many suppliers are exposed
    maximum    = highest r         whether any supplier is highly exposed
    weighted   = sum of s * r      whether the large suppliers are exposed
    average    = weighted / sum s  the same on the 0 to 5 rating scale, comparable between chains
"""

from __future__ import annotations

import pandas as pd

from vcmap.chain import Chain
from vcmap.reference import DIMENSIONS, PRESSURES, SECTORS


def suppliers(chain: Chain, top: int = 4, cover: float | None = None) -> pd.DataFrame:
    """The kept supplier sectors of every tier, largest first."""
    rows = [
        {
            "tier": tier.number,
            "rank": rank,
            "sector": chain.sectors[i],
            "sector_name": SECTORS[chain.sectors[i]],
            "value": tier.by_sector[i],
            "share": tier.by_sector[i] / tier.total,
            "foreign_share": 1 - tier.home_by_sector[i] / tier.by_sector[i],
        }
        for tier in chain.tiers
        for rank, i in enumerate(chain.kept(tier, top, cover), start=1)
    ]
    return pd.DataFrame(rows, columns=["tier", "rank", "sector", "sector_name", "value", "share", "foreign_share"])


def score(kept: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    """One row per dimension with the four measures. `kept` needs the columns sector and share."""
    rated = scores.loc[kept["sector"], list(DIMENSIONS)].to_numpy(dtype=float)
    share = kept["share"].to_numpy(dtype=float)
    weighted = share @ rated
    return pd.DataFrame(
        {
            "dimension": list(DIMENSIONS),
            "label": list(DIMENSIONS.values()),
            "kind": ["pressure" if d in PRESSURES else "dependency" for d in DIMENSIONS],
            "cumulative": rated.sum(axis=0).astype(int),
            "maximum": rated.max(axis=0, initial=0).astype(int),
            "weighted": weighted,
            "average": weighted / share.sum() if share.sum() > 0 else 0.0,
        }
    )
