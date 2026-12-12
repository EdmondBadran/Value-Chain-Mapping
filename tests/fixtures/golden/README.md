# Golden fixtures

Reference numbers used by the golden tests in `tests/golden/` and `tests/test_real_icio.py`. They come from
my original Excel reference workbook (the `workbook` key in the focal files) and contain numbers only. Every file is keyed
by an OECD ICIO focal sector (for example `DNK_C10T12`); there are no asset names, asset codes or holdings.

| File | Content |
|---|---|
| `DNK_C10T12.json`, `DNK_C21.json`, `DNK_L.json` | The 12 kept supplier rows (3 tiers x top 4: tier, rank, sector, share), the sector scores of the sectors involved (38 ratings each, in `vcmap.schemas.DIMENSIONS` order), the cumulative / maximum / weighted rows as stored in the workbook, and the weighted row recomputed with the corrected formula. `DNK_L.json` also holds the sector contributions shown on the workbook dashboard. |
| `dashboard_DNK_L.json` | The dashboard totals for `DNK_L` as stored in the workbook, including the "Total Weighted" product that `vcmap` replaces with a plain sum. |
| `helper_sheet1.json` | The workbook's sector-by-dimension rating table: 30 ICIO sectors x 38 ratings. Used to check the ENCORE-to-ICIO crosswalk. |

The workbook values were verified by recomputing them from the stored inputs: cumulative is the sum, maximum is the
maximum, and weighted is the sum of share x score over the 12 rows.

## Attribution and licence

The sector ratings (`sector_scores` in the focal files and all of `helper_sheet1.json`) are derived from ENCORE:

> ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital Opportunities,
> Risks and Exposure. [On-line], October 2024 version, Cambridge, UK: the ENCORE Partners. Available at:
> https://encorenature.org. DOI: https://doi.org/10.34892/dz3x-y059. Licensed under CC BY-SA 4.0.

These ratings are adapted: each ICIO sector takes the highest ENCORE rating over the activities that belong to it,
with "N/A" and "ND" counted as 0. The adapted files are shared under the same licence,
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

The tier shares (`tiers` in the focal files) are derived from the OECD Inter-Country Input-Output (ICIO) tables,
2025 edition: OECD (2025) OECD Inter-Country Input-Output Database, http://oe.cd/icio.

See also `src/vcmap/data/ATTRIBUTION.md` for the bundled sector-score table.
