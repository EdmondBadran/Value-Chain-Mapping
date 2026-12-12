"""Command line: `vcmap run ...` and `vcmap build-scores ...`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from vcmap import __version__
from vcmap.schemas import RunConfig, RunResult

DEFAULT_YEAR_WITH_TIERS = 2022
FORMATS = ("xlsx", "html")


def _tiers_arg(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an integer") from None
    if not 1 <= value <= 6:
        raise argparse.ArgumentTypeError("must be between 1 and 6")
    return value


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an integer") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _threshold(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError("must be above 0 and at most 1")
    return value


def _formats(text: str) -> tuple[str, ...]:
    chosen = tuple(dict.fromkeys(p.strip().lower() for p in text.split(",") if p.strip()))
    bad = [f for f in chosen if f not in FORMATS]
    if bad or not chosen:
        raise argparse.ArgumentTypeError(f"formats must be a comma-separated subset of {', '.join(FORMATS)}")
    return chosen


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vcmap",
        description="Map a company's upstream value chain with OECD ICIO tables and score it with ENCORE ratings.",
    )
    parser.add_argument("--version", action="version", version=f"vcmap {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{run,build-scores}")

    run = sub.add_parser("run", help="run the value chain analysis and write the reports")
    run.add_argument(
        "--focals",
        required=True,
        type=Path,
        metavar="FILE",
        help="assets csv (asset_id, asset_name, isic_code, country[, weight])",
    )
    run.add_argument("--year", type=int, help="ICIO year; required unless --tiers-from is given (then 2022)")
    run.add_argument(
        "--tiers", type=_tiers_arg, default=3, metavar="N", help="number of upstream tiers, 1 to 6 (default 3)"
    )
    select = run.add_mutually_exclusive_group()
    select.add_argument(
        "--top-n", type=_positive_int, metavar="N", help="keep the N largest sectors per tier (default 4)"
    )
    select.add_argument(
        "--cum-threshold",
        type=_threshold,
        metavar="T",
        help="keep sectors up to this cumulative share per tier, e.g. 0.8",
    )
    run.add_argument(
        "--scope",
        choices=("all", "domestic"),
        default="all",
        help="suppliers from all economies or the focal economy only",
    )
    run.add_argument("--icio-dir", type=Path, metavar="DIR", help="folder holding the ICIO csv files")
    run.add_argument("--cache-dir", type=Path, metavar="DIR", help="folder for the parsed-table cache")
    scores = run.add_mutually_exclusive_group()
    scores.add_argument(
        "--sector-scores", type=Path, metavar="FILE", help="sector score table (csv); default is the bundled table"
    )
    scores.add_argument(
        "--encore", type=Path, metavar="FILE", help="ENCORE ratings (csv or xlsx); scores are built on the fly"
    )
    run.add_argument(
        "--encore-sheet",
        metavar="NAME",
        help="sheet to read when the --encore workbook has several sheets with ENCORE headers",
    )
    run.add_argument("--tiers-from", type=Path, metavar="FILE", help="precomputed tiers csv; skips the ICIO table")
    run.add_argument("--out", type=Path, default=Path("out"), metavar="DIR", help="output folder (default out)")
    run.add_argument(
        "--format",
        type=_formats,
        default=FORMATS,
        metavar="LIST",
        dest="formats",
        help="comma-separated: xlsx,html (default both)",
    )

    build = sub.add_parser("build-scores", help="build the sector score table from an ENCORE ratings file")
    build.add_argument("--encore", required=True, type=Path, metavar="FILE", help="ENCORE ratings (csv or xlsx)")
    build.add_argument(
        "--sheet",
        metavar="NAME",
        help="sheet to read when the workbook has several sheets with ENCORE headers",
    )
    build.add_argument("--out", required=True, type=Path, metavar="FILE", help="csv file to write")
    build.add_argument(
        "--kb-version",
        default="version not stated",
        metavar="TEXT",
        help="ENCORE knowledge-base version for the file header, e.g. 'October 2024 version'",
    )
    return parser


def _config_from_args(args: argparse.Namespace, parser: argparse.ArgumentParser) -> RunConfig:
    year = args.year
    if year is None:
        if args.tiers_from is None:
            parser.error("--year is required unless --tiers-from is given")
        year = DEFAULT_YEAR_WITH_TIERS
    if args.encore_sheet is not None and args.encore is None:
        parser.error("--encore-sheet only applies together with --encore")
    selection_kwargs: dict[str, object] = {}
    if args.cum_threshold is not None:
        selection_kwargs = {"selection": "cum_threshold", "cum_threshold": args.cum_threshold}
    elif args.top_n is not None:
        selection_kwargs = {"selection": "top_n", "top_n": args.top_n}
    return RunConfig(
        year=year,
        tiers=args.tiers,
        scope=args.scope,
        icio_dir=args.icio_dir,
        cache_dir=args.cache_dir,
        sector_scores_path=args.sector_scores,
        encore_path=args.encore,
        encore_sheet=args.encore_sheet,
        out_dir=args.out,
        formats=tuple(args.formats),
        **selection_kwargs,
    )


def _say(message: str) -> None:
    print(message, file=sys.stderr)


def _summarise(result: RunResult, written: list[Path]) -> None:
    n_assets = len(result.assets)
    n_focals = result.assets["focal"].nunique()
    _say(
        f"vcmap: {n_assets} asset(s), {n_focals} focal column(s), "
        f"year {result.config.year}, {result.config.tiers} tier(s)"
    )
    for path in written:
        _say(f"vcmap: wrote {path}")
    for message in result.warnings:
        _say(f"warning: {message}")


def _require_file(path: Path | None, what: str) -> None:
    if path is not None and not path.is_file():
        raise FileNotFoundError(f"{what} not found: {path}")


def _run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    from vcmap import pipeline, report_excel, report_html

    cfg = _config_from_args(args, parser)
    _require_file(args.focals, "assets file")
    _require_file(args.tiers_from, "tiers file")
    _require_file(args.sector_scores, "sector score file")
    _require_file(args.encore, "ENCORE file")
    if args.icio_dir is not None and not args.icio_dir.is_dir():
        raise FileNotFoundError(f"ICIO folder not found: {args.icio_dir}")
    result = pipeline.run(cfg, args.focals, tiers_from=args.tiers_from)

    written: list[Path] = []
    if "xlsx" in cfg.formats:
        written.append(report_excel.write_excel(result, cfg.out_dir / "value_chain.xlsx"))
    if "html" in cfg.formats:
        written.append(report_html.write_html(result, cfg.out_dir / "dashboard.html"))
    _summarise(result, written)
    return 0


def _build_scores(args: argparse.Namespace) -> int:
    from vcmap import encore

    _require_file(args.encore, "ENCORE file")
    warnings: list[str] = []
    activities = encore.load_encore(args.encore, sheet=args.sheet)
    table = encore.build_sector_scores(activities, warnings)
    out = encore.write_sector_scores(table, args.out, version=args.kb_version)
    _say(f"vcmap: wrote {out} ({len(table)} sectors from {len(activities)} activities)")
    for message in dict.fromkeys(warnings):
        _say(f"warning: {message}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _run(args, parser)
        return _build_scores(args)
    except (FileNotFoundError, ValueError) as exc:
        _say("vcmap: error: " + " ".join(str(exc).split()))
        return 2


if __name__ == "__main__":
    sys.exit(main())
