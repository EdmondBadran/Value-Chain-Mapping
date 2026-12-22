import pandas as pd
import pytest

from vcmap.reference import DIMENSIONS
from vcmap.score import score, suppliers

MEASURES = ["cumulative", "maximum", "weighted", "average"]


def test_the_four_measures_by_hand():
    first = list(DIMENSIONS)[0]
    scores = pd.DataFrame(0, index=["A01", "G", "K"], columns=list(DIMENSIONS))
    scores.loc[["A01", "G"], first] = [5, 2]
    kept = pd.DataFrame({"sector": ["A01", "G", "G", "K"], "share": [0.5, 0.25, 0.75, 0.1]})
    found = score(kept, scores).set_index("dimension")
    # 5 + 2 + 2 + 0; the highest; 0.5 * 5 + 0.25 * 2 + 0.75 * 2 + 0.1 * 0; that divided by 1.6
    assert found.loc[first, MEASURES].tolist() == pytest.approx([9, 5, 4.5, 4.5 / 1.6])
    assert not found.drop(first)[MEASURES].to_numpy().any()


def test_no_suppliers_scores_zero():
    kept = pd.DataFrame({"sector": pd.Series(dtype=str), "share": pd.Series(dtype=float)})
    scores = pd.DataFrame(1, index=["G"], columns=list(DIMENSIONS))
    assert not score(kept, scores)[MEASURES].to_numpy().any()


def test_suppliers_are_ranked_with_their_share_of_the_tier(tracer):
    kept = suppliers(tracer.trace("AAA", "C20", tiers=1))
    assert kept["sector"].tolist() == ["C20", "A01", "K"]
    assert kept["rank"].tolist() == [1, 2, 3]
    assert kept["share"].tolist() == pytest.approx([6 / 9, 2 / 9, 1 / 9])
    assert kept["foreign_share"].tolist() == pytest.approx([1, 0, 0])
