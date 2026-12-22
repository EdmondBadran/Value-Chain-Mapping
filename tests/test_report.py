import json
import re

import pytest
from openpyxl import load_workbook

from vcmap.cli import main

LIST = "name,activity,country\n=1+1</script><b>,20,AAA\nTra\x0bder,46,CHN\nBank,64,CHN\n"


@pytest.fixture()
def output(tables, tmp_path, capsys):
    companies = tmp_path / "companies.csv"
    companies.write_text(LIST)
    assert main(["map", str(companies), "--tables", str(tables), "--out", str(tmp_path / "out")]) == 0
    return tmp_path / "out", capsys.readouterr()


def test_page_is_one_file_that_loads_nothing(output):
    page = (output[0] / "report.html").read_text(encoding="utf-8")
    assert not re.search(r"<(?:link|img|iframe)|src=|@import|url\(|fetch\(", page)
    data = json.loads(re.search(r'type="application/json">(.*?)</script>', page, re.S)[1])
    assert [c["name"] for c in data["companies"]] == ["=1+1</script><b>", "Tra\x0bder"]
    assert "Bank is left out" in data["notes"][0]
    assert page.count("</script>") == 3  # the hostile name did not close one


def test_a_company_without_a_chain_is_reported(output):
    assert "Bank is left out" in output[1].err


def test_workbook(output):
    book = load_workbook(output[0] / "value_chains.xlsx")
    assert book.sheetnames[:3] == ["About", "Summary", "Suppliers by sector"]
    assert "Potential materiality at sector level" in " ".join(str(c.value) for c in book["About"]["A"])
    names = {c.value for sheet in book.worksheets[1:6] for c in sheet["A"][1:]}
    assert names == {"'=1+1</script><b>", "Trader"}
    assert all(c.data_type != "f" for sheet in book for row in sheet for c in row)
    summary = dict(zip(*[[c.value for c in row] for row in book["Summary"].iter_rows(max_row=2)], strict=True))
    assert summary["tier 1 inputs per $1"] == 9 / 16
    assert summary["tier 1 made abroad"] == pytest.approx(6 / 9)
    links = [row for row in book["Who sells to whom"].iter_rows(min_row=2, values_only=True) if row[0] != "Trader"]
    first = sum(row[5] for row in links if row[1] == 1)
    assert first == pytest.approx(1)  # all three supplier sectors are kept, so the links cover the tier
