from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from conftest import FIXTURES
from vcmap.crosswalk import group_activities, sector_scores_from_activities
from vcmap.encore import load_encore
from vcmap.schemas import DIMENSIONS, ICIO_SECTORS

DIMS = list(DIMENSIONS)


@pytest.fixture(scope="module")
def activities() -> pd.DataFrame:
    return load_encore(FIXTURES / "encore_subset.csv")


def _activity_frame(rows: dict[str, dict[str, float]]) -> pd.DataFrame:
    """Activities with NaN everywhere except the listed (dimension: rating) cells."""
    records = []
    for code, ratings in rows.items():
        record = {"isic_code": code, **dict.fromkeys(DIMS, np.nan)}
        record.update(ratings)
        records.append(record)
    return pd.DataFrame(records)


def _max_over(activities: pd.DataFrame, codes: list[str]) -> np.ndarray:
    rows = activities[activities["isic_code"].isin(codes)]
    assert len(rows) == len(codes)
    return np.nan_to_num(rows[DIMS].to_numpy(dtype=float), nan=0.0).max(axis=0).astype(int)


def _differing(a: np.ndarray, b: np.ndarray) -> list[int]:
    return [i for i in range(len(DIMS)) if a[i] != b[i]]


# --------------------------------------------------------------------------------------
# group_activities
# --------------------------------------------------------------------------------------


def test_group_activities_lists_positions_per_sector():
    members, unmapped = group_activities(["C_10_101", "G_46", "C_11_110_1101", "C_24_243", "U_99_990", "C_30_301"])
    assert list(members) == list(ICIO_SECTORS)
    assert members["C10T12"] == [0, 2]
    assert members["G"] == [1]
    assert members["C24A"] == [3]
    assert members["C24B"] == [3]
    assert members["C301"] == [5]
    assert members["K"] == []
    assert unmapped == ["U_99_990"]


def test_group_activities_collects_unreadable_codes_instead_of_failing():
    members, unmapped = group_activities(["C_10_101", "not a code", "C_24_240", None])
    assert members["C10T12"] == [0]
    assert unmapped == ["not a code", "C_24_240", "None"]


# --------------------------------------------------------------------------------------
# sector_scores_from_activities
# --------------------------------------------------------------------------------------


def test_max_over_activities_with_na_as_zero():
    df = _activity_frame(
        {
            "G_46_461": {"emissions_ghg": 2, "water_supply": 4},
            "G_47_471": {"emissions_ghg": 5, "pollination": 1},
            "G_45_451": {"emissions_ghg": np.nan, "water_supply": 3},
        }
    )
    warnings: list[str] = []
    scores = sector_scores_from_activities(df, warnings)
    g = scores.loc["G"]
    assert g["emissions_ghg"] == 5
    assert g["water_supply"] == 4
    assert g["pollination"] == 1
    assert g["disturbances"] == 0  # unrated in every activity
    assert g["n_activities"] == 3
    assert g[DIMS].sum() == 5 + 4 + 1


def test_every_dimension_is_the_columnwise_max(activities):
    scores = sector_scores_from_activities(activities, [])
    for sector, codes in {
        "H50": ["H_50_501", "H_50_502"],
        "C17_18": ["C_17_179", "C_18_181", "C_18_182"],
        "C10T12": ["C_10_101", "C_11_110_1101"],
        "C21": ["C_21_219"],
        "K": ["K_64_643"],
        "A01": ["A_1_11_111"],
        "C24A": ["C_24_241", "C_24_243"],
        "C24B": ["C_24_242", "C_24_243"],
        "C301": ["C_30_301"],
        "C302T309": ["C_30_302"],
    }.items():
        assert (scores.loc[sector, DIMS].to_numpy() == _max_over(activities, codes)).all(), sector


def test_row_order_and_duplicates_do_not_change_the_result(activities):
    base = sector_scores_from_activities(activities, [])
    shuffled = activities.sample(frac=1.0, random_state=7).reset_index(drop=True)
    pd.testing.assert_frame_equal(sector_scores_from_activities(shuffled, []), base)

    # a repeated activity (the knowledge base lists some codes several times) adds to the count only
    doubled = pd.concat([activities, activities[activities["isic_code"] == "H_50_501"]], ignore_index=True)
    again = sector_scores_from_activities(doubled, [])
    assert again.loc["H50", "n_activities"] == base.loc["H50", "n_activities"] + 1
    pd.testing.assert_frame_equal(again[DIMS], base[DIMS])


def test_input_frame_is_not_modified(activities):
    before = activities.copy()
    sector_scores_from_activities(activities, [])
    pd.testing.assert_frame_equal(activities, before)


def test_empty_activity_table_gives_zeros_and_one_warning_per_sector():
    empty = pd.DataFrame({"isic_code": pd.Series([], dtype=object), **{d: pd.Series([], dtype=float) for d in DIMS}})
    warnings: list[str] = []
    scores = sector_scores_from_activities(empty, warnings)
    assert list(scores.index) == list(ICIO_SECTORS)
    assert (scores[DIMS + ["n_activities"]] == 0).all().all()
    assert len(warnings) == 50
    assert len(set(warnings)) == 50


def test_ratings_of_zero_are_accepted_and_stay_zero():
    scores = sector_scores_from_activities(_activity_frame({"G_46": {"emissions_ghg": 0}}), [])
    assert scores.loc["G", "emissions_ghg"] == 0
    assert scores.loc["G", "n_activities"] == 1


def test_invalid_ratings_are_rejected():
    for bad in (6, -1, 2.5, np.inf):
        with pytest.raises(ValueError):
            sector_scores_from_activities(_activity_frame({"G_46": {"emissions_ghg": bad}}), [])


# --------------------------------------------------------------------------------------
# Rule vs the original workbook's hand-built table (see MEMORY.md for the decision)
# --------------------------------------------------------------------------------------


def test_c17_18_pools_divisions_17_and_18(activities):
    # C_17_179 is a synthetic row (see tests/fixtures/README.md), so the pinned indices belong to this fixture.
    # The workbook's own division-17-only shortcut is checked against the full knowledge base in the golden tests.
    full = _max_over(activities, ["C_17_179", "C_18_181", "C_18_182"])
    division_17_only = _max_over(activities, ["C_17_179"])
    scores = sector_scores_from_activities(activities, [])
    assert (scores.loc["C17_18", DIMS].to_numpy() == full).all()
    assert _differing(full, division_17_only) == [0, 7, 9, 22, 25, 32, 33]


def test_c24_sectors_include_the_casting_group_unlike_the_workbook(activities):
    c24a = _max_over(activities, ["C_24_241", "C_24_243"])
    c24b = _max_over(activities, ["C_24_242", "C_24_243"])
    assert _differing(c24a, _max_over(activities, ["C_24_241"])) == [8, 16, 21]
    assert _differing(c24b, _max_over(activities, ["C_24_242"])) == [16]
    scores = sector_scores_from_activities(activities, [])
    assert (scores.loc["C24A", DIMS].to_numpy() == c24a).all()
    assert (scores.loc["C24B", DIMS].to_numpy() == c24b).all()


def test_water_transport_is_the_max_of_both_activities(activities):
    h501 = _max_over(activities, ["H_50_501"])
    h502 = _max_over(activities, ["H_50_502"])
    scores = sector_scores_from_activities(activities, [])
    assert (scores.loc["H50", DIMS].to_numpy() == np.maximum(h501, h502)).all()
    # neither activity alone gives the sector score
    assert (h501 != scores.loc["H50", DIMS].to_numpy()).any()
    assert (h502 != scores.loc["H50", DIMS].to_numpy()).any()
