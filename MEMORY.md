# vcmap: decisions and roads not taken

Why the system is the way it is, and what I deliberately rejected. It stops the same argument being had four times,
and it makes reversing a call cheap when it turns out wrong. What the system is today is in [CONTEXT.md](CONTEXT.md).

"The earlier workbook" below is my original Excel and R implementation of this method, which `vcmap` replaces.

## Python for the whole pipeline, not R plus Excel

**Decision.** One Python package takes the asset list through to the reports.

**Why.** The earlier workbook computed the tiers in an R script, and the shares were then pasted into Excel as
values. The chain from input table to final score could not be re-run in one step, and nothing could be tested. One language, one installable
package and a CLI make every number reproducible from the ICIO file and the ENCORE ratings.

**Rejected:**
- Keep R for the tiers and Python for the scoring. Two runtimes to install and a manual hand-off in the middle,
  which is the weakness I wanted to remove.
- An R package. The rest of the pipeline (concordance, scoring, Excel and HTML reports, CI) is easier to build and test in one place in Python.
- Excel formulas alone. Matrix powers of a 4250 x 4250 table do not belong in a spreadsheet.

**To reverse this:** `tiers.py` is a short function of numpy arrays; a port would be a rewrite of that one module.

## Top 4 sectors per tier is the default; the 80 % cut is supported

**Decision.** `--top-n 4` is the default. `--cum-threshold 0.8` is available.

**Why.** The earlier workbook keeps exactly the four largest sectors in each tier, and that is what produced the
the workbook's numbers. The R script's own default was an 80 % cumulative cut. The two disagree a lot: for a Danish
food manufacturer, an 80 % cut keeps 6, 12 and 15 sectors in tiers I to III instead of 4, 4 and 4, and every score
changes. With top 4 the defaults reproduce the workbook's numbers; with the 80 % cut a user can see more of the chain.
Coverage of each tier is reported in both modes so the choice is visible.

**Rejected:**
- The 80 % cut as default. It changes every score against the workbook's numbers, and cumulative scores then depend on how diffuse
  each chain is, which makes assets harder to compare.
- Supporting only one mode. The sensitivity of the result to this cut is itself informative.

**Whose call.** Mine. I chose continuity with the workbook's numbers over the R script's default.

**To reverse this:** change the default of `RunConfig.selection` and the `--top-n` help text in `cli.py`.

## Corrected formulas replace the workbook's, with no compatibility mode

**Decision.** `vcmap` implements the intended definitions. It does not reproduce the earlier workbook's errors, and
there is no switch to turn them back on. The golden tests keep the stored workbook values next to the corrected ones
and assert the exact difference between them.

**Why.** The errors are listed below. Putting a known mistake behind a flag keeps it alive, doubles what has to be tested, and invites people to use it.

**Rejected:**
- A `--workbook-compat` mode. Rejected for the reasons above. Anyone who needs the old numbers has the old workbook,
  and the tests document how they differ.
- Silent correction without a record. The difference between old and new numbers has to be explainable.

**Whose call.** Mine.

**To reverse this:** add a mode in `score.py` that applies the stored quirk; the golden fixtures already hold the numbers to test it against.

## The weighted score uses each row's own share

**Decision.** The weighted measure is the sum of share times rating over the kept rows. The earlier workbook's weighted
formula contained an absolute cell reference (`$E$12`) in its eleventh term. It was copied into every block after the
first, so those blocks weighted their eleventh supplier row by the first block's share instead of their own. I fixed
it.

**Why.** It is a copy error. The intended value follows from the formula's own definition. The golden tests show the
effect: for two of the three reference sectors the stored value differs from the corrected one by exactly
(first block's share minus the row's own share) times the row's rating, up to 0.16 on a single score.

**Rejected:** Keeping the stored values as the reference. They are not what the method says.

**To reverse this:** none intended; see the compatibility entry above.

## Total weighted is the sum of the weighted scores

**Decision.** The total weighted score is the sum of the per-dimension weighted scores.

**Why.** The earlier workbook's dashboard computed it as the sum of cumulative times weighted for each dimension
(632.65 for the example asset, against about 24.5 for the sum). That product mixes two measures with different units and has no interpretation.

**Rejected:** Reproducing the product for consistency. A number that cannot be explained should not be published.

**To reverse this:** none intended.

## Crosswalk by the maximum over the whole ISIC division

**Decision.** An ICIO sector's score on a dimension is the highest ENCORE rating among all activities in the ISIC
divisions that make up the sector (for the split division 24, by group; casting, group 243, counts towards both
`C24A` and `C24B`).

**Why.** It is a fixed rule that can be stated in one sentence and rebuilt from any ENCORE release. The earlier
workbook's sector table followed the same rule for 25 of its 30 sectors, which is how I know the rule was the intent.

**Rejected:**
- Copying the workbook's hard-coded sector table. It was pasted by hand and would freeze the omissions below.
- Averaging over activities. A sector would then look benign when only some of its activities are exposed, which is
  the wrong error for a screening tool.
- One representative activity per sector. Arbitrary and not reproducible.

**To reverse this:** change `crosswalk.py` and regenerate `sector_scores.csv`; the golden crosswalk test names every sector that would move.

## Five sectors in the earlier workbook's crosswalk had gaps, and the rule fixes them

**Decision.** For `H52`, `C17_18`, `J62_63`, `C24A` and `C24B` the rule above gives different ratings from the earlier
workbook's table, and `vcmap` uses the rule. The workbook's `H52` took an activity from
`H53` (postal and courier, a sector of its own) and left out warehousing (`H_52_521`); `C17_18` used division 17
(paper) only and left out division 18 (printing); `J62_63` used division 62 only and left out division 63; `C24A` and
`C24B` left out the casting group.

**Why.** Each difference traces to omitted or misplaced activities, not to a different intent. Together they move 4,
2, 3, 3 and 1 of the 38 scores of those sectors.

**Rejected:** Treating the workbook's table as the reference. Its other 25 sectors match the rule exactly, so the five are the exceptions.

**To reverse this:** edit the pinned indices in `tests/golden/test_golden_crosswalk.py` together with whatever changes the mapping.

## ND and N/A count as 0

**Decision.** `ND` (no data), `N/A` and blank ratings are read as 0 in every maximum, sum and weighted sum.

**Why.** It is what the earlier workbook did (the spreadsheet MAX and SUM ignore text), and it follows the research
paper's treatment of ND. The sector score stays an integer from 0 to 5 and is easy to explain. The count of ND cells
is kept per ENCORE activity, and the README states the limitation.

**Rejected:**
- Dropping ND and rescaling. Raises scores exactly where information is missing.
- Imputing a rating. Invents data.
- Carrying a separate "unknown" flag through every measure. More machinery than a screening score justifies.

**To reverse this:** change `parse_rating` and `build_sector_scores` in `encore.py`; `n_nd` is already available.

## Sector-level potential, not company-level impact

**Decision.** `vcmap` scores sectors. Every asset in the same sector and country gets the same chain, and results
are described as potential materiality per unit of output.

**Why.** ICIO describes industries, and ENCORE rates activities. Neither carries company information, so anything more
specific would be false precision.

**Rejected:**
- Scaling by revenue or portfolio weight. The weight column is carried through to reports but kept out of the maths.
- Company-level supplier data. Not available in the sources used.

**To reverse this:** would need a company-level input and a new method, not a setting.

## Suppliers are summed across all countries by default

**Decision.** `--scope all`: a tier's value for a sector adds up suppliers in every economy. `--scope domestic`
restricts them to the focal economy.

**Why.** The earlier workbook did the same. Foreign suppliers are a large part of a small open economy's chain. For
the Danish food sector the domestic-only ranking of tier I puts a different sector first.

**Rejected:** Domestic-only as default. It hides imported inputs and would not reproduce the workbook's numbers.

**To reverse this:** change the default of `RunConfig.scope`.

## ENCORE-derived data is shipped under CC BY-SA 4.0

**Decision.** The sector score table in `src/vcmap/data/` is bundled with the package. It is an adaptation of ENCORE
ratings and carries the CC BY-SA 4.0 licence with attribution; the code stays MIT. The ENCORE-derived test fixtures follow the same licence.

**Why.** Without the table the tool cannot run out of the box, and neither can CI or the sample.

**Rejected:**
- Asking every user to download ENCORE and build the table. The download needs a login, so the first run would stop.
- Putting the whole repository under CC BY-SA. That would impose share-alike on the code.

**Whose call.** Mine.

**To reverse this:** delete `src/vcmap/data/sector_scores.csv`. `load_sector_scores` then asks the user for `--sector-scores` or `--encore`. Update the licence section of the README.

## Each sum of kept shares gets its own name, and a normalised weighted score is added

**Decision.** The earlier workbook's "Share" total (1.29 to 1.69) is reported as `captured_share_sum`, together with
`coverage_tier1..3`. The sector contribution is reported raw (`share_sum`) and normalised (`share_norm`). The
weighted score also comes as `weighted_norm`, which divides by the kept share.

**Why.** The old "Share" was a sum over three tiers, so it was not a share and could exceed 1. The weighted score has
a scale that depends on how much of the chain the kept sectors cover, so assets with different coverage were not
comparable. Adding columns changes no existing number.

**Rejected:** Renormalising the shares inside the kept sectors before weighting. That changes the workbook's weighted score.

**To reverse this:** drop the extra columns in `score.py`; nothing depends on them but the reports.

## No data from any real portfolio in the repository

**Decision.** The sample assets are invented ("Example Dairy Co" and similar). The golden fixtures contain numbers only,
keyed by ICIO sector (`DNK_C10T12`), with no asset names or codes.

**Why.** The earlier workbook was built around a real asset list. That list is not mine to publish, and the repository is public.

**Rejected:**
- Using the real list as the demo. Not mine to publish.
- An anonymised copy of it. Codes and weights would still allow it to be recognised.

**To reverse this:** not reversible once published; check new fixtures before every commit.

## The HTML report makes no external requests

**Decision.** `dashboard.html` is one file with its data, CSS, JavaScript and SVG charts inline.

**Why.** It can be emailed, opened offline and archived, and nothing about the reader's session leaves their machine.

**Rejected:** A charting library from a CDN. It needs a network, adds a dependency and a tracking surface, and breaks when the file is archived.

**To reverse this:** replace the inline chart code in `templates/dashboard.html`.

## Dependencies stay at numpy, pandas and openpyxl

**Decision.** Nothing else at runtime. The command line uses argparse, downloads (optional) use urllib, the HTML uses a string template.

**Why.** Fewer things to install and to break for an analyst setting this up.

**Rejected:**
- scipy sparse matrices. A dense 4250 x 4250 table is 144 MB and matrix-vector products are enough.
- jinja2, click or typer, requests, xlsxwriter, plotting libraries. Each solves something the standard library or the three chosen packages already handle.

**To reverse this:** add the dependency to `pyproject.toml`; no module is written to prevent it.

## ICIO tables are not committed, and the sample ships precomputed tiers

**Decision.** The ICIO files stay outside the repository; the user downloads them. `examples/` carries precomputed
tiers for the sample assets so the sample and CI run without the 90 MB file.

**Why.** The files are large, and I could not verify the OECD's terms for redistribution. Small derived shares are cited as derived from the 2025 edition.

**Rejected:**
- Committing the ICIO CSVs. Size, and unverified terms.
- Downloading automatically by default. I could not verify the file addresses, so `icio_url_template` is optional and empty.

**To reverse this:** set `icio_url_template` once the OECD addresses and terms are confirmed.

## Docs are built with the Pages Jekyll action

**Decision.** `pages.yml` builds `docs/` with the GitHub Pages Jekyll action before deploying, so `index.md` is rendered.

**Why.** The deploy action publishes files as they are, and a Markdown file with no build step would be served as plain text.

**Rejected:** MkDocs or another generator. It adds a tool and a config file for one page.

**To reverse this:** replace the build step with `docs/index.html` written by hand.
