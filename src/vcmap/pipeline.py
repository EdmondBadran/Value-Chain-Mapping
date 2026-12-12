"""End-to-end run: assets -> tiers -> sector scores -> scored chain."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from vcmap import concordance, encore, icio, tiers
from vcmap import score as score_module
from vcmap.schemas import RunConfig, RunResult


def _dedupe(messages: list[str]) -> list[str]:
    """Drop repeated messages, keeping the first occurrence of each."""
    return list(dict.fromkeys(messages))


def _resolve_focals(assets: pd.DataFrame, known_areas: set[str] | None, warnings: list[str]) -> pd.DataFrame:
    """Overwrite `area` and `focal` with the resolved ICIO area (CHN -> CN1, unknown -> ROW)."""
    assets = assets.copy()
    focals = [
        tiers.resolve_focal(str(area), str(sector), known_areas, warnings)
        for area, sector in zip(assets["area"], assets["icio_sector"], strict=True)
    ]
    assets["focal"] = focals
    # Areas never contain an underscore; sector codes such as C17_18 do.
    assets["area"] = [f.split("_", 1)[0] for f in focals]
    return assets


def _tiers_from_file(path: Path, focals: list[str], cfg: RunConfig, warnings: list[str]) -> pd.DataFrame:
    """Precomputed TIERS restricted to the focals this run needs and to cfg.tiers tiers."""
    table = tiers.read_tiers_csv(path)
    table = table[table["focal"].isin(focals) & (table["tier"] <= cfg.tiers)]
    present = set(table["focal"])
    for focal in focals:
        if focal not in present:
            warnings.append(f"no precomputed tiers for focal {focal} in {path.name}; its assets have an empty chain")
    if len(table) and int(table["tier"].max()) < cfg.tiers:
        warnings.append(f"{path.name} holds {int(table['tier'].max())} tier(s); {cfg.tiers} were requested")
    return table.reset_index(drop=True)


def run(cfg: RunConfig, assets_path: Path, *, tiers_from: Path | None = None) -> RunResult:
    """read_assets -> map_assets -> (read_tiers_csv | load_icio -> compute_tiers) -> sector scores -> score."""
    warnings: list[str] = []

    assets = concordance.read_assets(Path(assets_path))
    assets = concordance.map_assets(assets, warnings)

    if tiers_from is not None:
        assets = _resolve_focals(assets, None, warnings)
        focals = list(dict.fromkeys(assets["focal"]))
        tier_rows = _tiers_from_file(Path(tiers_from), focals, cfg, warnings)
    else:
        table = icio.load_icio(cfg.year, cfg)
        assets = _resolve_focals(assets, set(table.areas), warnings)
        focals = list(dict.fromkeys(assets["focal"]))
        tier_rows = tiers.compute_tiers(table, focals, cfg, warnings)

    if cfg.encore_path is not None:
        activities = encore.load_encore(Path(cfg.encore_path), sheet=cfg.encore_sheet)
        sector_scores = encore.build_sector_scores(activities, warnings)
    else:
        sector_scores = encore.load_sector_scores(cfg.sector_scores_path)

    chain, summary, totals, contributions = score_module.score(
        assets, tier_rows, sector_scores, warnings, n_tiers=cfg.tiers
    )

    return RunResult(
        config=cfg,
        assets=assets,
        tiers=tier_rows,
        sector_scores=sector_scores,
        chain=chain,
        summary=summary,
        totals=totals,
        contributions=contributions,
        warnings=_dedupe(warnings),
    )
