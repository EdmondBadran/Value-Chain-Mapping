"""Excel report (values only, no formulas)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from vcmap import __version__
from vcmap.schemas import (
    DEPENDENCIES,
    DIMENSION_LABELS,
    DIMENSIONS,
    ICIO_SECTORS,
    PRESSURES,
    RunResult,
    totals_columns,
)

CITATION_ICIO = "OECD (2025) OECD Inter-Country Input-Output Database, http://oe.cd/icio"
CITATION_ENCORE = (
    "ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital "
    "Opportunities, Risks and Exposure. [On-line], October 2024 version, Cambridge, UK: the ENCORE Partners. "
    "Available at: https://encorenature.org. DOI: https://doi.org/10.34892/dz3x-y059. "
    "Licensed CC BY-SA 4.0. Sector scores derived from ENCORE ratings are shared under the same licence."
)

SHEET_INTRO = "Introduction"
SHEET_SKELETON = "Value Chain Skeleton"
SHEET_TIERS = "Tier Calculations"
SHEET_SCORES = "Sector Scores"
SHEET_CHAIN = "Merged Chain"
SHEET_DASHBOARD = "Dashboard"

# Merged Chain: one header row, then one block per asset followed by an empty row.
CHAIN_FIRST_DIM_COL = 7  # columns A-F hold asset, focal, tier, rank, sector, share
CHAIN_MEASURES = (
    ("cumulative", "Cumulative"),
    ("maximum", "Maximum"),
    ("weighted", "Weighted"),
    ("weighted_norm", "Weighted (normalised)"),
)

_HEADER_FILL = PatternFill("solid", fgColor="DCE6F1")
_PRESSURE_FILL = PatternFill("solid", fgColor="FCE4D6")
_DEPENDENCY_FILL = PatternFill("solid", fgColor="DDEBF7")
_GROUP_FILL = PatternFill("solid", fgColor="EDEDED")
_TOTAL_FILL = PatternFill("solid", fgColor="F2F2F2")
_BOLD = Font(bold=True)
_TITLE = Font(bold=True, size=14)
_WRAP_TOP = Alignment(wrap_text=True, vertical="top")
_HEADER_ALIGN = Alignment(wrap_text=True, vertical="center", horizontal="center")

_SHARE_FMT = "0.0000"
_SCORE_FMT = "0.000"


def _clean(v: Any) -> Any:
    """Plain Python scalar for a cell; NaN and missing become an empty cell."""
    if v is None:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and v != v:
        return None
    return v


def _put(ws: Worksheet, row: int, col: int, value: Any, *, fmt: str | None = None, bold: bool = False) -> None:
    cell = ws.cell(row=row, column=col, value=_clean(value))
    if fmt is not None:
        cell.number_format = fmt
    if bold:
        cell.font = _BOLD


def _put_row(ws: Worksheet, row: int, values: list[Any], *, start_col: int = 1, bold: bool = False) -> None:
    for offset, value in enumerate(values):
        _put(ws, row, start_col + offset, value, bold=bold)


def _style_header(ws: Worksheet, row: int, first_col: int, last_col: int, *, height: float | None = None) -> None:
    for col in range(first_col, last_col + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = _BOLD
        cell.fill = _HEADER_FILL
        cell.alignment = _HEADER_ALIGN
    if height is not None:
        ws.row_dimensions[row].height = height


def _widths(ws: Worksheet, widths: dict[int, float]) -> None:
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width


def _asset_ids(result: RunResult) -> list[str]:
    return [str(a) for a in result.assets["asset_id"]]


def _focals(result: RunResult) -> list[str]:
    return list(dict.fromkeys(str(f) for f in result.assets["focal"]))


def _describe_selection(result: RunResult) -> str:
    cfg = result.config
    if cfg.selection == "cum_threshold":
        return f"sectors up to a cumulative share of {cfg.cum_threshold:g} in each tier"
    return f"top {cfg.top_n} sectors in each tier"


def _scores_source(result: RunResult) -> str:
    cfg = result.config
    if cfg.encore_path is not None:
        return f"built from ENCORE file {Path(cfg.encore_path).name}"
    if cfg.sector_scores_path is not None:
        return f"sector score table {Path(cfg.sector_scores_path).name}"
    return "bundled sector score table"


# --------------------------------------------------------------------------------------
# Sheets
# --------------------------------------------------------------------------------------


def _sheet_introduction(wb: Workbook, result: RunResult) -> None:
    ws = wb.active
    ws.title = SHEET_INTRO
    cfg = result.config
    scope = "the focal economy only (domestic scope)" if cfg.scope == "domestic" else "all economies in the table"

    row = 1
    _put(ws, row, 1, "Upstream value chain report", bold=True)
    ws.cell(row=row, column=1).font = _TITLE
    row += 1
    _put(ws, row, 1, f"vcmap {__version__}")
    row += 2

    _put(ws, row, 1, "Method", bold=True)
    row += 1
    method = [
        "Each asset is mapped to an OECD ICIO sector and, with its country, to a focal column (AREA_SECTOR) "
        "of the table.",
        "Suppliers are traced through the technical coefficient matrix A. Tier 1 is the focal column of A; "
        "tier k+1 is A applied to tier k. Values are per unit of focal output and are summed by supplier sector "
        f"across {scope}, then turned into shares of each tier total.",
        f"The kept sectors ({_describe_selection(result)}) are scored with ENCORE ratings from 0 to 5 for "
        f"{len(PRESSURES)} pressures and {len(DEPENDENCIES)} dependencies.",
        "Cumulative is the sum of the kept sectors' scores. Maximum is the highest single score. "
        "Weighted is the sum of share times score. Weighted (normalised) is Weighted divided by the sum of the kept "
        "shares, which puts it on the 0 to 5 rating scale.",
        "Totals add the dimensions of each kind (pressures, dependencies). The total maximum is the highest "
        "dimension maximum.",
        "Scores are potential materiality at sector level per unit of output. N/A and ND ratings count as 0. "
        "They say nothing about a specific company's actual impacts.",
    ]
    for line in method:
        _put(ws, row, 1, line)
        ws.cell(row=row, column=1).alignment = _WRAP_TOP
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        ws.row_dimensions[row].height = 15 * (1 + len(line) // 110)
        row += 1
    row += 1

    _put(ws, row, 1, "Parameters", bold=True)
    row += 1
    params = [
        ("ICIO year", cfg.year),
        ("Tiers", cfg.tiers),
        ("Selection", _describe_selection(result)),
        ("Scope", cfg.scope),
        ("Assets", len(result.assets)),
        ("Focal columns", len(_focals(result))),
        ("Sector scores", _scores_source(result)),
    ]
    for label, value in params:
        _put(ws, row, 1, label)
        _put(ws, row, 2, value)
        ws.cell(row=row, column=2).alignment = Alignment(horizontal="left")
        row += 1
    row += 1

    _put(ws, row, 1, "Sources", bold=True)
    row += 1
    for line in (CITATION_ICIO, CITATION_ENCORE):
        _put(ws, row, 1, line)
        ws.cell(row=row, column=1).alignment = _WRAP_TOP
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        ws.row_dimensions[row].height = 15 * (1 + len(line) // 110)
        row += 1
    row += 1

    _put(ws, row, 1, "Warnings", bold=True)
    row += 1
    if result.warnings:
        for message in result.warnings:
            _put(ws, row, 1, message)
            ws.cell(row=row, column=1).alignment = _WRAP_TOP
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            ws.row_dimensions[row].height = 15 * (1 + len(message) // 110)
            row += 1
    else:
        _put(ws, row, 1, "None")

    _widths(ws, {1: 34, 2: 90})


def _sheet_skeleton(wb: Workbook, result: RunResult) -> None:
    ws = wb.create_sheet(SHEET_SKELETON)
    n_tiers = result.config.tiers
    coverage_cols = totals_columns(n_tiers)[7:]
    headers = ["asset_id", "asset_name", "isic_code", "country", "focal", "captured_share_sum", *coverage_cols]
    has_weight = "weight" in result.assets.columns and result.assets["weight"].notna().any()
    if has_weight:
        headers.append("weight")
    _put_row(ws, 1, headers)
    _style_header(ws, 1, 1, len(headers))

    totals = result.totals
    first_kind = totals.drop_duplicates("asset_id").set_index("asset_id") if len(totals) else None
    for r, asset in enumerate(result.assets.itertuples(index=False), start=2):
        values: list[Any] = [asset.asset_id, asset.asset_name, asset.isic_code, asset.country, asset.focal]
        if first_kind is not None and asset.asset_id in first_kind.index:
            t = first_kind.loc[asset.asset_id]
            values += [t["captured_share_sum"], *[t.get(c, 0.0) for c in coverage_cols]]
        else:
            values += [0.0] * (1 + len(coverage_cols))
        if has_weight:
            values.append(asset.weight)
        _put_row(ws, r, values)
        for col in range(6, 6 + 1 + len(coverage_cols)):
            ws.cell(row=r, column=col).number_format = _SHARE_FMT

    _widths(ws, {1: 12, 2: 32, 3: 12, 4: 10, 5: 16, 6: 20, **{7 + i: 15 for i in range(len(coverage_cols) + 1)}})
    ws.freeze_panes = "B2"


def _sheet_tiers(wb: Workbook, result: RunResult) -> None:
    ws = wb.create_sheet(SHEET_TIERS)
    headers = ["Focal", "Tier", "Rank", "Sector", "Sector name", "Share", "Cumulative share", "Assets"]
    assets_by_focal = result.assets.groupby("focal", sort=False)["asset_id"].apply(lambda s: ", ".join(map(str, s)))

    row = 1
    for focal in _focals(result):
        block = result.tiers[result.tiers["focal"] == focal].sort_values(["tier", "rank"], kind="stable")
        _put_row(ws, row, headers)
        _style_header(ws, row, 1, len(headers))
        row += 1
        for rec in block.itertuples(index=False):
            _put_row(
                ws,
                row,
                [
                    focal,
                    rec.tier,
                    rec.rank,
                    rec.sector,
                    rec.sector_name,
                    rec.share,
                    rec.cum_share,
                    assets_by_focal[focal],
                ],
            )
            ws.cell(row=row, column=6).number_format = _SHARE_FMT
            ws.cell(row=row, column=7).number_format = _SHARE_FMT
            row += 1
        _put(ws, row, 1, "Total", bold=True)
        _put(ws, row, 6, float(block["share"].sum()), fmt=_SHARE_FMT, bold=True)
        for col in range(1, len(headers) + 1):
            ws.cell(row=row, column=col).fill = _TOTAL_FILL
        row += 2

    _widths(ws, {1: 16, 2: 7, 3: 7, 4: 12, 5: 60, 6: 10, 7: 18, 8: 30})
    ws.freeze_panes = "A2"


def _chain_sectors(result: RunResult) -> list[str]:
    seen = set(result.chain["sector"]) if len(result.chain) else set()
    ordered = [s for s in ICIO_SECTORS if s in seen]
    return ordered + sorted(seen - set(ICIO_SECTORS))


def _sheet_sector_scores(wb: Workbook, result: RunResult) -> None:
    ws = wb.create_sheet(SHEET_SCORES)
    headers = ["Sector", "Sector name", *[DIMENSION_LABELS[d] for d in DIMENSIONS], "ENCORE activities"]
    _put_row(ws, 1, headers)
    _style_header(ws, 1, 1, len(headers), height=90)
    for i in range(len(DIMENSIONS)):
        ws.cell(row=1, column=3 + i).fill = _PRESSURE_FILL if i < len(PRESSURES) else _DEPENDENCY_FILL

    scores = result.sector_scores
    for r, sector in enumerate(_chain_sectors(result), start=2):
        present = sector in scores.index
        values: list[Any] = [sector, ICIO_SECTORS.get(sector, sector)]
        values += [int(scores.at[sector, d]) if present else 0 for d in DIMENSIONS]
        n_act = scores.at[sector, "n_activities"] if present and "n_activities" in scores.columns else 0
        values.append(int(n_act))
        _put_row(ws, r, values)

    _widths(ws, {1: 10, 2: 50, **{3 + i: 13 for i in range(len(DIMENSIONS))}, 3 + len(DIMENSIONS): 12})
    ws.freeze_panes = "C2"


def _sheet_chain(wb: Workbook, result: RunResult) -> None:
    ws = wb.create_sheet(SHEET_CHAIN)
    headers = ["Asset", "Focal", "Tier", "Rank", "Sector", "Share", *[DIMENSION_LABELS[d] for d in DIMENSIONS]]
    _put_row(ws, 1, headers)
    _style_header(ws, 1, 1, len(headers), height=90)
    for i in range(len(DIMENSIONS)):
        ws.cell(row=1, column=CHAIN_FIRST_DIM_COL + i).fill = _PRESSURE_FILL if i < len(PRESSURES) else _DEPENDENCY_FILL

    summary = result.summary.set_index(["asset_id", "dimension"]) if len(result.summary) else None
    row = 2
    for asset_id in _asset_ids(result):
        block = result.chain[result.chain["asset_id"] == asset_id].sort_values(["tier", "rank"], kind="stable")
        for rec in block.to_dict("records"):
            _put_row(
                ws,
                row,
                [asset_id, rec["focal"], rec["tier"], rec["rank"], rec["sector"], rec["share"]]
                + [rec[d] for d in DIMENSIONS],
            )
            ws.cell(row=row, column=6).number_format = _SHARE_FMT
            row += 1
        for key, label in CHAIN_MEASURES:
            _put(ws, row, 1, asset_id, bold=True)
            _put(ws, row, 5, label, bold=True)
            for i, dim in enumerate(DIMENSIONS):
                value = 0
                if summary is not None and (asset_id, dim) in summary.index:
                    value = summary.at[(asset_id, dim), key]
                fmt = None if key in ("cumulative", "maximum") else _SCORE_FMT
                _put(ws, row, CHAIN_FIRST_DIM_COL + i, value, fmt=fmt, bold=True)
            for col in range(1, len(headers) + 1):
                ws.cell(row=row, column=col).fill = _TOTAL_FILL
            row += 1
        row += 1

    _widths(
        ws, {1: 10, 2: 16, 3: 6, 4: 6, 5: 22, 6: 9, **{CHAIN_FIRST_DIM_COL + i: 13 for i in range(len(DIMENSIONS))}}
    )
    ws.freeze_panes = ws.cell(row=2, column=CHAIN_FIRST_DIM_COL)


def _dashboard_group(
    ws: Worksheet,
    row: int,
    title: str,
    dims: tuple[str, ...],
    summary: pd.DataFrame | None,
    asset_id: str,
    total: dict[str, Any],
) -> int:
    _put(ws, row, 1, title, bold=True)
    for col in range(1, 6):
        ws.cell(row=row, column=col).fill = _GROUP_FILL
    row += 1
    for dim in dims:
        _put(ws, row, 1, DIMENSION_LABELS[dim])
        for col, key in enumerate(("cumulative", "maximum", "weighted", "weighted_norm"), start=2):
            value = 0
            if summary is not None and (asset_id, dim) in summary.index:
                value = summary.at[(asset_id, dim), key]
            _put(ws, row, col, value, fmt=_SCORE_FMT if col >= 4 else None)
        row += 1
    _put(ws, row, 1, f"Total {title.lower()}", bold=True)
    for col, key in enumerate(("total_cumulative", "total_maximum", "total_weighted", "total_weighted_norm"), start=2):
        _put(ws, row, col, total.get(key, 0), fmt=_SCORE_FMT if col >= 4 else None, bold=True)
    for col in range(1, 6):
        ws.cell(row=row, column=col).fill = _TOTAL_FILL
    return row + 1


def _sheet_dashboard(wb: Workbook, result: RunResult) -> None:
    ws = wb.create_sheet(SHEET_DASHBOARD)
    summary = result.summary.set_index(["asset_id", "dimension"]) if len(result.summary) else None
    totals = {(rec["asset_id"], rec["kind"]): rec for rec in result.totals.to_dict("records")}
    n_tiers = result.config.tiers
    row = 1
    for asset in result.assets.itertuples(index=False):
        asset_id = str(asset.asset_id)
        any_total = totals.get((asset_id, "pressure"), {})
        _put(ws, row, 1, f"{asset_id} - {asset.asset_name}")
        ws.cell(row=row, column=1).font = _TITLE
        row += 1
        coverage = ", ".join(
            f"tier {t}: {float(any_total.get(f'coverage_tier{t}', 0.0)):.4f}" for t in range(1, n_tiers + 1)
        )
        _put(
            ws,
            row,
            1,
            f"ISIC {asset.isic_code} | {asset.country} | focal {asset.focal} | "
            f"captured share sum {float(any_total.get('captured_share_sum', 0.0)):.4f} ({coverage})",
        )
        row += 1
        _put_row(ws, row, ["Dimension", "Cumulative", "Maximum", "Weighted", "Weighted (normalised)"])
        _style_header(ws, row, 1, 5)
        row += 1
        row = _dashboard_group(
            ws, row, "Pressures", PRESSURES, summary, asset_id, totals.get((asset_id, "pressure"), {})
        )
        row = _dashboard_group(
            ws, row, "Dependencies", DEPENDENCIES, summary, asset_id, totals.get((asset_id, "dependency"), {})
        )
        row += 1
        _put(ws, row, 1, "Sector contribution", bold=True)
        row += 1
        _put_row(ws, row, ["Sector name", "Sector", "Share sum", "Share (normalised)"])
        _style_header(ws, row, 1, 4)
        row += 1
        block = result.contributions[result.contributions["asset_id"] == asset_id]
        for rec in block.itertuples(index=False):
            _put_row(ws, row, [rec.sector_name, rec.sector, rec.share_sum, rec.share_norm])
            ws.cell(row=row, column=3).number_format = _SHARE_FMT
            ws.cell(row=row, column=4).number_format = _SHARE_FMT
            row += 1
        row += 2

    _widths(ws, {1: 52, 2: 14, 3: 14, 4: 14, 5: 22})


def write_excel(result: RunResult, path: Path) -> Path:
    """Write the workbook (values only) and return its path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    _sheet_introduction(wb, result)
    _sheet_skeleton(wb, result)
    _sheet_tiers(wb, result)
    _sheet_sector_scores(wb, result)
    _sheet_chain(wb, result)
    _sheet_dashboard(wb, result)
    wb.save(path)
    return path
