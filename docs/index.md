---
layout: default
title: vcmap, the method
---

# vcmap: the method in detail

`vcmap` screens the *upstream* value chain of an asset for nature-related materiality. This page explains each step
and the maths behind it, with two small examples. The short version is in the project
[README](https://github.com/EdmondBadran/Value-Chain-Mapping#readme).

**Live demo:** [the sample dashboard](https://edmondbadran.github.io/Value-Chain-Mapping/demo/), built from
`examples/sample_assets.csv` and published with GitHub Pages.

![Pipeline: assets and the ICIO table give supplier tiers, ENCORE ratings score them, reports follow](method.svg)

## The question

ENCORE tells you, for an economic activity, how strongly it puts pressure on nature (13 pressures such as GHG
emissions, water use or land use) and depends on nature (25 dependencies such as water supply, pollination or flood
mitigation). It rates the activity itself. It does not tell you who supplies that activity, and for many assets the
exposure sits in the suppliers.

The OECD Inter-Country Input-Output (ICIO) tables describe how industries buy from one another. Combining the two
answers a screening question: *which supplier sectors make up the chain behind this asset, and how exposed to nature
are they?*

The output is a sector-level screen of **potential** materiality. It does not measure the impacts of a particular
company.

## Step 1: from asset to focal sector

Each asset has an ISIC Rev. 4 code and a country. The ICIO tables use 50 sectors that group ISIC divisions, for example
divisions 10 to 12 form `C10T12` (food products, beverages and tobacco) and division 68 is `L` (real estate).
`vcmap` translates the code with a fixed concordance. Two divisions are split in the ICIO sector list: division 24
(group 241 is `C24A`, basic iron and steel; group 242 is `C24B`, non-ferrous metals) and division 30 (group 301 is
`C301`, ships and boats; the other groups are `C302T309`). For these the asset's code has to include the group.

The asset's *focal column* is the country and sector together, written `AREA_SECTOR`, for instance `DNK_C10T12`.
In the 2025 edition of the tables China and Mexico appear as two split areas each (`CN1`, `CN2`, `MX1`, `MX2`); an
asset in `CHN` or `MEX` is therefore assigned to the first of the pair, with a warning. An economy that is not in the
table falls back to `ROW` (rest of the world), also with a warning.

Several assets in the same sector and country share one focal column, so the tiers are computed once and reused.

## Step 2: supplier tiers

Let `Z[i, j]` be the value (USD million, current prices) that industry *i* sold to industry *j* in the chosen year,
and `x[j]` the total output of industry *j*. The **technical coefficient matrix** is

```
A[i, j] = Z[i, j] / x[j]
```

Column *j* of A is the average purchasing recipe of industry *j*: how much input from each industry is used per unit
of output. Where `x[j]` is zero the column is set to zero.

For a focal column *f*:

```
tier I   = A[:, f]            direct suppliers
tier II  = A  @  (tier I)     suppliers of the direct suppliers
tier III = A  @  (tier II)    one step further
```

This is the focal column of A, A squared and A cubed, but `vcmap` never forms those matrices. It repeats one
matrix-vector product per tier, which keeps the 4250 x 4250 table cheap to handle.

Each tier is a vector over the 4250 country-sector pairs. It is summed by sector across all economies (the default,
`--scope all`) or only over the focal economy (`--scope domestic`), giving one value per sector. The **share** of a
sector is its value divided by the sum over all 50 sectors of that tier:

```
share(sector, tier) = value(sector, tier) / sum of value over all sectors in the tier
```

Shares are per unit of the focal sector's output. They describe the *composition* of the chain, and the absolute size
of the asset plays no role.

### A small example

Three sectors: Farm (F), Factory (M) and Shop (S). The table shows what each sector (row) sold to each sector (column),
and below it the output of the column sector:

| sold by \ bought by | F | M | S |
|---|---|---|---|
| F | 0 | 40 | 0 |
| M | 10 | 0 | 30 |
| S | 5 | 10 | 0 |
| **output x** | 100 | 200 | 150 |

Dividing each column of the flows by that sector's output gives

```
        F      M      S
F     0.00   0.20   0.00
M     0.10   0.00   0.20
S     0.05   0.05   0.00
```

With the Factory as focal sector, tier I is the column M: Farm 0.20, Factory 0, Shop 0.05. Its shares are 80 % Farm and
20 % Shop. Applying A to that vector gives tier II: Farm 0, Factory 0.03, Shop 0.01, which is 75 % Factory and 25 % Shop.
Applying A again gives tier III: Farm 0.006, Factory 0.002, Shop 0.0015, which is 63 %, 21 % and 16 %. A sector can
appear in several tiers, and the focal sector can be its own supplier, as the Factory is in tier II.

## Step 3: keep the main suppliers

A chain over 50 sectors is long, so each tier is cut down. Sectors are ranked by share, largest first, with ties broken
by sector code. Two cuts are available:

* **Top N** (the default, `--top-n 4`): keep the first four. Four sectors do not always cover the same part of the
  chain. For the Danish food manufacturer used below they cover 72 % of tier I, 51 % of tier II and 42 % of tier III.
* **Cumulative threshold** (`--cum-threshold 0.8`): keep sectors until their shares add up to at least 80 % of the
  tier, including the sector that crosses the line. This keeps 6, 12 and 15 sectors in tiers I, II and III for the same
  manufacturer.

The coverage of each tier is reported as `coverage_tier1`, `coverage_tier2`, ... and their sum as
`captured_share_sum`, so you can always see how much of the chain the scores are based on.

## Step 4: ENCORE scores per sector

ENCORE rates each economic activity (271 in the October 2024 knowledge base) on 38 dimensions, from 1 (very low) to 5
(very high). Some cells have no rating: `N/A` (not applicable) and `ND` (no data). These count as 0.

An ICIO sector contains several ENCORE activities, so `vcmap` takes, for each dimension, the **highest** rating among
the activities in the ISIC divisions of that sector. For example, sector `H50` (water transport) holds the ENCORE
activities for sea and coastal and for inland water transport, and the sector score on each dimension is the larger of
the two. The casting group of division 24 (ISIC 243) counts towards both `C24A` and `C24B`. A sector with no ENCORE
activity scores 0 everywhere, and a warning says so.

Using the maximum is deliberate: it keeps the screen conservative, so that a sector is flagged if any of its main
activities is highly exposed.

## Step 5: three measures

For one asset and one dimension *d*, let the kept supplier rows be *i* (up to four per tier, across the tiers), with
share *s_i* and sector score *r_i,d*:

```
cumulative_d    = sum over i of r_i,d
maximum_d       = max over i of r_i,d
weighted_d      = sum over i of s_i * r_i,d
weighted_norm_d = weighted_d / sum over i of s_i
```

* *Cumulative* counts exposure: how many of the kept suppliers are rated, and how highly.
* *Maximum* is the worst case among the kept suppliers.
* *Weighted* gives large supplier sectors more say. A rating of 5 in a sector that makes up a fifth of the chain
  counts for much more than a 5 in a sector that makes up a fiftieth.
* *Weighted (normalised)* divides by the share that was kept, which puts the number back on the 0 to 5 rating scale and
  makes assets with different coverage comparable.

A sector that appears in several tiers counts once per tier in all four formulas.

**Totals** are given separately for the 13 pressures and the 25 dependencies:

```
total_cumulative    = sum over d of cumulative_d
total_maximum       = max over d of maximum_d
total_weighted      = sum over d of weighted_d
total_weighted_norm = sum over d of weighted_norm_d
```

**Sector contribution** shows which sectors carry the chain: `share_sum` adds up a sector's kept shares over the tiers,
and `share_norm` rescales those so that they add up to 1.

### Worked example

A Danish food manufacturer (focal `DNK_C10T12`), the "disturbances" pressure (noise, light and similar):

| Tier | Rank | Supplier sector | Share | Rating |
|---|---|---|---|---|
| I | 1 | G, wholesale and retail trade | 0.216 | 2 |
| I | 2 | H50, water transport | 0.212 | 5 |
| I | 3 | A01, agriculture and hunting | 0.179 | 3 |
| I | 4 | C10T12, food, beverages and tobacco | 0.112 | 3 |
| II | 1 | H50, water transport | 0.158 | 5 |
| II | 2 | G, wholesale and retail trade | 0.155 | 2 |
| II | 3 | H52, warehousing and transport support | 0.128 | 1 |
| II | 4 | A01, agriculture and hunting | 0.072 | 3 |
| III | 1 | H50, water transport | 0.128 | 5 |
| III | 2 | H52, warehousing and transport support | 0.123 | 1 |
| III | 3 | G, wholesale and retail trade | 0.114 | 2 |
| III | 4 | C19, coke and refined petroleum | 0.054 | 5 |

* cumulative = 2 + 5 + 3 + 3 + 5 + 2 + 1 + 3 + 5 + 1 + 2 + 5 = **37**
* maximum = **5**
* weighted = 0.216 x 2 + 0.212 x 5 + 0.179 x 3 + ... + 0.054 x 5 = **5.07** (from the unrounded shares)
* the kept shares add up to 1.650, so weighted (normalised) = 5.07 / 1.650 = **3.07**

(The shares above are rounded to three decimals; the tool uses the full precision.)

## Settings that change the result

| Setting | Effect |
|---|---|
| `--tiers` (1 to 6) | How far back the chain is followed. Later tiers are more diffuse |
| `--top-n` or `--cum-threshold` | How many supplier sectors are kept per tier. `cumulative` grows with the number kept, so it is only comparable under the same setting |
| `--scope` | `all` counts suppliers in every economy, `domestic` only in the focal economy |
| `--year` | The ICIO table year, which fixes the supply structure |
| ENCORE release | Another knowledge-base release changes the sector scores |

## What the numbers mean, and do not mean

* A score describes the **potential** materiality of the sectors in the chain, as ENCORE rates them. It is a place to
  start a conversation with a company, or to compare the structure of assets. It is not an estimate of harm.
* Everything is **per unit of output and at sector level**. Two companies in the same sector and country get the same
  chain, whatever their suppliers, sourcing policies or size.
* **`ND` and `N/A` count as 0**, which lowers scores where ENCORE has not yet rated an activity.
* Averages hide structure: 50 sectors stand for the whole economy, so broad sectors (trade, professional services)
  mix activities with very different exposure, and the maximum rule rates them by their most exposed activity.

## Reproducing the numbers

The golden tests in `tests/golden/` check the scoring against numbers stored from the original Excel workbook for three
focal sectors, and `tests/test_real_icio.py` checks the tiers against the real 2022 ICIO table when you have it. The
choices behind the method, and the three errors in the original workbook that were corrected on the way, are recorded in
the project's MEMORY.md.

## Sources

* OECD (2025) OECD Inter-Country Input-Output Database, <http://oe.cd/icio> (2025 edition). The sample file
  `examples/sample_tiers_2022.csv` is derived from this edition; it holds only derived supplier shares for six sample
  sectors, not the OECD tables.
* ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital Opportunities,
  Risks and Exposure. [On-line], October 2024 version, Cambridge, UK: the ENCORE Partners. Available at:
  <https://encorenature.org>. DOI: <https://doi.org/10.34892/dz3x-y059>. Licensed under CC BY-SA 4.0; the sector
  tables derived from it are shared under the same licence.
* H. Funke (2025) *Making value-chain risk visible: Extending ENCORE for systemic insights*. The cumulative, maximum and
  weighted measures follow this paper; `vcmap` extends it by using ICIO supplier shares as the weights.
