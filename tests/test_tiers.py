"""Tests for vcmap.tiers on the tiny ICIO fixture (tests/fixtures/icio_tiny.csv).

Layout, see test_icio.py: industry index 0 AAA_A01, 1 AAA_C20, 2 AAA_G, 3 AAA_K, 4 BBB_A01, 5 BBB_C20,
6 BBB_G, 7 BBB_K, 8 CN1_A01, 9 CN1_C20, 10 CN1_G, 11 CN1_K.
Output x = [8, 16, 8, 8, 16, 16, 16, 4, 4, 8, 16, 0]. CN1_K has zero output; CN1_A01 buys no inputs.
Every x is a power of two, so every coefficient, tier value and sum below is exact in floating point.

Flows Z[i, j] (supplier i, user j), listed by user column:
  col 0 AAA_A01 (x 8):  AAA_A01 1, AAA_C20 1, BBB_G 1
  col 1 AAA_C20 (x 16): AAA_A01 2, AAA_K 1, BBB_C20 4, CN1_C20 2
  col 2 AAA_G   (x 8):  AAA_C20 1, AAA_G 1, AAA_K 1, BBB_A01 1, BBB_G 2, CN1_G 1
  col 3 AAA_K   (x 8):  AAA_G 1, AAA_K 1, BBB_K 1
  col 4 BBB_A01 (x 16): AAA_C20 2, BBB_C20 2, BBB_G 4
  col 5 BBB_C20 (x 16): AAA_G 1, BBB_A01 2, BBB_C20 2, CN1_C20 1
  col 6 BBB_G   (x 16): AAA_G 1, BBB_G 2, BBB_K 1, CN1_G 2
  col 7 BBB_K   (x 4):  AAA_K 1, BBB_G 1, BBB_K 1
  col 8 CN1_A01, col 11 CN1_K: no inputs
  col 9 CN1_C20 (x 8):  BBB_C20 2, CN1_A01 2, CN1_C20 1, CN1_G 1
  col 10 CN1_G  (x 16): AAA_K 2, BBB_G 2, CN1_C20 4, CN1_G 4

Worked example, focal AAA_G (column 2, x = 8):
  tier 1  v1 = A[:, 2] = Z[:, 2] / 8 = [0, 1, 1, 1, 1, 0, 2, 0, 0, 0, 1, 0] / 8,           total 7/8
  tier 2  v2 = A @ v1  = [2, 4, 6, 7, 2, 6, 14, 4, 0, 6, 10, 0] / 128,                      total 61/128
  tier 3  v3 = A @ v2  = [6, 10, 23, 33, 12, 28, 50, 22, 12, 33, 46, 0] / 1024,             total 275/1024
  (v2 total check: sum over users j of v1[j] * column sum of A[:, j]
   = (1/8)(9/16) + (1/8)(7/8) + (1/8)(3/8) + (1/8)(1/2) + (2/8)(3/8) + (1/8)(3/4) = 61/128.)
By supplier sector, summed over the three areas (A01 = idx 0, 4, 8; C20 = 1, 5, 9; G = 2, 6, 10; K = 3, 7, 11):
  tier 1  G 4/8, A01 1/8, C20 1/8, K 1/8   -> shares G 4/7, A01 1/7, C20 1/7, K 1/7 (three-way tie)
  tier 2  G 30, C20 16, K 11, A01 4 (/128) -> shares 30/61, 16/61, 11/61, 4/61
  tier 3  G 119, C20 71, K 55, A01 30 (/1024) -> shares 119/275, 71/275, 55/275, 30/275
Domestic (AAA suppliers only, idx 0..3):
  tier 1  C20 1/8, G 1/8, K 1/8 (A01 is 0 and dropped), total 3/8 -> shares 1/3 each
  tier 2  K 7, G 6, C20 4, A01 2 (/128), total 19/128
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from conftest import FIXTURES
from vcmap.icio import read_icio
from vcmap.schemas import ICIO_SECTORS, TIERS, IcioTable, RunConfig
from vcmap.tiers import (
    aggregate_tier,
    area_group,
    compute_tiers,
    read_tiers_csv,
    resolve_focal,
    select_rows,
    technical_coefficients,
    tier_vectors,
)

TINY = FIXTURES / "icio_tiny.csv"
CFG = RunConfig(year=2022)
J_AAA_G = 2


@pytest.fixture(scope="module")
def table() -> IcioTable:
    return read_icio(TINY, 2022)


@pytest.fixture(scope="module")
def A(table) -> np.ndarray:
    return technical_coefficients(table.Z, table.x)


def rows_of(df: pd.DataFrame, focal: str, tier: int) -> pd.DataFrame:
    return df[(df["focal"] == focal) & (df["tier"] == tier)].reset_index(drop=True)


# --------------------------------------------------------------------------------------
# technical coefficients
# --------------------------------------------------------------------------------------


def test_technical_coefficients_hand_values(A):
    assert A.shape == (12, 12)
    np.testing.assert_array_equal(A[:, 2], np.array([0, 1, 1, 1, 1, 0, 2, 0, 0, 0, 1, 0]) / 8)
    np.testing.assert_array_equal(A[:, 1], np.array([2, 0, 0, 1, 0, 4, 0, 0, 0, 2, 0, 0]) / 16)
    np.testing.assert_array_equal(A[:, 7], np.array([0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 0, 0]) / 4)
    # column sums of A are the input share of output: 7/8 for AAA_G, 3/4 for CN1_G
    assert A[:, 2].sum() == 7 / 8
    assert A[:, 10].sum() == 12 / 16


def test_zero_output_column_gives_zero_coefficients(A):
    assert np.isfinite(A).all()
    assert not A[:, 11].any()  # CN1_K, x = 0
    assert not A[:, 8].any()  # CN1_A01 buys nothing


def test_bad_output_values_give_zero_columns_not_nan():
    Z = np.ones((4, 4))
    x = np.array([2.0, 0.0, -4.0, np.nan])
    A = technical_coefficients(Z, x)
    np.testing.assert_array_equal(A[:, 0], 0.5)
    assert not A[:, 1:].any()
    assert np.isfinite(A).all()
    x_inf = np.array([2.0, np.inf, 4.0, 4.0])
    assert not technical_coefficients(Z, x_inf)[:, 1].any()


def test_technical_coefficients_shape_check():
    with pytest.raises(ValueError, match="square"):
        technical_coefficients(np.ones((3, 4)), np.ones(3))
    with pytest.raises(ValueError, match="match"):
        technical_coefficients(np.ones((3, 3)), np.ones(4))


# --------------------------------------------------------------------------------------
# tier vectors
# --------------------------------------------------------------------------------------


def test_tier_vectors_hand_values(A):
    v1, v2, v3 = tier_vectors(A, J_AAA_G, 3)
    np.testing.assert_array_equal(v1, np.array([0, 1, 1, 1, 1, 0, 2, 0, 0, 0, 1, 0]) / 8)
    np.testing.assert_array_equal(v2, np.array([2, 4, 6, 7, 2, 6, 14, 4, 0, 6, 10, 0]) / 128)
    np.testing.assert_array_equal(v3, np.array([6, 10, 23, 33, 12, 28, 50, 22, 12, 33, 46, 0]) / 1024)
    assert (v1.sum(), v2.sum(), v3.sum()) == (7 / 8, 61 / 128, 275 / 1024)


def test_tier_vectors_agree_with_matrix_powers(A):
    # an independent route: the focal column of A^k
    for j in (0, 2, 6, 10):
        got = tier_vectors(A, j, 4)
        for k, v in enumerate(got, start=1):
            np.testing.assert_allclose(v, np.linalg.matrix_power(A, k)[:, j], rtol=0, atol=1e-15)


def test_tier_vectors_options_and_isolation(A):
    assert len(tier_vectors(A, 2, 1)) == 1
    before = A.copy()
    v1 = tier_vectors(A, 2, 2)[0]
    v1[:] = 99.0
    np.testing.assert_array_equal(A, before)  # the returned vector is a copy
    with pytest.raises(ValueError, match="at least 1"):
        tier_vectors(A, 2, 0)


# --------------------------------------------------------------------------------------
# aggregation
# --------------------------------------------------------------------------------------


def test_aggregate_tier_sums_by_sector_over_all_areas(table, A):
    v1 = tier_vectors(A, J_AAA_G, 1)[0]
    agg = aggregate_tier(v1, table.areas, table.sectors, area_group=None)
    assert agg.index.name == "sector"
    assert list(agg.index[:3]) == ["A01", "A02", "A03"]  # ICIO order, all 50 sectors present
    assert len(agg) == 50 and set(agg.index) == set(ICIO_SECTORS)
    assert agg["G"] == 4 / 8 and agg["A01"] == agg["C20"] == agg["K"] == 1 / 8
    assert agg.drop(["A01", "C20", "G", "K"]).abs().sum() == 0
    assert agg.sum() == 7 / 8


def test_aggregate_tier_domestic_group(table, A):
    v1 = tier_vectors(A, J_AAA_G, 1)[0]
    agg = aggregate_tier(v1, table.areas, table.sectors, area_group={"AAA"})
    assert agg["A01"] == 0 and agg["C20"] == agg["G"] == agg["K"] == 1 / 8
    assert agg.sum() == 3 / 8
    both = aggregate_tier(v1, table.areas, table.sectors, area_group={"AAA", "BBB"})
    assert both["G"] == 3 / 8  # AAA_G 1/8 + BBB_G 2/8


def test_aggregate_tier_keeps_sectors_outside_the_standard_fifty():
    agg = aggregate_tier(np.array([1.0, 2.0]), ["AAA", "AAA"], ["G", "ZZZ"], area_group=None)
    assert len(agg) == 51 and agg["ZZZ"] == 2.0 and agg.index[-1] == "ZZZ"


def test_aggregate_tier_length_check():
    with pytest.raises(ValueError, match="same length"):
        aggregate_tier(np.ones(3), ["AAA"] * 3, ["G"] * 2, area_group=None)


def test_area_group():
    assert area_group("DNK") == {"DNK"}
    assert area_group("CN1") == area_group("CN2") == {"CN1", "CN2"}
    assert area_group("MX1") == area_group("MX2") == {"MX1", "MX2"}
    assert area_group("ROW") == {"ROW"}


# --------------------------------------------------------------------------------------
# select_rows
# --------------------------------------------------------------------------------------

SELECT_COLUMNS = ["sector", "value", "share", "cum_share", "tier_total", "rank"]


def agg_of(values: dict[str, float]) -> pd.Series:
    return pd.Series(values, name="value", dtype=float).rename_axis("sector")


def test_select_rows_top_n_with_ties_broken_by_sector_code():
    # the input order is deliberately not alphabetical
    agg = agg_of({"K": 1, "G": 1, "C20": 3, "A01": 1, "B05": 2})
    got = select_rows(agg, selection="top_n", top_n=3, cum_threshold=0.8)
    assert list(got.columns) == SELECT_COLUMNS
    assert got["sector"].tolist() == ["C20", "B05", "A01"]  # 3/8, 2/8, then 1/8 three-way tie -> A01 first
    assert got["rank"].tolist() == [1, 2, 3]
    assert got["value"].tolist() == [3, 2, 1]
    assert got["tier_total"].tolist() == [8, 8, 8]
    # share is value / full total, not renormalised over the kept rows
    np.testing.assert_allclose(got["share"], [3 / 8, 2 / 8, 1 / 8])
    np.testing.assert_allclose(got["cum_share"], [3 / 8, 5 / 8, 6 / 8])
    assert got["rank"].dtype == np.int64


def test_select_rows_full_tie_orders_by_sector_code():
    agg = agg_of({"K": 2, "G": 2, "A01": 2, "C20": 2})
    got = select_rows(agg, selection="top_n", top_n=4, cum_threshold=0.8)
    assert got["sector"].tolist() == ["A01", "C20", "G", "K"]


def test_select_rows_top_n_larger_than_available():
    agg = agg_of({"G": 3, "K": 1, "A01": 0})
    got = select_rows(agg, selection="top_n", top_n=10, cum_threshold=0.8)
    assert got["sector"].tolist() == ["G", "K"]  # the zero row is dropped
    assert got["cum_share"].iloc[-1] == pytest.approx(1.0)


def test_select_rows_cum_threshold_keeps_the_row_that_reaches_it():
    agg = agg_of({"G": 5, "K": 3, "C20": 1, "A01": 1})  # shares .5 .3 .1 .1, cum .5 .8 .9 1.0

    def kept(t: float) -> list[str]:
        return select_rows(agg, selection="cum_threshold", top_n=4, cum_threshold=t)["sector"].tolist()

    assert kept(0.4) == ["G"]
    assert kept(0.5) == ["G"]  # reached exactly, so it stops there
    assert kept(0.6) == ["G", "K"]
    assert kept(0.8) == ["G", "K"]  # cum .5 + .3 is exactly .8 here
    assert kept(0.85) == ["G", "K", "A01"]  # the tie of C20 and A01 goes to A01
    assert kept(1.0) == ["G", "K", "A01", "C20"]


def test_select_rows_threshold_of_one_keeps_every_row():
    # the shares add up to 1 only up to rounding, so the cut must cope with a last cum_share just under 1
    agg = agg_of({"A01": 0.1, "C20": 0.2, "G": 0.3})
    got = select_rows(agg, selection="cum_threshold", top_n=1, cum_threshold=1.0)
    assert got["sector"].tolist() == ["G", "C20", "A01"]
    assert got["rank"].tolist() == [1, 2, 3]


def test_select_rows_drops_non_positive_values_and_keeps_total():
    agg = agg_of({"G": 4.0, "K": 0.0, "A01": -1.0, "C20": 1.0})
    got = select_rows(agg, selection="top_n", top_n=4, cum_threshold=0.8)
    assert got["sector"].tolist() == ["G", "C20"]
    # the total still counts every entry: 4 + 0 - 1 + 1 = 4, so G's share is exactly 1
    assert got["tier_total"].tolist() == [4.0, 4.0]
    assert got["share"].tolist() == [1.0, 0.25]


def test_select_rows_zero_total_gives_no_rows():
    got = select_rows(agg_of({"G": 0.0, "K": 0.0}), selection="top_n", top_n=4, cum_threshold=0.8)
    assert got.empty
    assert list(got.columns) == SELECT_COLUMNS
    assert got["rank"].dtype == np.int64 and got["value"].dtype == np.float64


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"selection": "top_n", "top_n": 0}, "top_n"),
        ({"selection": "top_n", "top_n": 2.5}, "top_n"),
        ({"selection": "cum_threshold", "cum_threshold": 0.0}, "cum_threshold"),
        ({"selection": "cum_threshold", "cum_threshold": 1.5}, "cum_threshold"),
        ({"selection": "median"}, "selection"),
    ],
)
def test_select_rows_validates_options(kwargs, message):
    options = {"top_n": 4, "cum_threshold": 0.8, **kwargs}
    with pytest.raises(ValueError, match=message):
        select_rows(agg_of({"G": 1.0}), **options)


# --------------------------------------------------------------------------------------
# resolve_focal
# --------------------------------------------------------------------------------------


def test_resolve_focal_remaps_china_and_mexico():
    warnings: list[str] = []
    assert resolve_focal("CHN", "C20", None, warnings) == "CN1_C20"
    assert resolve_focal("MEX", "G", None, warnings) == "MX1_G"
    assert len(warnings) == 2
    assert "CN1" in warnings[0] and "CHN" in warnings[0]
    assert "MX1" in warnings[1] and "MEX" in warnings[1]


def test_resolve_focal_plain_area_has_no_warning():
    warnings: list[str] = []
    assert resolve_focal("dnk", "C10T12", None, warnings) == "DNK_C10T12"
    assert resolve_focal("CN2", "K", None, warnings) == "CN2_K"
    assert warnings == []


def test_resolve_focal_unknown_area_becomes_row_only_when_areas_are_given():
    warnings: list[str] = []
    assert resolve_focal("XYZ", "G", None, warnings) == "XYZ_G"
    assert warnings == []
    known = {"DNK", "ROW", "CN1", "MX1"}
    assert resolve_focal("XYZ", "G", known, warnings) == "ROW_G"
    assert len(warnings) == 1 and "XYZ" in warnings[0] and "ROW" in warnings[0]
    assert resolve_focal("DNK", "G", known, warnings) == "DNK_G"
    assert len(warnings) == 1


def test_resolve_focal_with_known_areas_still_remaps_china():
    warnings: list[str] = []
    known = {"DNK", "ROW", "CHN", "CN1", "CN2"}
    assert resolve_focal("CHN", "C20", known, warnings) == "CN1_C20"
    assert len(warnings) == 1


def test_resolve_focal_keeps_china_in_an_edition_without_the_split():
    warnings: list[str] = []
    assert resolve_focal("CHN", "C20", {"DNK", "CHN", "ROW"}, warnings) == "CHN_C20"
    assert warnings == []


def test_resolve_focal_does_not_repeat_a_warning():
    warnings: list[str] = []
    for _ in range(3):
        resolve_focal("CHN", "C20", None, warnings)
        resolve_focal("XYZ", "G", {"DNK", "ROW"}, warnings)
    assert len(warnings) == 2


# --------------------------------------------------------------------------------------
# compute_tiers
# --------------------------------------------------------------------------------------


def test_compute_tiers_returns_the_tiers_schema(table):
    warnings: list[str] = []
    df = compute_tiers(table, ["AAA_G"], CFG, warnings)
    assert warnings == []
    assert list(df.columns) == TIERS
    assert df["tier"].dtype == np.int64 and df["rank"].dtype == np.int64
    for col in ("value", "share", "cum_share", "tier_total"):
        assert df[col].dtype == np.float64
    assert len(df) == 12  # 4 sectors x 3 tiers, all four are positive in every tier
    assert (df["focal"] == "AAA_G").all()
    assert df.groupby("tier")["rank"].apply(list).to_dict() == {1: [1, 2, 3, 4], 2: [1, 2, 3, 4], 3: [1, 2, 3, 4]}
    assert df["sector_name"].tolist()[0] == ICIO_SECTORS["G"]


def test_compute_tiers_hand_values_all_scope(table):
    df = compute_tiers(table, ["AAA_G"], CFG, [])
    t1, t2, t3 = (rows_of(df, "AAA_G", k) for k in (1, 2, 3))

    # tier 1: G 4/8 first, then the three-way tie A01, C20, K broken by sector code
    assert t1["sector"].tolist() == ["G", "A01", "C20", "K"]
    np.testing.assert_array_equal(t1["value"], np.array([4, 1, 1, 1]) / 8)
    assert t1["tier_total"].tolist() == [7 / 8] * 4
    np.testing.assert_allclose(t1["share"], [4 / 7, 1 / 7, 1 / 7, 1 / 7], rtol=1e-15)
    np.testing.assert_allclose(t1["cum_share"], [4 / 7, 5 / 7, 6 / 7, 1.0], rtol=1e-15)

    assert t2["sector"].tolist() == ["G", "C20", "K", "A01"]
    np.testing.assert_array_equal(t2["value"], np.array([30, 16, 11, 4]) / 128)
    assert t2["tier_total"].tolist() == [61 / 128] * 4
    np.testing.assert_allclose(t2["share"], np.array([30, 16, 11, 4]) / 61, rtol=1e-15)

    assert t3["sector"].tolist() == ["G", "C20", "K", "A01"]
    np.testing.assert_array_equal(t3["value"], np.array([119, 71, 55, 30]) / 1024)
    assert t3["tier_total"].tolist() == [275 / 1024] * 4
    np.testing.assert_allclose(t3["share"], np.array([119, 71, 55, 30]) / 275, rtol=1e-15)
    assert t3["cum_share"].iloc[-1] == pytest.approx(1.0, abs=1e-15)


def test_compute_tiers_top_n_does_not_renormalise(table):
    cfg = replace(CFG, top_n=2)
    df = compute_tiers(table, ["AAA_G"], cfg, [])
    t1 = rows_of(df, "AAA_G", 1)
    assert t1["sector"].tolist() == ["G", "A01"]  # the tie of A01, C20, K goes to A01
    np.testing.assert_allclose(t1["share"], [4 / 7, 1 / 7])  # not 4/5 and 1/5
    np.testing.assert_allclose(t1["cum_share"], [4 / 7, 5 / 7])
    assert t1["tier_total"].tolist() == [7 / 8, 7 / 8]
    assert rows_of(df, "AAA_G", 2)["sector"].tolist() == ["G", "C20"]
    assert rows_of(df, "AAA_G", 3)["rank"].tolist() == [1, 2]


def test_compute_tiers_cum_threshold_mode(table):
    cfg = replace(CFG, selection="cum_threshold", cum_threshold=0.8)
    df = compute_tiers(table, ["AAA_G"], cfg, [])
    # tier 1: cum 4/7 = .571, 5/7 = .714, 6/7 = .857 >= .8 reached by C20, so K (last of the tie) is cut
    assert rows_of(df, "AAA_G", 1)["sector"].tolist() == ["G", "A01", "C20"]
    # tier 2: cum .492, .754, .934 >= .8 reached by K
    assert rows_of(df, "AAA_G", 2)["sector"].tolist() == ["G", "C20", "K"]
    # tier 3: cum .433, .691, .891 >= .8 reached by K
    assert rows_of(df, "AAA_G", 3)["sector"].tolist() == ["G", "C20", "K"]

    low = compute_tiers(table, ["AAA_G"], replace(cfg, cum_threshold=0.5), [])
    assert rows_of(low, "AAA_G", 1)["sector"].tolist() == ["G"]  # .571 already passes .5
    assert rows_of(low, "AAA_G", 2)["sector"].tolist() == ["G", "C20"]  # .492 does not, .754 does
    assert rows_of(low, "AAA_G", 3)["sector"].tolist() == ["G", "C20"]
    # ranks restart at 1 within every (focal, tier)
    assert low.groupby("tier")["rank"].min().tolist() == [1, 1, 1]

    full = compute_tiers(table, ["AAA_G"], replace(cfg, cum_threshold=1.0), [])
    assert len(full) == 12


def test_compute_tiers_number_of_tiers(table):
    one = compute_tiers(table, ["AAA_G"], replace(CFG, tiers=1), [])
    assert set(one["tier"]) == {1}
    five = compute_tiers(table, ["AAA_G"], replace(CFG, tiers=5), [])
    assert sorted(set(five["tier"])) == [1, 2, 3, 4, 5]


def test_compute_tiers_domestic_scope(table):
    cfg = replace(CFG, scope="domestic")
    df = compute_tiers(table, ["AAA_G"], cfg, [])
    t1, t2 = rows_of(df, "AAA_G", 1), rows_of(df, "AAA_G", 2)
    # tier 1: only AAA suppliers; A01 has value 0 and is dropped; three-way tie ordered by code
    assert t1["sector"].tolist() == ["C20", "G", "K"]
    np.testing.assert_array_equal(t1["value"], [1 / 8] * 3)
    assert t1["tier_total"].tolist() == [3 / 8] * 3  # the domestic total, not 7/8
    np.testing.assert_allclose(t1["share"], [1 / 3] * 3, rtol=1e-15)
    # tier 2: the chain still runs through foreign suppliers; only the final sum is restricted
    assert t2["sector"].tolist() == ["K", "G", "C20", "A01"]
    np.testing.assert_array_equal(t2["value"], np.array([7, 6, 4, 2]) / 128)
    assert t2["tier_total"].tolist() == [19 / 128] * 4
    np.testing.assert_allclose(t2["share"], np.array([7, 6, 4, 2]) / 19, rtol=1e-15)


def test_compute_tiers_domestic_scope_for_a_split_area_focal(table):
    # CN1_G column: inputs AAA_K 2, BBB_G 2, CN1_C20 4, CN1_G 4 (all /16)
    one_tier = replace(CFG, tiers=1)
    everywhere = compute_tiers(table, ["CN1_G"], one_tier, [])
    assert everywhere["sector"].tolist() == ["G", "C20", "K"]  # G = BBB_G 2 + CN1_G 4 = 6/16
    np.testing.assert_allclose(everywhere["share"], [1 / 2, 1 / 3, 1 / 6], rtol=1e-15)
    assert everywhere["tier_total"].iloc[0] == 12 / 16
    home = compute_tiers(table, ["CN1_G"], replace(one_tier, scope="domestic"), [])
    assert home["sector"].tolist() == ["C20", "G"]  # CN1_C20 4/16 and CN1_G 4/16 tie, so by code
    np.testing.assert_allclose(home["share"], [1 / 2, 1 / 2])
    assert home["tier_total"].iloc[0] == 8 / 16


def test_cn1_and_cn2_count_as_one_domestic_group():
    # six industries: CN1, CN2 and DNK, each with sectors A01 and G; the focal CN1_G buys from all of them
    labels = ["CN1_A01", "CN1_G", "CN2_A01", "CN2_G", "DNK_A01", "DNK_G"]
    Z = np.zeros((6, 6))
    Z[:, 1] = [1, 0, 2, 1, 0, 2]  # inputs to CN1_G: CN1_A01 1, CN2_A01 2, CN2_G 1, DNK_G 2
    t = IcioTable(
        year=2022,
        labels=labels,
        areas=[lab.split("_")[0] for lab in labels],
        sectors=[lab.split("_")[1] for lab in labels],
        Z=Z,
        x=np.full(6, 8.0),
    )
    cfg = RunConfig(year=2022, tiers=1)
    allv = compute_tiers(t, ["CN1_G"], cfg, [])
    assert allv["sector"].tolist() == ["A01", "G"]  # A01 3/8 ties with G (CN2_G 1/8 + DNK_G 2/8): code order
    assert allv["tier_total"].tolist() == [6 / 8, 6 / 8]
    dom = compute_tiers(t, ["CN1_G"], replace(cfg, scope="domestic"), [])
    assert dom["sector"].tolist() == ["A01", "G"]
    np.testing.assert_array_equal(dom["value"], [3 / 8, 1 / 8])  # CN1 and CN2 together, DNK_G left out
    assert dom["tier_total"].tolist() == [4 / 8, 4 / 8]
    np.testing.assert_allclose(dom["share"], [0.75, 0.25])


def test_compute_tiers_focal_order_duplicates_and_independence(table):
    df = compute_tiers(table, ["CN1_G", "AAA_G", "CN1_G"], CFG, [])
    assert list(dict.fromkeys(df["focal"])) == ["CN1_G", "AAA_G"]
    assert len(df) == len(compute_tiers(table, ["CN1_G"], CFG, [])) + len(compute_tiers(table, ["AAA_G"], CFG, []))
    # a focal's rows do not depend on which other focals are asked for
    alone = compute_tiers(table, ["AAA_G"], CFG, [])
    pd.testing.assert_frame_equal(rows_of(df, "AAA_G", 2), rows_of(alone, "AAA_G", 2))


def test_compute_tiers_matches_matrix_powers_for_every_focal(table):
    # independent check: all rows kept, shares recomputed from numpy matrix powers and a groupby
    cfg = replace(CFG, top_n=50)
    live = [lab for lab, x in zip(table.labels, table.x, strict=True) if x > 0 and lab != "CN1_A01"]
    df = compute_tiers(table, live, cfg, [])
    A = technical_coefficients(table.Z, table.x)
    for focal in live:
        j = table.labels.index(focal)
        for k in (1, 2, 3):
            v = np.linalg.matrix_power(A, k)[:, j]
            by_sector = pd.Series(v).groupby(table.sectors).sum()
            by_sector = by_sector[by_sector > 0]
            got = rows_of(df, focal, k).set_index("sector")
            assert set(got.index) == set(by_sector.index)
            np.testing.assert_allclose(got["value"], by_sector.loc[got.index], rtol=0, atol=1e-15)
            np.testing.assert_allclose(got["share"], (by_sector / v.sum()).loc[got.index], rtol=0, atol=1e-15)


def test_compute_tiers_zero_output_focal_warns(table):
    warnings: list[str] = []
    df = compute_tiers(table, ["CN1_K", "AAA_G"], CFG, warnings)
    assert set(df["focal"]) == {"AAA_G"}
    assert len(warnings) == 1 and "CN1_K" in warnings[0] and "zero output" in warnings[0]

    only = compute_tiers(table, ["CN1_K"], CFG, [])
    assert only.empty and list(only.columns) == TIERS
    assert only["tier"].dtype == np.int64 and only["share"].dtype == np.float64


def test_compute_tiers_zero_total_tier_warns(table):
    # CN1_A01 has output but buys no inputs, so its tier 1 total is zero
    warnings: list[str] = []
    df = compute_tiers(table, ["CN1_A01", "AAA_G"], CFG, warnings)
    assert set(df["focal"]) == {"AAA_G"}
    assert len(warnings) == 1
    assert "CN1_A01" in warnings[0] and "tier 1" in warnings[0] and "zero" in warnings[0]


def test_compute_tiers_empty_result_keeps_the_schema(table):
    df = compute_tiers(table, ["CN1_K", "CN1_A01"], CFG, [])
    assert df.empty and list(df.columns) == TIERS


def test_compute_tiers_unknown_focal(table):
    with pytest.raises(ValueError, match="XXX_G"):
        compute_tiers(table, ["AAA_G", "XXX_G"], CFG, [])


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"tiers": 0}, "tiers"),
        ({"selection": "median"}, "selection"),
        ({"top_n": 0}, "top_n"),
        ({"selection": "cum_threshold", "cum_threshold": 0.0}, "cum_threshold"),
        ({"scope": "regional"}, "scope"),
    ],
)
def test_compute_tiers_validates_config(table, changes, message):
    with pytest.raises(ValueError, match=message):
        compute_tiers(table, ["AAA_G"], replace(CFG, **changes), [])


# --------------------------------------------------------------------------------------
# read_tiers_csv
# --------------------------------------------------------------------------------------


def test_read_tiers_csv_round_trip(table, tmp_path):
    df = compute_tiers(table, ["AAA_G", "CN1_G", "BBB_K"], replace(CFG, top_n=3), [])
    path = tmp_path / "tiers.csv"
    df.to_csv(path, index=False)
    back = read_tiers_csv(path)
    pd.testing.assert_frame_equal(back, df)  # exact, including dtypes
    assert back["tier"].dtype == np.int64 and back["rank"].dtype == np.int64


def test_read_tiers_csv_keeps_float_values_exactly(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(
        "focal,tier,rank,sector,sector_name,value,share,cum_share,tier_total\n"
        "DNK_C10T12,1,1,G,Wholesale,0.17840294750104,0.21608175176666697,0.21608175176666697,0.8256280211229\n"
    )
    row = read_tiers_csv(path).iloc[0]
    assert row["share"] == 0.21608175176666697
    assert row["tier"] == 1 and row["sector"] == "G"


def test_read_tiers_csv_drops_extra_columns_and_reorders(tmp_path):
    df = compute_tiers(read_icio(TINY, 2022), ["AAA_G"], replace(CFG, tiers=1), [])
    shuffled = df[list(reversed(TIERS))].assign(note="x")
    path = tmp_path / "t.csv"
    shuffled.to_csv(path, index=False)
    back = read_tiers_csv(path)
    assert list(back.columns) == TIERS
    pd.testing.assert_frame_equal(back, df)


def test_read_tiers_csv_missing_column(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("focal,tier,rank,sector,value,share,cum_share,tier_total\nA_G,1,1,G,1.0,1.0,1.0,1.0\n")
    with pytest.raises(ValueError, match="sector_name"):
        read_tiers_csv(path)


def test_read_tiers_csv_blank_values(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(
        "focal,tier,rank,sector,sector_name,value,share,cum_share,tier_total\nA_G,1,1,G,Trade,1.0,,1.0,1.0\n"
    )
    with pytest.raises(ValueError, match="share"):
        read_tiers_csv(path)


def test_read_tiers_csv_empty_table(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(",".join(TIERS) + "\n")
    df = read_tiers_csv(path)
    assert df.empty and list(df.columns) == TIERS
