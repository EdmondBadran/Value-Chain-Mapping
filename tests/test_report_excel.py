"""Excel report: sheet layout, block positions and a few values, from hand-built RunResult frames."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import pytest

from conftest import make_scores_df, make_tiers_df
from vcmap.report_excel import CITATION_ENCORE, CITATION_ICIO, write_excel
from vcmap.schemas import (
    ASSETS_MAPPED,
    CHAIN,
    CONTRIBUTIONS,
    DIMENSION_LABELS,
    DIMENSIONS,
    ICIO_SECTORS,
    KIND,
    SUMMARY,
    RunConfig,
    RunResult,
    totals_columns,
)

SECTORS = ["C10T12", "A01", "G", "H50", "K", "L", "M", "C20", "D", "J62_63", "N", "F"]
FOCALS = [
    ("DNK", "C10T12", "1050"),
    ("DEU", "C21", "2100"),
    ("SWE", "C24A", "2410"),
    ("USA", "J62_63", "6201"),
    ("VNM", "C13T15", "1410"),
    ("NLD", "H52", "5210"),
]
SHEETS = [
    "Introduction",
    "Value Chain Skeleton",
    "Tier Calculations",
    "Sector Scores",
    "Merged Chain",
    "Dashboard",
]


# --------------------------------------------------------------------------------------
# Hand-built RunResult frames (shared with the other report tests)
# --------------------------------------------------------------------------------------


def reference_score(assets: pd.DataFrame, tiers: pd.DataFrame, sector_scores: pd.DataFrame, n_tiers: int):
    """Plain restatement of the scoring rules, used only to build report inputs."""
    dims = list(DIMENSIONS)
    chain_rows, summary_rows, totals_rows, contrib_rows = [], [], [], []
    for a in assets.itertuples(index=False):
        rows = tiers[tiers["focal"] == a.focal].sort_values(["tier", "rank"], kind="stable")
        shares = rows["share"].to_numpy(dtype=float)
        scores = np.array([sector_scores.loc[s, dims].to_numpy(dtype=int) for s in rows["sector"]], dtype=int)
        scores = scores.reshape(len(rows), len(dims))
        for rec, vec in zip(rows.itertuples(index=False), scores, strict=True):
            chain_rows.append(
                {
                    "asset_id": a.asset_id,
                    "focal": a.focal,
                    "tier": rec.tier,
                    "rank": rec.rank,
                    "sector": rec.sector,
                    "share": rec.share,
                    **dict(zip(dims, (int(v) for v in vec), strict=True)),
                }
            )
        cum = scores.sum(axis=0)
        mx = scores.max(axis=0) if len(rows) else np.zeros(len(dims), dtype=int)
        weighted = shares @ scores if len(rows) else np.zeros(len(dims))
        norm = weighted / shares.sum() if shares.sum() > 0 else np.zeros(len(dims))
        for i, d in enumerate(dims):
            summary_rows.append(
                {
                    "asset_id": a.asset_id,
                    "dimension": d,
                    "kind": KIND[d],
                    "cumulative": int(cum[i]),
                    "maximum": int(mx[i]),
                    "weighted": float(weighted[i]),
                    "weighted_norm": float(norm[i]),
                }
            )
        coverage = {
            f"coverage_tier{t}": float(rows.loc[rows["tier"] == t, "share"].sum()) for t in range(1, n_tiers + 1)
        }
        for kind in ("pressure", "dependency"):
            idx = [i for i, d in enumerate(dims) if KIND[d] == kind]
            totals_rows.append(
                {
                    "asset_id": a.asset_id,
                    "kind": kind,
                    "total_cumulative": int(cum[idx].sum()),
                    "total_maximum": int(mx[idx].max()),
                    "total_weighted": float(weighted[idx].sum()),
                    "total_weighted_norm": float(norm[idx].sum()),
                    "captured_share_sum": float(shares.sum()),
                    **coverage,
                }
            )
        by_sector = (
            rows.groupby("sector")["share"]
            .sum()
            .reset_index()
            .sort_values(["share", "sector"], ascending=[False, True], kind="stable")
        )
        total = float(by_sector["share"].sum())
        for rec in by_sector.itertuples(index=False):
            contrib_rows.append(
                {
                    "asset_id": a.asset_id,
                    "sector": rec.sector,
                    "sector_name": ICIO_SECTORS[rec.sector],
                    "share_sum": float(rec.share),
                    "share_norm": float(rec.share) / total,
                }
            )
    chain = pd.DataFrame(chain_rows, columns=CHAIN)
    summary = pd.DataFrame(summary_rows, columns=SUMMARY)
    totals = pd.DataFrame(totals_rows, columns=totals_columns(n_tiers))
    contributions = pd.DataFrame(contrib_rows, columns=CONTRIBUTIONS)
    return chain, summary, totals, contributions


def _assemble(assets, tiers, sector_scores, cfg, warnings) -> RunResult:
    chain, summary, totals, contributions = reference_score(assets, tiers, sector_scores, cfg.tiers)
    return RunResult(
        config=cfg,
        assets=assets,
        tiers=tiers,
        sector_scores=sector_scores,
        chain=chain,
        summary=summary,
        totals=totals,
        contributions=contributions,
        warnings=list(warnings or []),
    )


def make_result(
    n_assets: int = 6,
    tiers: int = 3,
    warnings: list[str] | None = None,
    n_focals: int | None = None,
    cfg: RunConfig | None = None,
) -> RunResult:
    """n_assets assets over n_focals focal columns, 4 kept sectors per tier."""
    n_focals = n_focals or n_assets
    records, tier_rows, used = [], [], []
    for i in range(n_assets):
        area, sector, isic = FOCALS[i % n_focals]
        focal = f"{area}_{sector}"
        records.append(
            {
                "asset_id": f"EX{i + 1:02d}",
                "asset_name": f"Example Company {i + 1}",
                "isic_code": isic,
                "country": area,
                "weight": float("nan") if i % 2 else 1.0 + i,
                "division": isic[:2],
                "icio_sector": sector,
                "area": area,
                "focal": focal,
            }
        )
        if focal not in used:
            used.append(focal)
            k = len(used) - 1
            for t in range(1, tiers + 1):
                for j, base in enumerate((0.40, 0.25, 0.15, 0.08)):
                    tier_rows.append((focal, t, j + 1, SECTORS[(k * 3 + t * 2 + j) % len(SECTORS)], base / t))
    assets = pd.DataFrame.from_records(records, columns=ASSETS_MAPPED)
    rng = np.random.default_rng(7)
    sector_scores = make_scores_df({s: rng.integers(0, 6, size=len(DIMENSIONS)).tolist() for s in SECTORS})
    cfg = cfg or RunConfig(year=2022, tiers=tiers)
    return _assemble(assets, make_tiers_df(tier_rows), sector_scores, cfg, warnings)


def make_tiny_result(warnings: list[str] | None = None) -> RunResult:
    """One asset, two tiers of two sectors; every number below can be checked by hand.

    Tier 1: G 0.5, K 0.3. Tier 2: G 0.4, A01 0.2. Sum of shares 1.4.
    disturbances: G 3, K 1, A01 5 -> cumulative 3+1+3+5 = 12, maximum 5, weighted 1.5+0.3+1.2+1.0 = 4.0.
    emissions_ghg: G 2, K 5, A01 0 -> cumulative 9, maximum 5, weighted 1.0+1.5+0.8 = 3.3.
    pollination: G 4, K 0, A01 2 -> cumulative 10, maximum 4, weighted 2.0+1.6+0.4 = 4.0.
    """
    assets = pd.DataFrame(
        [
            {
                "asset_id": "EX01",
                "asset_name": "Example Dairy Co",
                "isic_code": "1050",
                "country": "DNK",
                "weight": 12.5,
                "division": "10",
                "icio_sector": "C10T12",
                "area": "DNK",
                "focal": "DNK_C10T12",
            }
        ],
        columns=ASSETS_MAPPED,
    )
    tiers = make_tiers_df(
        [
            ("DNK_C10T12", 1, 1, "G", 0.5),
            ("DNK_C10T12", 1, 2, "K", 0.3),
            ("DNK_C10T12", 2, 1, "G", 0.4),
            ("DNK_C10T12", 2, 2, "A01", 0.2),
        ]
    )
    scores = make_scores_df(
        {
            "G": {"disturbances": 3, "emissions_ghg": 2, "pollination": 4},
            "K": {"disturbances": 1, "emissions_ghg": 5},
            "A01": {"disturbances": 5, "pollination": 2},
        }
    )
    return _assemble(assets, tiers, scores, RunConfig(year=2022, tiers=2), warnings)


# --------------------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------------------

D_COL = 7  # first dimension column on Merged Chain
DIM_COL = {d: D_COL + i for i, d in enumerate(DIMENSIONS)}


@pytest.fixture
def tiny_wb(tmp_path: Path):
    path = write_excel(make_tiny_result(["first warning", "second warning"]), tmp_path / "tiny.xlsx")
    return openpyxl.load_workbook(path)


def test_returns_path_and_creates_parent(tmp_path: Path):
    target = tmp_path / "deep" / "er" / "value_chain.xlsx"
    assert write_excel(make_tiny_result(), target) == target
    assert target.is_file()


def test_sheet_names_and_title_length(tiny_wb):
    assert tiny_wb.sheetnames == SHEETS
    assert all(len(name) <= 31 for name in tiny_wb.sheetnames)


def test_values_only_no_formulas(tmp_path: Path):
    wb = openpyxl.load_workbook(write_excel(make_result(), tmp_path / "all.xlsx"))
    for ws in wb:
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", f"{ws.title}!{cell.coordinate}"
                assert not (isinstance(cell.value, str) and cell.value.startswith("=")), f"{ws.title}!{cell.coordinate}"


def test_introduction_has_method_parameters_citations_and_warnings(tiny_wb):
    ws = tiny_wb["Introduction"]
    text = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    joined = "\n".join(text)
    assert CITATION_ICIO in text
    assert CITATION_ENCORE in text
    assert "OECD (2025) OECD Inter-Country Input-Output Database, http://oe.cd/icio" in joined
    assert "CC BY-SA 4.0" in joined
    assert "potential materiality at sector level per unit of output" in joined
    assert "N/A and ND ratings count as 0" in joined
    assert "first warning" in text and "second warning" in text
    labels = {row[0].value: row[1].value for row in ws.iter_rows(min_col=1, max_col=2) if row[0].value}
    assert labels["ICIO year"] == 2022
    assert labels["Tiers"] == 2
    assert labels["Selection"] == "top 4 sectors in each tier"
    assert labels["Assets"] == 1


def test_introduction_without_warnings_says_none(tmp_path: Path):
    ws = openpyxl.load_workbook(write_excel(make_tiny_result(), tmp_path / "x.xlsx"))["Introduction"]
    column = [row[0].value for row in ws.iter_rows(min_col=1, max_col=1)]
    assert column[column.index("Warnings") + 1] == "None"


def test_introduction_describes_cum_threshold_selection(tmp_path: Path):
    cfg = RunConfig(year=2019, tiers=3, selection="cum_threshold", cum_threshold=0.8, scope="domestic")
    ws = openpyxl.load_workbook(write_excel(make_result(2, cfg=cfg), tmp_path / "c.xlsx"))["Introduction"]
    labels = {row[0].value: row[1].value for row in ws.iter_rows(min_col=1, max_col=2) if row[0].value}
    assert "cumulative share of 0.8" in labels["Selection"]
    assert labels["Scope"] == "domestic"
    assert labels["ICIO year"] == 2019


def test_skeleton_columns_and_values(tiny_wb):
    ws = tiny_wb["Value Chain Skeleton"]
    header = [c.value for c in ws[1]]
    assert header == [
        "asset_id",
        "asset_name",
        "isic_code",
        "country",
        "focal",
        "captured_share_sum",
        "coverage_tier1",
        "coverage_tier2",
        "weight",
    ]
    row = [c.value for c in ws[2]]
    assert row[:5] == ["EX01", "Example Dairy Co", "1050", "DNK", "DNK_C10T12"]
    assert row[5] == pytest.approx(1.4)
    assert row[6] == pytest.approx(0.8)
    assert row[7] == pytest.approx(0.6)
    assert row[8] == 12.5
    assert ws.freeze_panes == "B2"
    assert ws.max_row == 2


@pytest.mark.parametrize("n_tiers", [1, 2, 4])
def test_skeleton_has_one_coverage_column_per_tier(tmp_path: Path, n_tiers: int):
    ws = openpyxl.load_workbook(write_excel(make_result(3, tiers=n_tiers), tmp_path / "t.xlsx"))["Value Chain Skeleton"]
    header = [c.value for c in ws[1]]
    assert [h for h in header if str(h).startswith("coverage_tier")] == [
        f"coverage_tier{t}" for t in range(1, n_tiers + 1)
    ]
    assert ws.max_row == 4
    first = [c.value for c in ws[2]]
    assert first[5] == pytest.approx(sum(first[6 : 6 + n_tiers]))


def test_skeleton_weight_column_is_blank_for_missing_weight(tmp_path: Path):
    ws = openpyxl.load_workbook(write_excel(make_result(2), tmp_path / "w.xlsx"))["Value Chain Skeleton"]
    assert ws.cell(row=1, column=10).value == "weight"
    assert ws.cell(row=2, column=10).value == 1.0
    assert ws.cell(row=3, column=10).value is None


def test_tier_calculations_single_block(tiny_wb):
    ws = tiny_wb["Tier Calculations"]
    assert [c.value for c in ws[1]][:7] == [
        "Focal",
        "Tier",
        "Rank",
        "Sector",
        "Sector name",
        "Share",
        "Cumulative share",
    ]
    assert [ws.cell(row=r, column=2).value for r in range(2, 6)] == [1, 1, 2, 2]
    assert [ws.cell(row=r, column=4).value for r in range(2, 6)] == ["G", "K", "G", "A01"]
    assert ws.cell(row=2, column=5).value == ICIO_SECTORS["G"]
    assert ws.cell(row=2, column=6).value == pytest.approx(0.5)
    assert ws.cell(row=3, column=7).value == pytest.approx(0.8)
    assert ws.cell(row=2, column=8).value == "EX01"
    assert ws.cell(row=6, column=1).value == "Total"
    assert ws.cell(row=6, column=6).value == pytest.approx(1.4)
    assert ws.freeze_panes == "A2"


def test_tier_calculations_blocks_are_fifteen_rows_apart(tmp_path: Path):
    ws = openpyxl.load_workbook(write_excel(make_result(), tmp_path / "b.xlsx"))["Tier Calculations"]
    for k, (area, sector, _isic) in enumerate(FOCALS):
        start = 1 + 15 * k
        assert ws.cell(row=start, column=1).value == "Focal"
        assert ws.cell(row=start + 1, column=1).value == f"{area}_{sector}"
        assert ws.cell(row=start + 13, column=1).value == "Total"
        assert ws.cell(row=start + 14, column=1).value is None


def test_tier_calculations_one_block_per_distinct_focal(tmp_path: Path):
    result = make_result(4, n_focals=2)
    ws = openpyxl.load_workbook(write_excel(result, tmp_path / "s.xlsx"))["Tier Calculations"]
    headers = [r for r in range(1, ws.max_row + 1) if ws.cell(row=r, column=1).value == "Focal"]
    assert headers == [1, 16]
    assert ws.cell(row=2, column=8).value == "EX01, EX03"
    assert ws.cell(row=17, column=8).value == "EX02, EX04"


def test_sector_scores_rows_are_the_sectors_in_the_chain(tiny_wb):
    ws = tiny_wb["Sector Scores"]
    header = [c.value for c in ws[1]]
    assert header[:2] == ["Sector", "Sector name"]
    assert header[2:40] == [DIMENSION_LABELS[d] for d in DIMENSIONS]
    assert [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)] == ["A01", "G", "K"]
    row_g = {c.column: c.value for c in ws[3]}
    assert row_g[2] == ICIO_SECTORS["G"]
    assert row_g[2 + 1 + DIMENSIONS.index("disturbances")] == 3
    assert row_g[2 + 1 + DIMENSIONS.index("pollination")] == 4
    assert row_g[41] == 1
    assert ws.freeze_panes == "C2"


def test_sector_scores_missing_sector_is_zero_row(tmp_path: Path):
    result = make_tiny_result()
    result.sector_scores = result.sector_scores.drop(index="K")
    ws = openpyxl.load_workbook(write_excel(result, tmp_path / "m.xlsx"))["Sector Scores"]
    k_row = next(r for r in range(2, ws.max_row + 1) if ws.cell(row=r, column=1).value == "K")
    assert [ws.cell(row=k_row, column=c).value for c in range(3, 42)] == [0] * 39


def test_merged_chain_tiny_block(tiny_wb):
    ws = tiny_wb["Merged Chain"]
    header = [c.value for c in ws[1]]
    assert header[:6] == ["Asset", "Focal", "Tier", "Rank", "Sector", "Share"]
    assert header[6:44] == [DIMENSION_LABELS[d] for d in DIMENSIONS]
    # kept rows, rows 2..5
    assert [ws.cell(row=r, column=5).value for r in range(2, 6)] == ["G", "K", "G", "A01"]
    assert [ws.cell(row=r, column=3).value for r in range(2, 6)] == [1, 1, 2, 2]
    assert [ws.cell(row=r, column=DIM_COL["disturbances"]).value for r in range(2, 6)] == [3, 1, 3, 5]
    # summary rows 6..9
    assert [ws.cell(row=r, column=5).value for r in range(6, 10)] == [
        "Cumulative",
        "Maximum",
        "Weighted",
        "Weighted (normalised)",
    ]
    col = DIM_COL["disturbances"]
    assert ws.cell(row=6, column=col).value == 12
    assert ws.cell(row=7, column=col).value == 5
    assert ws.cell(row=8, column=col).value == pytest.approx(4.0)
    assert ws.cell(row=9, column=col).value == pytest.approx(4.0 / 1.4)
    col = DIM_COL["emissions_ghg"]
    assert [ws.cell(row=r, column=col).value for r in (6, 7)] == [9, 5]
    assert ws.cell(row=8, column=col).value == pytest.approx(3.3)
    col = DIM_COL["pollination"]
    assert [ws.cell(row=r, column=col).value for r in (6, 7)] == [10, 4]
    assert ws.cell(row=8, column=col).value == pytest.approx(4.0)
    assert ws.cell(row=9, column=col).value == pytest.approx(4.0 / 1.4)
    assert ws.cell(row=6, column=1).value == "EX01"
    assert ws.cell(row=10, column=1).value is None
    assert ws.freeze_panes == "G2"


def test_merged_chain_blocks_are_seventeen_rows_apart(tmp_path: Path):
    ws = openpyxl.load_workbook(write_excel(make_result(), tmp_path / "mc.xlsx"))["Merged Chain"]
    for i in range(6):
        first = 2 + 17 * i
        assert ws.cell(row=first, column=1).value == f"EX{i + 1:02d}"
        assert ws.cell(row=first, column=3).value == 1
        assert ws.cell(row=first + 11, column=3).value == 3
        assert ws.cell(row=first + 12, column=5).value == "Cumulative"
        assert ws.cell(row=first + 15, column=5).value == "Weighted (normalised)"
        assert ws.cell(row=first + 16, column=1).value is None


def test_merged_chain_cumulative_equals_column_sum(tmp_path: Path):
    result = make_result(3)
    ws = openpyxl.load_workbook(write_excel(result, tmp_path / "cs.xlsx"))["Merged Chain"]
    first = 2 + 17  # second asset
    for dim in ("emissions_ghg", "volume_water_use", "pollination"):
        col = DIM_COL[dim]
        kept = [ws.cell(row=r, column=col).value for r in range(first, first + 12)]
        assert ws.cell(row=first + 12, column=col).value == sum(kept)
        assert ws.cell(row=first + 13, column=col).value == max(kept)


def test_dashboard_tiny_block_layout(tiny_wb):
    ws = tiny_wb["Dashboard"]
    assert ws.cell(row=1, column=1).value == "EX01 - Example Dairy Co"
    assert "focal DNK_C10T12" in ws.cell(row=2, column=1).value
    assert "captured share sum 1.4000" in ws.cell(row=2, column=1).value
    assert [c.value for c in ws[3]][:5] == ["Dimension", "Cumulative", "Maximum", "Weighted", "Weighted (normalised)"]
    assert ws.cell(row=4, column=1).value == "Pressures"
    # pressures rows 5..17
    assert ws.cell(row=5, column=1).value == DIMENSION_LABELS["disturbances"]
    assert [ws.cell(row=5, column=c).value for c in (2, 3)] == [12, 5]
    assert ws.cell(row=5, column=4).value == pytest.approx(4.0)
    assert ws.cell(row=5, column=5).value == pytest.approx(4.0 / 1.4)
    assert ws.cell(row=17, column=1).value == DIMENSION_LABELS["invasive_species"]
    assert ws.cell(row=18, column=1).value == "Total pressures"
    assert [ws.cell(row=18, column=c).value for c in (2, 3)] == [21, 5]
    assert ws.cell(row=18, column=4).value == pytest.approx(7.3)
    assert ws.cell(row=18, column=5).value == pytest.approx(7.3 / 1.4)
    # dependencies rows 20..44
    assert ws.cell(row=19, column=1).value == "Dependencies"
    assert ws.cell(row=20, column=1).value == DIMENSION_LABELS["other_provisioning"]
    assert ws.cell(row=44, column=1).value == DIMENSION_LABELS["spiritual_artistic_symbolic"]
    pollination_row = 20 + DIMENSIONS.index("pollination") - 13
    assert ws.cell(row=pollination_row, column=1).value == "Pollination"
    assert [ws.cell(row=pollination_row, column=c).value for c in (2, 3)] == [10, 4]
    assert ws.cell(row=45, column=1).value == "Total dependencies"
    assert [ws.cell(row=45, column=c).value for c in (2, 3)] == [10, 4]
    assert ws.cell(row=45, column=4).value == pytest.approx(4.0)
    # contributions
    assert ws.cell(row=46, column=1).value is None
    assert ws.cell(row=47, column=1).value == "Sector contribution"
    assert [c.value for c in ws[48]][:4] == ["Sector name", "Sector", "Share sum", "Share (normalised)"]
    assert [ws.cell(row=r, column=2).value for r in (49, 50, 51)] == ["G", "K", "A01"]
    assert [ws.cell(row=r, column=3).value for r in (49, 50, 51)] == pytest.approx([0.9, 0.3, 0.2])
    assert [ws.cell(row=r, column=4).value for r in (49, 50, 51)] == pytest.approx([0.9 / 1.4, 0.3 / 1.4, 0.2 / 1.4])
    assert sum(ws.cell(row=r, column=4).value for r in (49, 50, 51)) == pytest.approx(1.0)
    assert ws.max_row == 51


def test_dashboard_second_block_follows_after_two_blank_rows(tmp_path: Path):
    result = make_result(2)
    ws = openpyxl.load_workbook(write_excel(result, tmp_path / "d.xlsx"))["Dashboard"]
    n_contrib = int((result.contributions["asset_id"] == "EX01").sum())
    second = 49 + n_contrib + 2
    assert ws.cell(row=second - 1, column=1).value is None
    assert ws.cell(row=second - 2, column=1).value is None
    assert ws.cell(row=second, column=1).value == "EX02 - Example Company 2"
    assert ws.cell(row=second + 3, column=1).value == "Pressures"


def test_asset_without_tier_rows_still_writes(tmp_path: Path):
    result = make_result(2)
    result.tiers = result.tiers[result.tiers["focal"] != result.assets.loc[1, "focal"]]
    chain, summary, totals, contributions = reference_score(result.assets, result.tiers, result.sector_scores, 3)
    result.chain, result.summary, result.totals, result.contributions = chain, summary, totals, contributions
    wb = openpyxl.load_workbook(write_excel(result, tmp_path / "e.xlsx"))
    skeleton = wb["Value Chain Skeleton"]
    assert skeleton.cell(row=3, column=6).value == 0
    chain_ws = wb["Merged Chain"]
    second = 2 + 17
    assert chain_ws.cell(row=second, column=5).value == "Cumulative"
    assert chain_ws.cell(row=second, column=DIM_COL["emissions_ghg"]).value == 0
    dash = wb["Dashboard"]
    n_contrib = int((contributions["asset_id"] == "EX01").sum())
    assert dash.cell(row=49 + n_contrib + 2, column=1).value == "EX02 - Example Company 2"


def test_hand_built_frames_follow_the_schemas():
    result = make_result()
    assert list(result.chain.columns) == CHAIN
    assert list(result.summary.columns) == SUMMARY
    assert list(result.totals.columns) == totals_columns(3)
    assert list(result.contributions.columns) == CONTRIBUTIONS
    assert len(result.summary) == 6 * 38
    assert len(result.totals) == 6 * 2


def test_header_labels_use_dimension_labels(tmp_path: Path):
    wb = openpyxl.load_workbook(write_excel(make_result(1), tmp_path / "h.xlsx"))
    labels = set(DIMENSION_LABELS.values())
    chain_header = {c.value for c in wb["Merged Chain"][1]}
    assert labels <= chain_header
    dashboard_labels = {wb["Dashboard"].cell(row=r, column=1).value for r in range(1, 60)}
    assert labels <= dashboard_labels
