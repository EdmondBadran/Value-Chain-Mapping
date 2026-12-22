"""Command line: demo, trace, map, ratings."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from importlib.resources import files
from pathlib import Path

from vcmap import __version__
from vcmap.chain import Chain, Tracer
from vcmap.payload import chain_payload, index
from vcmap.ratings import build_scores, load_scores, write_scores
from vcmap.reference import ECONOMIES, SHORT_NAMES, sector_of
from vcmap.report import Company, html_page, write_excel
from vcmap.table import find_table, read_table

COLUMNS = ("name", "activity", "country")


def read_companies(path: Path) -> list[tuple[str, str, str]]:
    """(name, economy, sector) per line of a CSV with the columns name, activity and country."""
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        titles = [title.strip().lower() for title in next(reader, [])]
        missing = [c for c in COLUMNS if c not in titles]
        if missing:
            raise ValueError(f"{path.name}: missing column {', '.join(missing)}; it needs {', '.join(COLUMNS)}")
        found = []
        for row in reader:
            cells = [cell.strip() for cell in row]
            if not any(cells):
                continue
            try:
                if len(cells) < len(titles) or any(cells[len(titles) :]):
                    raise ValueError(f"{len(cells)} values for {len(titles)} columns; put names with a comma in quotes")
                name, activity, country = (cells[titles.index(c)] for c in COLUMNS)
                if not name or not country:
                    raise ValueError("name and country cannot be empty")
                found.append((name, country.upper(), sector_of(activity)))
            except ValueError as exc:
                raise ValueError(f"{path.name}, line {reader.line_num}: {exc}") from None
    if not found:
        raise ValueError(f"{path.name}: no companies in the file")
    return found


def outline(chain: Chain) -> str:
    """The chain as indented text for the terminal."""
    place = ECONOMIES.get(chain.economy, (chain.economy,))[0]
    lines = [f"{SHORT_NAMES[chain.sector]} in {place}, {chain.year}"]
    for tier in chain.tiers:
        if not tier.total > 0:
            lines.append(f"\nTier {tier.number}: nothing bought")
            continue
        lines.append(
            f"\nTier {tier.number}: ${tier.total:.2f} of inputs per $1.00 sold, {tier.foreign_share:.0%} made abroad"
        )
        for i in chain.kept(tier):
            share = tier.by_sector[i] / tier.total
            lines.append(f"  {SHORT_NAMES[chain.sectors[i]]:<18}{share:>5.0%}  {'#' * round(share * 60)}")
    return "\n".join(lines)


def _demo(args: argparse.Namespace) -> list[Path]:
    data = json.loads((files("vcmap") / "data" / "sample.json").read_text(encoding="utf-8"))
    path = args.out / "report.html"
    args.out.mkdir(parents=True, exist_ok=True)
    path.write_text(html_page(data), encoding="utf-8")
    return [path]


def _write(args: argparse.Namespace, wanted: list[tuple[str, str, str]]) -> list[Path]:
    scores = load_scores(args.ratings)
    table = read_table(find_table(args.tables, args.year), args.year)
    tracer = Tracer(table)
    for name, economy, sector in wanted:
        try:
            tracer.members(economy, sector)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from None
    notes: list[str] = []
    companies: list[Company] = []
    chains = tracer.trace_many([(economy, sector) for _, economy, sector in wanted], args.tiers)
    for (name, economy, sector), chain in zip(wanted, chains, strict=True):
        if chain is None:
            notes.append(f"{name} is left out: {economy}_{sector} has no output in the {args.year} table.")
        else:
            companies.append(Company(name, chain))
    for note in notes:
        print(f"warning: {note}", file=sys.stderr)
    if not companies:
        raise ValueError("none of the companies has a chain in this table")
    args.out.mkdir(parents=True, exist_ok=True)
    page, book = args.out / "report.html", args.out / "value_chains.xlsx"
    data = {
        "index": index(table, scores),
        "companies": [{"name": c.name, "place": c.place, "chain": chain_payload(c.chain)} for c in companies],
        "notes": notes,
    }
    page.write_text(html_page(data), encoding="utf-8")
    write_excel(companies, scores, book, top=args.top, cover=args.cover, notes=notes)
    if args.command == "trace":
        print(outline(companies[0].chain) + "\n")
    return [page, book]


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _fraction(text: str) -> float:
    value = float(text)
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError("must be above 0 and at most 1, for example 0.8")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vcmap", description="Trace upstream value chains through OECD tables.")
    parser.add_argument("--version", action="version", version=f"vcmap {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    out = argparse.ArgumentParser(add_help=False)
    out.add_argument("--out", type=Path, default=Path("out"), metavar="DIR", help="output folder (default: out)")
    run = argparse.ArgumentParser(add_help=False, parents=[out])
    run.add_argument("--tables", type=Path, required=True, metavar="DIR", help="folder with the OECD ICIO CSV files")
    run.add_argument("--year", type=int, default=2022, help="table year (default: 2022)")
    run.add_argument("--tiers", type=_positive, default=3, choices=range(1, 7), metavar="1-6", help="default: 3")
    run.add_argument("--ratings", type=Path, metavar="CSV", help="your own sector scores, from `vcmap ratings`")
    cut = run.add_mutually_exclusive_group()
    cut.add_argument("--top", type=_positive, default=4, metavar="N", help="Excel: score the N largest sectors a tier")
    cut.add_argument("--cover", type=_fraction, metavar="SHARE", help="Excel: score sectors up to this share, e.g. 0.8")

    commands.add_parser("demo", parents=[out], help="write a sample report; needs no downloads")
    trace = commands.add_parser("trace", parents=[run], help="trace one industry, e.g. `vcmap trace FRA 1050`")
    trace.add_argument("country", help="economy code, e.g. FRA")
    trace.add_argument("activity", help="ISIC Rev. 4 code (1050) or ICIO sector (C10T12)")
    many = commands.add_parser("map", parents=[run], help="trace every company in a CSV")
    many.add_argument("companies", type=Path, help="CSV with the columns name, activity, country")
    rate = commands.add_parser("ratings", help="build sector scores from an ENCORE export")
    rate.add_argument("encore", type=Path, help="ENCORE ratings, CSV or Excel")
    rate.add_argument("--sheet", help="sheet name, if the workbook has several")
    rate.add_argument("--out", type=Path, default=Path("sector_scores.csv"), metavar="CSV")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "demo":
            written = _demo(args)
        elif args.command == "trace":
            sector = sector_of(args.activity)
            economy = args.country.strip().upper()
            place = ECONOMIES.get(economy, (economy,))[0]
            written = _write(args, [(f"{SHORT_NAMES[sector]}, {place}", economy, sector)])
        elif args.command == "map":
            written = _write(args, read_companies(args.companies))
        else:
            table, unplaced = build_scores(args.encore, args.sheet)
            if unplaced:
                print(f"warning: no OECD sector for {', '.join(unplaced)}; left out", file=sys.stderr)
            write_scores(table, args.out)
            written = [args.out]
    except (OSError, ValueError) as exc:
        print(f"vcmap: {exc}", file=sys.stderr)
        return 2
    for path in written:
        print(f"wrote {path}")
    return 0
