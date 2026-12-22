"""Build the website data from an OECD ICIO table, and copy the shared view into docs/.

    python scripts/build_site.py --tables path/to/icio

Writes docs/data/*.json (one file per economy), docs/chain.js, docs/chain.css, docs/preview.svg and
src/vcmap/data/sample.json. Everything on the site that is a number comes from these files.
"""

from __future__ import annotations

import argparse
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from preview import preview_svg

from vcmap.chain import Tracer
from vcmap.cli import read_companies
from vcmap.payload import chain_payload, index
from vcmap.ratings import load_scores
from vcmap.reference import ECONOMIES
from vcmap.table import find_table, read_table

ROOT = Path(__file__).resolve().parents[1]
STORY = ("FRA", "C10T12")


def write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=True, separators=(",", ":")), encoding="utf-8", newline="")


def copy_shared() -> None:
    for name in ("chain.js", "chain.css"):
        shutil.copyfile(ROOT / "src/vcmap/web" / name, ROOT / "docs" / name)


def draw_preview(folder: Path) -> None:
    story, shared = (json.loads((folder / f"{name}.json").read_text(encoding="utf-8")) for name in ("story", "index"))
    (ROOT / "docs/preview.svg").write_text(preview_svg(story, shared), encoding="utf-8", newline="")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tables", type=Path, help="folder with the ICIO CSV files; without it only the views")
    parser.add_argument("--year", type=int, default=2022)
    args = parser.parse_args()
    copy_shared()
    folder = ROOT / "docs" / "data"
    if args.tables is None:
        draw_preview(folder)
        return

    table = read_table(find_table(args.tables, args.year), args.year)
    tracer = Tracer(table)
    shared = index(table, load_scores())
    folder.mkdir(parents=True, exist_ok=True)

    def build(economy: str) -> int:
        chains = tracer.trace_many([(economy, sector) for sector in table.sectors])
        found = [chain_payload(chain) for chain in chains if chain is not None and chain.tiers[0].total > 0]
        write(folder / f"{economy}.json", found)
        return len(found)

    with ThreadPoolExecutor(max_workers=4) as pool:
        count = sum(pool.map(build, [e for e in table.economies if e != "ROW"]))
    shared["chains"] = count
    write(folder / "index.json", shared)
    write(folder / "story.json", chain_payload(tracer.trace(*STORY)))
    draw_preview(folder)

    companies = read_companies(ROOT / "examples/companies.csv")
    chains = tracer.trace_many([(economy, sector) for _, economy, sector in companies])
    sample = [
        {"name": name, "place": ECONOMIES[economy][0], "chain": chain_payload(chain)}
        for (name, economy, _), chain in zip(companies, chains, strict=True)
        if chain is not None
    ]
    shared.pop("chains")
    write(
        ROOT / "src/vcmap/data/sample.json",
        {"index": shared, "companies": sample, "notes": ["These companies are invented."]},
    )
    print(f"{count} chains in {len(table.economies) - 1} economies")


if __name__ == "__main__":
    main()
