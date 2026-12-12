"""Internal helpers for the ENCORE -> ICIO sector crosswalk.

Internal module: the public entry points live in vcmap.encore.

Rule: the score of an ICIO sector in a dimension is the maximum rating over every ENCORE activity
whose ISIC code falls in that sector (see vcmap.concordance). N/A, ND and blank ratings count as 0,
so a sector whose activities are all unrated in a dimension scores 0 there.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from vcmap.concordance import sectors_for_activity
from vcmap.schemas import DIMENSIONS, ICIO_SECTORS, SECTOR_SCORES_INDEX, validate


def group_activities(codes: Iterable[object]) -> tuple[dict[str, list[int]], list[str]]:
    """Assign activity positions to ICIO sectors.

    -> ({sector: [positions of the activities in it]}, [codes with no ICIO sector]).
    Every ICIO sector is a key, with an empty list when no activity falls in it.
    """
    members: dict[str, list[int]] = {s: [] for s in ICIO_SECTORS}
    unmapped: list[str] = []
    for pos, code in enumerate(codes):
        try:
            sectors = sectors_for_activity(code)  # type: ignore[arg-type]
        except ValueError:
            unmapped.append(str(code))
            continue
        for sector in sectors:
            members[sector].append(pos)
    return members, unmapped


def sector_scores_from_activities(activities: pd.DataFrame, warnings: list[str]) -> pd.DataFrame:
    """Max rating per ICIO sector and dimension (NaN counts as 0); see vcmap.encore.build_sector_scores."""
    validate(activities, ["isic_code", *DIMENSIONS], "activities")
    ratings = activities[list(DIMENSIONS)].to_numpy(dtype="float64")
    if np.isinf(ratings).any() or (ratings[~np.isnan(ratings)] < 0).any() or (ratings > 5).any():
        raise ValueError("activities: ratings must be NaN or between 0 and 5")
    if (ratings[~np.isnan(ratings)] % 1 != 0).any():
        raise ValueError("activities: ratings must be whole numbers")
    ratings = np.nan_to_num(ratings, nan=0.0)

    members, unmapped = group_activities(activities["isic_code"])
    if unmapped:
        codes = sorted(set(unmapped))
        warnings.append(f"{len(unmapped)} ENCORE activities have no ICIO sector and were ignored: {', '.join(codes)}")

    table = np.zeros((len(ICIO_SECTORS), len(DIMENSIONS)), dtype="int64")
    counts = np.zeros(len(ICIO_SECTORS), dtype="int64")
    for i, (sector, name) in enumerate(ICIO_SECTORS.items()):
        rows = members[sector]
        if rows:
            table[i] = ratings[rows].max(axis=0).astype("int64")
            counts[i] = len(rows)
        else:
            warnings.append(f"No ENCORE activity maps to ICIO sector {sector} ({name}); its scores are all 0.")

    out = pd.DataFrame(table, index=pd.Index(list(ICIO_SECTORS), name=SECTOR_SCORES_INDEX), columns=list(DIMENSIONS))
    out["n_activities"] = counts
    return out
