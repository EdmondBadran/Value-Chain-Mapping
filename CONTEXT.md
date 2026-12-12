# vcmap: what the system is

Present tense. What is true right now. No history, no justification: the reasoning lives in
[MEMORY.md](MEMORY.md).

`vcmap` is a Python package and command-line tool that maps the upstream value chain of an asset (an ISIC activity
in a country) with OECD ICIO input-output tables, and scores the supplier sectors with ENCORE ratings. It writes an
Excel workbook and a self-contained HTML dashboard.

## Stack

- **Language and packaging:** Python 3.10 or newer, `src/` layout, built with hatchling. Entry point `vcmap = "vcmap.cli:main"`.
- **Runtime dependencies:** numpy, pandas, openpyxl. Nothing else. Dev extra: pytest, ruff.
- **Interfaces:** command line (`vcmap run`, `vcmap build-scores`, argparse) and the Python function `vcmap.pipeline.run`.
- **Inputs:** an assets CSV; one ICIO CSV per year supplied by the user (OECD 2025 edition, 4250 industries); an
  optional precomputed tiers CSV; the ENCORE sector score table bundled in `src/vcmap/data/` (or an ENCORE export given with `--encore`).
- **Outputs:** `value_chain.xlsx` (openpyxl, values only, no formulas) and `dashboard.html` (one file, data embedded
  as JSON, inline CSS, JavaScript and SVG, no external requests).
- **Cache:** the parsed ICIO table is stored as `icio_{year}.npz` in the cache folder (`--cache-dir`, else `VCMAP_CACHE`, else `~/.cache/vcmap`).
- **CI:** GitHub Actions. `ci.yml` runs ruff and pytest on Python 3.10 and 3.12 and a smoke run of the CLI on the
  sample assets. `pages.yml` publishes `docs/` to GitHub Pages on pushes to `main`.
- **Errors and warnings:** there is no service to monitor. Run warnings are collected in one list, printed to stderr
  and written into both reports. Missing files and invalid input end the run with exit code 2 and a one-line message.

## Folder structure

```
src/vcmap/
  schemas.py        constants (38 dimensions, 50 ICIO sectors), RunConfig, containers, column schemas
  concordance.py    ISIC Rev.4 -> ICIO sector; assets CSV reading and mapping
  icio.py           locate, read, cache and (optionally) download ICIO tables
  tiers.py          technical coefficients, tier vectors, aggregation, selection, focal resolution
  encore.py         ENCORE rating parsing and loading; sector score table build and load
  crosswalk.py      helper for the ENCORE activity -> ICIO sector maximum
  score.py          cumulative, maximum, weighted measures, totals, contributions
  pipeline.py       end-to-end run
  cli.py            argparse command line
  report_excel.py   Excel report
  report_html.py    HTML report (template in templates/dashboard.html)
  data/             bundled ENCORE-derived sector scores and ATTRIBUTION.md (CC BY-SA 4.0)
scripts/            build_sector_scores.py (ENCORE export -> sector score csv)
examples/           sample_assets.csv (six invented assets); sample_tiers_2022.csv (precomputed supplier shares for the six
                    sample focal sectors, derived from the OECD ICIO 2025 edition)
docs/               index.md (method write-up), method.svg (diagram), demo/index.html (sample dashboard); published with GitHub Pages
tests/              unit tests per module; fixtures/ (synthetic ICIO, ENCORE subset); golden/ and fixtures/golden/ (reference numbers)
.github/workflows/  ci.yml, pages.yml
```

## Data model

Every hand-off between stages is a pandas DataFrame with the exact columns defined in `schemas.py`.

```
ASSETS_IN       asset_id, asset_name, isic_code, country, weight (optional)
ASSETS_MAPPED   ASSETS_IN + division, icio_sector, area, focal      focal = "AREA_SECTOR", e.g. DNK_C10T12
TIERS           focal, tier, rank, sector, sector_name, value, share, cum_share, tier_total
                  one row per kept supplier sector; tier 1..k, rank restarts at 1 within (focal, tier)
SECTOR_SCORES   index = ICIO sector code; columns = 38 dimensions (int 0..5) + n_activities
CHAIN           asset_id, focal, tier, rank, sector, share + 38 dimension columns (int scores)
SUMMARY         asset_id, dimension, kind, cumulative, maximum, weighted, weighted_norm
                  38 rows per asset, in DIMENSIONS order
TOTALS          asset_id, kind, total_cumulative, total_maximum, total_weighted, total_weighted_norm,
                captured_share_sum, coverage_tier1..coverage_tierK      (one pressure and one dependency row per asset)
CONTRIBUTIONS   asset_id, sector, sector_name, share_sum, share_norm
```

- `DIMENSIONS` is 13 pressures followed by 25 dependencies, in the column order of the original workbook. Positional
  fixtures (lists of 38 values) rely on that order.
- `RunConfig` holds the run parameters: `year`, `tiers` (default 3), `selection` (`top_n` or `cum_threshold`), `top_n`
  (4), `cum_threshold` (0.8), `scope` (`all` or `domestic`), paths, `out_dir`, `formats`.
- ENCORE activities are loaded with `isic_code, division, group, level`, the 38 ratings as floats (NaN for N/A, ND or
  blank) and `n_nd`, the count of ND cells.

## Subsystem behaviour

**Concordance.** An ISIC code is accepted as plain digits (`1050`, `105`, `10`) or in the ENCORE style (`C_13_139`).
The division maps to one ICIO sector, except division 24 (group 241 to `C24A`, 242 to `C24B`) and division 30 (group
301 to `C301`, others to `C302T309`), which need a group. An ENCORE activity in group 243 (casting) counts towards
both `C24A` and `C24B`; as an asset code it maps to `C24A` with a warning.

**Tiers.** `A = Z / x` per column, with `1/x` set to 0 where output is zero or not finite. Tier I is the focal column of
`A`; each next tier is `A` times the previous vector (matrix-vector products only, `A^2` is never formed). A tier is summed by sector across all
areas (`scope = all`) or over the focal's area group (`domestic`; CN1 and CN2 form one group, MX1 and MX2 another).
`share = value / tier total`. Rows are ranked by share descending, then sector code ascending. `top_n` keeps the first
n rows; `cum_threshold` keeps rows up to and including the first whose cumulative share reaches the threshold. Rows
with value 0 are dropped. A focal with zero output gets no rows and a warning. `CHN` becomes `CN1`, `MEX` becomes `MX1`,
and an area missing from the table becomes `ROW`, each with a warning.

**Sector scores.** For each ICIO sector and dimension, the highest rating among the ENCORE activities mapped to the
sector. `N/A`, `ND`, `#N/A` and blank count as 0. Letter ratings (VH, H, M, L, VL) are read as 5 to 1. A sector with no
activity scores 0 everywhere, with a warning. Activities that map to no ICIO sector (for example extraterritorial
organisations) are ignored with a warning. The bundled table is written by `vcmap build-scores` with `#` comment lines at the top giving
the source, version and licence.

**Scoring.** For each asset, over its focal's kept rows *i* (share `s_i`, sector score `r_i,d`): `cumulative = sum r`,
`maximum = max r`, `weighted = sum s_i * r_i,d`, `weighted_norm = weighted / sum s_i`. Totals per kind: the sum of
cumulative, the largest maximum, the sum of weighted and the sum of weighted_norm. `coverage_tier{t}` is the sum of
kept shares in tier t and `captured_share_sum` their total. A sector missing from the score table scores 0 with one
warning. Contributions list only sectors present in the kept rows, `share_sum` summed over tiers, `share_norm =
share_sum / sum of share_sum`, sorted by `share_sum` descending then sector. Nothing is rounded. Assets that share a
focal reuse its tier rows.

**Reports.** The Excel workbook has the sheets Introduction, Value Chain Skeleton, Tier Calculations, Sector Scores,
Merged Chain and Dashboard. The HTML file has an asset selector, totals, pressure and dependency charts, the supplier
table by tier, sector contributions, warnings and the method text.

**Tests.** `pytest` runs without external data. The golden tests compare scoring with reference numbers kept in
`tests/fixtures/golden/` (three focal sectors, keyed by ICIO sector). Two groups skip unless data is supplied:
`tests/test_real_icio.py` needs `VCMAP_ICIO_DIR` (a folder with the 2022 table), and the crosswalk golden test uses
the bundled score table unless `VCMAP_ENCORE` points at an ENCORE export (optional `VCMAP_ENCORE_SHEET`). Against the October 2024
knowledge base the crosswalk reproduces 25 of the 30 reference sectors exactly; the other five (H52, C17_18, J62_63,
C24A, C24B) are pinned to known differences.

## Status

- **Done:** the full run from assets CSV to Excel and HTML reports, including the command line and the library entry
  point. Supplier tiers computed from the real 2022 ICIO table agree with the reference workbook (same sectors in the
  same order, shares within 1e-8), and the 80 % cut keeps the counts recorded in the tests. Scores agree with the
  reference workbook wherever its formulas were sound. Unit tests per module, golden tests and a clean `ruff check`.
  README, method write-up and diagram in `docs/`, CI and Pages workflows, a six-asset sample portfolio of invented assets.
  The sample runs without any download: `vcmap run --focals examples/sample_assets.csv --tiers-from
  examples/sample_tiers_2022.csv --out out` reads the precomputed supplier shares in `examples/sample_tiers_2022.csv`
  (used by the CI smoke step and the README quickstart). The demo dashboard `docs/demo/index.html` is built from the
  same sample and is published by the Pages workflow.
- **Not done:**
  - GitHub Pages must be enabled by the owner in the repository settings (Settings > Pages > Source: GitHub Actions).
    Until it is, `pages.yml` cannot publish `docs/` and the live demo link does not resolve.
  - The ICIO tables are user-supplied. They are not part of the repository and are downloaded by hand from the OECD;
    `icio_url_template` is empty by default. The download address and the OECD terms of use are not verified, because
    `oecd.org` refused automated requests.
- **Out of scope:** company-level data, absolute (size-scaled) footprints and more than one year per run.
- **Blocked:** the official ENCORE knowledge-base export format is not verified, because the download needs a login.
  The loader accepts several header spellings and letter ratings; the bundled table comes from the October 2024
  version, and a fresh export from the owner's login would confirm or refresh it.
