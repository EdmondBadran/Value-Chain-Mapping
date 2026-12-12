"""Build the ICIO sector score table from an ENCORE knowledge-base file.

    python scripts/build_sector_scores.py --encore <file.csv|file.xlsx> --out <sector_scores.csv>

The table holds, for each of the 50 OECD ICIO sectors and each of the 38 ENCORE dimensions, the highest
rating among the ENCORE activities in that sector (N/A, ND and blank count as 0). The csv starts with
`#` comment lines giving the source and the CC BY-SA 4.0 attribution.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from vcmap.encore import build_sector_scores, load_encore, write_sector_scores


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--encore", required=True, type=Path, help="ENCORE knowledge-base file (csv or xlsx)")
    parser.add_argument("--sheet", help="sheet name when the workbook has more than one sheet with ENCORE headers")
    parser.add_argument("--out", required=True, type=Path, help="csv file to write")
    parser.add_argument(
        "--version",
        default="version not stated",
        help="ENCORE knowledge-base version for the header, e.g. 'October 2024 version'",
    )
    args = parser.parse_args(argv)

    warnings: list[str] = []
    activities = load_encore(args.encore, sheet=args.sheet)
    scores = build_sector_scores(activities, warnings)
    write_sector_scores(scores, args.out, version=args.version)

    for message in warnings:
        print(f"warning: {message}", file=sys.stderr)
    print(f"{len(activities)} activities -> {len(scores)} sectors, written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
