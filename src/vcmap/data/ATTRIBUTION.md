# Data attribution

The ENCORE-derived tables in this folder (for example `sector_scores.csv`) are derived from the ENCORE knowledge
base.

ENCORE (Exploring Natural Capital Opportunities, Risks and Exposure) is published by the ENCORE Partners (Global
Canopy, UNEP FI and UNEP-WCMC).

Cite it as:

> ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital Opportunities,
> Risks and Exposure. [On-line], October 2024 version, Cambridge, UK: the ENCORE Partners. Available at:
> https://encorenature.org. DOI: https://doi.org/10.34892/dz3x-y059.

- Source: https://encorenature.org
- DOI: 10.34892/dz3x-y059
- Version used: knowledge base of October 2024
- Licence: Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0),
  https://creativecommons.org/licenses/by-sa/4.0/

## Changes made

- The ENCORE activities were grouped into the 50 OECD ICIO sectors through the ISIC Rev.4 concordance in
  `vcmap.reference`. For each sector and each of the 38 pressure and dependency dimensions the table keeps the
  highest rating among the activities in that sector.
- `N/A`, `ND` (no data) and blank ratings count as 0, so a score of 0 means "no rating", not "no relationship".
- Rating columns were renamed to snake_case names (see `vcmap.reference.DIMENSIONS`).

Tables built from these ratings are shared under the same licence (CC BY-SA 4.0). The package code is licensed
separately (see the repository `LICENSE`).

The ICIO tables are not part of this package. `sample.json` and the files in `docs/data/` hold results derived from
the 2022 table: OECD (2025), OECD Inter-Country Input-Output Database, http://oe.cd/icio. This is an adaptation of an
original work by the OECD. The opinions expressed and arguments employed in this adaptation should not be reported as
representing the official views of the OECD or of its Member countries. Both also carry the ENCORE-derived scores.
