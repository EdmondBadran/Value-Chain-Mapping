from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from conftest import FIXTURES, make_scores_df
from vcmap import encore
from vcmap.encore import (
    build_sector_scores,
    load_encore,
    load_sector_scores,
    parse_rating,
    write_sector_scores,
)
from vcmap.schemas import (
    DIMENSION_LABELS,
    DIMENSIONS,
    ENCORE_ACTIVITIES,
    ICIO_SECTORS,
    SECTOR_SCORES_INDEX,
)

FIXTURE = FIXTURES / "encore_subset.csv"
FIXTURE_COLUMNS = [*ENCORE_ACTIVITIES, *DIMENSIONS, "n_nd"]

# Headers of the ENCORE knowledge-base sheet (after the six ISIC columns), as exported.
KB_HEADERS = [
    "Disturbances (e.g noise, light)", "Area of freshwater use", "Emissions of GHG", "Area of seabed use",
    "Emissions of non-GHG air pollutants", "Other biotic resource extraction (e.g. fish, timber)",
    "Other abiotic resource extraction", "Emissions of toxic soil and water pollutants",
    "Emissions of nutrient soil and water pollutants", "Generation and release of solid waste", "Area of land use",
    "Volume of water use", "Introduction of invasive species", "Other provisioning services - Animal-based energy",
    "Biomass provisioning", "Solid waste remediation", "Soil and sediment retention", "Water purification",
    "Soil quality regulation", "Other regulating and maintenance service - Dilution by atmosphere and ecosystems",
    "Biological control", "Air Filtration", "Flood mitigation services", "Genetic material",
    "Global climate regulation", "Water supply", "Nursery population and habitat maintenance", "Noise attenuation ",
    "Other regulating and maintenance service - Mediation of sensory impacts (other than noise)",
    "Local (micro and meso) climate regulation", "Pollination", "Storm mitigation", "Water flow regulation",
    "Rainfall pattern regulation", "Recreation related services", "Visual amenity services",
    "Education, scientific and research services", "Spiritual, artistic and symbolic services",
]  # fmt: skip

# Headers of the original workbook's sector table, spelling mistakes included.
WORKBOOK_HEADERS = [
    "Disturbance (e.g noise,light", "Area of Freshwater use", "Emissions of GHG", "Area of Seabed Use",
    "Emissions of non-GHG air pollutants", "Other Biotic Resoure Extraction", "Other Abiotic Resource Extraction",
    "Emissions of toxic soil and water pollutants", "Emissions of Nutrient Soil and Water Pollutants",
    "Generations and release of solid waste", "Area of Land Use", "Volume of Water Use",
    "Introduction to Invasive Species", "Other Provisioning Services", "Biomass Provisioning",
    "Solid Waste Remediation", "Soil and Sediment Retention", "Water Purfication", "Soil Quality Regulation",
    "Dilution by Atmosphere and Ecosystems", "Biological Control", "Air Filitration", "Flood Mitgation Services",
    "Genetic Material", "Global Climate Regulation", "Water Supply", "Nursery populaiton and habitat maintenance",
    "Noise Attention", "Mediation of Sensory Impact ", "Local (micro and meso) Climate Regulation", "Pollination ",
    "Storm Mitigation", "Water Flow Regulation", "Rainfall Pattern Regulation", "Recreation Related Services",
    "Visual Amenity Services", "Education Scientific and Research Services",
    "Spiritual, Artistic and Symbolic Services",
]  # fmt: skip


def _fixture_cells() -> pd.DataFrame:
    """The fixture as written: text cells, N/A and ND kept."""
    return pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)


def _cell(text: str) -> object:
    return int(text) if text.isdigit() else text


def _scores(activities: pd.DataFrame, sector: str, codes: list[str]) -> np.ndarray:
    """Independent max over the listed activities, N/A and ND as 0."""
    rows = activities[activities["isic_code"].isin(codes)]
    assert len(rows) == len(codes)
    return np.nan_to_num(rows[list(DIMENSIONS)].to_numpy(dtype=float), nan=0.0).max(axis=0).astype(int)


# --------------------------------------------------------------------------------------
# parse_rating
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1, 1.0), (5, 5.0), (3.0, 3.0), ("4", 4.0), (" 2 ", 2.0), ("3.0", 3.0),
        (np.int64(2), 2.0), (np.float64(5), 5.0),
        ("VH", 5.0), ("H", 4.0), ("M", 3.0), ("L", 2.0), ("VL", 1.0), (" vh ", 5.0), ("l", 2.0),
        ("Very High", 5.0), ("high", 4.0), ("Medium", 3.0), ("Low", 2.0), ("very low", 1.0),
    ],
)  # fmt: skip
def test_parse_rating_values(raw, expected):
    assert parse_rating(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["N/A", "n/a", "ND", "nd", " ND ", "N/A  ", "#N/A", "", "   ", None, float("nan"), np.nan, pd.NA, "NA", "nan"],
)
def test_parse_rating_no_rating_is_nan(raw):
    assert math.isnan(parse_rating(raw))


@pytest.mark.parametrize("raw", [0, 6, -1, 2.5, "0", "7", "2.5", "x", "very", True, False, float("inf"), "inf", [3]])
def test_parse_rating_rejects(raw):
    with pytest.raises(ValueError):
        parse_rating(raw)


# --------------------------------------------------------------------------------------
# load_encore: csv
# --------------------------------------------------------------------------------------


def test_load_fixture_shape_and_types():
    df = load_encore(FIXTURE)
    assert list(df.columns) == FIXTURE_COLUMNS
    assert len(df) == 16
    assert all(df[d].dtype == np.float64 for d in DIMENSIONS)
    assert df["n_nd"].dtype == np.int64
    assert set(df["division"]) <= {f"{i:02d}" for i in range(1, 100)}
    # ratings are 1..5 or NaN
    values = df[list(DIMENSIONS)].to_numpy()
    assert ((np.isnan(values)) | ((values >= 1) & (values <= 5))).all()


def test_load_fixture_codes_divisions_groups_levels():
    df = load_encore(FIXTURE).set_index("isic_code")
    assert list(df.index[:3]) == ["A_1_11_111", "C_10_101", "C_11_110_1101"]
    assert (df.loc["A_1_11_111", "division"], df.loc["A_1_11_111", "group"]) == ("01", "011")
    assert (df.loc["C_10_101", "division"], df.loc["C_10_101", "group"]) == ("10", "101")
    assert (df.loc["C_11_110_1101", "division"], df.loc["C_11_110_1101", "group"]) == ("11", "110")
    assert df.loc["A_1_11_111", "level"] == "Class"
    assert df.loc["C_10_101", "level"] == "Group"
    assert df.loc["C_11_110_1101", "level"] == "Class"


def test_load_fixture_nd_counts_and_nan_cells():
    df = load_encore(FIXTURE).set_index("isic_code")
    cells = _fixture_cells().set_index("isic_code")
    for code in df.index:
        raw = cells.loc[code, list(DIMENSIONS)]
        assert df.loc[code, "n_nd"] == (raw == "ND").sum()
        assert df.loc[code, list(DIMENSIONS)].isna().sum() == raw.isin(["N/A", "ND"]).sum()
    assert df.loc["A_1_11_111", "n_nd"] == 1
    assert df.loc["C_11_110_1101", "n_nd"] == 5
    assert df.loc["U_99_990", "n_nd"] == 0
    # N/A and ND both load as NaN
    assert math.isnan(df.loc["A_1_11_111", "area_seabed_use"])  # N/A
    assert math.isnan(df.loc["A_1_11_111", "other_biotic_extraction"])  # ND
    assert df.loc["A_1_11_111", "disturbances"] == 3.0


def test_load_csv_with_workbook_and_kb_style_headers(tmp_path):
    cells = _fixture_cells()
    for name, headers in (("workbook", WORKBOOK_HEADERS), ("kb", KB_HEADERS)):
        out = cells.copy()
        out.columns = ["isic_code", *headers]
        path = tmp_path / f"{name}.csv"
        out.to_csv(path, index=False)
        pd.testing.assert_frame_equal(load_encore(path), load_encore(FIXTURE))


def test_all_header_aliases_resolve_to_one_dimension():
    for headers in (KB_HEADERS, WORKBOOK_HEADERS, [DIMENSION_LABELS[d] for d in DIMENSIONS], list(DIMENSIONS)):
        resolved = [encore._ALIASES[encore._norm(h)] for h in headers]
        assert resolved == list(DIMENSIONS)


@pytest.mark.parametrize(
    ("header", "dimension"),
    [
        ("Water Purfication", "water_purification"),
        ("AIR   FILITRATION", "air_filtration"),
        ("Noise Attention", "noise_attenuation"),
        ("Flood Mitgation Services", "flood_mitigation"),
        ("Disturbance (e.g noise,light", "disturbances"),
        ("emissions_of_ghg", "emissions_ghg"),
        ("Local micro and meso climate regulation", "local_climate_regulation"),
        ("water-supply", "water_supply"),
    ],
)
def test_header_aliases(header, dimension):
    assert encore._ALIASES[encore._norm(header)] == dimension


def test_csv_with_title_row_bom_blank_rows_and_extra_columns(tmp_path):
    cells = _fixture_cells()
    cells.insert(1, "ISIC Section", "x")
    cells["level"] = "Group"
    header = ",".join(["Economic activity", *[""] * (len(cells.columns) - 1)])
    body = cells.to_csv(index=False)
    path = tmp_path / "kb.csv"
    path.write_bytes(("﻿" + header + "\n" + body + ",,\n" + ",".join([""] * len(cells.columns)) + "\n").encode())
    df = load_encore(path)
    assert len(df) == 16
    assert (df["level"] == "Group").all()  # taken from the file's level column
    pd.testing.assert_frame_equal(df.drop(columns="level"), load_encore(FIXTURE).drop(columns="level"))


def test_csv_column_order_does_not_matter(tmp_path):
    cells = _fixture_cells()
    shuffled = cells[["isic_code", *reversed(DIMENSIONS)]]
    path = tmp_path / "shuffled.csv"
    shuffled.to_csv(path, index=False)
    pd.testing.assert_frame_equal(load_encore(path), load_encore(FIXTURE))


def test_letter_ratings_in_csv(tmp_path):
    cells = _fixture_cells().iloc[:1].copy()
    cells[list(DIMENSIONS)] = "N/A"
    cells["disturbances"] = "VH"
    cells["emissions_ghg"] = "l"
    cells["area_seabed_use"] = "ND"
    path = tmp_path / "letters.csv"
    cells.to_csv(path, index=False)
    row = load_encore(path).iloc[0]
    assert (row["disturbances"], row["emissions_ghg"]) == (5.0, 2.0)
    assert math.isnan(row["area_seabed_use"])
    assert row["n_nd"] == 1


def test_load_encore_errors(tmp_path):
    cells = _fixture_cells()

    missing = tmp_path / "missing.csv"
    cells.drop(columns=["pollination", "storm_mitigation"]).to_csv(missing, index=False)
    with pytest.raises(ValueError, match=r"missing ENCORE rating columns.*pollination.*storm_mitigation"):
        load_encore(missing)

    dup = tmp_path / "dup.csv"
    d = cells.copy()
    d["Water Purfication"] = d["water_purification"]
    d.to_csv(dup, index=False)
    with pytest.raises(ValueError, match="more than one column.*water_purification"):
        load_encore(dup)

    bad = tmp_path / "bad.csv"
    b = cells.copy()
    b.loc[2, "emissions_ghg"] = "9"
    b.to_csv(bad, index=False)
    with pytest.raises(ValueError, match="line 4.*whole number from 1 to 5"):
        load_encore(bad)

    badcode = tmp_path / "badcode.csv"
    c = cells.copy()
    c.loc[0, "isic_code"] = "not-a-code"
    c.to_csv(badcode, index=False)
    with pytest.raises(ValueError, match="line 2.*cannot read ISIC code"):
        load_encore(badcode)

    nocode = tmp_path / "nocode.csv"
    n = cells.copy()
    n.loc[1, "isic_code"] = ""
    n.to_csv(nocode, index=False)
    with pytest.raises(ValueError, match="line 3.*without an ISIC code"):
        load_encore(nocode)

    nohead = tmp_path / "nohead.csv"
    nohead.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no header row"):
        load_encore(nohead)

    other = tmp_path / "other.txt"
    other.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported file type"):
        load_encore(other)


# --------------------------------------------------------------------------------------
# load_encore: xlsx
# --------------------------------------------------------------------------------------


def _write_kb_workbook(path: Path, sheet_name: str = "All EAs & MRs", extra_sheets: tuple[str, ...] = ()) -> Path:
    from openpyxl import Workbook

    cells = _fixture_cells()
    wb = Workbook()
    notes = wb.active
    notes.title = "Preface"
    notes.append(["Notes on the knowledge base"])
    for name in extra_sheets:
        wb.create_sheet(name).append(["nothing to see here"])
    ws = wb.create_sheet(sheet_name)
    ws.append(["Economic activity", None, None, None, None, None, "Pressures"])
    ws.append(
        [
            "ISIC Unique code", "ISIC Section", "ISIC Division", "ISIC Group", "ISIC Class",
            "ISIC level used for analysis", *KB_HEADERS,
        ]
    )  # fmt: skip
    for _, row in cells.iterrows():
        level = "Class" if len(str(row["isic_code"]).split("_")) == 4 else "Group"
        ws.append(
            [row["isic_code"], "Section name", "Division name", "Group name", None, level]
            + [_cell(row[d]) for d in DIMENSIONS]
        )
    wb.save(path)
    return path


def test_xlsx_round_trip_matches_csv(tmp_path):
    path = _write_kb_workbook(tmp_path / "kb.xlsx")
    pd.testing.assert_frame_equal(load_encore(path), load_encore(FIXTURE))


def test_xlsx_named_sheet_and_ambiguity(tmp_path):
    path = _write_kb_workbook(tmp_path / "kb.xlsx", extra_sheets=("Other",))
    pd.testing.assert_frame_equal(load_encore(path, sheet="All EAs & MRs"), load_encore(FIXTURE))

    with pytest.raises(ValueError, match="no sheet named 'Nope'"):
        load_encore(path, sheet="Nope")
    with pytest.raises(ValueError, match="no header row"):
        load_encore(path, sheet="Other")

    # a second sheet with the same headers makes the choice ambiguous
    from openpyxl import load_workbook

    wb = load_workbook(path)
    copy = wb.copy_worksheet(wb["All EAs & MRs"])
    copy.title = "Copy"
    wb.save(path)
    with pytest.raises(ValueError, match="several sheets.*pass the sheet name"):
        load_encore(path)
    assert len(load_encore(path, sheet="Copy")) == 16


def test_xlsx_numeric_code_cells_and_text_ratings(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["ISIC code", *KB_HEADERS])
    ws.append([1050, *[" 3 "] * 38])  # numeric code, ratings stored as text
    ws.append([105.0, *["H"] * 38])
    path = tmp_path / "numbers.xlsx"
    wb.save(path)
    df = load_encore(path)
    assert df["isic_code"].tolist() == ["1050", "105"]
    assert df["division"].tolist() == ["10", "10"]
    assert df["group"].tolist() == ["105", "105"]
    assert df["level"].tolist() == ["Class", "Group"]
    assert (df.loc[0, list(DIMENSIONS)] == 3.0).all()
    assert (df.loc[1, list(DIMENSIONS)] == 4.0).all()


# --------------------------------------------------------------------------------------
# build_sector_scores
# --------------------------------------------------------------------------------------


def test_build_sector_scores_shape_and_dtypes():
    warnings: list[str] = []
    scores = build_sector_scores(load_encore(FIXTURE), warnings)
    assert scores.index.name == SECTOR_SCORES_INDEX == "sector"
    assert list(scores.index) == list(ICIO_SECTORS)
    assert list(scores.columns) == [*DIMENSIONS, "n_activities"]
    assert all(scores[c].dtype == np.int64 for c in scores.columns)
    values = scores[list(DIMENSIONS)].to_numpy()
    assert values.min() >= 0
    assert values.max() <= 5


def test_max_rule_over_activities_of_one_sector():
    activities = load_encore(FIXTURE)
    scores = build_sector_scores(activities, [])
    h50 = scores.loc["H50", list(DIMENSIONS)].to_numpy()
    assert (h50 == _scores(activities, "H50", ["H_50_501", "H_50_502"])).all()
    # the two activities disagree, so the max really picks across rows
    both = activities[activities["division"] == "50"][list(DIMENSIONS)].fillna(0).to_numpy()
    assert (both[0] != both[1]).any()
    # first five dimensions as stored in the original sector table
    assert h50[:5].tolist() == [5, 3, 4, 3, 5]
    # C21 comes from a synthetic activity: N/A, 2, 3, 4, ND -> 0, 2, 3, 4, 0
    assert scores.loc["C21", list(DIMENSIONS)].to_numpy()[:5].tolist() == [0, 2, 3, 4, 0]
    assert scores.loc["H50", "n_activities"] == 2


def test_na_nd_and_blank_count_as_zero():
    cells = _fixture_cells()
    scores = build_sector_scores(load_encore(FIXTURE), [])
    # K has a single activity whose area_freshwater_use is N/A
    assert cells.set_index("isic_code").loc["K_64_643", "area_freshwater_use"] == "N/A"
    assert scores.loc["K", "area_freshwater_use"] == 0
    # C21 has a single activity: every digit survives, every N/A or ND becomes 0
    raw = cells.set_index("isic_code").loc["C_21_219"]
    assert (raw == "ND").any() and (raw == "N/A").any()
    for d in DIMENSIONS:
        expected = int(raw[d]) if raw[d].isdigit() else 0
        assert scores.loc["C21", d] == expected


def test_one_unrated_activity_does_not_lower_a_sector():
    # one activity rates the dimension 4, the other has no rating: the sector keeps 4
    activities = load_encore(FIXTURE)
    scores = build_sector_scores(activities, [])
    c1718 = activities[activities["division"].isin(["17", "18"])]
    col = "disturbances"
    assert c1718[col].isna().sum() >= 1
    assert scores.loc["C17_18", col] == int(c1718[col].max())


def test_activities_in_merged_divisions_pool_into_one_sector():
    activities = load_encore(FIXTURE)
    scores = build_sector_scores(activities, [])
    assert scores.loc["C10T12", "n_activities"] == 2  # divisions 10 and 11
    assert scores.loc["C17_18", "n_activities"] == 3  # divisions 17 and 18
    expected = _scores(activities, "C10T12", ["C_10_101", "C_11_110_1101"])
    assert (scores.loc["C10T12", list(DIMENSIONS)].to_numpy() == expected).all()


def test_group_243_counts_towards_both_c24_sectors():
    activities = load_encore(FIXTURE)
    scores = build_sector_scores(activities, [])
    assert scores.loc["C24A", "n_activities"] == 2
    assert scores.loc["C24B", "n_activities"] == 2
    a = _scores(activities, "C24A", ["C_24_241", "C_24_243"])
    b = _scores(activities, "C24B", ["C_24_242", "C_24_243"])
    assert (scores.loc["C24A", list(DIMENSIONS)].to_numpy() == a).all()
    assert (scores.loc["C24B", list(DIMENSIONS)].to_numpy() == b).all()
    assert scores.loc["C301", "n_activities"] == 1
    assert scores.loc["C302T309", "n_activities"] == 1


def test_sectors_without_activity_score_zero_and_warn_once_each():
    warnings: list[str] = []
    scores = build_sector_scores(load_encore(FIXTURE), warnings)
    covered = {"A01", "C10T12", "C17_18", "C21", "C24A", "C24B", "C301", "C302T309", "H50", "K"}
    empty = [s for s in ICIO_SECTORS if s not in covered]
    assert len(empty) == 40
    assert (scores.loc[empty, list(DIMENSIONS)] == 0).all().all()
    assert (scores.loc[empty, "n_activities"] == 0).all()
    no_activity = [w for w in warnings if w.startswith("No ENCORE activity maps to ICIO sector")]
    assert len(no_activity) == 40
    for sector in empty:
        assert len([w for w in no_activity if f"sector {sector} " in w]) == 1
    for sector in covered:
        assert not [w for w in no_activity if f"sector {sector} " in w]


def test_activity_with_no_icio_sector_is_ignored_with_one_warning():
    warnings: list[str] = []
    scores = build_sector_scores(load_encore(FIXTURE), warnings)
    ignored = [w for w in warnings if "no ICIO sector" in w]
    assert len(ignored) == 1
    assert "U_99_990" in ignored[0]
    # nothing leaked into any sector: T has no activity
    assert scores.loc["T", "n_activities"] == 0


def test_full_coverage_gives_no_warnings():
    # one activity per ICIO sector through a plain division code
    from vcmap.concordance import DIVISION_TO_SECTOR

    rows = []
    seen = set()
    for division, (sector,) in DIVISION_TO_SECTOR.items():
        if sector not in seen:
            seen.add(sector)
            rows.append(division)
    rows += ["2410", "2420", "3010", "3020"]
    df = pd.DataFrame({"isic_code": rows})
    for d in DIMENSIONS:
        df[d] = 2.0
    warnings: list[str] = []
    scores = build_sector_scores(df, warnings)
    assert warnings == []
    assert (scores["n_activities"] >= 1).all()
    assert (scores[list(DIMENSIONS)] == 2).all().all()


def test_build_sector_scores_validates_input():
    with pytest.raises(ValueError, match="missing columns"):
        build_sector_scores(pd.DataFrame({"isic_code": ["C_10_105"]}), [])
    df = pd.DataFrame({"isic_code": ["C_10_105"], **{d: [3.0] for d in DIMENSIONS}})
    df.loc[0, "disturbances"] = 7.0
    with pytest.raises(ValueError, match="between 0 and 5"):
        build_sector_scores(df, [])
    df.loc[0, "disturbances"] = 2.5
    with pytest.raises(ValueError, match="whole numbers"):
        build_sector_scores(df, [])


# --------------------------------------------------------------------------------------
# load_sector_scores / write_sector_scores
# --------------------------------------------------------------------------------------


def test_write_and_load_sector_scores_round_trip(tmp_path):
    scores = build_sector_scores(load_encore(FIXTURE), [])
    path = write_sector_scores(scores, tmp_path / "nested" / "scores.csv", version="October 2024 version")
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    header = [ln for ln in lines if ln.startswith("#")]
    assert lines[: len(header)] == header  # comments come first
    joined = "\n".join(header)
    assert "CC BY-SA 4.0" in joined
    assert "10.34892/dz3x-y059" in joined
    assert "ENCORE Partners (Global Canopy, UNEP FI and UNEP-WCMC)" in joined
    assert "October 2024 version" in joined
    assert "knowledge base" not in joined
    assert "Changes:" in joined

    loaded = load_sector_scores(path)
    pd.testing.assert_frame_equal(loaded, scores)


def test_load_sector_scores_skips_comment_lines_anywhere(tmp_path):
    scores = make_scores_df({"A01": {"emissions_ghg": 3}, "G": [1] * 38})
    body = scores.to_csv(lineterminator="\n").splitlines()
    path = tmp_path / "scores.csv"
    path.write_text(
        "\n".join(["# first", body[0], "  # indented comment", *body[1:], "# last"]) + "\n", encoding="utf-8"
    )
    loaded = load_sector_scores(path)
    assert list(loaded.index) == ["A01", "G"]
    assert loaded.loc["A01", "emissions_ghg"] == 3
    assert loaded.loc["G", "disturbances"] == 1
    assert loaded.index.name == "sector"
    assert list(loaded.columns) == [*DIMENSIONS, "n_activities"]


def test_load_sector_scores_without_n_activities_column(tmp_path):
    scores = make_scores_df({"A01": [2] * 38}).drop(columns="n_activities")
    path = tmp_path / "scores.csv"
    scores.to_csv(path)
    loaded = load_sector_scores(path)
    assert loaded["n_activities"].tolist() == [0]
    assert loaded["n_activities"].dtype == np.int64
    assert (loaded.loc["A01", list(DIMENSIONS)] == 2).all()


def test_sector_code_n_is_not_read_as_missing(tmp_path):
    scores = make_scores_df({"N": [1] * 38, "T": [1] * 38})
    path = tmp_path / "scores.csv"
    scores.to_csv(path)
    assert list(load_sector_scores(path).index) == ["N", "T"]


def test_load_sector_scores_rejects_bad_tables(tmp_path):
    good = make_scores_df({"A01": [1] * 38, "G": [2] * 38})

    no_sector = tmp_path / "a.csv"
    good.reset_index().rename(columns={"sector": "code"}).to_csv(no_sector, index=False)
    with pytest.raises(ValueError, match="no 'sector' column"):
        load_sector_scores(no_sector)

    missing = tmp_path / "b.csv"
    good.drop(columns=["pollination"]).to_csv(missing)
    with pytest.raises(ValueError, match="missing dimension columns.*pollination"):
        load_sector_scores(missing)

    dup = tmp_path / "c.csv"
    pd.concat([good, good]).to_csv(dup)
    with pytest.raises(ValueError, match="duplicate sectors.*A01"):
        load_sector_scores(dup)

    for name, value in (("high", 6), ("negative", -1), ("fraction", 2.5), ("text", "many")):
        bad = good.astype(object).copy()
        bad.loc["G", "emissions_ghg"] = value
        path = tmp_path / f"{name}.csv"
        bad.to_csv(path)
        with pytest.raises(ValueError, match="scores must be"):
            load_sector_scores(path)

    missing_value = tmp_path / "d.csv"
    blank = good.astype(object).copy()
    blank.loc["G", "emissions_ghg"] = None
    blank.to_csv(missing_value)
    with pytest.raises(ValueError, match="scores must be"):
        load_sector_scores(missing_value)


def test_load_sector_scores_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_sector_scores(tmp_path / "nope.csv")


def test_load_sector_scores_without_bundled_table_explains_the_options(tmp_path, monkeypatch):
    monkeypatch.setattr(encore, "_bundled_scores", lambda: tmp_path / "sector_scores.csv")
    with pytest.raises(FileNotFoundError) as info:
        load_sector_scores(None)
    message = str(info.value)
    assert "--sector-scores" in message
    assert "--encore" in message


def test_load_sector_scores_reads_the_bundled_table(tmp_path, monkeypatch):
    scores = build_sector_scores(load_encore(FIXTURE), [])
    path = write_sector_scores(scores, tmp_path / "sector_scores.csv")
    monkeypatch.setattr(encore, "_bundled_scores", lambda: path)
    pd.testing.assert_frame_equal(load_sector_scores(), scores)


def test_bundled_table_location_is_the_package_data_folder():
    resource = encore._bundled_scores()
    assert str(resource).replace("\\", "/").endswith("vcmap/data/sector_scores.csv")


# --------------------------------------------------------------------------------------
# scripts/build_sector_scores.py
# --------------------------------------------------------------------------------------


def _load_script():
    path = Path(__file__).resolve().parent.parent / "scripts" / "build_sector_scores.py"
    spec = importlib.util.spec_from_file_location("build_sector_scores_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_script_writes_a_loadable_table(tmp_path, capsys):
    script = _load_script()
    out = tmp_path / "out" / "sector_scores.csv"
    code = script.main(["--encore", str(FIXTURE), "--out", str(out), "--version", "test version"])
    assert code == 0
    captured = capsys.readouterr()
    assert "16 activities -> 50 sectors" in captured.out
    assert "warning: 1 ENCORE activities have no ICIO sector" in captured.err
    assert out.read_text(encoding="utf-8").startswith("# ")
    pd.testing.assert_frame_equal(load_sector_scores(out), build_sector_scores(load_encore(FIXTURE), []))


def test_build_script_reads_a_workbook_sheet(tmp_path, capsys):
    workbook = _write_kb_workbook(tmp_path / "kb.xlsx")
    out = tmp_path / "scores.csv"
    assert _load_script().main(["--encore", str(workbook), "--sheet", "All EAs & MRs", "--out", str(out)]) == 0
    pd.testing.assert_frame_equal(load_sector_scores(out), build_sector_scores(load_encore(FIXTURE), []))
    text = out.read_text(encoding="utf-8")
    assert "kb.xlsx" not in text  # the input file name is not written
    assert str(tmp_path) not in text
