# Test fixtures

## encore_subset.csv

Sixteen activity rows used by `test_ratings.py`. Fourteen are ENCORE knowledge-base
rows (October 2024 version). Two are synthetic (see below).

- Columns: `isic_code` (the ENCORE code) followed by the 38 ratings, one column per dimension, with the
  snake_case names of `vcmap.reference.DIMENSIONS` as headers.
- Cells hold `1` to `5`, `N/A` (not applicable) or `ND` (no data). The ENCORE rows keep the knowledge-base values.
- Rows were chosen to cover the cases the crosswalk has to get right: water transport (`H_50_501`, `H_50_502`,
  one ICIO sector built from two activities), the split division 24 (`C_24_241`, `C_24_242`, `C_24_243`), the
  split division 30 (`C_30_301`, `C_30_302`), the merged sectors `C17_18` (`C_17_179`, `C_18_181`, `C_18_182`) and
  `C10T12` (`C_10_101`, `C_11_110_1101`), a single-activity sector (`C_21_219`), a code with a one-digit division
  (`A_1_11_111`), a financial activity with mostly `N/A` columns (`K_64_643`) and an activity whose division has no
  ICIO sector (`U_99_990`).

### Synthetic rows

`C_17_179` and `C_21_219` are not ENCORE data. They are made-up rows with invented ratings and codes (ISIC has no
group 179 in division 17 and no group 219 in division 21). They stand in for the merged sector `C17_18` (together with
the two real division 18 rows) and for a sector with a single activity (`C21`). Do not read any rating in these two rows
as an ENCORE value.

### Source and licence

The ENCORE rows come from ENCORE, by the ENCORE Partners (Global Canopy, UNEP FI and UNEP-WCMC):

> ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital Opportunities,
> Risks and Exposure. [On-line], October 2024 version, Cambridge, UK: the ENCORE Partners. Available at:
> https://encorenature.org. DOI: https://doi.org/10.34892/dz3x-y059.

Licensed under Creative Commons Attribution-ShareAlike 4.0 International
(https://creativecommons.org/licenses/by-sa/4.0/). This file stays under the same licence.

Changes: only 14 of the 271 activity rows were kept, two synthetic rows were added, and the rating columns were
renamed to snake_case headers. The ratings of the ENCORE rows are unchanged.

## icio_tiny.csv

A made-up table in the OECD layout: three economies (one of them half of China) and four sectors, with numbers that
are easy to check by hand.
