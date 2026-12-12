from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from vcmap.concordance import (
    DIVISION_TO_SECTOR,
    GROUP_TO_SECTOR,
    map_assets,
    parse_isic,
    read_assets,
    sector_for_asset,
    sectors_for_activity,
)
from vcmap.schemas import ASSETS_IN, ASSETS_MAPPED, ICIO_SECTORS

# Every ISIC Rev.4 division, written as the ranges of the standard.
ALL_DIVISIONS = [
    *range(1, 4),
    *range(5, 34),
    *range(35, 40),
    *range(41, 44),
    *range(45, 48),
    *range(49, 54),
    *range(55, 57),
    *range(58, 67),
    68,
    *range(69, 76),
    *range(77, 83),
    *range(84, 89),
    *range(90, 99),
]
SPLIT = {"24", "30"}

EXPECTED = {
    "01": "A01", "02": "A02", "03": "A03", "05": "B05", "06": "B06", "07": "B07", "08": "B08", "09": "B09",
    "10": "C10T12", "11": "C10T12", "12": "C10T12", "13": "C13T15", "14": "C13T15", "15": "C13T15",
    "16": "C16", "17": "C17_18", "18": "C17_18", "19": "C19", "20": "C20", "21": "C21", "22": "C22",
    "23": "C23", "25": "C25", "26": "C26", "27": "C27", "28": "C28", "29": "C29",
    "31": "C31T33", "32": "C31T33", "33": "C31T33", "35": "D",
    "36": "E", "37": "E", "38": "E", "39": "E", "41": "F", "42": "F", "43": "F",
    "45": "G", "46": "G", "47": "G", "49": "H49", "50": "H50", "51": "H51", "52": "H52", "53": "H53",
    "55": "I", "56": "I", "58": "J58T60", "59": "J58T60", "60": "J58T60", "61": "J61",
    "62": "J62_63", "63": "J62_63", "64": "K", "65": "K", "66": "K", "68": "L",
    "69": "M", "70": "M", "71": "M", "72": "M", "73": "M", "74": "M", "75": "M",
    "77": "N", "78": "N", "79": "N", "80": "N", "81": "N", "82": "N", "84": "O", "85": "P",
    "86": "Q", "87": "Q", "88": "Q", "90": "R", "91": "R", "92": "R", "93": "R",
    "94": "S", "95": "S", "96": "S", "97": "T", "98": "T",
}  # fmt: skip


def test_every_division_has_one_sector():
    wanted = {f"{d:02d}" for d in ALL_DIVISIONS} - SPLIT
    assert set(DIVISION_TO_SECTOR) == wanted
    assert DIVISION_TO_SECTOR == {d: (s,) for d, s in EXPECTED.items()}


def test_targets_are_icio_sectors_and_all_sectors_are_reachable():
    reached = {s for sectors in DIVISION_TO_SECTOR.values() for s in sectors}
    reached |= {s for sectors in GROUP_TO_SECTOR.values() for s in sectors}
    assert reached == set(ICIO_SECTORS)


@pytest.mark.parametrize("division", sorted(EXPECTED))
def test_division_maps_for_activity_and_asset(division):
    code = f"{division}00"  # a plain 4-digit code in that division
    warnings: list[str] = []
    assert sectors_for_activity(division) == (EXPECTED[division],)
    assert sector_for_asset(division, warnings) == EXPECTED[division]
    assert sector_for_asset(code, warnings) == EXPECTED[division]
    assert warnings == []


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("C_10_101", ("10", "101")),
        ("A_1_11_111", ("01", "011")),
        ("A_1_12", ("01", "012")),
        ("A_2_21", ("02", "021")),
        ("G_46", ("46", None)),
        ("C_11_110_1101", ("11", "110")),
        ("c_24_243", ("24", "243")),
        (" H_50_501 ", ("50", "501")),
        ("1050", ("10", "105")),
        ("105", ("10", "105")),
        ("10", ("10", None)),
        ("1", ("01", None)),
        ("0111", ("01", "011")),
        ("2431", ("24", "243")),
        ("U_99_990", ("99", "990")),
        (1050, ("10", "105")),
    ],
)
def test_parse_isic(code, expected):
    assert parse_isic(code) == expected


@pytest.mark.parametrize(
    "code",
    [
        "", "   ", "C", "C_", "10_101", "C_10_101_1010_1", "C_100", "C_10_207",
        "C_24_2431", "C1050", "10.7", "12345", "00", "abc", "C_00_001", "C_10_101_1020",
    ],
)  # fmt: skip
def test_parse_isic_rejects(code):
    with pytest.raises(ValueError):
        parse_isic(code)


def test_parse_isic_rejects_non_text():
    for bad in (None, 3.5, True, ["10"]):
        with pytest.raises(ValueError, match="text"):
            parse_isic(bad)  # type: ignore[arg-type]


def test_activity_in_group_243_counts_for_both_sectors():
    assert sectors_for_activity("C_24_241") == ("C24A",)
    assert sectors_for_activity("C_24_242") == ("C24B",)
    assert sectors_for_activity("C_24_243") == ("C24A", "C24B")
    assert sectors_for_activity("243") == ("C24A", "C24B")
    # class level settles the split
    assert sectors_for_activity("2431") == ("C24A",)
    assert sectors_for_activity("C_24_243_2432") == ("C24B",)


def test_activity_in_division_30_by_group():
    assert sectors_for_activity("C_30_301") == ("C301",)
    for group in ("302", "303", "304", "309"):
        assert sectors_for_activity(f"C_30_{group}") == ("C302T309",)


def test_activity_coded_at_division_level_counts_for_every_sector_of_it():
    assert sectors_for_activity("C_24") == ("C24A", "C24B")
    assert sectors_for_activity("30") == ("C301", "C302T309")


def test_activity_with_unknown_group_or_division_raises():
    with pytest.raises(ValueError, match="group 240"):
        sectors_for_activity("C_24_240")
    with pytest.raises(ValueError, match="division 99"):
        sectors_for_activity("U_99_990")
    with pytest.raises(ValueError, match="division 04"):
        sectors_for_activity("04")


def test_asset_in_split_division_needs_a_group():
    for code in ("24", "C_24", "30"):
        with pytest.raises(ValueError, match="3-digit group"):
            sector_for_asset(code, [])
    with pytest.raises(ValueError, match="241 or 242 or 243"):
        sector_for_asset("24", [])
    with pytest.raises(ValueError, match="301 or 302 or 303 or 304 or 309"):
        sector_for_asset("30", [])


def test_asset_in_division_24_and_30_by_group():
    warnings: list[str] = []
    assert sector_for_asset("2410", warnings) == "C24A"
    assert sector_for_asset("241", warnings) == "C24A"
    assert sector_for_asset("C_24_242", warnings) == "C24B"
    assert sector_for_asset("3011", warnings) == "C301"
    assert sector_for_asset("3030", warnings) == "C302T309"
    assert sector_for_asset("C_30_309", warnings) == "C302T309"
    assert warnings == []


def test_asset_in_group_243_maps_to_c24a_with_warning_unless_class_is_given():
    warnings: list[str] = []
    assert sector_for_asset("C_24_243", warnings) == "C24A"
    assert len(warnings) == 1
    assert "243" in warnings[0]
    assert "C24A" in warnings[0] and "C24B" in warnings[0]

    warnings.clear()
    assert sector_for_asset("2431", warnings) == "C24A"
    assert sector_for_asset("2432", warnings) == "C24B"
    assert warnings == []


def test_asset_with_unknown_group_or_division_raises():
    with pytest.raises(ValueError, match="group 300"):
        sector_for_asset("3000", [])
    with pytest.raises(ValueError, match="division 99"):
        sector_for_asset("99", [])
    with pytest.raises(ValueError, match="division 76"):
        sector_for_asset("7600", [])


def _assets(rows):
    return pd.DataFrame(rows, columns=["asset_id", "asset_name", "isic_code", "country"])


def test_map_assets_adds_division_sector_area_focal():
    assets = _assets(
        [
            ("A1", "Dairy", "C_10_105", "dnk"),
            ("A2", "Software", "6201", " usa "),
            ("A3", "Steel", "2410", "SWE"),
            ("A4", "Farm", "A_1_11_111", "chn"),
        ]
    )
    assets["weight"] = [1.0, 2.0, np.nan, 4.0]
    warnings: list[str] = []
    out = map_assets(assets, warnings)

    assert list(out.columns) == ASSETS_MAPPED
    assert out["division"].tolist() == ["10", "62", "24", "01"]
    assert out["icio_sector"].tolist() == ["C10T12", "J62_63", "C24A", "A01"]
    # no CHN/MEX resolution here: that is the pipeline's job
    assert out["area"].tolist() == ["DNK", "USA", "SWE", "CHN"]
    assert out["focal"].tolist() == ["DNK_C10T12", "USA_J62_63", "SWE_C24A", "CHN_A01"]
    assert out["asset_id"].tolist() == ["A1", "A2", "A3", "A4"]
    assert out["isic_code"].tolist() == ["C_10_105", "6201", "2410", "A_1_11_111"]
    assert out["weight"].tolist()[:2] == [1.0, 2.0]
    assert warnings == []


def test_map_assets_without_weight_column_gives_nan_weight():
    out = map_assets(_assets([("A1", "Dairy", "1050", "DNK")]), [])
    assert list(out.columns) == ASSETS_MAPPED
    assert np.isnan(out.loc[0, "weight"])


def test_map_assets_warns_for_group_243_and_keeps_going():
    warnings: list[str] = []
    out = map_assets(_assets([("A1", "Caster", "243", "DEU"), ("A2", "Caster", "2432", "DEU")]), warnings)
    assert out["icio_sector"].tolist() == ["C24A", "C24B"]
    assert len(warnings) == 1


def test_map_assets_does_not_modify_input():
    assets = _assets([("A1", "Dairy", "1050", "dnk")])
    before = assets.copy()
    map_assets(assets, [])
    pd.testing.assert_frame_equal(assets, before)


def test_map_assets_names_the_failing_asset():
    with pytest.raises(ValueError, match="asset A2.*group"):
        map_assets(_assets([("A1", "Dairy", "1050", "DNK"), ("A2", "Steel", "24", "DNK")]), [])
    with pytest.raises(ValueError, match="asset A1"):
        map_assets(_assets([("A1", "Dairy", "not a code", "DNK")]), [])
    with pytest.raises(ValueError, match="asset A1.*country"):
        map_assets(_assets([("A1", "Dairy", "1050", " ")]), [])


def test_map_assets_requires_columns():
    with pytest.raises(ValueError, match="isic_code"):
        map_assets(pd.DataFrame({"asset_id": ["A1"], "asset_name": ["x"], "country": ["DNK"]}), [])


def test_read_assets_round_trip(tmp_path):
    path = tmp_path / "assets.csv"
    path.write_text(
        "asset_id,asset_name,isic_code,country,weight\n"
        "A1, Dairy ,0111,DNK,0.25\n"
        "A2,Software,6201,USA,\n"
        "A3,Steel,2410,SWE,3\n",
        encoding="utf-8",
    )
    out = read_assets(path)
    assert list(out.columns) == ASSETS_IN
    assert out["asset_id"].tolist() == ["A1", "A2", "A3"]
    assert out["asset_name"].tolist() == ["Dairy", "Software", "Steel"]
    # leading zeros survive because every column is read as text
    assert out["isic_code"].tolist() == ["0111", "6201", "2410"]
    assert out["weight"].dtype == np.float64
    assert out["weight"].iloc[0] == 0.25
    assert np.isnan(out["weight"].iloc[1])
    assert out["weight"].iloc[2] == 3.0
    assert parse_isic(out["isic_code"].iloc[0]) == ("01", "011")


def test_read_assets_without_weight_column(tmp_path):
    path = tmp_path / "assets.csv"
    path.write_text("asset_id,asset_name,isic_code,country\nA1,Dairy,1050,DNK\n", encoding="utf-8")
    out = read_assets(path)
    assert list(out.columns) == ASSETS_IN
    assert out["weight"].isna().all()
    assert out["weight"].dtype == np.float64


def test_read_assets_accepts_bom_and_header_case(tmp_path):
    path = tmp_path / "assets.csv"
    path.write_bytes("﻿Asset_ID, Asset_Name ,ISIC_Code,Country\nA1,Dairy,1050,DNK\n".encode())
    out = read_assets(path)
    assert out["asset_id"].tolist() == ["A1"]


def test_read_assets_rejects_duplicate_and_empty_ids(tmp_path):
    path = tmp_path / "dup.csv"
    path.write_text("asset_id,asset_name,isic_code,country\nA1,x,1050,DNK\nA1,y,1050,DNK\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate asset_id.*A1"):
        read_assets(path)

    path = tmp_path / "empty.csv"
    path.write_text("asset_id,asset_name,isic_code,country\nA1,x,1050,DNK\n ,y,1050,DNK\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty asset_id.*3"):
        read_assets(path)


def test_read_assets_rejects_missing_columns_and_bad_weight(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("asset_id,asset_name,country\nA1,x,DNK\n", encoding="utf-8")
    with pytest.raises(ValueError, match="isic_code"):
        read_assets(path)

    path = tmp_path / "weight.csv"
    path.write_text("asset_id,asset_name,isic_code,country,weight\nA1,x,1050,DNK,heavy\n", encoding="utf-8")
    with pytest.raises(ValueError, match="weight must be numeric"):
        read_assets(path)


def test_read_then_map(tmp_path):
    path = tmp_path / "assets.csv"
    path.write_text(
        "asset_id,asset_name,isic_code,country\nA1,Dairy,C_10_105,dnk\nA2,Ships,3011,nld\n",
        encoding="utf-8",
    )
    out = map_assets(read_assets(path), [])
    assert out["focal"].tolist() == ["DNK_C10T12", "NLD_C301"]
