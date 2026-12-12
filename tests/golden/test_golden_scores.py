"""Golden tests for the scoring maths.

The fixtures in tests/fixtures/golden hold numbers taken from the earlier reference workbook, keyed by ICIO
focal sector (no asset names or codes). Three focal sectors are used:

* DNK_C10T12 - the one block of the workbook that is free of the absolute-reference slip, so every
  measure (cumulative, maximum, weighted) is reproduced exactly.
* DNK_C21 and DNK_L - blocks where the workbook's Weighted formula multiplies the eleventh supplier row by the
  first block's share instead of its own. We implement the corrected definition, so the stored workbook values
  differ from ours by a known, exactly predictable amount (see test_workbook_absolute_reference_difference).
* DNK_L also carries the dashboard figures, including the "Total Weighted" product that the workbook
  computed as sum(cumulative x weighted) instead of sum(weighted).

Everything here runs without any external data.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from conftest import FIXTURES, make_scores_df, make_tiers_df
from vcmap.schemas import (
    ASSETS_MAPPED,
    CHAIN,
    CONTRIBUTIONS,
    DIMENSIONS,
    ICIO_SECTORS,
    KIND,
    PRESSURES,
    SUMMARY,
    totals_columns,
)
from vcmap.score import score

GOLDEN = FIXTURES / "golden"
FOCALS = ("DNK_C10T12", "DNK_C21", "DNK_L")
BUGGED_FOCALS = ("DNK_C21", "DNK_L")
N_PRESSURES = len(PRESSURES)

# Neutral stand-in assets: (isic_code, division, icio_sector) per focal.
STAND_IN = {
    "DNK_C10T12": ("1050", "10", "C10T12"),
    "DNK_C21": ("2100", "21", "C21"),
    "DNK_L": ("6810", "68", "L"),
}


def load(name: str) -> dict:
    return json.loads((GOLDEN / f"{name}.json").read_text(encoding="utf-8"))


def asset_id(focal: str) -> str:
    return f"ASSET_{focal}"


def mapped_assets(focals: tuple[str, ...]) -> pd.DataFrame:
    rows = []
    for focal in focals:
        isic, division, sector = STAND_IN[focal]
        rows.append(
            {
                "asset_id": asset_id(focal),
                "asset_name": f"Stand-in for {focal}",
                "isic_code": isic,
                "country": "DNK",
                "weight": 1.0,
                "division": division,
                "icio_sector": sector,
                "area": "DNK",
                "focal": focal,
            }
        )
    return pd.DataFrame(rows, columns=ASSETS_MAPPED)


def tiers_frame(fixtures: list[dict]) -> pd.DataFrame:
    return make_tiers_df(
        [(fx["focal"], t["tier"], t["rank"], t["sector"], t["share"]) for fx in fixtures for t in fx["tiers"]]
    )


def scores_frame(fixtures: list[dict]) -> pd.DataFrame:
    merged: dict[str, list[int]] = {}
    for fx in fixtures:
        for sector, values in fx["sector_scores"].items():
            assert merged.setdefault(sector, values) == values
    return make_scores_df(merged)


def run_score(focals: tuple[str, ...]):
    fixtures = [load(f) for f in focals]
    warnings: list[str] = []
    result = score(mapped_assets(focals), tiers_frame(fixtures), scores_frame(fixtures), warnings, n_tiers=3)
    return (*result, warnings)


def per_dimension(summary: pd.DataFrame, focal: str) -> pd.DataFrame:
    """SUMMARY rows of one asset, indexed by dimension in DIMENSIONS order."""
    sub = summary[summary["asset_id"] == asset_id(focal)].set_index("dimension")
    return sub.loc[list(DIMENSIONS)]


@pytest.fixture(scope="module", params=FOCALS)
def scored(request):
    focal = request.param
    chain, summary, totals, contributions, warnings = run_score((focal,))
    return {
        "focal": focal,
        "fx": load(focal),
        "chain": chain,
        "summary": summary,
        "totals": totals,
        "contributions": contributions,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------------------
# The fixtures themselves (no vcmap code involved)
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("focal", FOCALS)
def test_fixture_reproduces_its_own_workbook_values(focal):
    """Recompute cumulative / maximum / weighted from the stored inputs and compare with the stored results."""
    fx = load(focal)
    rows = fx["tiers"]
    assert [r["tier"] for r in rows] == [1] * 4 + [2] * 4 + [3] * 4
    assert [r["rank"] for r in rows] == [1, 2, 3, 4] * 3
    matrix = np.array([fx["sector_scores"][r["sector"]] for r in rows])
    shares = np.array([r["share"] for r in rows])
    assert matrix.shape == (12, len(DIMENSIONS))

    assert matrix.sum(axis=0).tolist() == fx["workbook"]["cumulative"]
    assert matrix.max(axis=0).tolist() == fx["workbook"]["maximum"]
    np.testing.assert_allclose(shares @ matrix, fx["expected_weighted_fixed"], rtol=0, atol=1e-12)


# --------------------------------------------------------------------------------------
# score() against the workbook
# --------------------------------------------------------------------------------------


def test_cumulative_and_maximum_equal_the_workbook_exactly(scored):
    dims = per_dimension(scored["summary"], scored["focal"])
    workbook = scored["fx"]["workbook"]
    assert dims["cumulative"].tolist() == workbook["cumulative"]
    assert dims["maximum"].tolist() == workbook["maximum"]


def test_cumulative_and_maximum_are_integers(scored):
    dims = scored["summary"]
    assert pd.api.types.is_integer_dtype(dims["cumulative"])
    assert pd.api.types.is_integer_dtype(dims["maximum"])
    chain_scores = scored["chain"][list(DIMENSIONS)]
    assert all(pd.api.types.is_integer_dtype(dt) for dt in chain_scores.dtypes)


def test_weighted_equals_the_corrected_definition(scored):
    dims = per_dimension(scored["summary"], scored["focal"])
    np.testing.assert_allclose(
        dims["weighted"].to_numpy(dtype=float), scored["fx"]["expected_weighted_fixed"], rtol=0, atol=1e-9
    )


def test_weighted_matches_the_workbook_where_its_formula_is_sound():
    """DNK_C10T12 is the first block, so the workbook's absolute reference points at its own row."""
    fx = load("DNK_C10T12")
    _chain, summary, _totals, _contrib, _warn = run_score(("DNK_C10T12",))
    dims = per_dimension(summary, "DNK_C10T12")
    np.testing.assert_allclose(dims["weighted"].to_numpy(dtype=float), fx["workbook"]["weighted"], rtol=0, atol=1e-9)


@pytest.mark.parametrize("focal", BUGGED_FOCALS)
def test_workbook_absolute_reference_difference(focal):
    """The workbook weights the 11th supplier row (tier III, rank 3) by the first block's share.

    So  workbook_weighted - corrected_weighted == (first_block_share - own_share) * score_of_that_row,
    for every dimension. This documents the slip and pins the size of the correction.
    """
    first_block_share = load("DNK_C10T12")["tiers"][10]["share"]
    assert first_block_share == pytest.approx(0.11380219, abs=1e-12)

    fx = load(focal)
    row11 = fx["tiers"][10]
    assert (row11["tier"], row11["rank"]) == (3, 3)
    row11_scores = np.array(fx["sector_scores"][row11["sector"]], dtype=float)

    _chain, summary, _totals, _contrib, _warn = run_score((focal,))
    ours = per_dimension(summary, focal)["weighted"].to_numpy(dtype=float)
    workbook = np.array(fx["workbook"]["weighted"], dtype=float)

    expected_gap = (first_block_share - row11["share"]) * row11_scores
    np.testing.assert_allclose(workbook - ours, expected_gap, rtol=0, atol=1e-9)
    assert np.abs(expected_gap).max() > 1e-3  # the slip is not a rounding-level effect


def test_weighted_norm_is_weighted_divided_by_kept_shares(scored):
    dims = per_dimension(scored["summary"], scored["focal"])
    share_total = sum(t["share"] for t in scored["fx"]["tiers"])
    np.testing.assert_allclose(
        dims["weighted_norm"].to_numpy(dtype=float),
        dims["weighted"].to_numpy(dtype=float) / share_total,
        rtol=0,
        atol=1e-12,
    )
    assert dims["weighted_norm"].max() <= 5.0


def test_summary_layout(scored):
    summary = scored["summary"]
    assert list(summary.columns) == SUMMARY
    assert len(summary) == len(DIMENSIONS)
    assert summary["dimension"].tolist() == list(DIMENSIONS)
    assert summary["kind"].tolist() == [KIND[d] for d in DIMENSIONS]


def test_chain_rows_carry_the_sector_scores(scored):
    fx, chain = scored["fx"], scored["chain"]
    assert list(chain.columns) == CHAIN
    chain = chain.sort_values(["tier", "rank"]).reset_index(drop=True)
    assert len(chain) == 12
    assert chain["tier"].tolist() == [t["tier"] for t in fx["tiers"]]
    assert chain["rank"].tolist() == [t["rank"] for t in fx["tiers"]]
    assert chain["sector"].tolist() == [t["sector"] for t in fx["tiers"]]
    np.testing.assert_allclose(chain["share"].to_numpy(), [t["share"] for t in fx["tiers"]], rtol=0, atol=1e-15)
    expected = np.array([fx["sector_scores"][t["sector"]] for t in fx["tiers"]])
    assert chain[list(DIMENSIONS)].to_numpy().tolist() == expected.tolist()


def test_totals_use_the_corrected_total_weighted(scored):
    fx, totals = scored["fx"], scored["totals"]
    dims = per_dimension(scored["summary"], scored["focal"])
    assert list(totals.columns) == totals_columns(3)
    assert totals["kind"].tolist() == ["pressure", "dependency"]

    tier_cover = [sum(t["share"] for t in fx["tiers"] if t["tier"] == k) for k in (1, 2, 3)]
    for _, row in totals.iterrows():
        sub = dims[dims["kind"] == row["kind"]]
        assert row["total_cumulative"] == sub["cumulative"].sum()
        assert row["total_maximum"] == sub["maximum"].max()
        assert row["total_weighted"] == pytest.approx(sub["weighted"].sum(), abs=1e-9)
        assert row["total_weighted_norm"] == pytest.approx(sub["weighted_norm"].sum(), abs=1e-9)
        for k in (1, 2, 3):
            assert row[f"coverage_tier{k}"] == pytest.approx(tier_cover[k - 1], abs=1e-12)
        assert row["captured_share_sum"] == pytest.approx(sum(tier_cover), abs=1e-12)


def test_complete_inputs_raise_no_warnings(scored):
    assert scored["warnings"] == []


# --------------------------------------------------------------------------------------
# DNK_L: dashboard figures, the Total Weighted product, contributions
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def dashboard():
    return load("dashboard_DNK_L")


@pytest.fixture(scope="module")
def l_run():
    chain, summary, totals, contributions, warnings = run_score(("DNK_L",))
    return {"summary": summary, "totals": totals, "contributions": contributions, "warnings": warnings}


def test_dnk_l_dashboard_cumulative_and_maximum_totals(l_run, dashboard):
    totals = l_run["totals"].set_index("kind")
    assert totals.loc["pressure", "total_cumulative"] == dashboard["B20"] == 234
    assert totals.loc["pressure", "total_maximum"] == dashboard["B21"] == 5
    assert totals.loc["dependency", "total_cumulative"] == dashboard["B49"] == 362
    assert totals.loc["dependency", "total_maximum"] == dashboard["B50"] == 5


def test_dnk_l_total_weighted_product_in_the_workbook(l_run, dashboard):
    """The workbook's 'Total Weighted' was sum(cumulative x weighted), which has no meaning.

    Reproducing 632.65... from the stored per-dimension values documents the diagnosis; our total is the plain sum.
    """
    fx = load("DNK_L")
    cumulative = np.array(fx["workbook"]["cumulative"], dtype=float)
    weighted = np.array(fx["workbook"]["weighted"], dtype=float)
    assert float((cumulative[:N_PRESSURES] * weighted[:N_PRESSURES]).sum()) == pytest.approx(dashboard["B22"], abs=1e-6)
    assert float((cumulative[N_PRESSURES:] * weighted[N_PRESSURES:]).sum()) == pytest.approx(dashboard["B51"], abs=1e-6)

    totals = l_run["totals"].set_index("kind")
    dims = per_dimension(l_run["summary"], "DNK_L")
    pressures = dims[dims["kind"] == "pressure"]["weighted"].sum()
    dependencies = dims[dims["kind"] == "dependency"]["weighted"].sum()
    assert totals.loc["pressure", "total_weighted"] == pytest.approx(pressures, abs=1e-9)
    assert totals.loc["dependency", "total_weighted"] == pytest.approx(dependencies, abs=1e-9)
    assert abs(totals.loc["pressure", "total_weighted"] - dashboard["B22"]) > 100
    assert abs(totals.loc["dependency", "total_weighted"] - dashboard["B51"]) > 100


def test_dnk_l_first_pressure_shows_both_the_stored_and_the_corrected_value(l_run, dashboard):
    dims = per_dimension(l_run["summary"], "DNK_L")
    assert load("DNK_L")["workbook"]["weighted"][0] == dashboard["D7_bugged"]
    assert dashboard["D7_bugged"] == pytest.approx(3.43116663, abs=1e-8)
    assert dims["weighted"].iloc[0] == pytest.approx(3.36619561, abs=1e-8)


def test_dnk_l_contributions(l_run):
    fx = load("DNK_L")
    contributions = l_run["contributions"]
    assert list(contributions.columns) == CONTRIBUTIONS
    assert set(contributions["asset_id"]) == {asset_id("DNK_L")}

    got = dict(zip(contributions["sector"], contributions["share_sum"], strict=True))
    assert set(got) == set(fx["contributions"])  # only sectors present in the kept rows: 6 of the 30 listed
    for sector, expected in fx["contributions"].items():
        assert got[sector] == pytest.approx(expected, abs=1e-9)

    # sorted by share_sum descending, then sector code ascending
    order = sorted(got, key=lambda s: (-got[s], s))
    assert contributions["sector"].tolist() == order
    # the raw column adds up to the captured share sum, the normalised one to 1
    assert contributions["share_sum"].sum() == pytest.approx(sum(t["share"] for t in fx["tiers"]), abs=1e-9)
    assert contributions["share_norm"].sum() == pytest.approx(1.0, abs=1e-12)
    np.testing.assert_allclose(
        contributions["share_norm"].to_numpy(),
        contributions["share_sum"].to_numpy() / contributions["share_sum"].sum(),
        rtol=0,
        atol=1e-12,
    )
    assert contributions["sector_name"].tolist() == [ICIO_SECTORS[s] for s in order]


# --------------------------------------------------------------------------------------
# Several assets in one call
# --------------------------------------------------------------------------------------


def test_several_assets_keep_input_order_and_match_single_runs():
    chain, summary, totals, contributions, warnings = run_score(FOCALS)
    assert warnings == []

    ids = [asset_id(f) for f in FOCALS]
    assert list(dict.fromkeys(summary["asset_id"])) == ids
    assert summary["dimension"].tolist() == list(DIMENSIONS) * 3
    assert totals["asset_id"].tolist() == [a for a in ids for _ in range(2)]
    assert totals["kind"].tolist() == ["pressure", "dependency"] * 3
    assert list(dict.fromkeys(contributions["asset_id"])) == ids

    for focal in FOCALS:
        _c, single_summary, single_totals, _contrib, _w = run_score((focal,))
        together = per_dimension(summary, focal)
        alone = per_dimension(single_summary, focal)
        assert together["cumulative"].tolist() == alone["cumulative"].tolist()
        assert together["maximum"].tolist() == alone["maximum"].tolist()
        np.testing.assert_allclose(
            together["weighted"].to_numpy(dtype=float), alone["weighted"].to_numpy(dtype=float), rtol=0, atol=1e-12
        )
        sub = totals[totals["asset_id"] == asset_id(focal)].reset_index(drop=True)
        np.testing.assert_allclose(
            sub["total_weighted"].to_numpy(dtype=float),
            single_totals["total_weighted"].to_numpy(dtype=float),
            rtol=0,
            atol=1e-12,
        )
