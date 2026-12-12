"""ISIC Rev.4 -> OECD ICIO sector concordance and asset-list handling.

The ICIO sector list groups ISIC divisions, with two exceptions that split a division:
division 24 (basic metals) is C24A for iron and steel and C24B for non-ferrous metals, and
division 30 (other transport equipment) is C301 for ships and C302T309 for the rest. The group
(3 digits) decides, so an asset in division 24 or 30 needs a group-level ISIC code.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from vcmap.schemas import ASSETS_IN, ASSETS_MAPPED, validate

# ISIC division ("01".."99") -> ICIO sector(s). Divisions 24 and 30 are absent: they resolve by group.
DIVISION_TO_SECTOR: dict[str, tuple[str, ...]] = {
    "01": ("A01",),
    "02": ("A02",),
    "03": ("A03",),
    "05": ("B05",),
    "06": ("B06",),
    "07": ("B07",),
    "08": ("B08",),
    "09": ("B09",),
    "10": ("C10T12",),
    "11": ("C10T12",),
    "12": ("C10T12",),
    "13": ("C13T15",),
    "14": ("C13T15",),
    "15": ("C13T15",),
    "16": ("C16",),
    "17": ("C17_18",),
    "18": ("C17_18",),
    "19": ("C19",),
    "20": ("C20",),
    "21": ("C21",),
    "22": ("C22",),
    "23": ("C23",),
    "25": ("C25",),
    "26": ("C26",),
    "27": ("C27",),
    "28": ("C28",),
    "29": ("C29",),
    "31": ("C31T33",),
    "32": ("C31T33",),
    "33": ("C31T33",),
    "35": ("D",),
    "36": ("E",),
    "37": ("E",),
    "38": ("E",),
    "39": ("E",),
    "41": ("F",),
    "42": ("F",),
    "43": ("F",),
    "45": ("G",),
    "46": ("G",),
    "47": ("G",),
    "49": ("H49",),
    "50": ("H50",),
    "51": ("H51",),
    "52": ("H52",),
    "53": ("H53",),
    "55": ("I",),
    "56": ("I",),
    "58": ("J58T60",),
    "59": ("J58T60",),
    "60": ("J58T60",),
    "61": ("J61",),
    "62": ("J62_63",),
    "63": ("J62_63",),
    "64": ("K",),
    "65": ("K",),
    "66": ("K",),
    "68": ("L",),
    "69": ("M",),
    "70": ("M",),
    "71": ("M",),
    "72": ("M",),
    "73": ("M",),
    "74": ("M",),
    "75": ("M",),
    "77": ("N",),
    "78": ("N",),
    "79": ("N",),
    "80": ("N",),
    "81": ("N",),
    "82": ("N",),
    "84": ("O",),
    "85": ("P",),
    "86": ("Q",),
    "87": ("Q",),
    "88": ("Q",),
    "90": ("R",),
    "91": ("R",),
    "92": ("R",),
    "93": ("R",),
    "94": ("S",),
    "95": ("S",),
    "96": ("S",),
    "97": ("T",),
    "98": ("T",),
}

# ISIC group ("241", "243", "301", ...) -> ICIO sector(s), for the two split divisions.
# Group 243 (casting of metals) is split by the OECD between C24A (2431) and C24B (2432).
GROUP_TO_SECTOR: dict[str, tuple[str, ...]] = {
    "241": ("C24A",),
    "242": ("C24B",),
    "243": ("C24A", "C24B"),
    "301": ("C301",),
    "302": ("C302T309",),
    "303": ("C302T309",),
    "304": ("C302T309",),
    "309": ("C302T309",),
}

# Class-level codes that settle the group 243 split.
_CLASS_TO_SECTOR: dict[str, tuple[str, ...]] = {"2431": ("C24A",), "2432": ("C24B",)}

_SPLIT_DIVISIONS = ("24", "30")

_ENCORE_CODE = re.compile(r"^([A-U])_(\d{1,2})(?:_(\d{1,3})(?:_(\d{1,4}))?)?$", re.ASCII)
_PLAIN_CODE = re.compile(r"^\d{1,4}$", re.ASCII)


def _split_code(code: object) -> tuple[str, str | None, str | None]:
    """-> (division, group, class); group and class are None when the code does not reach that level."""
    if isinstance(code, bool):
        raise ValueError(f"ISIC code must be text, got {code!r}")
    if isinstance(code, (int, np.integer)):
        text = str(int(code))
    elif isinstance(code, str):
        text = code.strip().upper()
    else:
        raise ValueError(f"ISIC code must be text, got {code!r}")
    if not text:
        raise ValueError("empty ISIC code")

    division: str
    group: str | None = None
    cls: str | None = None
    m = _ENCORE_CODE.match(text)
    if m:
        division = m.group(2).zfill(2)
        if m.group(3) is not None:
            group = m.group(3).zfill(3)
        if m.group(4) is not None:
            cls = m.group(4).zfill(4)
    elif _PLAIN_CODE.match(text):
        if len(text) <= 2:
            division = text.zfill(2)
        else:
            division = text[:2]
            group = text[:3]
            if len(text) == 4:
                cls = text
    else:
        raise ValueError(
            f"cannot read ISIC code {code!r}: use the ENCORE style (C_10_105, G_46) or plain digits (1050, 105, 10)"
        )

    if division == "00":
        raise ValueError(f"ISIC code {code!r} has division 00")
    if group is not None and group[:2] != division:
        raise ValueError(f"ISIC code {code!r}: group {group} is not in division {division}")
    if cls is not None and group is not None and cls[:3] != group:
        raise ValueError(f"ISIC code {code!r}: class {cls} is not in group {group}")
    return division, group, cls


def parse_isic(code: str) -> tuple[str, str | None]:
    """-> (division "01".."99", group "241" or None). Accepts ENCORE style (C_10_105) or plain digits.

    One-digit divisions are zero-padded (A_1_11_111 -> "01"). Keep leading zeros when reading plain
    codes from a file: "0111" and "111" are different codes.
    """
    division, group, _ = _split_code(code)
    return division, group


def _sectors_of_split_division(division: str) -> tuple[str, ...]:
    found: list[str] = []
    for group, sectors in GROUP_TO_SECTOR.items():
        if group[:2] == division:
            found.extend(s for s in sectors if s not in found)
    return tuple(found)


def sectors_for_activity(code: str) -> tuple[str, ...]:
    """ENCORE activity code -> 1..2 ICIO sectors.

    An activity in group 243 counts towards both C24A and C24B (towards one of them when the code
    reaches class level, 2431 or 2432). An activity coded only at division 24 or 30 counts towards
    every sector of that division. Raises ValueError for a division with no ICIO sector (e.g. 99).
    """
    division, group, cls = _split_code(code)
    if division in DIVISION_TO_SECTOR:
        return DIVISION_TO_SECTOR[division]
    if division in _SPLIT_DIVISIONS:
        if group is None:
            return _sectors_of_split_division(division)
        if group not in GROUP_TO_SECTOR:
            raise ValueError(f"ISIC code {code!r}: group {group} is not a group of division {division}")
        if cls in _CLASS_TO_SECTOR:
            return _CLASS_TO_SECTOR[cls]
        return GROUP_TO_SECTOR[group]
    raise ValueError(f"ISIC code {code!r}: division {division} has no OECD ICIO sector")


def sector_for_asset(code: str, warnings: list[str]) -> str:
    """Exactly one ICIO sector for an asset's ISIC code; error if division 24/30 lacks a group.

    Group 243 is shared by C24A and C24B. A class-level code (2431, 2432) decides; a bare 243 maps to
    C24A and adds a warning.
    """
    division, group, cls = _split_code(code)
    if division in DIVISION_TO_SECTOR:
        return DIVISION_TO_SECTOR[division][0]
    if division in _SPLIT_DIVISIONS:
        if group is None:
            options = " or ".join(sorted(g for g in GROUP_TO_SECTOR if g[:2] == division))
            raise ValueError(
                f"ISIC code {code!r} is in division {division}, which maps to more than one ICIO sector: "
                f"give the 3-digit group ({options})"
            )
        if group not in GROUP_TO_SECTOR:
            raise ValueError(f"ISIC code {code!r}: group {group} is not a group of division {division}")
        if cls in _CLASS_TO_SECTOR:
            return _CLASS_TO_SECTOR[cls][0]
        sectors = GROUP_TO_SECTOR[group]
        if len(sectors) > 1:
            warnings.append(
                f"ISIC code {code}: group {group} is split between {' and '.join(sectors)} in the ICIO tables; "
                f"mapped to {sectors[0]}. Use the 4-digit class (2431 or 2432) to choose."
            )
        return sectors[0]
    raise ValueError(f"ISIC code {code!r}: division {division} has no OECD ICIO sector")


def map_assets(assets: pd.DataFrame, warnings: list[str]) -> pd.DataFrame:
    """ASSETS_IN -> ASSETS_MAPPED. area = country upper-cased; the pipeline resolves CHN/MEX/unknown."""
    validate(assets, [c for c in ASSETS_IN if c != "weight"], "assets")
    out = assets.reset_index(drop=True).copy()
    if "weight" not in out.columns:
        out["weight"] = np.nan
    divisions: list[str] = []
    sectors: list[str] = []
    areas: list[str] = []
    for asset_id, code, country in zip(out["asset_id"], out["isic_code"], out["country"], strict=True):
        try:
            divisions.append(parse_isic(code)[0])
            sectors.append(sector_for_asset(code, warnings))
        except ValueError as exc:
            raise ValueError(f"asset {asset_id}: {exc}") from exc
        if not isinstance(country, str) or not country.strip():
            raise ValueError(f"asset {asset_id}: country is empty")
        areas.append(country.strip().upper())
    out["division"] = divisions
    out["icio_sector"] = sectors
    out["area"] = areas
    out["focal"] = [f"{a}_{s}" for a, s in zip(areas, sectors, strict=True)]
    return out[ASSETS_MAPPED]


def read_assets(path: Path) -> pd.DataFrame:
    """Read an assets csv; ASSETS_IN columns (weight is NaN when the column is absent); asset_id must be unique."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df.columns = [str(c).strip().lower() for c in df.columns]
    validate(df, [c for c in ASSETS_IN if c != "weight"], f"assets file {path}")
    for col in df.columns:
        df[col] = df[col].str.strip()

    ids = df["asset_id"]
    if (ids == "").any():
        rows = [str(i + 2) for i in df.index[ids == ""]]
        raise ValueError(f"assets file {path}: empty asset_id on line(s) {', '.join(rows)}")
    dup = sorted(ids[ids.duplicated()].unique())
    if dup:
        raise ValueError(f"assets file {path}: duplicate asset_id {dup}")

    if "weight" in df.columns:
        try:
            weight = pd.to_numeric(df["weight"].replace("", np.nan), errors="raise").astype("float64")
        except ValueError as exc:
            raise ValueError(f"assets file {path}: weight must be numeric ({exc})") from exc
    else:
        weight = pd.Series(np.nan, index=df.index, dtype="float64")
    df["weight"] = weight
    return df[ASSETS_IN].reset_index(drop=True)
