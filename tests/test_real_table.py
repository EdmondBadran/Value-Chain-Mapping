"""Against the real 2022 OECD table. Runs only when VCMAP_ICIO_DIR names the folder that holds it."""

import json
import os
from pathlib import Path

import numpy as np
import pytest

from conftest import ROOT
from vcmap.chain import Tracer
from vcmap.payload import chain_payload, index
from vcmap.ratings import load_scores
from vcmap.score import suppliers
from vcmap.table import find_table, read_table

FOLDER = os.environ.get("VCMAP_ICIO_DIR")
pytestmark = pytest.mark.skipif(not FOLDER, reason="set VCMAP_ICIO_DIR to the folder with the ICIO 2022 table")


@pytest.fixture(scope="module")
def real():
    return Tracer(read_table(find_table(Path(FOLDER), 2022), 2022))


@pytest.mark.parametrize("industry", ["DEU_C29", "FRA_C10T12", "VNM_C13T15"])
def test_suppliers_match_a_direct_calculation(real, industry):
    """Tier t is the industry's column of the t-th power of A, added up by sector without using the tracer."""
    table = real.table
    column = np.zeros(len(table.labels))
    column[table.labels.index(industry)] = 1
    kept = suppliers(real.trace(*industry.split("_", 1)))
    for _, tier in kept.groupby("tier"):
        column = table.recipe @ column
        totals: dict[str, float] = {}
        for label, value in zip(table.labels, column, strict=True):
            sector = label.split("_", 1)[1]
            totals[sector] = totals.get(sector, 0) + value
        largest = sorted(totals, key=totals.get, reverse=True)[:4]
        assert tier["sector"].tolist() == largest
        np.testing.assert_allclose(tier["share"], [totals[s] / column.sum() for s in largest], rtol=0, atol=1e-12)


def test_the_website_data_comes_from_this_table(real):
    data = ROOT / "docs" / "data"
    story = json.loads((data / "story.json").read_text())
    assert chain_payload(real.trace("FRA", "C10T12")) == story
    shared = json.loads((data / "index.json").read_text())
    shared.pop("chains")
    assert json.loads(json.dumps(index(real.table, load_scores()))) == shared
    for economy in ("CHN", "USA", "VNM"):
        for chain in json.loads((data / f"{economy}.json").read_text())[::9]:
            assert chain_payload(real.trace(economy, chain["s"])) == chain
