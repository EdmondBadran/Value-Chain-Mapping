import pandas as pd
import pytest

from vcmap.cli import main, read_companies


def test_demo_needs_nothing(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path)]) == 0
    assert "Maison Exemple" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_trace_prints_the_chain(tables, tmp_path, capsys):
    assert main(["trace", "aaa", "20", "--tables", str(tables), "--out", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    assert "Tier 1: $0.56 of inputs per $1.00 sold, 67% made abroad" in printed
    assert (tmp_path / "value_chains.xlsx").is_file()


@pytest.mark.parametrize(
    ("arguments", "words"),
    [
        (["trace", "XXX", "20"], "'XXX' is not in the 2022 table"),
        (["trace", "AAA", "24"], "add a digit"),
        (["trace", "CHN", "64"], "none of the companies has a chain"),
        (["trace", "AAA", "20", "--year", "2015"], "no table for 2015"),
        (["map", "missing.csv"], "missing.csv"),
        (["map", "typo.csv"], "Shop: economy 'UK'"),
    ],
)
def test_mistakes_give_one_line_and_code_2(tables, tmp_path, capsys, arguments, words, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "typo.csv").write_text("name,activity,country\nFarm,01,AAA\nShop,47,UK\n")
    assert main([*arguments, "--tables", str(tables), "--out", str(tmp_path / "out")]) == 2
    message = capsys.readouterr().err.strip().splitlines()[-1]
    assert message.startswith("vcmap: ") and words in message


def test_ratings(tmp_path):
    from conftest import FIXTURES

    out = tmp_path / "scores.csv"
    assert main(["ratings", str(FIXTURES / "encore_subset.csv"), "--out", str(out)]) == 0
    assert "CC BY-SA 4.0" in out.read_text(encoding="utf-8")


def test_a_broken_workbook_is_one_line(tmp_path, capsys):
    path = tmp_path / "broken.xlsx"
    path.write_bytes(b"not a workbook")
    assert main(["ratings", str(path)]) == 2
    assert capsys.readouterr().err == "vcmap: broken.xlsx is not a readable Excel workbook\n"


@pytest.mark.parametrize(("option", "rows"), [(["--top", "1"], 6), (["--cover", "0.66"], None), ([], None)])
def test_tiers_and_selection_reach_the_workbook(tables, tmp_path, option, rows):
    out = tmp_path / "out"
    assert main(["trace", "AAA", "20", "--tables", str(tables), "--tiers", "6", "--out", str(out), *option]) == 0
    kept = pd.read_excel(out / "value_chains.xlsx", sheet_name="Suppliers by sector")
    assert kept["tier"].unique().tolist() == [1, 2, 3, 4, 5, 6]
    if rows:
        assert len(kept) == rows
    elif option:
        shares = kept.groupby("tier")["share"]
        assert (shares.sum() >= 0.66).all()
        assert (shares.sum() - shares.last() < 0.66).all()  # and no sector more than needed


def test_company_list(tmp_path):
    path = tmp_path / "c.csv"
    path.write_text('Name, Activity ,country\n"Farm, Ltd",0111,nld,\n', encoding="utf-8-sig")
    assert read_companies(path) == [("Farm, Ltd", "NLD", "A01")]
    for text, words in [
        ("name,country\nA,FRA\n", "missing column activity"),
        ("name,activity,country\n", "no companies"),
        ("name,activity,country\nA,1050,FRA\nB,9999,FRA\n", "line 3"),
        ("name,activity,country\nA,1050,\n", "cannot be empty"),
        ("name,activity,country\n\nAcme, Inc,1050,FRA\n", "line 3: 4 values for 3 columns"),
    ]:
        path.write_text(text)
        with pytest.raises(ValueError, match=words):
            read_companies(path)
