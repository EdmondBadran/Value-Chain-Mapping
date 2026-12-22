import pytest

from conftest import TINY
from vcmap.table import find_table, read_table


def test_recipe_is_purchases_divided_by_output(table):
    food = table.labels.index("AAA_C20")
    bought = {label: value for label, value in zip(table.labels, table.recipe[:, food], strict=True) if value}
    assert bought == {"AAA_A01": 2 / 16, "AAA_K": 1 / 16, "BBB_C20": 4 / 16, "CN1_C20": 2 / 16}


def test_an_industry_without_output_has_an_empty_recipe(table):
    assert table.recipe[:, table.labels.index("CN1_K")].sum() == 0


def test_the_halves_of_china_count_as_one_economy(table):
    assert table.economies == ["AAA", "BBB", "CHN"]


def test_reordered_columns_are_refused(tmp_path):
    text = TINY.read_text().replace("V1,AAA_A01,AAA_C20", "V1,AAA_C20,AAA_A01")
    path = tmp_path / "2022.csv"
    path.write_text(text)
    with pytest.raises(ValueError, match="same order"):
        read_table(path, 2022)


@pytest.mark.parametrize("text", ["", "a,b\n1,2\n", "V1,AAA_A01\nAAA_A01,1\n"])
def test_other_files_are_refused(tmp_path, text):
    path = tmp_path / "2022.csv"
    path.write_text(text)
    with pytest.raises(ValueError, match="not an ICIO table"):
        read_table(path, 2022)


def test_find_table(tmp_path):
    with pytest.raises(FileNotFoundError, match="oe.cd/icio"):
        find_table(tmp_path, 2022)
    (tmp_path / "ICIO2022_2021.csv").touch()  # the 2022 edition of the 2021 table
    (tmp_path / "ICIO2025_2022.csv").touch()
    assert find_table(tmp_path, 2022).name == "ICIO2025_2022.csv"
    (tmp_path / "copy_2022.csv").touch()
    with pytest.raises(FileNotFoundError, match="several"):
        find_table(tmp_path, 2022)
    (tmp_path / "2022.csv").touch()
    assert find_table(tmp_path, 2022).name == "2022.csv"
