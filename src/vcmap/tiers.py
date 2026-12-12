"""Upstream supplier tiers from an ICIO table (technical coefficients A, A^2, A^3).

For a focal industry column f, tier 1 is the vector of inputs per unit of output, A[:, f]; tier k+1 is
A @ (tier k). Each tier is summed by supplier sector, across all areas (scope "all") or across the
focal's own area group only (scope "domestic"), turned into shares of that tier's total, ranked and cut.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from vcmap.schemas import ICIO_SECTORS, SPLIT_AREAS, TIERS, IcioTable, RunConfig, Selection, validate

_SELECTED_COLUMNS = ["sector", "value", "share", "cum_share", "tier_total", "rank"]

# pandas before 3.0 parses floats approximately unless asked otherwise; 3.0 deprecates the option
# because its default is already exact.
_EXACT_FLOATS: dict[str, str] = {"float_precision": "round_trip"} if int(pd.__version__.split(".")[0]) < 3 else {}


def area_group(area: str) -> set[str]:
    """The areas that count as domestic for `area`: CN1 and CN2 go together, as do MX1 and MX2."""
    for pair in SPLIT_AREAS.values():
        if area in pair:
            return set(pair)
    return {area}


def technical_coefficients(Z: np.ndarray, x: np.ndarray) -> np.ndarray:
    """A = Z * diag(1/x); 1/x is set to 0 where x <= 0 or not finite."""
    Z = np.asarray(Z, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    if Z.ndim != 2 or Z.shape[0] != Z.shape[1] or x.shape != (Z.shape[0],):
        raise ValueError(f"Z must be square and x must match it, got Z{Z.shape} and x{x.shape}")
    ok = np.isfinite(x) & (x > 0)
    inv_x = np.where(ok, 1.0 / np.where(ok, x, 1.0), 0.0)
    return Z * inv_x[None, :]


def tier_vectors(A: np.ndarray, j: int, tiers: int) -> list[np.ndarray]:
    """[A[:, j], A @ v1, ...] using matrix-vector products only (A @ A is never formed)."""
    if tiers < 1:
        raise ValueError(f"tiers must be at least 1, got {tiers}")
    v = np.array(A[:, j], dtype=np.float64)
    out = [v]
    for _ in range(tiers - 1):
        v = A @ v
        out.append(v)
    return out


def aggregate_tier(
    v: np.ndarray,
    areas: list[str],
    sectors: list[str],
    *,
    area_group: set[str] | None,
) -> pd.Series:
    """Sum a tier vector by sector (index = sector code, all 50 present). area_group restricts suppliers."""
    v = np.asarray(v, dtype=np.float64)
    if not (len(v) == len(areas) == len(sectors)):
        raise ValueError("v, areas and sectors must have the same length")
    if area_group is not None:
        v = np.where(np.isin(np.asarray(areas), sorted(area_group)), v, 0.0)
    order = [*ICIO_SECTORS, *sorted(set(sectors) - set(ICIO_SECTORS))]
    pos = {s: i for i, s in enumerate(order)}
    idx = np.fromiter((pos[s] for s in sectors), dtype=np.intp, count=len(sectors))
    sums = np.bincount(idx, weights=v, minlength=len(order))
    return pd.Series(sums, index=pd.Index(order, name="sector"), name="value")


def _check_selection(selection: str, top_n: int, cum_threshold: float) -> None:
    if selection == "top_n":
        if int(top_n) != top_n or top_n < 1:
            raise ValueError(f"top_n must be a whole number of at least 1, got {top_n}")
    elif selection == "cum_threshold":
        if not 0 < cum_threshold <= 1:
            raise ValueError(f"cum_threshold must be in (0, 1], got {cum_threshold}")
    else:
        raise ValueError(f"selection must be 'top_n' or 'cum_threshold', got {selection!r}")


def select_rows(
    agg: pd.Series,
    *,
    selection: Selection,
    top_n: int,
    cum_threshold: float,
) -> pd.DataFrame:
    """Rank by (share desc, sector asc); columns sector, value, share, cum_share, tier_total, rank.

    share = value / sum of all values in `agg`; it is not renormalised after the cut. Rows with
    value <= 0 are dropped. "top_n" keeps the first n rows. "cum_threshold" keeps rows up to and
    including the first one whose cum_share reaches the threshold (all rows if it never does).
    A total of zero gives an empty frame.
    """
    _check_selection(selection, top_n, cum_threshold)
    total = float(agg.sum())
    if not total > 0:
        return pd.DataFrame(
            {
                "sector": pd.Series(dtype=str),
                "value": pd.Series(dtype=np.float64),
                "share": pd.Series(dtype=np.float64),
                "cum_share": pd.Series(dtype=np.float64),
                "tier_total": pd.Series(dtype=np.float64),
                "rank": pd.Series(dtype=np.int64),
            }
        )[_SELECTED_COLUMNS]

    sector = np.asarray(agg.index, dtype=str)
    value = agg.to_numpy(dtype=np.float64)
    share = value / total
    # last key is the primary one: share descending, then sector code ascending
    order = np.lexsort((sector, -share))
    order = order[value[order] > 0]
    sector, value, share = sector[order], value[order], share[order]
    cum_share = np.cumsum(share)

    if selection == "top_n":
        keep = min(int(top_n), len(sector))
    else:
        reached = np.flatnonzero(cum_share >= cum_threshold)
        keep = int(reached[0]) + 1 if reached.size else len(sector)

    out = pd.DataFrame(
        {
            "sector": sector[:keep],
            "value": value[:keep],
            "share": share[:keep],
            "cum_share": cum_share[:keep],
            "tier_total": np.full(keep, total, dtype=np.float64),
            "rank": np.arange(1, keep + 1, dtype=np.int64),
        }
    )
    return out[_SELECTED_COLUMNS]


def resolve_focal(area: str, icio_sector: str, known_areas: set[str] | None, warnings: list[str]) -> str:
    """CHN -> CN1, MEX -> MX1 (each with a warning); returns "AREA_SECTOR".

    If known_areas is given, an area not in it becomes ROW (with a warning); if None, only the
    CHN/MEX remap is applied. The pipeline calls this for every asset and overwrites both the
    `area` and `focal` columns, including on --tiers-from runs where no ICIO table is loaded.

    When known_areas is given and does not contain the split area (an edition that still carries
    CHN or MEX whole), the area is left alone. Identical warnings are added only once.
    """
    area = area.strip().upper()
    for whole, (first, second) in SPLIT_AREAS.items():
        if area == whole and (known_areas is None or first in known_areas):
            _warn_once(
                warnings,
                f"{whole} has no data of its own in this ICIO edition (its flows sit in {first} and {second}); "
                f"using {first}",
            )
            area = first
            break
    if known_areas is not None and area not in known_areas:
        _warn_once(warnings, f"area {area} is not in the ICIO table; using ROW (rest of the world)")
        area = "ROW"
    return f"{area}_{icio_sector}"


def _warn_once(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def _empty_tiers() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "focal": pd.Series(dtype=str),
            "tier": pd.Series(dtype=np.int64),
            "rank": pd.Series(dtype=np.int64),
            "sector": pd.Series(dtype=str),
            "sector_name": pd.Series(dtype=str),
            "value": pd.Series(dtype=np.float64),
            "share": pd.Series(dtype=np.float64),
            "cum_share": pd.Series(dtype=np.float64),
            "tier_total": pd.Series(dtype=np.float64),
        }
    )[TIERS]


def compute_tiers(
    table: IcioTable,
    focals: list[str],
    cfg: RunConfig,
    warnings: list[str],
) -> pd.DataFrame:
    """TIERS frame for the distinct focal columns, in order of first appearance.

    Values are per unit of the focal's output. A focal with zero output gets no rows and a warning.
    A tier whose total is zero gets no rows and a warning (later tiers are then empty too).
    """
    if cfg.tiers < 1:
        raise ValueError(f"tiers must be at least 1, got {cfg.tiers}")
    _check_selection(cfg.selection, cfg.top_n, cfg.cum_threshold)
    if cfg.scope not in ("all", "domestic"):
        raise ValueError(f"scope must be 'all' or 'domestic', got {cfg.scope!r}")

    column = {label: i for i, label in enumerate(table.labels)}
    unknown = [f for f in dict.fromkeys(focals) if f not in column]
    if unknown:
        raise ValueError(f"focal(s) not in the ICIO table: {unknown}")

    A = technical_coefficients(table.Z, table.x)
    frames: list[pd.DataFrame] = []
    for focal in dict.fromkeys(focals):
        j = column[focal]
        if not (np.isfinite(table.x[j]) and table.x[j] > 0):
            _warn_once(warnings, f"focal {focal} has zero output in the {table.year} table, so it has no tiers")
            continue
        group = area_group(table.areas[j]) if cfg.scope == "domestic" else None
        for tier, v in enumerate(tier_vectors(A, j, cfg.tiers), start=1):
            agg = aggregate_tier(v, table.areas, table.sectors, area_group=group)
            rows = select_rows(
                agg, selection=cfg.selection, top_n=cfg.top_n, cum_threshold=cfg.cum_threshold
            )
            if rows.empty:
                _warn_once(
                    warnings,
                    f"focal {focal}: tier {tier} has a total of zero (no upstream supply), "
                    f"so tiers {tier} to {cfg.tiers} have no rows",
                )
                break
            rows.insert(0, "focal", focal)
            rows.insert(1, "tier", np.int64(tier))
            rows["sector_name"] = [ICIO_SECTORS.get(s, s) for s in rows["sector"]]
            frames.append(rows[TIERS])
    if not frames:
        return _empty_tiers()
    out = pd.concat(frames, ignore_index=True)
    return out.astype({"tier": np.int64, "rank": np.int64})


def read_tiers_csv(path: Path) -> pd.DataFrame:
    """Load a precomputed TIERS csv (for --tiers-from and the bundled examples).

    Raises ValueError if a TIERS column is missing or a value is blank. Extra columns are dropped.
    Floats are parsed round-trip exact, so a frame written with to_csv reads back unchanged.
    """
    path = Path(path)
    header = pd.read_csv(path, nrows=0)
    validate(header, TIERS, f"tiers csv {path.name}")
    df = pd.read_csv(
        path,
        usecols=TIERS,
        dtype={
            "focal": str,
            "tier": np.int64,
            "rank": np.int64,
            "sector": str,
            "sector_name": str,
            "value": np.float64,
            "share": np.float64,
            "cum_share": np.float64,
            "tier_total": np.float64,
        },
        **_EXACT_FLOATS,
    )
    if df.isna().any().any():
        bad = [c for c in TIERS if df[c].isna().any()]
        raise ValueError(f"tiers csv {path.name}: blank values in {bad}")
    return df[TIERS]
