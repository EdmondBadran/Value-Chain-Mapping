import pytest

from conftest import FIXTURES
from vcmap.ratings import build_scores, load_scores, rating, write_scores
from vcmap.reference import DIMENSIONS, SECTORS, sectors_of

SUBSET = FIXTURES / "encore_subset.csv"

def test_rating():
    assert [rating(v) for v in (3, 3.0, "4", "VH", " very low ", "N/A", "ND", "", None)] == [3, 3, 4, 5, 1, 0, 0, 0, 0]
    for bad in (6, 0, 2.5, "often", -1):
        with pytest.raises(ValueError):
            rating(bad)


def test_bundled_scores_are_complete():
    table = load_scores()
    assert table.shape == (len(SECTORS), len(DIMENSIONS))
    assert set(table.to_numpy().ravel()) == {0, 1, 2, 3, 4, 5}


def test_bundled_scores_cover_the_real_encore_rows():
    table = load_scores()
    for line in SUBSET.read_text(encoding="utf-8").splitlines()[1:]:
        code, *cells = line.split(",")
        if code in ("C_17_179", "C_21_219", "U_99_990"):  # made-up rows, and one without a sector
            continue
        for sector in sectors_of(code):
            assert (table.loc[sector].to_numpy() >= [rating(c) for c in cells]).all(), (code, sector)


def test_a_sector_takes_its_highest_rating(tmp_path):
    table, unplaced = build_scores(SUBSET)
    assert unplaced == ["U_99_990"]
    rows = {line.split(",")[0]: line.split(",")[1:] for line in SUBSET.read_text(encoding="utf-8").splitlines()}
    expected = [max(rating(a), rating(b)) for a, b in zip(rows["H_50_501"], rows["H_50_502"], strict=True)]
    assert table.loc["H50"].tolist() == expected
    # casting counts for both metal sectors
    assert (table.loc[["C24A", "C24B"]].to_numpy() >= [rating(v) for v in rows["C_24_243"]]).all()

    write_scores(table, tmp_path / "scores.csv")
    assert load_scores(tmp_path / "scores.csv").equals(table)


def test_official_column_titles_and_title_rows_are_understood(tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["ENCORE export"])
    sheet = book.create_sheet("Ratings")
    sheet.append(["Some title"])
    sheet.append(["ISIC Unique code", *DIMENSIONS.values()])
    sheet.append(["A_1_011", *["H"] * 38])
    book.save(tmp_path / "encore.xlsx")
    table, _ = build_scores(tmp_path / "encore.xlsx")
    assert set(table.loc["A01"]) == {4}


def test_incomplete_files_are_refused(tmp_path):
    path = tmp_path / "ratings.csv"
    path.write_text("isic_code,disturbances\n10,3\n")
    with pytest.raises(ValueError, match="38 ENCORE columns"):
        build_scores(path)
    path.write_text("sector,disturbances\nA01,3\n")
    with pytest.raises(ValueError, match="missing"):
        load_scores(path)
    good = SUBSET.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([good[0], "10," + ",".join(["9"] * 38)]))
    with pytest.raises(ValueError, match="line 2: '9' is not an ENCORE rating"):
        build_scores(path)
