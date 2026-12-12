from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from conftest import make_scores_df, make_tiers_df
from vcmap.schemas import (
    ASSETS_MAPPED,
    CHAIN,
    CONTRIBUTIONS,
    DEPENDENCIES,
    DIMENSIONS,
    ICIO_SECTORS,
    KIND,
    PRESSURES,
    SUMMARY,
    totals_columns,
)
from vcmap.score import score

DIMS = list(DIMENSIONS)
FOCAL = "DNK_C10T12"


def make_assets(pairs: list[tuple[str, str]]) -> pd.DataFrame:
    """ASSETS_MAPPED-shaped frame from (asset_id, focal) pairs."""
    rows = []
    for asset_id, focal in pairs:
        area, sector = focal.split("_", 1)
        rows.append([asset_id, f"Asset {asset_id}", "1050", area, np.nan, "10", sector, area, focal])
    return pd.DataFrame(rows, columns=ASSETS_MAPPED)


@pytest.fixture
def sector_scores() -> pd.DataFrame:
    return make_scores_df(
        {
            "A01": {"emissions_ghg": 3, "water_supply": 2, "disturbances": 1},
            "G": {"emissions_ghg": 5, "disturbances": 4, "pollination": 3},
            "K": {"emissions_ghg": 1, "pollination": 5},
            "C20": {"emissions_ghg": 2, "water_supply": 4},
        }
    )


@pytest.fixture
def tiers() -> pd.DataFrame:
    # DNK_C10T12: six kept rows over three tiers, shares add up to 1.3.
    #   scores:    A01 -> ghg 3, water 2, dist 1   G -> ghg 5, dist 4, pollination 3
    #              K   -> ghg 1, pollination 5     C20 -> ghg 2, water 4
    return make_tiers_df(
        [
            (FOCAL, 1, 1, "A01", 0.40),
            (FOCAL, 1, 2, "G", 0.20),
            (FOCAL, 2, 1, "G", 0.30),
            (FOCAL, 2, 2, "K", 0.10),
            (FOCAL, 3, 1, "A01", 0.25),
            (FOCAL, 3, 2, "C20", 0.05),
            # SWE_C21 keeps a single row in tier 1; tiers 2 and 3 are empty
            ("SWE_C21", 1, 1, "K", 0.50),
        ]
    )


def _summary_row(summary: pd.DataFrame, asset_id: str, dimension: str) -> pd.Series:
    rows = summary[(summary["asset_id"] == asset_id) & (summary["dimension"] == dimension)]
    assert len(rows) == 1
    return rows.iloc[0]


def _totals_row(totals: pd.DataFrame, asset_id: str, kind: str) -> pd.Series:
    rows = totals[(totals["asset_id"] == asset_id) & (totals["kind"] == kind)]
    assert len(rows) == 1
    return rows.iloc[0]


# --------------------------------------------------------------------------------------
# Hand-calculated example
# --------------------------------------------------------------------------------------


def test_cumulative_maximum_weighted_by_hand(tiers, sector_scores):
    chain, summary, totals, contributions = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])

    # emissions_ghg over the six rows: scores 3, 5, 5, 1, 3, 2 with shares .40 .20 .30 .10 .25 .05
    ghg = _summary_row(summary, "X1", "emissions_ghg")
    assert ghg["kind"] == "pressure"
    assert ghg["cumulative"] == 19
    assert ghg["maximum"] == 5
    assert ghg["weighted"] == pytest.approx(0.4 * 3 + 0.2 * 5 + 0.3 * 5 + 0.1 * 1 + 0.25 * 3 + 0.05 * 2)
    assert ghg["weighted"] == pytest.approx(4.65)
    assert ghg["weighted_norm"] == pytest.approx(4.65 / 1.3)

    water = _summary_row(summary, "X1", "water_supply")  # 2, 0, 0, 0, 2, 4
    assert water["kind"] == "dependency"
    assert (water["cumulative"], water["maximum"]) == (8, 4)
    assert water["weighted"] == pytest.approx(0.4 * 2 + 0.25 * 2 + 0.05 * 4)
    assert water["weighted_norm"] == pytest.approx(1.5 / 1.3)

    dist = _summary_row(summary, "X1", "disturbances")  # 1, 4, 4, 0, 1, 0
    assert (dist["cumulative"], dist["maximum"]) == (10, 4)
    assert dist["weighted"] == pytest.approx(2.65)

    pollination = _summary_row(summary, "X1", "pollination")  # 0, 3, 3, 5, 0, 0
    assert (pollination["cumulative"], pollination["maximum"]) == (11, 5)
    assert pollination["weighted"] == pytest.approx(2.0)

    # a dimension no sector scores in
    zero = _summary_row(summary, "X1", "storm_mitigation")
    assert (zero["cumulative"], zero["maximum"], zero["weighted"], zero["weighted_norm"]) == (0, 0, 0.0, 0.0)


def test_weighted_norm_divides_by_the_sum_of_kept_shares(tiers, sector_scores):
    _, summary, _, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    shares = tiers[tiers["focal"] == FOCAL]["share"].sum()
    assert shares == pytest.approx(1.3)
    scale = summary["weighted"] / summary["weighted_norm"].replace(0, np.nan)
    assert scale.dropna().to_numpy() == pytest.approx(np.full(scale.notna().sum(), shares))
    assert summary["weighted_norm"].max() <= 5


def test_nothing_is_rounded(tiers, sector_scores):
    _, summary, totals, contributions = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    ghg = _summary_row(summary, "X1", "emissions_ghg")
    assert abs(ghg["weighted_norm"] - 4.65 / 1.3) < 1e-12
    assert abs(contributions.loc[contributions["sector"] == "G", "share_norm"].iloc[0] - 0.5 / 1.3) < 1e-12
    assert abs(_totals_row(totals, "X1", "pressure")["total_weighted_norm"] - 7.3 / 1.3) < 1e-12


def test_totals_per_kind(tiers, sector_scores):
    _, summary, totals, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])

    pressure = _totals_row(totals, "X1", "pressure")
    assert pressure["total_cumulative"] == 19 + 10  # ghg + disturbances
    assert pressure["total_maximum"] == 5
    assert pressure["total_weighted"] == pytest.approx(4.65 + 2.65)
    assert pressure["total_weighted_norm"] == pytest.approx(7.3 / 1.3)

    dependency = _totals_row(totals, "X1", "dependency")
    assert dependency["total_cumulative"] == 8 + 11  # water supply + pollination
    assert dependency["total_maximum"] == 5
    assert dependency["total_weighted"] == pytest.approx(1.5 + 2.0)
    assert dependency["total_weighted_norm"] == pytest.approx(3.5 / 1.3)

    # totals are plain sums over the kind's dimensions
    for kind, names in (("pressure", PRESSURES), ("dependency", DEPENDENCIES)):
        part = summary[summary["dimension"].isin(names)]
        row = _totals_row(totals, "X1", kind)
        assert row["total_cumulative"] == part["cumulative"].sum()
        assert row["total_maximum"] == part["maximum"].max()
        assert row["total_weighted"] == pytest.approx(part["weighted"].sum())
        assert row["total_weighted_norm"] == pytest.approx(part["weighted_norm"].sum())


def test_total_weighted_is_the_sum_of_weighted_not_cumulative_times_weighted(tiers, sector_scores):
    _, summary, totals, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    pressures = summary[summary["kind"] == "pressure"]
    product_sum = float((pressures["cumulative"] * pressures["weighted"]).sum())
    assert product_sum == pytest.approx(19 * 4.65 + 10 * 2.65)
    row = _totals_row(totals, "X1", "pressure")
    assert row["total_weighted"] == pytest.approx(7.3)
    assert row["total_weighted"] != pytest.approx(product_sum)


def test_coverage_per_tier(tiers, sector_scores):
    _, _, totals, _ = score(make_assets([("X1", FOCAL), ("X3", "SWE_C21")]), tiers, sector_scores, [])
    assert list(totals.columns) == totals_columns(3)
    for kind in ("pressure", "dependency"):
        row = _totals_row(totals, "X1", kind)
        assert row["coverage_tier1"] == pytest.approx(0.60)
        assert row["coverage_tier2"] == pytest.approx(0.40)
        assert row["coverage_tier3"] == pytest.approx(0.30)
        assert row["captured_share_sum"] == pytest.approx(1.30)
    # tiers 2 and 3 of SWE_C21 are empty
    for kind in ("pressure", "dependency"):
        row = _totals_row(totals, "X3", kind)
        assert (row["coverage_tier1"], row["coverage_tier2"], row["coverage_tier3"]) == (0.5, 0.0, 0.0)
        assert row["captured_share_sum"] == 0.5


def test_empty_tiers_still_score_the_other_tiers(tiers, sector_scores):
    chain, summary, totals, contributions = score(make_assets([("X3", "SWE_C21")]), tiers, sector_scores, [])
    assert len(chain) == 1
    ghg = _summary_row(summary, "X3", "emissions_ghg")
    assert (ghg["cumulative"], ghg["maximum"]) == (1, 1)
    assert ghg["weighted"] == pytest.approx(0.5)
    assert ghg["weighted_norm"] == pytest.approx(1.0)
    pollination = _summary_row(summary, "X3", "pollination")
    assert (pollination["cumulative"], pollination["maximum"]) == (5, 5)
    assert pollination["weighted_norm"] == pytest.approx(5.0)
    assert contributions["share_norm"].tolist() == [1.0]


def test_a_tier_missing_in_the_middle(sector_scores):
    tiers = make_tiers_df([(FOCAL, 1, 1, "A01", 0.4), (FOCAL, 3, 1, "G", 0.2)])
    _, _, totals, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    row = _totals_row(totals, "X1", "pressure")
    assert (row["coverage_tier1"], row["coverage_tier2"], row["coverage_tier3"]) == (0.4, 0.0, 0.2)
    assert row["captured_share_sum"] == pytest.approx(0.6)


# --------------------------------------------------------------------------------------
# Contributions
# --------------------------------------------------------------------------------------


def test_contributions_sum_shares_per_sector_and_normalise(tiers, sector_scores):
    _, _, _, contributions = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    assert list(contributions.columns) == CONTRIBUTIONS
    # A01 appears in tiers 1 and 3, G in tiers 1 and 2
    assert contributions["sector"].tolist() == ["A01", "G", "K", "C20"]
    assert contributions["share_sum"].tolist() == pytest.approx([0.65, 0.50, 0.10, 0.05])
    assert contributions["share_norm"].tolist() == pytest.approx([0.65 / 1.3, 0.5 / 1.3, 0.1 / 1.3, 0.05 / 1.3])
    assert contributions["share_norm"].sum() == pytest.approx(1.0)
    assert contributions["share_sum"].sum() == pytest.approx(1.3)
    assert contributions["sector_name"].tolist() == [ICIO_SECTORS[s] for s in contributions["sector"]]
    assert set(contributions["asset_id"]) == {"X1"}


def test_contributions_list_only_present_sectors_and_break_ties_by_sector_code(sector_scores):
    tiers = make_tiers_df(
        [
            (FOCAL, 1, 1, "K", 0.2),
            (FOCAL, 1, 2, "G", 0.2),
            (FOCAL, 1, 3, "A01", 0.1),
            (FOCAL, 2, 1, "C20", 0.2),
        ]
    )
    _, _, _, contributions = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    assert contributions["sector"].tolist() == ["C20", "G", "K", "A01"]
    assert len(contributions) == 4  # not the 50 sectors


def test_contributions_follow_asset_order(tiers, sector_scores):
    assets = make_assets([("X3", "SWE_C21"), ("X1", FOCAL)])
    _, _, _, contributions = score(assets, tiers, sector_scores, [])
    assert contributions["asset_id"].tolist() == ["X3"] + ["X1"] * 4


# --------------------------------------------------------------------------------------
# Chain, ordering, shared focals
# --------------------------------------------------------------------------------------


def test_chain_rows_carry_the_sector_scores(tiers, sector_scores):
    chain, _, _, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    assert list(chain.columns) == CHAIN
    assert len(chain) == 6
    assert chain[["tier", "rank"]].to_numpy().tolist() == [[1, 1], [1, 2], [2, 1], [2, 2], [3, 1], [3, 2]]
    assert chain["sector"].tolist() == ["A01", "G", "G", "K", "A01", "C20"]
    assert chain["share"].tolist() == [0.40, 0.20, 0.30, 0.10, 0.25, 0.05]
    assert set(chain["asset_id"]) == {"X1"}
    assert set(chain["focal"]) == {FOCAL}
    first = chain.iloc[0]
    assert (first["emissions_ghg"], first["water_supply"], first["disturbances"], first["pollination"]) == (3, 2, 1, 0)
    # every score comes straight from the sector table
    table = sector_scores[DIMS]
    for _, row in chain.iterrows():
        assert row[DIMS].astype(int).tolist() == table.loc[row["sector"]].tolist()


def test_dtypes(tiers, sector_scores):
    chain, summary, totals, contributions = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    assert all(chain[d].dtype == np.int64 for d in DIMS)
    assert chain["tier"].dtype == np.int64
    assert chain["rank"].dtype == np.int64
    assert chain["share"].dtype == np.float64
    assert summary["cumulative"].dtype == np.int64
    assert summary["maximum"].dtype == np.int64
    assert summary["weighted"].dtype == np.float64
    assert summary["weighted_norm"].dtype == np.float64
    assert totals["total_cumulative"].dtype == np.int64
    assert totals["total_maximum"].dtype == np.int64
    for col in ("total_weighted", "total_weighted_norm", "captured_share_sum", "coverage_tier1"):
        assert totals[col].dtype == np.float64
    assert contributions["share_sum"].dtype == np.float64
    assert contributions["share_norm"].dtype == np.float64


def test_summary_and_totals_ordering(tiers, sector_scores):
    assets = make_assets([("X3", "SWE_C21"), ("X1", FOCAL)])  # input order, not alphabetical
    _, summary, totals, _ = score(assets, tiers, sector_scores, [])

    assert list(summary.columns) == SUMMARY
    assert len(summary) == 2 * 38  # one row per asset x dimension
    assert summary["asset_id"].tolist() == ["X3"] * 38 + ["X1"] * 38
    assert summary["dimension"].tolist() == DIMS + DIMS
    assert summary["kind"].tolist() == [KIND[d] for d in DIMS] * 2

    assert len(totals) == 4  # two kinds per asset
    assert totals["asset_id"].tolist() == ["X3", "X3", "X1", "X1"]
    assert totals["kind"].tolist() == ["pressure", "dependency", "pressure", "dependency"]


def test_assets_sharing_a_focal_get_identical_results(tiers, sector_scores):
    assets = make_assets([("X1", FOCAL), ("X2", FOCAL)])
    chain, summary, totals, contributions = score(assets, tiers, sector_scores, [])

    def only(df, asset_id):
        return df[df["asset_id"] == asset_id].drop(columns="asset_id").reset_index(drop=True)

    for frame in (chain, summary, totals, contributions):
        pd.testing.assert_frame_equal(only(frame, "X1"), only(frame, "X2"))
    assert len(chain) == 12
    assert len(contributions) == 8
    assert chain["asset_id"].tolist() == ["X1"] * 6 + ["X2"] * 6


def test_each_asset_is_weighted_by_its_own_shares(sector_scores):
    # Same sectors and ranks, different shares. Every row must use its own focal's share.
    rows = [("DNK_C10T12", 1, r, s, sh) for r, (s, sh) in enumerate([("A01", 0.4), ("G", 0.2), ("K", 0.1)], 1)]
    rows += [("SWE_C10T12", 1, r, s, sh) for r, (s, sh) in enumerate([("A01", 0.1), ("G", 0.3), ("K", 0.5)], 1)]
    tiers = make_tiers_df(rows)
    assets = make_assets([("X1", "DNK_C10T12"), ("X2", "SWE_C10T12")])
    _, summary, _, _ = score(assets, tiers, sector_scores, [])
    assert _summary_row(summary, "X1", "emissions_ghg")["weighted"] == pytest.approx(0.4 * 3 + 0.2 * 5 + 0.1 * 1)
    assert _summary_row(summary, "X2", "emissions_ghg")["weighted"] == pytest.approx(0.1 * 3 + 0.3 * 5 + 0.5 * 1)
    assert _summary_row(summary, "X2", "pollination")["weighted"] == pytest.approx(0.3 * 3 + 0.5 * 5)


def test_matches_a_plain_loop_on_random_tables():
    rng = np.random.default_rng(11)
    sectors = ["A01", "C20", "G", "K", "L", "M"]
    table = make_scores_df({s: rng.integers(0, 6, size=38).tolist() for s in sectors})
    rows = []
    for focal in ("AAA_G", "BBB_K"):
        for tier in (1, 2, 3):
            for rank, sector in enumerate(rng.choice(sectors, size=int(rng.integers(1, 5)), replace=False), 1):
                rows.append((focal, tier, rank, str(sector), float(rng.uniform(0.01, 0.4))))
    tiers = make_tiers_df(rows)
    assets = make_assets([("P", "AAA_G"), ("Q", "BBB_K"), ("R", "AAA_G")])
    _, summary, totals, contributions = score(assets, tiers, table, [])

    for asset_id, focal in (("P", "AAA_G"), ("Q", "BBB_K"), ("R", "AAA_G")):
        mine = [r for r in rows if r[0] == focal]
        total_share = sum(r[4] for r in mine)
        for d in DIMS:
            values = [int(table.loc[r[3], d]) for r in mine]
            row = _summary_row(summary, asset_id, d)
            assert row["cumulative"] == sum(values)
            assert row["maximum"] == max(values)
            assert row["weighted"] == pytest.approx(sum(r[4] * v for r, v in zip(mine, values, strict=True)))
            assert row["weighted_norm"] == pytest.approx(row["weighted"] / total_share)
        pressure = _totals_row(totals, asset_id, "pressure")
        assert pressure["captured_share_sum"] == pytest.approx(total_share)
        shares = contributions[contributions["asset_id"] == asset_id]
        assert shares["share_sum"].sum() == pytest.approx(total_share)


# --------------------------------------------------------------------------------------
# Missing data and edge cases
# --------------------------------------------------------------------------------------


def test_missing_sector_scores_zero_with_one_warning_per_sector(sector_scores):
    tiers = make_tiers_df(
        [
            ("AAA_G", 1, 1, "ZZZ", 0.3),
            ("AAA_G", 1, 2, "A01", 0.2),
            ("AAA_G", 2, 1, "ZZZ", 0.1),
            ("BBB_K", 1, 1, "ZZZ", 0.4),
            ("BBB_K", 1, 2, "YYY", 0.1),
        ]
    )
    warnings: list[str] = []
    chain, summary, _, contributions = score(
        make_assets([("P", "AAA_G"), ("Q", "BBB_K")]), tiers, sector_scores, warnings
    )

    assert len(warnings) == 2
    assert sum("ZZZ" in w for w in warnings) == 1
    assert sum("YYY" in w for w in warnings) == 1
    zzz_rows = chain[chain["sector"] == "ZZZ"]
    assert len(zzz_rows) == 3
    assert (zzz_rows[DIMS] == 0).all().all()
    # the missing sector still counts for share and coverage
    ghg = _summary_row(summary, "P", "emissions_ghg")
    assert ghg["cumulative"] == 3
    assert ghg["weighted"] == pytest.approx(0.2 * 3)
    assert ghg["weighted_norm"] == pytest.approx(0.6 / 0.6)
    assert set(contributions[contributions["asset_id"] == "P"]["sector"]) == {"ZZZ", "A01"}


def test_sector_missing_only_from_unused_focals_does_not_warn(sector_scores):
    tiers = make_tiers_df([("AAA_G", 1, 1, "A01", 0.3), ("OTHER_G", 1, 1, "ZZZ", 0.3)])
    warnings: list[str] = []
    score(make_assets([("P", "AAA_G")]), tiers, sector_scores, warnings)
    assert warnings == []


def test_asset_without_tier_rows(tiers, sector_scores):
    assets = make_assets([("X1", FOCAL), ("X4", "NOR_L")])
    warnings: list[str] = []
    chain, summary, totals, contributions = score(assets, tiers, sector_scores, warnings)

    assert len(warnings) == 1
    assert "X4" in warnings[0] and "NOR_L" in warnings[0]
    assert "X4" not in set(chain["asset_id"])
    assert "X4" not in set(contributions["asset_id"])

    rows = summary[summary["asset_id"] == "X4"]
    assert rows["dimension"].tolist() == DIMS
    assert (rows[["cumulative", "maximum", "weighted", "weighted_norm"]] == 0).all().all()

    for kind in ("pressure", "dependency"):
        row = _totals_row(totals, "X4", kind)
        assert row[[c for c in totals.columns if c not in ("asset_id", "kind")]].tolist() == [0.0] * 8


def test_asset_without_tier_rows_alone_gives_typed_frames(sector_scores):
    warnings: list[str] = []
    empty_tiers = make_tiers_df([])
    chain, summary, totals, contributions = score(make_assets([("X4", "NOR_L")]), empty_tiers, sector_scores, warnings)
    assert len(warnings) == 1
    assert list(chain.columns) == CHAIN and chain.empty
    assert list(contributions.columns) == CONTRIBUTIONS and contributions.empty
    assert len(summary) == 38
    assert len(totals) == 2
    assert totals["total_cumulative"].dtype == np.int64


def test_no_assets_gives_empty_frames(tiers, sector_scores):
    chain, summary, totals, contributions = score(make_assets([]), tiers, sector_scores, [])
    assert list(chain.columns) == CHAIN and chain.empty
    assert list(summary.columns) == SUMMARY and summary.empty
    assert list(totals.columns) == totals_columns(3) and totals.empty
    assert list(contributions.columns) == CONTRIBUTIONS and contributions.empty


def test_zero_shares_give_zero_normalised_scores(sector_scores):
    tiers = make_tiers_df([(FOCAL, 1, 1, "A01", 0.0), (FOCAL, 1, 2, "G", 0.0)])
    _, summary, totals, contributions = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    ghg = _summary_row(summary, "X1", "emissions_ghg")
    assert (ghg["cumulative"], ghg["maximum"]) == (8, 5)
    assert (ghg["weighted"], ghg["weighted_norm"]) == (0.0, 0.0)
    assert contributions["share_norm"].tolist() == [0.0, 0.0]
    assert _totals_row(totals, "X1", "pressure")["captured_share_sum"] == 0.0


# --------------------------------------------------------------------------------------
# n_tiers
# --------------------------------------------------------------------------------------


def test_two_tiers_drop_the_third_with_a_warning(tiers, sector_scores):
    warnings: list[str] = []
    chain, summary, totals, contributions = score(
        make_assets([("X1", FOCAL)]), tiers, sector_scores, warnings, n_tiers=2
    )
    assert list(totals.columns) == totals_columns(2)
    assert "coverage_tier3" not in totals.columns
    assert len(warnings) == 1 and "beyond tier 2" in warnings[0]

    assert chain["tier"].tolist() == [1, 1, 2, 2]
    ghg = _summary_row(summary, "X1", "emissions_ghg")  # scores 3, 5, 5, 1
    assert (ghg["cumulative"], ghg["maximum"]) == (14, 5)
    assert ghg["weighted"] == pytest.approx(0.4 * 3 + 0.2 * 5 + 0.3 * 5 + 0.1 * 1)
    assert ghg["weighted_norm"] == pytest.approx(3.8 / 1.0)
    row = _totals_row(totals, "X1", "pressure")
    assert row["coverage_tier1"] == pytest.approx(0.6)
    assert row["coverage_tier2"] == pytest.approx(0.4)
    assert row["captured_share_sum"] == pytest.approx(1.0)
    assert contributions["sector"].tolist() == ["G", "A01", "K"]  # A01 .4, G .5, K .1 without tier 3
    assert contributions["share_sum"].tolist() == pytest.approx([0.5, 0.4, 0.1])


def test_more_tiers_than_the_data_has_adds_empty_coverage_columns(tiers, sector_scores):
    _, _, totals, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [], n_tiers=4)
    assert list(totals.columns) == totals_columns(4)
    row = _totals_row(totals, "X1", "dependency")
    assert row["coverage_tier4"] == 0.0
    assert row["captured_share_sum"] == pytest.approx(1.3)


def test_one_tier(tiers, sector_scores):
    _, summary, totals, _ = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [], n_tiers=1)
    assert list(totals.columns) == totals_columns(1)
    ghg = _summary_row(summary, "X1", "emissions_ghg")  # A01 .4 -> 3, G .2 -> 5
    assert ghg["cumulative"] == 8
    assert ghg["weighted"] == pytest.approx(0.4 * 3 + 0.2 * 5)


# --------------------------------------------------------------------------------------
# Input checks
# --------------------------------------------------------------------------------------


def test_inputs_are_not_modified(tiers, sector_scores):
    assets = make_assets([("X1", FOCAL)])
    before = (assets.copy(), tiers.copy(), sector_scores.copy())
    score(assets, tiers, sector_scores, [])
    pd.testing.assert_frame_equal(assets, before[0])
    pd.testing.assert_frame_equal(tiers, before[1])
    pd.testing.assert_frame_equal(sector_scores, before[2])


def test_sector_scores_column_order_and_extra_columns_do_not_matter(tiers, sector_scores):
    shuffled = sector_scores[["n_activities", *reversed(DIMS)]]
    a = score(make_assets([("X1", FOCAL)]), tiers, shuffled, [])
    b = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    for x, y in zip(a, b, strict=True):
        pd.testing.assert_frame_equal(x, y)


def test_float_scores_that_are_whole_numbers_are_accepted(tiers, sector_scores):
    as_float = sector_scores.astype(float)
    a = score(make_assets([("X1", FOCAL)]), tiers, as_float, [])
    b = score(make_assets([("X1", FOCAL)]), tiers, sector_scores, [])
    for x, y in zip(a, b, strict=True):
        pd.testing.assert_frame_equal(x, y)


def test_input_errors(tiers, sector_scores):
    assets = make_assets([("X1", FOCAL)])
    with pytest.raises(ValueError, match="n_tiers"):
        score(assets, tiers, sector_scores, [], n_tiers=0)
    with pytest.raises(ValueError, match="focal"):
        score(assets.drop(columns="focal"), tiers, sector_scores, [])
    with pytest.raises(ValueError, match="share"):
        score(assets, tiers.drop(columns="share"), sector_scores, [])
    with pytest.raises(ValueError, match="emissions_ghg"):
        score(assets, tiers, sector_scores.drop(columns="emissions_ghg"), [])
    with pytest.raises(ValueError, match="unique"):
        score(make_assets([("X1", FOCAL), ("X1", FOCAL)]), tiers, sector_scores, [])
    with pytest.raises(ValueError, match="whole numbers"):
        bad = sector_scores.astype(float)
        bad.loc["G", "emissions_ghg"] = 2.5
        score(assets, tiers, bad, [])
    with pytest.raises(ValueError, match="duplicate sector"):
        score(assets, tiers, pd.concat([sector_scores, sector_scores]), [])
    with pytest.raises(ValueError, match="tier must be 1 or more"):
        zero_tier = tiers.copy()
        zero_tier.loc[0, "tier"] = 0
        score(assets, zero_tier, sector_scores, [])
    with pytest.raises(ValueError, match="finite"):
        nan_share = tiers.copy()
        nan_share.loc[0, "share"] = np.nan
        score(assets, nan_share, sector_scores, [])
