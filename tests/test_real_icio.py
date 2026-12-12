"""Checks against the real OECD ICIO 2022 table.

The ICIO files are large (about 90 MB per year) and are not part of the repository, so these tests run only when
VCMAP_ICIO_DIR points at a folder that holds the 2022 table (for example 2022.csv). Without it every test here is
skipped. Run locally with:

    VCMAP_ICIO_DIR=/path/to/icio python -m pytest tests/test_real_icio.py

test_golden_tiers compares the supplier tiers computed from the table with the tiers stored from the earlier
reference workbook (tests/fixtures/golden). The workbook pasted shares rounded to 8 decimals, so shares agree to
1e-8, and the sector order has to match exactly.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pytest

from conftest import FIXTURES
from vcmap.icio import load_icio
from vcmap.schemas import RunConfig
from vcmap.tiers import compute_tiers

ICIO_DIR = os.environ.get("VCMAP_ICIO_DIR")

pytestmark = pytest.mark.skipif(not ICIO_DIR, reason="set VCMAP_ICIO_DIR to a folder with the ICIO 2022 table")

GOLDEN = FIXTURES / "golden"
FOCALS = ("DNK_C10T12", "DNK_C21", "DNK_L")

# Sectors kept per tier (I, II, III) when suppliers are cut at 80 % of the tier total.
CUM_80_COUNTS = {
    "DNK_C10T12": (6, 12, 15),
    "DNK_C20": (6, 13, 16),
    "DNK_L": (8, 16, 18),
}


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    cfg = RunConfig(year=2022, icio_dir=Path(ICIO_DIR), cache_dir=tmp_path_factory.mktemp("icio_cache"))
    return load_icio(2022, cfg)


def run_tiers(table, focals, **options):
    warnings: list[str] = []
    cfg = RunConfig(year=2022, icio_dir=Path(ICIO_DIR), **options)
    frame = compute_tiers(table, list(focals), cfg, warnings)
    return frame, warnings


def test_table_shape(table):
    assert table.year == 2022
    assert len(table.labels) == 4250 == len(table.areas) == len(table.sectors)
    assert table.Z.shape == (4250, 4250)
    assert table.x.shape == (4250,)
    assert "DNK_C10T12" in table.labels


@pytest.mark.parametrize("focal", FOCALS)
def test_golden_tiers(table, focal):
    """Top four sectors per tier: same sectors in the same order, shares to 1e-8."""
    fx = json.loads((GOLDEN / f"{focal}.json").read_text(encoding="utf-8"))
    frame, _warnings = run_tiers(table, [focal], selection="top_n", top_n=4)
    got = frame[frame["focal"] == focal].sort_values(["tier", "rank"]).reset_index(drop=True)

    assert got["tier"].tolist() == [t["tier"] for t in fx["tiers"]]
    assert got["rank"].tolist() == [t["rank"] for t in fx["tiers"]]
    assert got["sector"].tolist() == [t["sector"] for t in fx["tiers"]]
    np.testing.assert_allclose(got["share"].to_numpy(), [t["share"] for t in fx["tiers"]], rtol=0, atol=1e-8)
    assert (got["tier_total"] > 0).all()


def test_first_tier_share_of_the_food_sector(table):
    frame, _warnings = run_tiers(table, ["DNK_C10T12"], selection="top_n", top_n=4)
    first = frame[(frame["focal"] == "DNK_C10T12") & (frame["tier"] == 1) & (frame["rank"] == 1)].iloc[0]
    assert first["sector"] == "G"
    assert first["share"] == pytest.approx(0.21608175, abs=1e-8)


def test_cum_threshold_kept_counts(table):
    """With the 80 % cut the number of kept sectors grows with the tier (the chain gets more diffuse)."""
    focals = list(CUM_80_COUNTS)
    frame, _warnings = run_tiers(table, focals, selection="cum_threshold", cum_threshold=0.8)
    counts = frame.groupby(["focal", "tier"]).size()
    for focal, expected in CUM_80_COUNTS.items():
        assert tuple(int(counts[(focal, t)]) for t in (1, 2, 3)) == expected

    # each tier is cut at the first sector that takes the cumulative share to 80 % or more
    for (_focal, _tier), group in frame.groupby(["focal", "tier"]):
        ordered = group.sort_values("rank")
        assert ordered["cum_share"].iloc[-1] >= 0.8
        assert (ordered["cum_share"].iloc[:-1] < 0.8).all()
