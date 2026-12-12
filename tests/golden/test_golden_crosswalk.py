"""Golden test for the ENCORE -> ICIO sector crosswalk.

helper_sheet1.json holds the sector-by-dimension rating table of the earlier reference workbook (30 sectors,
38 ratings each, ENCORE-derived; see tests/fixtures/golden/README.md for the attribution). The crosswalk in
vcmap takes, for each ICIO sector, the maximum rating over every ENCORE activity in the sector's ISIC divisions.
That rule reproduces 25 of the 30 sectors exactly. In the other five the workbook left out activities (or, for
H52, mixed in one from a neighbouring sector), so vcmap deliberately gives different values there. The exact
differences are pinned below:
if the crosswalk, the concordance or the underlying ENCORE release changes, this test fails and the change has
to be made on purpose.

The comparison needs the full sector table, which comes from one of:

* the environment variable VCMAP_ENCORE, pointing at an ENCORE knowledge-base export (an optional sheet name can be
  given in VCMAP_ENCORE_SHEET; the sheet of the October 2024 release that was used here is "All EAs & MRs"), or
* the table bundled with the package (src/vcmap/data/sector_scores.csv).

Without either, the data-dependent tests skip. The pinned values refer to the October 2024 release of the
ENCORE knowledge base.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import pytest

import vcmap
from conftest import FIXTURES
from vcmap.schemas import DIMENSIONS, ICIO_SECTORS

GOLDEN = FIXTURES / "golden"
BUNDLED = Path(vcmap.__file__).parent / "data" / "sector_scores.csv"

KNOWN_DEVIATIONS = {"H52", "C17_18", "J62_63", "C24A", "C24B"}

# sector -> {dimension index: (value in the earlier workbook, value under the full-division maximum)}.
# Indices follow DIMENSIONS order (0-12 pressures, 13-37 dependencies).
PINNED_DEVIATIONS: dict[str, dict[int, tuple[int, int]]] = {
    # the workbook used H_53_531 for warehousing and left out H_52_521 and H_53_532
    "H52": {0: (3, 1), 16: (2, 3), 24: (3, 1), 33: (3, 1)},
    # the workbook used only division 17 and left out division 18
    "C17_18": {25: (3, 4), 32: (3, 4)},
    # the workbook used only division 62 and left out division 63
    "J62_63": {3: (0, 1), 9: (1, 2), 21: (0, 2)},
    # the workbook used only group 241; the casting group 243 belongs to both C24A and C24B
    "C24A": {8: (0, 3), 16: (2, 3), 21: (1, 3)},
    # the workbook used only group 242
    "C24B": {16: (2, 3)},
}


def helper_sheet() -> dict[str, list[int]]:
    return json.loads((GOLDEN / "helper_sheet1.json").read_text(encoding="utf-8"))


def load_full_sector_table() -> pd.DataFrame | None:
    from vcmap import encore

    env_path = os.environ.get("VCMAP_ENCORE")
    if env_path:
        activities = encore.load_encore(Path(env_path), sheet=os.environ.get("VCMAP_ENCORE_SHEET") or None)
        return encore.build_sector_scores(activities, [])
    if BUNDLED.exists():
        return encore.load_sector_scores(None)
    return None


@pytest.fixture(scope="module")
def sector_table() -> pd.DataFrame:
    table = load_full_sector_table()
    if table is None:
        pytest.skip("no full sector table: set VCMAP_ENCORE or bundle src/vcmap/data/sector_scores.csv")
    return table


def table_row(table: pd.DataFrame, sector: str) -> list[int]:
    return [int(v) for v in table.loc[sector, list(DIMENSIONS)]]


# --------------------------------------------------------------------------------------
# The stored table itself (always runs)
# --------------------------------------------------------------------------------------


def test_helper_sheet_fixture_is_well_formed():
    sheet = helper_sheet()
    assert len(sheet) == 30
    assert set(sheet) <= set(ICIO_SECTORS)
    assert all(len(v) == len(DIMENSIONS) for v in sheet.values())
    assert all(isinstance(x, int) and 0 <= x <= 5 for v in sheet.values() for x in v)
    assert KNOWN_DEVIATIONS <= set(sheet)
    assert set(PINNED_DEVIATIONS) == KNOWN_DEVIATIONS


@pytest.mark.parametrize("sector", sorted(PINNED_DEVIATIONS))
def test_pinned_workbook_values_are_in_the_fixture(sector):
    sheet = helper_sheet()
    for index, (workbook_value, _full_rule_value) in PINNED_DEVIATIONS[sector].items():
        assert sheet[sector][index] == workbook_value


# --------------------------------------------------------------------------------------
# vcmap's sector table against the workbook (needs the full table)
# --------------------------------------------------------------------------------------


def test_table_covers_every_icio_sector_and_all_dimensions(sector_table):
    assert set(ICIO_SECTORS) <= set(sector_table.index)
    assert set(DIMENSIONS) <= set(sector_table.columns)


@pytest.mark.parametrize("sector", sorted(set(helper_sheet()) - KNOWN_DEVIATIONS))
def test_sector_matches_the_workbook(sector_table, sector):
    assert table_row(sector_table, sector) == helper_sheet()[sector]


@pytest.mark.parametrize("sector", sorted(KNOWN_DEVIATIONS))
def test_known_deviation_is_exactly_the_pinned_one(sector_table, sector):
    workbook = helper_sheet()[sector]
    ours = table_row(sector_table, sector)
    differing = {i: (workbook[i], ours[i]) for i in range(len(DIMENSIONS)) if workbook[i] != ours[i]}
    assert differing == PINNED_DEVIATIONS[sector]


def test_twenty_five_of_thirty_sectors_agree(sector_table):
    sheet = helper_sheet()
    agreeing = [s for s in sheet if table_row(sector_table, s) == sheet[s]]
    assert len(agreeing) == 25
    assert set(sheet) - set(agreeing) == KNOWN_DEVIATIONS
