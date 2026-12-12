# vcmap

**Upstream value-chain mapping for nature-related materiality screening.**

Most nature-risk screens look at what a company does itself. For many sectors (food, retail, finance, real estate)
most of the exposure sits further up the supply chain, in the industries that sell to the industries that sell to
the company. `vcmap` makes that chain visible. Give it a list of assets, each with an activity code and a country.
For every asset it works out which supplier sectors matter, up to three tiers back, and rates each of them against
38 ENCORE nature pressures and dependencies. The result is an Excel workbook and a one-file HTML dashboard.

It combines two open datasets:

* the **OECD Inter-Country Input-Output (ICIO) tables**, which record what every industry in 80+ economies buys
  from every other industry, and
* **ENCORE**, which rates how strongly each economic activity depends on nature and puts pressure on it.

The scores are a sector-level screen of *potential* materiality, not a measurement of a company's actual impacts.
See [Limitations](#limitations) before drawing conclusions from them.

**Live demo:** <https://edmondbadran.github.io/Value-Chain-Mapping/demo/>, the sample dashboard, built from
[`examples/sample_assets.csv`](examples/sample_assets.csv) and published with GitHub Pages.

![How vcmap works: asset list and OECD ICIO table give supplier tiers, ENCORE ratings score them, reports follow](docs/method.svg)

## Contents

[Quickstart](#quickstart) · [Use it on your own portfolio](#use-it-on-your-own-portfolio) ·
[Inputs](#inputs) · [Outputs](#outputs) · [How it works](#how-it-works-in-plain-language) ·
[Parameters](#parameters) · [Data sources](#data-sources-and-citations) · [Limitations](#limitations) ·
[Development](#development) · [Licence](#licence)

## Quickstart

You need Python 3.10 or newer. The first run below uses the supplier tiers precomputed in `examples/`, so it needs
no downloads.

```bash
git clone https://github.com/EdmondBadran/Value-Chain-Mapping.git
cd Value-Chain-Mapping
pip install .
vcmap run --focals examples/sample_assets.csv --tiers-from examples/sample_tiers_2022.csv --out out
```

That reads six invented assets (a dairy, a pharmaceutical maker, a steelworks, a software firm, an apparel maker and
a logistics firm in six countries), and writes two files into `out/`:

* `value_chain.xlsx`, the full workbook, and
* `dashboard.html`, a single self-contained page. Open it in any browser; it makes no external requests.

## Use it on your own portfolio

1. **Download the ICIO table** for the year you want from the OECD (see [Data sources](#data-sources-and-citations)).
   Put the CSV in a folder, named `2022.csv` or with the year somewhere in the file name. The tables are large
   (about 90 MB a year) and are not redistributed here.
2. **Write your asset list** as a CSV with `asset_id`, `asset_name`, `isic_code`, `country` and optionally `weight`
   (see [Inputs](#inputs)).
3. **Run it:**

   ```bash
   vcmap run --focals my_assets.csv --year 2022 --icio-dir path/to/icio --out results
   ```

The first run parses the ICIO file and caches it (in `~/.cache/vcmap`, or wherever `--cache-dir` or the `VCMAP_CACHE`
environment variable points), so later runs start in seconds.

To keep more of the chain, cut each tier at 80 % of its total instead of keeping the four largest sectors:

```bash
vcmap run --focals my_assets.csv --year 2022 --icio-dir path/to/icio --cum-threshold 0.8
```

As a library:

```python
from pathlib import Path
from vcmap.pipeline import run
from vcmap.schemas import RunConfig

result = run(RunConfig(year=2022, icio_dir=Path("path/to/icio")), Path("my_assets.csv"))
result.totals          # one row per asset and kind (pressure, dependency)
result.summary         # cumulative, maximum and weighted per asset and dimension
result.chain           # the kept suppliers of each asset with their ratings
result.contributions   # which supplier sectors carry the chain
```

All of these are pandas DataFrames.

## Inputs

### Assets CSV

| Column | Meaning |
|---|---|
| `asset_id` | Unique identifier of the asset |
| `asset_name` | Label shown in the reports |
| `isic_code` | Economic activity, in ISIC Rev. 4. Plain digits (`1050`, `105`, `10`) or the ENCORE style (`C_13_139`, `G_46`) both work. Divisions 24 (basic metals) and 30 (other transport equipment) are split in the ICIO tables, so for those give at least the 3-digit group, such as `2410` |
| `country` | ISO 3-letter code of an economy in the ICIO table (`DNK`, `DEU`, `USA`, ...). `CHN` and `MEX` are mapped to the split areas the 2025 edition uses (`CN1`, `MX1`), and an economy that is not in the table falls back to `ROW`; both cases are reported as warnings |
| `weight` | Optional, e.g. portfolio weight. Carried through to the reports and not used in the scoring |

[`examples/sample_assets.csv`](examples/sample_assets.csv) is a complete example.

### ICIO table

One CSV per year, in the OECD layout (industry-by-industry flows for 85 areas x 50 sectors, plus the output row).
`vcmap` looks for `{year}.csv` in `--icio-dir`, or a single `.csv` whose name contains the year. Years 2016 to 2022
were used while developing the tool.

### ENCORE sector scores

A table of 50 ICIO sectors by 38 dimensions, with whole-number scores from 0 to 5, is bundled with the package
(built from the October 2024 ENCORE knowledge base, see
[`src/vcmap/data/ATTRIBUTION.md`](src/vcmap/data/ATTRIBUTION.md)). To use a different ENCORE release, export the
ratings (one row per ENCORE activity: an ISIC code and the 38 ratings) to CSV or Excel and either pass it directly
with `--encore ratings.csv`, or build a reusable table once with:

```bash
vcmap build-scores --encore ratings.csv --out my_sector_scores.csv
vcmap run ... --sector-scores my_sector_scores.csv
```

## Outputs

`value_chain.xlsx` holds values only (no formulas), in six sheets:

| Sheet | What is in it |
|---|---|
| Introduction | Method summary, the parameters of the run, sources, and any warnings |
| Value Chain Skeleton | One line per asset: its focal sector, and how much of each tier the kept suppliers cover |
| Tier Calculations | The kept supplier sectors of every asset by tier, with shares |
| Sector Scores | The ENCORE sector scores that were used |
| Merged Chain | Every kept supplier with its 38 ratings, followed by the cumulative, maximum and weighted rows |
| Dashboard | One block per asset: the three measures for each pressure and dependency, totals, and sector contributions |

`dashboard.html` shows the same results with an asset selector, bar charts for pressures and dependencies, the
supplier table by tier, and the sector contributions. The data is embedded in the file, so you can email it or open it
offline.

For every asset and each of the 38 dimensions you get three measures (defined [below](#how-it-works-in-plain-language)):

* **cumulative**: the ratings of the kept suppliers added up. High when many suppliers are exposed.
* **maximum**: the single highest rating among the kept suppliers. High when at least one supplier is highly exposed.
* **weighted**: ratings weighted by each supplier sector's share of the chain. High when the *large* suppliers are
  exposed. `weighted_norm` rescales it to the 0 to 5 rating scale so that assets can be compared.

Totals are given separately for pressures and for dependencies. `captured_share_sum` and `coverage_tier1..3` say how
much of each tier the kept suppliers represent, which is worth checking before comparing assets.

## How it works in plain language

The full write-up, with a worked example, is in [`docs/index.md`](docs/index.md). In short:

1. **Asset to sector.** The ISIC code is translated to one of the 50 ICIO sectors. With the country this gives the
   asset's *focal column* in the table, for example `DNK_C10T12` (food, beverages and tobacco in Denmark).
2. **Supplier tiers.** An input-output table records, for each industry, how much it buys from every other industry.
   Dividing each column by that industry's total output turns purchases into a *recipe*: dollars of each input per
   dollar of output (the technical coefficients, matrix A). Reading the focal column of A gives the direct suppliers,
   **tier I**. Applying A again to that result gives the suppliers of those suppliers, **tier II**, and once more
   **tier III**. Suppliers are summed by sector across all economies (or, with `--scope domestic`, within the focal
   economy only), and each sector's value is expressed as a share of the tier total.
3. **Main suppliers.** By default the four largest sectors of each tier are kept (`--top-n 4`). Alternatively
   `--cum-threshold 0.8` keeps the sectors needed to reach 80 % of each tier. The share of the tier covered is
   reported either way.
4. **ENCORE sector score.** ENCORE rates about 270 economic activities from 1 (very low) to 5 (very high) on 13
   pressures and 25 dependencies. Each ICIO sector takes, per dimension, the *highest* rating among the ENCORE
   activities that belong to it. Ratings of `N/A` (not applicable) and `ND` (no data) count as 0.
5. **Three measures.** For a dimension *d*, with kept supplier sectors *i*, supplier share *s_i* and sector score
   *r_i,d*:

   ```
   cumulative_d    = sum over i of r_i,d
   maximum_d       = max over i of r_i,d
   weighted_d      = sum over i of s_i * r_i,d
   weighted_norm_d = weighted_d / sum over i of s_i
   ```

   Totals per kind (pressures or dependencies) are the sum of the cumulative values, the largest maximum, the sum of
   the weighted values and the sum of the normalised values.

A worked example for a Danish food manufacturer on the "disturbances" pressure: the twelve kept supplier rows (four
per tier) have ratings 2, 5, 3, 3, 5, 2, 1, 3, 5, 1, 2, 5. The cumulative score is their sum, 37. The maximum is 5
(for example water transport). The weighted score is 5.07, and 3.07 after normalising by the 1.65 of share that the kept sectors
cover in total.

## Parameters

| `vcmap run` option | Default | Meaning |
|---|---|---|
| `--focals FILE` | required | Assets CSV |
| `--year YEAR` | required, or 2022 with `--tiers-from` | ICIO year to use |
| `--icio-dir DIR` | none | Folder with the ICIO CSV files |
| `--cache-dir DIR` | `~/.cache/vcmap` | Where the parsed ICIO table is cached (also `VCMAP_CACHE`) |
| `--tiers N` | 3 | Number of upstream tiers, 1 to 6 |
| `--top-n N` | 4 | Keep the N largest sectors in each tier |
| `--cum-threshold T` | off | Keep sectors up to this cumulative share of each tier (for example `0.8`). Cannot be combined with `--top-n` |
| `--scope all\|domestic` | `all` | Count suppliers from all economies, or from the focal economy only |
| `--sector-scores FILE` | bundled table | Sector score table to use |
| `--encore FILE` | none | Build sector scores from an ENCORE ratings file (CSV or Excel) instead. Cannot be combined with `--sector-scores` |
| `--tiers-from FILE` | none | Use precomputed supplier tiers and skip the ICIO table |
| `--out DIR` | `out` | Output folder |
| `--format LIST` | `xlsx,html` | Which reports to write |

`vcmap build-scores --encore FILE --out FILE [--kb-version TEXT]` writes a reusable sector score table.
`vcmap run --help` lists the same options.

## Data sources and citations

* **OECD Inter-Country Input-Output (ICIO) Database**, 2025 edition. OECD (2025) OECD Inter-Country Input-Output
  Database, <http://oe.cd/icio>. The tables are not included in this repository; download them from the OECD and check
  the terms of use there.
* **ENCORE** (Exploring Natural Capital Opportunities, Risks and Exposure). ENCORE Partners (Global Canopy, UNEP FI,
  and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital Opportunities, Risks and Exposure. [On-line], October 2024
  version, Cambridge, UK: the ENCORE Partners. Available at: <https://encorenature.org>. DOI:
  <https://doi.org/10.34892/dz3x-y059>. Licensed under CC BY-SA 4.0. The bundled sector score table is an adaptation of
  the ENCORE ratings and is shared under the same licence.
* **The three measures.** Reporting a cumulative, a maximum and a weighted score for the upstream chain comes from the
  research paper *Making value-chain risk visible: Extending ENCORE for systemic insights* (H. Funke, 2025). `vcmap`
  extends it by weighting each supplier with its share of the chain taken from the ICIO tables.

## Limitations

* **Potential, not actual.** ENCORE rates how material a pressure or dependency can be for an *activity*. A score says
  where to look first. It says nothing about what a specific company does, how it manages its suppliers, or where
  its suppliers operate.
* **Sector level.** All firms in a sector share the same supplier recipe, and each ICIO sector (50 of them) stands
  for many ENCORE activities, of which the highest rating is used. Broad sectors such as professional services or
  wholesale trade are therefore coarse.
* **Per unit of output, not absolute.** Tiers describe the composition of the chain for one unit of output. They do
  not scale with the size of the asset, and the scores are not tonnes, hectares or money.
* **`ND` and `N/A` count as 0.** Missing ENCORE data therefore lowers a score. A 0 means "no rating", not "no
  relationship with nature".
* **Cut-off effects.** `cumulative` grows with the number of suppliers kept, so compare assets only under the same
  selection settings. `weighted` depends on how much of the chain is covered; use `weighted_norm` to compare assets
  with different coverage.
* **One year, fixed structure.** The supply structure is that of the chosen ICIO year. Where a sector buys from is
  an average across all firms and countries of supply.

## Validation

The tool grew out of an Excel and R workbook. The supplier shares reproduce the workbook to the 8 decimals it
stored. Given the workbook's own sector ratings, the cumulative and maximum scores reproduce it exactly. Three errors
found in the workbook (an absolute cell reference in the weighted formula, a total that multiplied two measures, and
gaps in the ENCORE-to-ICIO sector mapping) are corrected here, so a few scores differ from the workbook on purpose. The
golden tests in `tests/golden/` pin both the corrected values and the size of each difference;
[MEMORY.md](MEMORY.md) records the decisions.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

The test suite runs without any external data. Two groups of tests use data you provide and are skipped otherwise:

* `VCMAP_ICIO_DIR=path/to/icio pytest tests/test_real_icio.py` checks the supplier tiers against the real 2022 table.
* `VCMAP_ENCORE=path/to/ratings.xlsx pytest tests/golden/test_golden_crosswalk.py` rebuilds the sector scores from an
  ENCORE export (add `VCMAP_ENCORE_SHEET` to name a sheet). Without that variable, those tests use the bundled
  sector table.

Project notes: [CONTEXT.md](CONTEXT.md) describes the system as it is, and [MEMORY.md](MEMORY.md) records why it is that way.

## Licence

The code is released under the [MIT licence](LICENSE). Data derived from ENCORE (the sector score table in
`src/vcmap/data/` and the ratings in `tests/fixtures/`) is licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); see
[`src/vcmap/data/ATTRIBUTION.md`](src/vcmap/data/ATTRIBUTION.md). The OECD ICIO tables are not part of this
repository and remain subject to the OECD's terms. `examples/sample_tiers_2022.csv` is derived from the OECD ICIO 2025
edition (OECD (2025) OECD Inter-Country Input-Output Database, <http://oe.cd/icio>); it holds only derived supplier
shares for six sample sectors, not the OECD tables.

Built by Edmond Badran.
