# vcmap: what the system is

What is true now. The reasons are in [MEMORY.md](MEMORY.md).

`vcmap` traces the upstream value chain of an industry through the OECD ICIO tables, rates its suppliers with ENCORE,
and shows the result as an animated page and an Excel workbook. The website in `docs/` uses the same data format and
the same view.

## Stack

- Python 3.10 or newer, `src/` layout, hatchling. Runtime dependencies: numpy, pandas, openpyxl. Dev: pytest, ruff.
- Website: plain HTML, CSS and JavaScript in `docs/`, no build step and no external requests. GitHub Pages publishes
  the folder as it is (`pages.yml`).

## Structure

```
src/vcmap/
  reference.py   sectors, economies, ENCORE dimensions, ISIC mapping, citations
  table.py       read an ICIO CSV -> Table (recipe matrix, output, joined economies)
  chain.py       Tracer.trace -> Chain of Tiers (by sector, by economy, links)
  ratings.py     ENCORE export -> sector scores; load the bundled table
  score.py       kept suppliers and the four measures
  worldmap.py    circle map: area from output, position from geography, overlaps pushed apart
  payload.py     compact JSON for the views
  report.py      report.html and value_chains.xlsx
  cli.py         demo, trace, map, ratings
  web/           chain.js and chain.css (the shared animated view), report.html (page template)
  data/          sector_scores.csv (ENCORE, CC BY-SA 4.0), sample.json (what `vcmap demo` shows)
docs/            website; chain.js and chain.css are copies made by scripts/build_site.py; data/ is built by it too
scripts/         build_site.py, preview.py (the moving picture in the README)
tests/           fixtures hold a small made-up table and a few public ENCORE rows
```

## Behaviour

- **Tiers.** `v(1)` is the industry's column of A, `v(t) = A v(t-1)`. Links are `A diag(v(t-1))`. Values are per unit of
  the industry's output. Home means the industry's own economy.
- **China and Mexico.** The table splits them in two. `CHN` and `MEX` combine both parts, weighted by output. `CN1`,
  `CN2`, `MX1` and `MX2` can still be traced alone.
- **Kept suppliers.** Four largest sectors per tier (`--top`), or as many as reach a share (`--cover`). This affects the
  scores and the Excel file. The animated views always show four plus "Other sectors".
- **Ratings.** A sector takes the highest rating of its ENCORE activities. N/A, ND and blank count as 0.
- **Payload.** Whole numbers of 1/100,000 of output. The keys are described in `payload.chain_payload`.
- **Errors.** Wrong input ends with one line on stderr and exit code 2. A company whose industry has no output is left
  out with a warning, in the terminal and in both reports.

## Website data

`python scripts/build_site.py --tables <folder>` rebuilds `docs/data/` (one file per economy, 4 MB in all),
`docs/preview.svg` and `sample.json`. Without `--tables` it copies the shared view and redraws the preview. After any
change to `src/vcmap/web/`, run it: a test fails if the copies differ.

`docs/share.png` is the picture shown when the link is shared. It is a still of `preview.svg` with a title, made by hand.

## Tests

`pytest` needs no external data. `VCMAP_ICIO_DIR=<folder>` adds the checks against the real 2022 table.
The figures in the website text carry `data-check` attributes that `tests/test_site.py` compares with the data.
