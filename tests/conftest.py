from __future__ import annotations

from pathlib import Path

import pandas as pd

from vcmap.schemas import DIMENSIONS, ICIO_SECTORS, SECTOR_SCORES_INDEX, TIERS

FIXTURES = Path(__file__).parent / "fixtures"


def make_tiers_df(rows: list[tuple[str, int, int, str, float]]) -> pd.DataFrame:
    """Build a TIERS frame from (focal, tier, rank, sector, share) tuples.

    value = share, tier_total = 1.0, cum_share = running sum within (focal, tier).
    """
    records = []
    running: dict[tuple[str, int], float] = {}
    for focal, tier, rank, sector, share in rows:
        key = (focal, tier)
        running[key] = running.get(key, 0.0) + share
        records.append(
            {
                "focal": focal,
                "tier": tier,
                "rank": rank,
                "sector": sector,
                "sector_name": ICIO_SECTORS.get(sector, sector),
                "value": share,
                "share": share,
                "cum_share": running[key],
                "tier_total": 1.0,
            }
        )
    return pd.DataFrame.from_records(records, columns=TIERS)


def make_scores_df(mapping: dict[str, dict[str, int] | list[int]]) -> pd.DataFrame:
    """Build a SECTOR_SCORES frame. Each value is a dict {dimension: score} or a list of 38 ints.

    Unlisted dimensions score 0; n_activities is 1.
    """
    records = {}
    for sector, scores in mapping.items():
        if isinstance(scores, dict):
            row = {d: int(scores.get(d, 0)) for d in DIMENSIONS}
        else:
            if len(scores) != len(DIMENSIONS):
                raise ValueError(f"{sector}: expected {len(DIMENSIONS)} scores, got {len(scores)}")
            row = dict(zip(DIMENSIONS, (int(s) for s in scores), strict=True))
        row["n_activities"] = 1
        records[sector] = row
    df = pd.DataFrame.from_dict(records, orient="index", columns=[*DIMENSIONS, "n_activities"])
    df.index.name = SECTOR_SCORES_INDEX
    return df
