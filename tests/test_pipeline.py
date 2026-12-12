"""Pipeline wiring: call order, focal resolution, warning de-duplication, --tiers-from path.

The ICIO/tier and ENCORE/scoring functions are replaced by recorders, so these tests check only how
the pipeline chains them. The last block runs the real modules on small hand-made inputs.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import openpyxl
import pandas as pd
import pytest

from conftest import FIXTURES, make_scores_df, make_tiers_df
from vcmap import concordance, encore, icio, pipeline, tiers
from vcmap import score as score_module
from vcmap.schemas import (
    ASSETS_IN,
    ASSETS_MAPPED,
    CHAIN,
    CONTRIBUTIONS,
    DIMENSIONS,
    SUMMARY,
    IcioTable,
    RunConfig,
    RunResult,
    totals_columns,
)

# --------------------------------------------------------------------------------------
# Recorders for the ICIO/tier and ENCORE/scoring functions
# --------------------------------------------------------------------------------------

ASSET_ROWS = [
    # asset_id, name, isic, country, sector
    ("EX01", "Example Dairy Co", "1050", "DNK", "C10T12"),
    ("EX02", "Example Bakery Co", "1071", "DNK", "C10T12"),
    ("EX03", "Example Pharma", "2100", "DEU", "C21"),
    ("EX04", "Example Chemicals", "2011", "CHN", "C20"),
    ("EX05", "Example Resins", "2016", "CHN", "C20"),
]
CHN_WARNING = "CHN has no data of its own in this ICIO edition; using CN1"


def tiers_for(focals: list[str], n_tiers: int = 3) -> pd.DataFrame:
    rows = []
    for focal in focals:
        for t in range(1, n_tiers + 1):
            rows.append((focal, t, 1, "G", 0.5))
            rows.append((focal, t, 2, "K", 0.25))
    return make_tiers_df(rows)


@pytest.fixture
def rec(monkeypatch) -> SimpleNamespace:
    """Replace every ICIO/tier and ENCORE/scoring entry point the pipeline uses; `rec.calls` lists them in order."""
    state = SimpleNamespace(calls=[], args={}, tiers_file=None, scores=make_scores_df({"G": {"emissions_ghg": 3}}))

    def read_assets(path):
        state.calls.append("read_assets")
        state.args["read_assets"] = path
        return pd.DataFrame([r[:4] + (1.0,) for r in ASSET_ROWS], columns=ASSETS_IN)

    def map_assets(assets, warnings):
        state.calls.append("map_assets")
        warnings.append("map note")
        out = assets.copy()
        out["division"] = [r[2][:2] for r in ASSET_ROWS]
        out["icio_sector"] = [r[4] for r in ASSET_ROWS]
        out["area"] = out["country"]
        out["focal"] = [f"{r[3]}_{r[4]}" for r in ASSET_ROWS]
        return out[ASSETS_MAPPED]

    def load_icio(year, cfg):
        state.calls.append("load_icio")
        state.args["load_icio"] = (year, cfg)
        labels = ["DNK_C10T12", "DEU_C21", "CN1_C20"]
        return IcioTable(
            year=year,
            labels=labels,
            areas=[x.split("_")[0] for x in labels],
            sectors=[x.split("_", 1)[1] for x in labels],
            Z=np.zeros((3, 3)),
            x=np.ones(3),
        )

    def resolve_focal(area, icio_sector, known_areas, warnings):
        state.calls.append("resolve_focal")
        state.args.setdefault("resolve_focal", []).append((area, icio_sector, known_areas))
        if area == "CHN":
            warnings.append(CHN_WARNING)
            area = "CN1"
        return f"{area}_{icio_sector}"

    def compute_tiers(table, focals, cfg, warnings):
        state.calls.append("compute_tiers")
        state.args["compute_tiers"] = (table, list(focals), cfg)
        return tiers_for(list(focals), cfg.tiers)

    def read_tiers_csv(path):
        state.calls.append("read_tiers_csv")
        state.args["read_tiers_csv"] = path
        return state.tiers_file

    def load_sector_scores(path=None):
        state.calls.append("load_sector_scores")
        state.args["load_sector_scores"] = path
        return state.scores

    def load_encore(path, sheet=None):
        state.calls.append("load_encore")
        state.args["load_encore"] = path
        state.args["load_encore_sheet"] = sheet
        return pd.DataFrame({"isic_code": ["C_10_101"]})

    def build_sector_scores(activities, warnings):
        state.calls.append("build_sector_scores")
        state.args["build_sector_scores"] = activities
        return state.scores

    def score(assets, tier_rows, sector_scores, warnings, *, n_tiers=3):
        state.calls.append("score")
        state.args["score"] = SimpleNamespace(assets=assets, tiers=tier_rows, scores=sector_scores, n_tiers=n_tiers)
        warnings.extend(["score note", CHN_WARNING, "score note"])
        return (
            pd.DataFrame(columns=CHAIN),
            pd.DataFrame(columns=SUMMARY),
            pd.DataFrame(columns=totals_columns(n_tiers)),
            pd.DataFrame(columns=CONTRIBUTIONS),
        )

    monkeypatch.setattr(concordance, "read_assets", read_assets)
    monkeypatch.setattr(concordance, "map_assets", map_assets)
    monkeypatch.setattr(icio, "load_icio", load_icio)
    monkeypatch.setattr(tiers, "resolve_focal", resolve_focal)
    monkeypatch.setattr(tiers, "compute_tiers", compute_tiers)
    monkeypatch.setattr(tiers, "read_tiers_csv", read_tiers_csv)
    monkeypatch.setattr(encore, "load_sector_scores", load_sector_scores)
    monkeypatch.setattr(encore, "load_encore", load_encore)
    monkeypatch.setattr(encore, "build_sector_scores", build_sector_scores)
    monkeypatch.setattr(score_module, "score", score)
    return state


# --------------------------------------------------------------------------------------
# ICIO path
# --------------------------------------------------------------------------------------


def test_call_order_on_an_icio_run(rec):
    pipeline.run(RunConfig(year=2022), Path("assets.csv"))
    assert rec.calls == [
        "read_assets",
        "map_assets",
        "load_icio",
        *["resolve_focal"] * len(ASSET_ROWS),
        "compute_tiers",
        "load_sector_scores",
        "score",
    ]


def test_assets_path_and_year_reach_the_readers(rec):
    cfg = RunConfig(year=2019)
    pipeline.run(cfg, Path("my_assets.csv"))
    assert rec.args["read_assets"] == Path("my_assets.csv")
    assert rec.args["load_icio"] == (2019, cfg)


def test_resolve_focal_is_given_the_known_areas(rec):
    pipeline.run(RunConfig(year=2022), Path("a.csv"))
    seen = rec.args["resolve_focal"]
    assert [(a, s) for a, s, _ in seen] == [(r[3], r[4]) for r in ASSET_ROWS]
    assert all(known == {"DNK", "DEU", "CN1"} for _, _, known in seen)


def test_compute_tiers_gets_each_focal_once_in_order(rec):
    cfg = RunConfig(year=2022, tiers=2)
    pipeline.run(cfg, Path("a.csv"))
    table, focals, used_cfg = rec.args["compute_tiers"]
    assert focals == ["DNK_C10T12", "DEU_C21", "CN1_C20"]
    assert used_cfg is cfg
    assert table.year == 2022


def test_chn_is_remapped_to_cn1_and_overwrites_area_and_focal(rec):
    result = pipeline.run(RunConfig(year=2022), Path("a.csv"))
    chn = result.assets[result.assets["asset_id"].isin(["EX04", "EX05"])]
    assert chn["area"].tolist() == ["CN1", "CN1"]
    assert chn["focal"].tolist() == ["CN1_C20", "CN1_C20"]
    assert chn["country"].tolist() == ["CHN", "CHN"]  # the input column is left alone
    assert rec.args["score"].assets["focal"].tolist() == result.assets["focal"].tolist()
    assert "CHN_C20" not in set(rec.args["score"].tiers["focal"])


def test_warnings_are_collected_once_in_first_seen_order(rec):
    result = pipeline.run(RunConfig(year=2022), Path("a.csv"))
    # map note, the CHN warning added for both CHN assets, then the score notes (one repeats the CHN text)
    assert result.warnings == ["map note", CHN_WARNING, "score note"]


def test_sector_scores_default_and_explicit_path(rec):
    pipeline.run(RunConfig(year=2022), Path("a.csv"))
    assert rec.args["load_sector_scores"] is None
    scores_csv = Path("my_scores.csv")
    pipeline.run(RunConfig(year=2022, sector_scores_path=scores_csv), Path("a.csv"))
    assert rec.args["load_sector_scores"] == scores_csv
    assert "load_encore" not in rec.args


def test_encore_path_builds_the_scores_instead_of_loading(rec):
    cfg = RunConfig(year=2022, encore_path=Path("kb.xlsx"))
    pipeline.run(cfg, Path("a.csv"))
    assert rec.args["load_encore"] == Path("kb.xlsx")
    assert "build_sector_scores" in rec.args
    assert "load_sector_scores" not in rec.args
    assert rec.calls[-3:] == ["load_encore", "build_sector_scores", "score"]


def test_score_gets_n_tiers_and_the_computed_tiers(rec):
    pipeline.run(RunConfig(year=2022, tiers=2), Path("a.csv"))
    got = rec.args["score"]
    assert got.n_tiers == 2
    assert got.scores is rec.scores
    assert sorted(set(got.tiers["focal"])) == ["CN1_C20", "DEU_C21", "DNK_C10T12"]


def test_run_result_fields(rec):
    cfg = RunConfig(year=2022, tiers=4)
    result = pipeline.run(cfg, Path("a.csv"))
    assert isinstance(result, RunResult)
    assert result.config is cfg
    assert list(result.assets.columns) == ASSETS_MAPPED
    assert result.sector_scores is rec.scores
    assert list(result.chain.columns) == CHAIN
    assert list(result.totals.columns) == totals_columns(4)
    assert list(result.contributions.columns) == CONTRIBUTIONS


# --------------------------------------------------------------------------------------
# --tiers-from path
# --------------------------------------------------------------------------------------


def test_tiers_from_skips_icio_and_compute_tiers(rec):
    rec.tiers_file = tiers_for(["DNK_C10T12", "DEU_C21", "CN1_C20"])
    pipeline.run(RunConfig(year=2022), Path("a.csv"), tiers_from=Path("tiers.csv"))
    assert "load_icio" not in rec.calls
    assert "compute_tiers" not in rec.calls
    assert rec.args["read_tiers_csv"] == Path("tiers.csv")
    assert rec.calls[:2] == ["read_assets", "map_assets"]
    assert rec.calls.index("resolve_focal") < rec.calls.index("read_tiers_csv") < rec.calls.index("score")


def test_tiers_from_resolves_focals_without_known_areas(rec):
    rec.tiers_file = tiers_for(["DNK_C10T12", "DEU_C21", "CN1_C20"])
    result = pipeline.run(RunConfig(year=2022), Path("a.csv"), tiers_from=Path("tiers.csv"))
    assert all(known is None for _, _, known in rec.args["resolve_focal"])
    assert result.assets["focal"].tolist() == [
        "DNK_C10T12",
        "DNK_C10T12",
        "DEU_C21",
        "CN1_C20",
        "CN1_C20",
    ]
    assert result.assets["area"].tolist() == ["DNK", "DNK", "DEU", "CN1", "CN1"]


def test_tiers_from_keeps_only_the_needed_focals_and_tiers(rec):
    rec.tiers_file = tiers_for(["DNK_C10T12", "DEU_C21", "CN1_C20", "USA_J62_63"], n_tiers=3)
    result = pipeline.run(RunConfig(year=2022, tiers=2), Path("a.csv"), tiers_from=Path("tiers.csv"))
    assert sorted(set(result.tiers["focal"])) == ["CN1_C20", "DEU_C21", "DNK_C10T12"]
    assert set(result.tiers["tier"]) == {1, 2}
    assert result.tiers.index.tolist() == list(range(len(result.tiers)))
    assert rec.args["score"].tiers is result.tiers
    assert rec.args["score"].n_tiers == 2


def test_tiers_from_warns_about_a_missing_focal(rec):
    rec.tiers_file = tiers_for(["DNK_C10T12", "DEU_C21"])
    result = pipeline.run(RunConfig(year=2022), Path("a.csv"), tiers_from=Path("tiers.csv"))
    missing = [w for w in result.warnings if "CN1_C20" in w]
    assert len(missing) == 1
    assert "tiers.csv" in missing[0]
    assert not any("DEU_C21" in w for w in result.warnings)


def test_tiers_from_warns_when_the_file_has_fewer_tiers_than_requested(rec):
    rec.tiers_file = tiers_for(["DNK_C10T12", "DEU_C21", "CN1_C20"], n_tiers=2)
    result = pipeline.run(RunConfig(year=2022, tiers=3), Path("a.csv"), tiers_from=Path("tiers.csv"))
    assert any("2 tier(s)" in w and "3 were requested" in w for w in result.warnings)


def test_tiers_from_uses_encore_scores_too(rec):
    rec.tiers_file = tiers_for(["DNK_C10T12", "DEU_C21", "CN1_C20"])
    cfg = RunConfig(year=2022, encore_path=Path("kb.csv"))
    pipeline.run(cfg, Path("a.csv"), tiers_from=Path("tiers.csv"))
    assert "build_sector_scores" in rec.args


# --------------------------------------------------------------------------------------
# Real ICIO/tier and ENCORE/scoring modules on small inputs
# --------------------------------------------------------------------------------------


def write_assets(path: Path, rows: list[tuple[str, str, str, str, str]]) -> Path:
    lines = ["asset_id,asset_name,isic_code,country,weight"]
    lines += [",".join(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_real_modules_with_a_tiers_file(tmp_path: Path):
    assets = write_assets(
        tmp_path / "assets.csv",
        [
            ("EX01", "Example Dairy Co", "1050", "DNK", "0.5"),
            ("EX02", "Example Bakery Co", "1071", "dnk", ""),
            ("EX03", "Example Chemicals", "2011", "CHN", "0.25"),
        ],
    )
    tier_rows = []
    for focal in ("DNK_C10T12", "CN1_C20"):
        tier_rows += [
            (focal, 1, 1, "G", 0.5),
            (focal, 1, 2, "K", 0.25),
            (focal, 2, 1, "G", 0.4),
            (focal, 2, 2, "A01", 0.1),
        ]
    tiers_csv = tmp_path / "tiers.csv"
    make_tiers_df(tier_rows).to_csv(tiers_csv, index=False)
    scores_csv = tmp_path / "scores.csv"
    make_scores_df(
        {"G": {"emissions_ghg": 3}, "K": {"emissions_ghg": 5}, "A01": {"emissions_ghg": 1, "pollination": 4}}
    ).to_csv(scores_csv)

    cfg = RunConfig(year=2022, tiers=2, sector_scores_path=scores_csv)
    result = pipeline.run(cfg, assets, tiers_from=tiers_csv)

    assert result.assets["focal"].tolist() == ["DNK_C10T12", "DNK_C10T12", "CN1_C20"]
    assert result.assets["area"].tolist() == ["DNK", "DNK", "CN1"]
    assert any("CN1" in w for w in result.warnings)
    assert list(result.totals.columns) == totals_columns(2)
    # 4 kept rows per asset
    assert result.chain.groupby("asset_id").size().to_dict() == {"EX01": 4, "EX02": 4, "EX03": 4}
    summary = result.summary.set_index(["asset_id", "dimension"])
    assert summary.at[("EX01", "emissions_ghg"), "cumulative"] == 3 + 5 + 3 + 1
    assert summary.at[("EX01", "emissions_ghg"), "maximum"] == 5
    assert summary.at[("EX01", "emissions_ghg"), "weighted"] == pytest.approx(0.5 * 3 + 0.25 * 5 + 0.4 * 3 + 0.1 * 1)
    assert summary.at[("EX03", "pollination"), "weighted_norm"] == pytest.approx(0.1 * 4 / 1.25)
    totals = result.totals.set_index(["asset_id", "kind"])
    assert totals.at[("EX01", "pressure"), "captured_share_sum"] == pytest.approx(1.25)
    assert totals.at[("EX01", "pressure"), "coverage_tier1"] == pytest.approx(0.75)


def test_real_modules_with_the_tiny_icio_table(tmp_path: Path):
    icio_dir = tmp_path / "icio"
    icio_dir.mkdir()
    shutil.copy(FIXTURES / "icio_tiny.csv", icio_dir / "2022.csv")
    assets = write_assets(
        tmp_path / "assets.csv",
        [
            ("EX01", "Example Chemicals A", "2011", "AAA", "1"),
            ("EX02", "Example Chemicals B", "2016", "AAA", "1"),
            ("EX03", "Example Chemicals C", "2011", "CHN", "1"),
        ],
    )
    scores_csv = tmp_path / "scores.csv"
    make_scores_df({s: {"emissions_ghg": i + 1} for i, s in enumerate(("A01", "C20", "G", "K"))}).to_csv(scores_csv)
    cfg = RunConfig(
        year=2022,
        tiers=2,
        top_n=2,
        icio_dir=icio_dir,
        cache_dir=tmp_path / "cache",
        sector_scores_path=scores_csv,
    )
    result = pipeline.run(cfg, assets)

    assert result.assets["focal"].tolist() == ["AAA_C20", "AAA_C20", "CN1_C20"]
    assert set(result.tiers["focal"]) == {"AAA_C20", "CN1_C20"}
    assert (result.tiers.groupby(["focal", "tier"]).size() <= 2).all()
    assert any("CN1" in w for w in result.warnings)
    assert len(result.warnings) == len(set(result.warnings))
    # assets that share a focal share its tier rows
    chain = result.chain
    a = chain[chain["asset_id"] == "EX01"].drop(columns="asset_id").reset_index(drop=True)
    b = chain[chain["asset_id"] == "EX02"].drop(columns="asset_id").reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)
    assert (tmp_path / "cache").is_dir()


# --------------------------------------------------------------------------------------
# ENCORE workbook with more than one sheet
# --------------------------------------------------------------------------------------


def write_two_sheet_encore(path: Path) -> Path:
    """Two sheets that both carry ENCORE headers; they rate the activity under sector G 4 and 1."""
    wb = openpyxl.Workbook()
    for i, (name, rating) in enumerate((("Knowledge base", 4), ("Draft", 1))):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = name
        ws.append(["isic_code", *DIMENSIONS])
        ws.append(["G_46_461", *([rating] * len(DIMENSIONS))])
    wb.save(path)
    return path


def test_encore_sheet_is_passed_to_load_encore(rec):
    pipeline.run(RunConfig(year=2022, encore_path=Path("kb.xlsx")), Path("a.csv"))
    assert rec.args["load_encore_sheet"] is None
    pipeline.run(RunConfig(year=2022, encore_path=Path("kb.xlsx"), encore_sheet="Draft"), Path("a.csv"))
    assert rec.args["load_encore_sheet"] == "Draft"


def test_real_encore_workbook_needs_the_sheet_name(tmp_path: Path):
    assets = write_assets(tmp_path / "assets.csv", [("EX01", "Example Trader", "4610", "DNK", "1")])
    tiers_csv = tmp_path / "tiers.csv"
    make_tiers_df([("DNK_G", 1, 1, "G", 0.5)]).to_csv(tiers_csv, index=False)
    workbook = write_two_sheet_encore(tmp_path / "kb.xlsx")

    cfg = RunConfig(year=2022, tiers=1, encore_path=workbook)
    with pytest.raises(ValueError, match="several sheets"):
        pipeline.run(cfg, assets, tiers_from=tiers_csv)

    for sheet, rating in (("Knowledge base", 4), ("Draft", 1)):
        cfg = RunConfig(year=2022, tiers=1, encore_path=workbook, encore_sheet=sheet)
        result = pipeline.run(cfg, assets, tiers_from=tiers_csv)
        assert result.sector_scores.at["G", "emissions_ghg"] == rating
        summary = result.summary.set_index(["asset_id", "dimension"])
        assert summary.at[("EX01", "emissions_ghg"), "cumulative"] == rating
