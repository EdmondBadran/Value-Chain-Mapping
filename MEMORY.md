# vcmap: decisions and roads not taken

Why the system is the way it is. What it is now is in [CONTEXT.md](CONTEXT.md).

## Rebuilt around countries and links (version 1.0)

**Decision.** The engine was written again. A tier now holds suppliers by sector and by economy, and who sells to whom.

**Why.** Version 0.1 added suppliers up by sector only. That hid the most useful thing a multi-regional table knows:
where inputs come from. The new results match version 0.1 on about 300 randomly chosen industries to 15 decimals.

**Rejected:** Adding countries to the old code. Its tables were built around one row per sector.

## One animated view for the website and the reports

**Decision.** `web/chain.js` draws both. The report embeds it, and the site gets a copy.

**Why.** What visitors try on the site is what they get from the tool, and there is one thing to test.

**Rejected:** A charting library. It would need a network or a large file, and none draws flows with moving particles.

## Bar and ribbon sizes are true to scale

**Decision.** Heights are value per $1 of output, on one scale for all tiers. Dots are coloured at random in proportion
to the home and foreign share of the supplier they leave.

**Why.** The picture can then be read as data. Later tiers really are smaller.

## Circles instead of a world map

**Decision.** Each economy is a circle sized by output, pushed apart where circles would overlap.

**Why.** Many chains sit mostly in Europe, which is a few pixels wide on a normal map. It also needs no map data.

**Rejected:** Country shapes. Large, empty countries would dominate.

## China and Mexico are joined, weighted by output

**Decision.** `CHN` combines `CN1` and `CN2`, and `MEX` combines `MX1` and `MX2`.

**Why.** Version 0.1 used only the first part, which leaves out export processing. That matters for electronics.

## Top 4 sectors per tier

**Decision.** Four by default, with `--cover 0.8` as the alternative.

**Why.** Four keeps the picture readable. An 80 % cut keeps many more sectors in later tiers, and
cumulative scores then depend on how spread out a chain is. The Excel file states how much of each tier is covered.

## No cache and few dependencies

**Decision.** The CSV is read each time. Only numpy, pandas and openpyxl are needed.

**Why.** Reading a year takes a few seconds, so a cache was 150 lines for little gain.

## OECD tables are not included

**Decision.** Users download them. The repository holds derived shares only, with the OECD's adaptation notice.

**Why.** Size, and the terms of the ICIO files themselves could not be checked: the OECD site refuses automated reading.

## No data from any real portfolio

**Decision.** All companies are invented. Tests use made-up tables and public data only.

**Why.** The original work is confidential. Codes or weights could make even an anonymous list recognisable.

## Crosswalk by the maximum over the whole ISIC division

**Decision.** An ICIO sector's score on a dimension is the highest ENCORE rating among all activities in the ISIC
divisions that make up the sector (for the split division 24, by group; casting, group 243, counts towards both
`C24A` and `C24B`).

**Why.** It is a fixed rule that can be stated in one sentence and rebuilt from any ENCORE release.

**Rejected:**
- Averaging over activities. A sector would then look benign when only some of its activities are exposed, which is
  the wrong error for a screening tool.
- One representative activity per sector. Arbitrary and not reproducible.

## ND and N/A count as 0

**Decision.** `ND` (no data), `N/A` and blank ratings are read as 0 in every maximum, sum and weighted sum.

**Why.** It follows the research paper's treatment of ND. The sector score stays an integer from 0 to 5 and is easy to explain. The README states the limitation.

**Rejected:**
- Dropping ND and rescaling. Raises scores exactly where information is missing.
- Imputing a rating. Invents data.
- Carrying a separate "unknown" flag through every measure. More machinery than a screening score justifies.

## Sector-level potential, not company-level impact

**Decision.** `vcmap` scores sectors. Every company in the same sector and country gets the same chain, and results
are described as potential materiality per unit of output.

**Why.** ICIO describes industries, and ENCORE rates activities. Neither carries company information, so anything more
specific would be false precision.

**Rejected:**
- Scaling by revenue or portfolio weight.
- Company-level supplier data. Not available in the sources used.

## ENCORE-derived data is shipped under CC BY-SA 4.0

**Decision.** The sector score table in `src/vcmap/data/` is bundled with the package. It is an adaptation of ENCORE
ratings and carries the CC BY-SA 4.0 licence with attribution; the code stays MIT. The ENCORE-derived test fixtures follow the same licence.

**Why.** Without the table the tool cannot run out of the box, and neither can CI or the sample.

**Rejected:**
- Asking every user to download ENCORE and build the table. The download needs a login, so the first run would stop.
- Putting the whole repository under CC BY-SA. That would impose share-alike on the code.
