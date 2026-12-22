from pathlib import Path

import pytest

from vcmap.chain import Tracer
from vcmap.table import Table, read_table

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
TINY = FIXTURES / "icio_tiny.csv"


@pytest.fixture(scope="session")
def table() -> Table:
    return read_table(TINY, 2022)


@pytest.fixture(scope="session")
def tracer(table) -> Tracer:
    return Tracer(table)


@pytest.fixture()
def tables(tmp_path) -> Path:
    """A folder with the tiny table in it, as a user would have it."""
    folder = tmp_path / "icio"
    folder.mkdir()
    (folder / "ICIO2025_2022.csv").write_bytes(TINY.read_bytes())
    return folder
