"""Materiality scoring of an upstream chain: cumulative, maximum and share-weighted scores.

For one asset, take the kept supplier-sector rows of its focal (tier t, rank r, share s_i, sector
sigma_i) and look up the 38 ENCORE scores of each sector. Per dimension d:

    cumulative_d    = sum_i score[sigma_i, d]
    maximum_d       = max_i score[sigma_i, d]
    weighted_d      = sum_i s_i * score[sigma_i, d]
    weighted_norm_d = weighted_d / sum_i s_i

The shares are fractions of each tier's full total, so the kept shares add up to less than 1 per
tier and `weighted` grows with how much of the chain the kept rows cover. `weighted_norm` removes
that effect (0..5 scale). `cumulative` grows with the number of kept rows, so it is only comparable
between assets whose chains keep the same number of rows.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from vcmap.schemas import (
    CHAIN,
    CONTRIBUTIONS,
    DIMENSIONS,
    ICIO_SECTORS,
    KIND,
    SUMMARY,
    totals_columns,
    validate,
)

_DIMS = list(DIMENSIONS)
_N_DIMS = len(_DIMS)
_KIND_INDEX = {
    kind: np.array([i for i, d in enumerate(_DIMS) if KIND[d] == kind], dtype=int)
    for kind in ("pressure", "dependency")
}
_TIER_COLUMNS = ["focal", "tier", "rank", "sector", "share"]


@dataclass
class _FocalScores:
    """Everything `score` needs for one focal, computed once and shared by its assets."""

    block: pd.DataFrame  # focal, tier, rank, sector, share, then the 38 dimensions
    cumulative: np.ndarray  # (38,) int64
    maximum: np.ndarray  # (38,) int64
    weighted: np.ndarray  # (38,) float64
    weighted_norm: np.ndarray  # (38,) float64
    coverage: np.ndarray  # (n_tiers,) float64
    contributions: pd.DataFrame  # sector, sector_name, share_sum, share_norm

    @property
    def n_rows(self) -> int:
        return len(self.block)


def _score_table(sector_scores: pd.DataFrame) -> pd.DataFrame:
    """The 38 score columns as int64, validated."""
    validate(sector_scores, _DIMS, "sector_scores")
    if not sector_scores.index.is_unique:
        raise ValueError("sector_scores: duplicate sector codes in the index")
    values = sector_scores[_DIMS].to_numpy(dtype="float64")
    if not np.isfinite(values).all() or (values % 1 != 0).any():
        raise ValueError("sector_scores: scores must be whole numbers")
    return pd.DataFrame(values.astype("int64"), index=sector_scores.index, columns=_DIMS)


def _sector_names(tiers: pd.DataFrame) -> dict[str, str]:
    names: dict[str, str] = {}
    if "sector_name" in tiers.columns:
        for sector, name in zip(tiers["sector"], tiers["sector_name"], strict=True):
            if isinstance(name, str) and name:
                names.setdefault(sector, name)
    return names


def _focal_scores(
    focal: str, rows: pd.DataFrame, table: pd.DataFrame, n_tiers: int, names: dict[str, str]
) -> _FocalScores:
    rows = rows.sort_values(["tier", "rank"], kind="stable").reset_index(drop=True)
    share = rows["share"].to_numpy(dtype="float64")
    tier = rows["tier"].to_numpy(dtype="int64")
    n = len(rows)

    scores = table.reindex(rows["sector"].to_numpy()).fillna(0).to_numpy(dtype="int64").reshape(n, _N_DIMS)
    cumulative = scores.sum(axis=0)
    maximum = scores.max(axis=0) if n else np.zeros(_N_DIMS, dtype="int64")
    weighted = share @ scores.astype("float64")
    total_share = float(share.sum())
    weighted_norm = weighted / total_share if total_share > 0 else np.zeros(_N_DIMS)
    coverage = np.array([share[tier == t].sum() for t in range(1, n_tiers + 1)], dtype="float64")

    block = rows[_TIER_COLUMNS].copy()
    block["focal"] = focal
    block["tier"] = tier
    block["rank"] = rows["rank"].to_numpy(dtype="int64")
    block = pd.concat([block, pd.DataFrame(scores, columns=_DIMS)], axis=1)

    if n:
        share_sum = rows.groupby("sector", sort=False)["share"].sum()
        contributions = pd.DataFrame({"sector": share_sum.index.to_numpy(), "share_sum": share_sum.to_numpy()})
        grand_total = float(contributions["share_sum"].sum())
        contributions["share_norm"] = contributions["share_sum"] / grand_total if grand_total > 0 else 0.0
        contributions = contributions.sort_values(["share_sum", "sector"], ascending=[False, True], kind="stable")
        contributions["sector_name"] = [ICIO_SECTORS.get(s, names.get(s, s)) for s in contributions["sector"]]
        contributions = contributions[["sector", "sector_name", "share_sum", "share_norm"]].reset_index(drop=True)
    else:
        contributions = pd.DataFrame({c: [] for c in ("sector", "sector_name", "share_sum", "share_norm")})

    return _FocalScores(block, cumulative, maximum, weighted, weighted_norm, coverage, contributions)


def _concat(parts: list[pd.DataFrame], columns: list[str]) -> pd.DataFrame:
    if parts:
        return pd.concat(parts, ignore_index=True)[columns]
    return pd.DataFrame({c: [] for c in columns})


def score(
    assets: pd.DataFrame,
    tiers: pd.DataFrame,
    sector_scores: pd.DataFrame,
    warnings: list[str],
    *,
    n_tiers: int = 3,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """-> (chain, summary, totals, contributions); see vcmap.schemas for the column layouts.

    n_tiers sets the number of coverage_tier{t} columns in totals (use schemas.totals_columns(n_tiers)).

    `assets` is ASSETS_MAPPED (asset_id and focal are used); `tiers` is TIERS; `sector_scores` is
    SECTOR_SCORES. Assets that share a focal reuse its tier rows. Output order follows the input
    order of `assets`; nothing is rounded.
    """
    if n_tiers < 1:
        raise ValueError(f"n_tiers must be at least 1, got {n_tiers}")
    validate(assets, ["asset_id", "focal"], "assets")
    validate(tiers, _TIER_COLUMNS, "tiers")
    table = _score_table(sector_scores)

    ids = list(assets["asset_id"])
    focals = list(assets["focal"])
    if len(set(ids)) != len(ids):
        raise ValueError("assets: asset_id must be unique")

    used = tiers[tiers["focal"].isin(set(focals))]
    if not np.isfinite(used["share"].to_numpy(dtype="float64")).all():
        raise ValueError("tiers: share must be a finite number")
    if (used["tier"] < 1).any():
        raise ValueError("tiers: tier must be 1 or more")
    beyond = used["tier"] > n_tiers
    if beyond.any():
        warnings.append(f"{int(beyond.sum())} tier row(s) beyond tier {n_tiers} were ignored.")
        used = used[~beyond]

    missing = sorted(set(used["sector"]) - set(table.index))
    for sector in missing:
        warnings.append(f"Sector {sector} has no row in the sector scores; it scores 0 in every dimension.")

    names = _sector_names(used)
    by_focal: dict[str, _FocalScores] = {}
    for focal, rows in used.groupby("focal", sort=False):
        by_focal[str(focal)] = _focal_scores(str(focal), rows, table, n_tiers, names)
    empty = _focal_scores("", used.iloc[0:0], table, n_tiers, names)

    chain_parts: list[pd.DataFrame] = []
    contribution_parts: list[pd.DataFrame] = []
    results: list[_FocalScores] = []
    for asset_id, focal in zip(ids, focals, strict=True):
        result = by_focal.get(focal)
        if result is None:
            warnings.append(
                f"Asset {asset_id}: focal {focal} has no tier rows (zero-output sector?); "
                "its scores are 0 and it has no contributions."
            )
            result = empty
        results.append(result)
        if result.n_rows:
            chain = result.block.copy()
            chain.insert(0, "asset_id", asset_id)
            chain_parts.append(chain)
            contribution = result.contributions.copy()
            contribution.insert(0, "asset_id", asset_id)
            contribution_parts.append(contribution)

    chain_df = _concat(chain_parts, CHAIN)
    chain_df = chain_df.astype({**{d: "int64" for d in _DIMS}, "tier": "int64", "rank": "int64", "share": "float64"})
    contributions_df = _concat(contribution_parts, CONTRIBUTIONS)
    contributions_df = contributions_df.astype({"share_sum": "float64", "share_norm": "float64"})

    summary_df = _summary(ids, results)
    totals_df = _totals(ids, results, n_tiers)
    return chain_df, summary_df, totals_df, contributions_df


def _summary(ids: list, results: list[_FocalScores]) -> pd.DataFrame:
    n = len(ids)
    kinds = [KIND[d] for d in _DIMS]
    df = pd.DataFrame(
        {
            "asset_id": [a for a in ids for _ in _DIMS],
            "dimension": _DIMS * n,
            "kind": kinds * n,
            "cumulative": np.concatenate([r.cumulative for r in results]) if n else np.zeros(0, dtype="int64"),
            "maximum": np.concatenate([r.maximum for r in results]) if n else np.zeros(0, dtype="int64"),
            "weighted": np.concatenate([r.weighted for r in results]) if n else np.zeros(0),
            "weighted_norm": np.concatenate([r.weighted_norm for r in results]) if n else np.zeros(0),
        }
    )
    return df[SUMMARY].astype(
        {"cumulative": "int64", "maximum": "int64", "weighted": "float64", "weighted_norm": "float64"}
    )


def _totals(ids: list, results: list[_FocalScores], n_tiers: int) -> pd.DataFrame:
    columns = totals_columns(n_tiers)
    records = []
    for asset_id, r in zip(ids, results, strict=True):
        for kind in ("pressure", "dependency"):
            idx = _KIND_INDEX[kind]
            record = {
                "asset_id": asset_id,
                "kind": kind,
                "total_cumulative": int(r.cumulative[idx].sum()),
                "total_maximum": int(r.maximum[idx].max()),
                "total_weighted": float(r.weighted[idx].sum()),
                "total_weighted_norm": float(r.weighted_norm[idx].sum()),
                "captured_share_sum": float(r.coverage.sum()),
            }
            for t in range(n_tiers):
                record[f"coverage_tier{t + 1}"] = float(r.coverage[t])
            records.append(record)
    df = pd.DataFrame.from_records(records, columns=columns)
    dtypes = {c: "float64" for c in columns if c not in ("asset_id", "kind")}
    dtypes["total_cumulative"] = "int64"
    dtypes["total_maximum"] = "int64"
    return df.astype(dtypes)
