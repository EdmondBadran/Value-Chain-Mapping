"""ENCORE ratings: parsing, loading and the ISIC-activity -> ICIO-sector crosswalk."""

from __future__ import annotations

import io
import math
import re
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from vcmap.concordance import parse_isic
from vcmap.crosswalk import sector_scores_from_activities
from vcmap.schemas import DIMENSION_LABELS, DIMENSIONS, ENCORE_ACTIVITIES, SECTOR_SCORES_INDEX

# --------------------------------------------------------------------------------------
# Ratings
# --------------------------------------------------------------------------------------

_NO_RATING = {"", "N/A", "NA", "ND", "#N/A", "NAN", "NONE"}
_LETTER_RATING = {
    "VH": 5,
    "H": 4,
    "M": 3,
    "L": 2,
    "VL": 1,
    "VERY HIGH": 5,
    "HIGH": 4,
    "MEDIUM": 3,
    "LOW": 2,
    "VERY LOW": 1,
}


def _whole_rating(number: float, original: object) -> float:
    if not math.isfinite(number) or number != int(number) or not 1 <= number <= 5:
        raise ValueError(f"ENCORE rating must be a whole number from 1 to 5, got {original!r}")
    return float(number)


def parse_rating(v: object) -> float:
    """1..5 or VH/H/M/L/VL -> float; N/A, ND, #N/A and blank -> nan."""
    if v is None or v is pd.NA:
        return math.nan
    if isinstance(v, bool):
        raise ValueError(f"ENCORE rating must be a whole number from 1 to 5, got {v!r}")
    if isinstance(v, (int, float, np.integer, np.floating)):
        number = float(v)
        if math.isnan(number):
            return math.nan
        return _whole_rating(number, v)
    if isinstance(v, str):
        text = v.strip().upper()
        if text in _NO_RATING:
            return math.nan
        if text in _LETTER_RATING:
            return float(_LETTER_RATING[text])
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"cannot read ENCORE rating {v!r}") from None
        return _whole_rating(number, v)
    raise ValueError(f"cannot read ENCORE rating {v!r}")


def _is_nd(v: object) -> bool:
    return isinstance(v, str) and v.strip().upper() == "ND"


def _is_blank(v: object) -> bool:
    if v is None or v is pd.NA:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and not v.strip()


# --------------------------------------------------------------------------------------
# Header matching
# --------------------------------------------------------------------------------------


def _norm(header: object) -> str:
    """Lower case, punctuation and spacing removed: 'Noise attenuation ' -> 'noise attenuation'."""
    return re.sub(r"[^a-z0-9]+", " ", str(header).lower()).strip()


# Headers seen in the ENCORE knowledge-base export and in the original workbook (including its
# spelling mistakes), in addition to the official label and the snake_case key of each dimension.
_EXTRA_ALIASES: dict[str, tuple[str, ...]] = {
    "disturbances": ("Disturbance (e.g noise,light", "Disturbances", "Disturbance"),
    "other_biotic_extraction": (
        "Other biotic resource extraction (e.g. fish, timber)",
        "Other Biotic Resoure Extraction",
    ),
    "solid_waste": ("Generations and release of solid waste",),
    "invasive_species": ("Introduction to Invasive Species",),
    "other_provisioning": ("Other provisioning services - Animal-based energy",),
    "water_purification": ("Water Purfication",),
    "dilution_atmosphere_ecosystems": (
        "Other regulating and maintenance service - Dilution by atmosphere and ecosystems",
    ),
    "air_filtration": ("Air Filitration",),
    "flood_mitigation": ("Flood Mitgation Services", "Flood mitigation"),
    "nursery_habitat_maintenance": ("Nursery populaiton and habitat maintenance",),
    "noise_attenuation": ("Noise Attention",),
    "mediation_sensory_impacts": (
        "Other regulating and maintenance service - Mediation of sensory impacts (other than noise)",
        "Mediation of Sensory Impact",
        "Mediation of sensory impacts",
    ),
    "recreation_services": ("Recreation services",),
    "visual_amenity": ("Visual amenity",),
    "education_research": ("Education, research",),
}

_CODE_HEADERS = {_norm(h) for h in ("isic_code", "ISIC Unique code", "ISIC code", "Activity code", "Code")}
_LEVEL_HEADERS = {_norm(h) for h in ("level", "ISIC level", "ISIC level used for analysis")}


def _build_aliases() -> dict[str, str]:
    aliases: dict[str, str] = {}

    def add(header: str, dimension: str) -> None:
        key = _norm(header)
        if aliases.setdefault(key, dimension) != dimension:
            raise AssertionError(f"header alias {header!r} is ambiguous")  # pragma: no cover

    for dimension in DIMENSIONS:
        add(dimension, dimension)
        add(DIMENSION_LABELS[dimension], dimension)
        for extra in _EXTRA_ALIASES.get(dimension, ()):
            add(extra, dimension)
    return aliases


_ALIASES = _build_aliases()
_HEADER_SEARCH_ROWS = 25


class _Header:
    def __init__(self, row: int, code: int, level: int | None, dims: dict[str, int], duplicates: list[str]) -> None:
        self.row = row
        self.code = code
        self.level = level
        self.dims = dims
        self.duplicates = duplicates

    @property
    def missing(self) -> list[str]:
        return [d for d in DIMENSIONS if d not in self.dims]


def _locate_header(rows: Sequence[Sequence[object]]) -> _Header | None:
    """The row (among the first few) that holds the ISIC code column and the most rating columns."""
    best: _Header | None = None
    for r, row in enumerate(rows[:_HEADER_SEARCH_ROWS]):
        code: int | None = None
        level: int | None = None
        dims: dict[str, int] = {}
        duplicates: list[str] = []
        for c, cell in enumerate(row):
            if _is_blank(cell):
                continue
            key = _norm(cell)
            if key in _CODE_HEADERS and code is None:
                code = c
            elif key in _LEVEL_HEADERS and level is None:
                level = c
            elif key in _ALIASES:
                dim = _ALIASES[key]
                if dim in dims:
                    duplicates.append(dim)
                else:
                    dims[dim] = c
        if code is None or not dims:
            continue
        if best is None or len(dims) > len(best.dims):
            best = _Header(r, code, level, dims, duplicates)
    return best


def _check_header(header: _Header | None, source: str) -> _Header:
    if header is None:
        raise ValueError(f"{source}: no header row with an ISIC code column and ENCORE rating columns")
    if header.duplicates:
        raise ValueError(f"{source}: more than one column matches {sorted(set(header.duplicates))}")
    if header.missing:
        raise ValueError(f"{source}: missing ENCORE rating columns {header.missing}")
    return header


# --------------------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------------------


def _cell(row: Sequence[object], col: int | None) -> object:
    return row[col] if col is not None and col < len(row) else None


def _code_text(cell: object) -> str:
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell).strip()


def _level_of(code: str, group: str | None) -> str:
    # ENCORE codes with a fourth token, and plain 4-digit codes, are classes.
    tokens = code.split("_")
    if len(tokens) == 4 or (len(tokens) == 1 and len(code) == 4):
        return "Class"
    return "Group" if group is not None else "Division"


def _frame_from_rows(rows: Sequence[Sequence[object]], header: _Header, source: str) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for offset, row in enumerate(rows[header.row + 1 :]):
        line = header.row + 2 + offset  # 1-based line in the sheet or file
        raw = [_cell(row, c) for c in header.dims.values()]
        code_cell = _cell(row, header.code)
        if _is_blank(code_cell):
            if all(_is_blank(v) for v in raw):
                continue
            raise ValueError(f"{source}, line {line}: ratings without an ISIC code")
        code = _code_text(code_cell)
        try:
            division, group = parse_isic(code)
            ratings = [parse_rating(v) for v in raw]
        except ValueError as exc:
            raise ValueError(f"{source}, line {line}: {exc}") from exc
        level_cell = _cell(row, header.level)
        level = str(level_cell).strip() if not _is_blank(level_cell) else _level_of(code, group)
        record: dict[str, Any] = {"isic_code": code, "division": division, "group": group, "level": level}
        record.update(zip(header.dims, ratings, strict=True))
        record["n_nd"] = sum(_is_nd(v) for v in raw)
        records.append(record)

    columns = [*ENCORE_ACTIVITIES, *DIMENSIONS, "n_nd"]
    df = pd.DataFrame.from_records(records, columns=columns)
    df[list(DIMENSIONS)] = df[list(DIMENSIONS)].astype("float64")
    df["n_nd"] = df["n_nd"].astype("int64")
    return df


def _read_csv_rows(path: Path) -> list[list[object]]:
    raw = pd.read_csv(path, header=None, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return raw.values.tolist()


def _read_xlsx_sheets(path: Path, sheet: str | None) -> dict[str, list[list[object]]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet is not None and sheet not in wb.sheetnames:
            raise ValueError(f"{path}: no sheet named {sheet!r}; sheets are {wb.sheetnames}")
        names = [sheet] if sheet is not None else wb.sheetnames
        sheets: dict[str, list[list[object]]] = {}
        for name in names:
            ws = wb[name]
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()
            sheets[name] = [list(r) for r in ws.iter_rows(values_only=True)]
        return sheets
    finally:
        wb.close()


def load_encore(path: Path, sheet: str | None = None) -> pd.DataFrame:
    """ENCORE_ACTIVITIES + DIMENSIONS + n_nd from a csv or xlsx; tolerant header matching.

    Headers are matched ignoring case, spacing and punctuation, so the official ENCORE labels, the
    snake_case keys of vcmap.schemas and the original workbook's spellings all work. The header row
    may sit below a few title rows. In a workbook, `sheet` names the sheet; when it is None the
    workbook must hold exactly one sheet with ENCORE headers. Ratings are float64 (NaN for N/A, ND
    and blank); n_nd counts the ND cells of each activity.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        rows = _read_csv_rows(path)
        header = _check_header(_locate_header(rows), str(path))
        return _frame_from_rows(rows, header, str(path))
    if suffix in {".xlsx", ".xlsm"}:
        sheets = _read_xlsx_sheets(path, sheet)
        found = {name: _locate_header(rows) for name, rows in sheets.items()}
        complete = [name for name, h in found.items() if h is not None and not h.missing]
        if sheet is not None:
            name = sheet
        elif len(complete) == 1:
            name = complete[0]
        elif not complete:
            partial = [n for n, h in found.items() if h is not None]
            if len(partial) == 1:
                name = partial[0]
            else:
                raise ValueError(f"{path}: no sheet has an ISIC code column and ENCORE rating columns")
        else:
            raise ValueError(f"{path}: several sheets have ENCORE headers {complete}; pass the sheet name")
        source = f"{path} [{name}]"
        header = _check_header(found[name], source)
        return _frame_from_rows(sheets[name], header, source)
    raise ValueError(f"{path}: unsupported file type {suffix!r}; use .csv or .xlsx")


# --------------------------------------------------------------------------------------
# Sector scores
# --------------------------------------------------------------------------------------


def build_sector_scores(activities: pd.DataFrame, warnings: list[str]) -> pd.DataFrame:
    """SECTOR_SCORES: per ICIO sector, the max rating over its ENCORE activities (NaN counts as 0).

    All 50 ICIO sectors are present, as int 0..5 plus n_activities. A sector with no ENCORE activity
    gets zeros and one warning; activities in a division with no ICIO sector are ignored with one warning.
    """
    return sector_scores_from_activities(activities, warnings)


def write_sector_scores(scores: pd.DataFrame, path: Path, *, version: str = "version not stated") -> Path:
    """Write a SECTOR_SCORES table as csv, with the ENCORE citation and licence in a `#` comment header."""
    header = [
        "# Sector scores for vcmap: for each OECD ICIO sector and ENCORE dimension, the highest ENCORE rating",
        "# among the activities in that sector. N/A, ND and blank ratings count as 0, so 0 means no rating.",
        "# Source: ENCORE Partners (Global Canopy, UNEP FI and UNEP-WCMC), ENCORE: Exploring Natural Capital",
        f"# Opportunities, Risks and Exposure, {version}. Cambridge, UK: the ENCORE Partners.",
        "# https://encorenature.org, DOI https://doi.org/10.34892/dz3x-y059",
        "# Licence: CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/."
        " This table is shared under the same licence.",
        "# Changes: activities grouped into ICIO sectors by ISIC Rev.4 division (vcmap.concordance),",
        "# maximum rating kept, rating columns renamed to snake_case.",
    ]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = scores.to_csv(lineterminator="\n")
    path.write_text("\n".join(header) + "\n" + body, encoding="utf-8", newline="")
    return path


def _bundled_scores() -> Any:
    """The packaged sector score table (a Traversable that may not exist)."""
    return files("vcmap") / "data" / "sector_scores.csv"


def _parse_sector_scores(text: str, source: str) -> pd.DataFrame:
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    df = pd.read_csv(io.StringIO("\n".join(lines)), dtype=str, keep_default_na=False)
    df.columns = [str(c).strip() for c in df.columns]
    if SECTOR_SCORES_INDEX not in df.columns:
        raise ValueError(f"{source}: no '{SECTOR_SCORES_INDEX}' column")
    missing = [d for d in DIMENSIONS if d not in df.columns]
    if missing:
        raise ValueError(f"{source}: missing dimension columns {missing}")

    df[SECTOR_SCORES_INDEX] = df[SECTOR_SCORES_INDEX].str.strip()
    if (df[SECTOR_SCORES_INDEX] == "").any():
        raise ValueError(f"{source}: empty sector code")
    dup = sorted(df.loc[df[SECTOR_SCORES_INDEX].duplicated(), SECTOR_SCORES_INDEX].unique())
    if dup:
        raise ValueError(f"{source}: duplicate sectors {dup}")

    try:
        values = df[list(DIMENSIONS)].apply(pd.to_numeric, errors="raise").to_numpy(dtype="float64")
    except ValueError as exc:
        raise ValueError(f"{source}: scores must be numbers ({exc})") from exc
    if not np.isfinite(values).all() or (values % 1 != 0).any() or (values < 0).any() or (values > 5).any():
        raise ValueError(f"{source}: scores must be whole numbers from 0 to 5")

    out = pd.DataFrame(values.astype("int64"), columns=list(DIMENSIONS), index=df[SECTOR_SCORES_INDEX].to_numpy())
    out.index.name = SECTOR_SCORES_INDEX
    if "n_activities" in df.columns:
        out["n_activities"] = pd.to_numeric(df["n_activities"], errors="raise").astype("int64").to_numpy()
    else:
        out["n_activities"] = 0
    return out


def load_sector_scores(path: Path | None = None) -> pd.DataFrame:
    """Load a SECTOR_SCORES csv; the bundled table when path is None.

    The csv has a `sector` column, one column per dimension and optionally `n_activities`. Lines
    starting with `#` are comments (the build script writes the data licence there).
    """
    if path is None:
        resource = _bundled_scores()
        if not resource.is_file():
            raise FileNotFoundError(
                "No sector score table is bundled with this install. Pass your own table with "
                "--sector-scores <csv>, or build one from the ENCORE knowledge base with --encore <file> "
                "(or `vcmap build-scores`)."
            )
        return _parse_sector_scores(resource.read_text(encoding="utf-8-sig"), "bundled sector_scores.csv")
    path = Path(path)
    return _parse_sector_scores(path.read_text(encoding="utf-8-sig"), str(path))
