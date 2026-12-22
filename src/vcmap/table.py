"""Read an OECD ICIO table and turn it into purchasing recipes."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from vcmap.reference import SECTORS, SPLIT_ECONOMIES


@dataclass(frozen=True)
class Table:
    """Industry i sells to industry j. `recipe[i, j]` is what j buys from i per unit of j's output."""

    year: int
    labels: list[str]  # "FRA_C10T12"; rows and columns share this order
    recipe: np.ndarray  # (n, n)
    output: np.ndarray  # (n,)
    economies: list[str]  # China and Mexico joined up
    sectors: list[str]
    economy_at: np.ndarray  # (n,) position in `economies`
    sector_at: np.ndarray  # (n,) position in `sectors`


def make_table(labels: list[str], flows: np.ndarray, output: np.ndarray, year: int) -> Table:
    parts = [label.partition("_") for label in labels]
    bad = [label for label, (area, _, sector) in zip(labels, parts, strict=True) if not area or sector not in SECTORS]
    if bad:
        raise ValueError(f"unexpected industry label {bad[0]!r}; expected ECONOMY_SECTOR as in FRA_C10T12")
    area = [SPLIT_ECONOMIES.get(a, a) for a, _, _ in parts]
    economies = list(dict.fromkeys(area))
    sectors = list(SECTORS)
    sells = np.isfinite(output) & (output > 0)
    recipe = np.nan_to_num(flows) * np.divide(1.0, output, out=np.zeros_like(output), where=sells)
    return Table(
        year=year,
        labels=labels,
        recipe=recipe,
        output=np.where(sells, output, 0.0),
        economies=economies,
        sectors=sectors,
        economy_at=np.array([economies.index(a) for a in area]),
        sector_at=np.array([sectors.index(s) for _, _, s in parts]),
    )


def read_table(path: Path, year: int) -> Table:
    """Parse one yearly CSV: industries as rows and columns, then an `OUT` row with total output."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        header = next(csv.reader(fh), [])
        rows = [line.split(",", 1)[0].strip().strip('"') for line in fh if line.strip()]
    n = next((i for i, label in enumerate(rows) if label in ("TLS", "VA", "OUT")), 0)
    if n == 0 or "OUT" not in rows:
        raise ValueError(f"{path.name} is not an ICIO table: it needs industry rows followed by TLS, VA and OUT")
    labels = rows[:n]
    if header[1 : n + 1] != labels or len(set(labels)) != n:
        raise ValueError(f"{path.name}: the industry columns must repeat the industry rows, in the same order")
    values = pd.read_csv(path, usecols=range(1, n + 1), dtype=np.float64, encoding="utf-8-sig").to_numpy()
    if len(values) != len(rows):
        raise ValueError(f"{path.name}: some rows could not be read")
    return make_table(labels, values[:n], np.nan_to_num(values[rows.index("OUT")]), year)


def find_table(folder: Path, year: int) -> Path:
    """`2022.csv`, or a CSV whose last four-digit number is the year (`ICIO2025_2022.csv`)."""
    if not folder.is_dir():
        raise FileNotFoundError(f"table folder not found: {folder}")
    exact = folder / f"{year}.csv"
    if exact.is_file():
        return exact
    found = [p for p in sorted(folder.glob("*.csv")) if re.findall(r"\d{4}", p.stem)[-1:] == [str(year)]]
    if len(found) == 1:
        return found[0]
    problem = f"several tables for {year}: {', '.join(p.name for p in found)}" if found else f"no table for {year}"
    raise FileNotFoundError(f"{problem} in {folder}. Download the ICIO tables (CSV) from http://oe.cd/icio")
