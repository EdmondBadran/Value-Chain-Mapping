"""ENCORE ratings: the bundled sector table, and the rule that builds one from an ENCORE export."""

from __future__ import annotations

import csv
import math
import re
from importlib.resources import files
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
import pandas as pd

from vcmap.reference import DIMENSIONS, SECTORS, sectors_of

_LETTERS = {"VH": 5, "H": 4, "M": 3, "L": 2, "VL": 1}
_WORDS = {"VERY HIGH": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "VERY LOW": 1}
_UNRATED = {"", "N/A", "NA", "ND", "#N/A", "NAN", "NONE"}

# Column titles in ENCORE exports that differ from the official dimension names.
_OTHER_TITLES = {
    "disturbance": "disturbances",
    "disturbances": "disturbances",
    "disturbance e g noise light": "disturbances",
    "other biotic resource extraction e g fish timber": "other_biotic_extraction",
    "other biotic resoure extraction": "other_biotic_extraction",
    "generations and release of solid waste": "solid_waste",
    "introduction to invasive species": "invasive_species",
    "other provisioning services animal based energy": "other_provisioning",
    "water purfication": "water_purification",
    "other regulating and maintenance service dilution by atmosphere and ecosystems": "dilution_atmosphere_ecosystems",
    "air filitration": "air_filtration",
    "flood mitgation services": "flood_mitigation",
    "flood mitigation": "flood_mitigation",
    "nursery populaiton and habitat maintenance": "nursery_habitat_maintenance",
    "noise attention": "noise_attenuation",
    "other regulating and maintenance service mediation of sensory impacts other than noise": (
        "mediation_sensory_impacts"
    ),
    "mediation of sensory impact": "mediation_sensory_impacts",
    "recreation services": "recreation_services",
    "visual amenity": "visual_amenity",
    "education research": "education_research",
}
_CODE_TITLES = {"isic code", "isic unique code", "activity code", "code"}


def _plain(title: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(title).lower()).strip()


_TITLES = {
    **{_plain(key): key for key in DIMENSIONS},
    **{_plain(label): key for key, label in DIMENSIONS.items()},
    **_OTHER_TITLES,
}


def rating(cell: object) -> int:
    """1 to 5, or VH/H/M/L/VL. Unrated cells (N/A, ND, blank) count as 0."""
    text = "" if cell is None else str(cell).strip().upper()
    if text in _UNRATED:
        return 0
    if text in _LETTERS or text in _WORDS:
        return _LETTERS.get(text) or _WORDS[text]
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if number not in (1, 2, 3, 4, 5):
        raise ValueError(f"{cell!r} is not an ENCORE rating (1 to 5, VH to VL, N/A or ND)")
    return int(number)


def _sheets(path: Path) -> dict[str, list[list[object]]]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as fh:
            return {path.name: list(csv.reader(fh))}
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        try:
            book = load_workbook(path, read_only=True, data_only=True)
        except (BadZipFile, KeyError):
            raise ValueError(f"{path.name} is not a readable Excel workbook") from None
        try:
            return {ws.title: [list(row) for row in ws.iter_rows(values_only=True)] for ws in book}
        finally:
            book.close()
    raise ValueError(f"{path.name}: use a .csv or .xlsx file")


def _header(rows: list[list[object]]) -> tuple[int, int, dict[str, int]] | None:
    """(row, column of the ISIC code, column of each dimension) if a complete header is near the top."""
    for number, row in enumerate(rows[:25]):
        titles = [_plain(cell) if cell is not None else "" for cell in row]
        code = next((i for i, title in enumerate(titles) if title in _CODE_TITLES), None)
        columns: dict[str, int] = {}
        for i, title in enumerate(titles):
            if title in _TITLES:
                if _TITLES[title] in columns:
                    raise ValueError(f"two columns hold {DIMENSIONS[_TITLES[title]]!r}")
                columns[_TITLES[title]] = i
        if code is not None and len(columns) == len(DIMENSIONS):
            return number, code, columns
    return None


def build_scores(path: Path, sheet: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Score each ICIO sector with the highest rating among the ENCORE activities that belong to it.

    Returns the table and the activity codes that belong to no ICIO sector.
    """
    sheets = _sheets(path)
    if sheet is not None:
        if sheet not in sheets:
            raise ValueError(f"{path.name} has no sheet {sheet!r}; it has {', '.join(sheets)}")
        sheets = {sheet: sheets[sheet]}
    usable = {name: (rows, head) for name, rows in sheets.items() if (head := _header(rows))}
    if len(usable) != 1:
        found = f"sheets {', '.join(usable)} all qualify; name one" if usable else "none found"
        raise ValueError(f"{path.name}: need one sheet with an ISIC code column and all 38 ENCORE columns ({found})")
    [(rows, (top, code_at, columns))] = usable.values()

    table = pd.DataFrame(0, index=pd.Index(SECTORS, name="sector"), columns=list(DIMENSIONS))
    unplaced: list[str] = []
    for line, row in enumerate(rows[top + 1 :], start=top + 2):
        code = "" if code_at >= len(row) or row[code_at] is None else str(row[code_at]).strip()
        if not code:
            continue
        try:
            values = [rating(row[i] if i < len(row) else None) for i in columns.values()]
        except ValueError as exc:
            raise ValueError(f"{path.name}, line {line}: {exc}") from None
        try:
            sectors = sectors_of(code)
        except ValueError:
            unplaced.append(code)
            continue
        for sector in sectors:
            table.loc[sector, list(columns)] = np.maximum(table.loc[sector, list(columns)], values)
    return table, unplaced


def write_scores(table: pd.DataFrame, path: Path) -> None:
    note = (
        "# Highest ENCORE rating per OECD ICIO sector; 0 means unrated (N/A or ND).\n"
        "# Adapted from ENCORE (https://encorenature.org, https://doi.org/10.34892/dz3x-y059), CC BY-SA 4.0.\n"
    )
    path.write_text(note + table.to_csv(lineterminator="\n"), encoding="utf-8", newline="")


def load_scores(path: Path | None = None) -> pd.DataFrame:
    """Sector scores: rows in SECTORS order, one column per dimension. The bundled table by default."""
    source = files("vcmap") / "data" / "sector_scores.csv" if path is None else path
    with source.open(encoding="utf-8-sig") as fh:
        table = pd.read_csv(fh, comment="#", index_col="sector")
    missing = [d for d in DIMENSIONS if d not in table] + [s for s in SECTORS if s not in table.index]
    if missing:
        raise ValueError(f"{source.name}: missing {', '.join(missing[:5])}")
    table = table.loc[list(SECTORS), list(DIMENSIONS)]
    if len(table) != len(SECTORS) or not table.isin(range(6)).all(axis=None):
        raise ValueError(f"{source.name}: needs one row per sector, with whole scores from 0 to 5")
    return table.astype(int)
