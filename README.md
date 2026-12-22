# Value chain mapping

I map value chains with multi-regional input-output (MRIO) tables: public records of what every industry buys from
every other, across 80 economies. This repository shows how, with an animated example and a Python tool you can use on
your own companies.

**[Open the animated example](https://edmondbadran.github.io/Value-Chain-Mapping/)**

Supplies flow from left to right, towards an invented food company in France. Orange comes from France and pink from
abroad. The further back you trace, the larger the foreign share.

[![Supplies flowing through three steps of suppliers to an invented French food company](docs/preview.svg)](https://edmondbadran.github.io/Value-Chain-Mapping/)

> I developed this method while working for a financial institution. That work is covered by an NDA, so this example
> uses an invented company and public data.

## What the example shows

Maison Exemple is an invented food producer in France. Its direct suppliers look local, but the chain behind them does
not:

| | Direct suppliers | Their suppliers | Third step |
|---|---|---|---|
| From abroad | 19% | 36% | 49% |

It also shows where the pressure on nature sits. On land use, food production itself is rated 2 out of 5. Farming, its
largest supplier, is rated 5. A check of the company alone would miss that.

On the site you can pick any of 3,879 industries and see its chain by sector, on a map, or coloured by its ratings.

## Map your own companies

You need Python 3.10 or newer.

```bash
pip install git+https://github.com/EdmondBadran/Value-Chain-Mapping.git
vcmap demo
```

`vcmap demo` writes a sample report to `out/report.html` and needs no data. For your own companies:

1. Download the yearly CSV files of the [OECD ICIO tables](http://oe.cd/icio) into a folder, here `icio`. Each year is
   about 90 MB, and the files are not included here.
2. List your companies in a CSV. The activity is an [ISIC Rev. 4](https://unstats.un.org/unsd/classifications/Econ/isic)
   code and the country a three-letter code. Keep the leading zero of farming and mining codes, such as `0141`:

   ```csv
   name,activity,country
   My supplier,1050,FRA
   My carmaker,2910,DEU
   ```

3. Trace them:

   ```bash
   vcmap map companies.csv --tables icio
   ```

You get two files in `out/`:

- `report.html`, an animated page with every company. It is a single file that works offline, so you can email it.
- `value_chains.xlsx`, with suppliers by sector and by economy, who sells to whom, and all ratings.

| Command | What it does |
|---|---|
| `vcmap demo` | Writes the sample report |
| `vcmap trace FRA 1050 --tables icio` | Traces one industry and prints its chain |
| `vcmap map companies.csv --tables icio` | Traces every company in a list |
| `vcmap ratings encore.xlsx` | Builds sector scores from your own ENCORE export, for use with `--ratings` |

`vcmap map --help` lists the options: table year, number of tiers (1 to 6), and how many
sectors to score in the Excel file. The animated page always rates the four largest.

From Python:

```python
from pathlib import Path
from vcmap.chain import Tracer
from vcmap.table import read_table

tracer = Tracer(read_table(Path("icio/2022.csv"), 2022))
chain = tracer.trace("FRA", "C10T12")
[round(tier.foreign_share, 2) for tier in chain.tiers]   # [0.19, 0.36, 0.49]
```

## How it works

1. **From company to industry.** The activity code and country pick one of the 4,250 industries in the OECD table, such
   as food production in France.
2. **From purchases to a recipe.** Dividing what an industry buys by what it produces gives its recipe: the inputs
   needed for $1 of output. All recipes together form the matrix *A*.
3. **Step upstream.** The industry's own column of *A* is tier 1. Multiplying by *A* gives tier 2, the inputs of those
   suppliers, and again for tier 3:

   *v₁ = A[:, company]*, *v₂ = A v₁*, *v₃ = A v₂*

4. **See who sells to whom.** *A · diag(vₜ₋₁)* holds every sale from tier *t* to the tier below. Adding it up by sector
   or by economy gives the two views on the site.
5. **Rate the suppliers.** [ENCORE](https://encorenature.org) rates how strongly each activity presses on nature (13
   pressures) and depends on it (25 dependencies), from 1 to 5. Each sector takes the highest rating of its activities.
   The four largest sectors of each tier are then combined into four measures: cumulative, maximum, weighted, and the
   weighted average.

China and Mexico are published in two parts each. They are joined here, weighted by output.

## Limits

- **Potential materiality at sector level, per unit of output.** It describes the average company in an industry. It
  shows where to look first, and says nothing about how a named company behaves.
- Ratings of N/A and ND (no data) count as 0. A 0 means there is no rating, not that there is no effect.
- Only the largest sectors of each tier are rated. The Excel file states how much of each tier they cover. In the
  averages, a tier counts by that covered share, not by its size, so tier 3 weighs more than its value alone would.
- Sectors are broad, and taking the highest rating can overstate a mixed one.

## Checks

- Supplier shares match a direct matrix calculation on the OECD table to 12 decimals for three industries.
- The scoring is tested against results worked out by hand.
- Every tier adds up to the same total by sector, by economy and by link.
- The figures in the website's story are tested against its data files.

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

With the 2022 OECD table in a folder, `VCMAP_ICIO_DIR=path/to/folder pytest` also checks the results against it, and
`python scripts/build_site.py --tables path/to/folder` rebuilds the website data.

## Sources and licence

- OECD (2025) OECD Inter-Country Input-Output Database, <http://oe.cd/icio>. This is an adaptation of an original work
  by the OECD. The opinions expressed and arguments employed in this adaptation should not be reported as representing
  the official views of the OECD or of its Member countries.
- ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital Opportunities,
  Risks and Exposure. October 2024 version, Cambridge, UK: the ENCORE Partners. <https://encorenature.org>,
  <https://doi.org/10.34892/dz3x-y059>. CC BY-SA 4.0.
- The cumulative, maximum and weighted measures follow *Making value-chain risk visible: Extending ENCORE for systemic
  insights* (H. Funke, 2025), extended with supplier shares from the OECD tables.

The code is under the [MIT licence](LICENSE). The ENCORE-derived scores, including those in `docs/data/`, are under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); see [the attribution](src/vcmap/data/ATTRIBUTION.md).

Built by Edmond Badran.
