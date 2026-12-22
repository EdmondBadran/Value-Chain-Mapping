"""Write the results: an animated HTML page and an Excel workbook."""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

import pandas as pd

from vcmap.chain import Chain
from vcmap.reference import CAVEAT, ECONOMIES, SECTORS, SOURCES
from vcmap.score import score, suppliers


@dataclass(frozen=True)
class Company:
    name: str
    chain: Chain

    @property
    def place(self) -> str:
        return ECONOMIES.get(self.chain.economy, (self.chain.economy,))[0]


def html_page(data: dict) -> str:
    """One self-contained page; it loads nothing from the network."""
    web = files("vcmap") / "web"
    # "<" is escaped so that a company name can never close the script element
    text = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    page = (web / "report.html").read_text(encoding="utf-8")
    page = page.replace("/*CSS*/", (web / "chain.css").read_text(encoding="utf-8"))
    page = page.replace("/*JS*/", (web / "chain.js").read_text(encoding="utf-8"))
    return page.replace("/*DATA*/", text)


def _cell(value: object) -> object:
    if isinstance(value, str):
        value = "".join(c for c in value if c >= " " or c in "\t\n")  # Excel refuses other control characters
    # text that starts like a formula must stay text when the workbook opens
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _sheet(book, title: str, frame: pd.DataFrame, percent: tuple[str, ...] = ()) -> None:
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    ws = book.create_sheet(title)
    ws.append(list(frame.columns))
    for row in frame.astype(object).itertuples(index=False):
        ws.append([_cell(value) for value in row])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for number, column in enumerate(frame.columns, start=1):
        letter = get_column_letter(number)
        longest = max([len(str(column)), *(len(str(v)) for v in frame[column].head(200) if isinstance(v, str))])
        ws.column_dimensions[letter].width = min(max(longest + 2, 11), 60)
        style = "0.0%" if column in percent else "0.0000" if pd.api.types.is_float_dtype(frame[column]) else None
        if style:
            for cell in ws[letter][1:]:
                cell.number_format = style


def write_excel(
    companies: list[Company],
    scores: pd.DataFrame,
    path: Path,
    *,
    top: int = 4,
    cover: float | None = None,
    notes: list[str] | None = None,
) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    summary, rows, places, links, measures = [], [], [], [], []
    for company in companies:
        name, chain = company.name, company.chain
        kept = suppliers(chain, top, cover)
        found = score(kept, scores)
        line = {"company": name, "economy": company.place, "sector": SECTORS[chain.sector]}
        for tier in chain.tiers:
            covered = kept.loc[kept["tier"] == tier.number, "share"].sum()
            line[f"tier {tier.number} inputs per $1"] = tier.total
            line[f"tier {tier.number} made abroad"] = tier.foreign_share
            line[f"tier {tier.number} covered by kept sectors"] = float(covered)
            for i, value in enumerate(tier.by_economy):
                if value > 0:
                    code = chain.economies[i]
                    place = ECONOMIES.get(code, (code,))[0]
                    places.append([name, tier.number, place, value, value / tier.total])
            for i in chain.kept(tier, top, cover):
                for j, value in enumerate(tier.sector_links[i]):
                    if value > 0:
                        supplier, buyer = SECTORS[chain.sectors[i]], SECTORS[chain.sectors[j]]
                        links.append([name, tier.number, supplier, buyer, value, value / tier.total])
        for kind in ("pressure", "dependency"):
            part = found[found["kind"] == kind]
            strongest = part.loc[part["average"].idxmax()]
            line[f"strongest {kind}"] = strongest["label"] if strongest["average"] > 0 else "none rated"
        summary.append(line)
        rows.append(kept.assign(company=name))
        measures.append(found.assign(company=name))

    book = Workbook()
    about = book.active
    about.title = "About"
    kept_rule = f"sectors covering {cover:.0%} of each tier" if cover else f"the {top} largest sectors of each tier"
    lines = [
        "Upstream value chains",
        f"Traced through the {companies[0].chain.year} OECD inter-country input-output table.",
        "Values are per $1 of the company's output. Tier 1 is what it buys, tier 2 what its suppliers buy, and so on.",
        f"Kept and scored: {kept_rule}.",
        CAVEAT,
        "A sector average: every company in the same sector and economy gets the same chain.",
        *(notes or []),
        *SOURCES,
    ]
    for text in lines:
        about.append([_cell(text)])
    about.column_dimensions["A"].width = 110
    about["A1"].font = Font(bold=True, size=14)
    for cell in about["A"]:
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    overview = pd.DataFrame(summary)
    shares = tuple(c for c in overview.columns if c.endswith(("abroad", "sectors")))
    _sheet(book, "Summary", overview, shares)
    front = ["company"]
    suppliers_all = pd.concat(rows, ignore_index=True)
    _sheet(
        book,
        "Suppliers by sector",
        suppliers_all[front + [c for c in suppliers_all if c != "company"]],
        ("share", "foreign_share"),
    )
    _sheet(
        book,
        "Suppliers by economy",
        pd.DataFrame(places, columns=["company", "tier", "economy", "value", "share"]),
        ("share",),
    )
    _sheet(
        book,
        "Who sells to whom",
        pd.DataFrame(links, columns=["company", "tier", "supplier", "buyer", "value", "share of tier"]),
        ("share of tier",),
    )
    rated = pd.concat(measures, ignore_index=True).drop(columns="dimension")
    _sheet(book, "Nature ratings", rated[front + [c for c in rated if c != "company"]])
    _sheet(book, "Sector scores used", scores.reset_index())
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
