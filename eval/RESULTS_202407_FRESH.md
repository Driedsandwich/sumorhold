Consider using the pymupdf_layout package for a greatly improved page layout analysis.
## 2024-07

Input `heldout/mts_202407.pdf` and matching API snapshots. PyMuPDF 1.26.7.

### Table 1

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 72/72 (100.0%) | 72/72 (100.0%) | 72/72 (100.0%) | 72/72 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF raw | 71/72 (98.6%) | 0/72 (0.0%) | 0/72 (0.0%) | 72/72 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF find_tables | 71/72 (98.6%) | 0/72 (0.0%) | 0/72 (0.0%) | 72/72 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |

- PDF-local arithmetic checks passed 30, failed 0, skipped 0.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Table 4

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 306/306 (100.0%) | 306/306 (100.0%) | 306/306 (100.0%) | 306/306 (100.0%) | 0 | 108/108 (100.0%) | 0 |
| PyMuPDF raw | 304/306 (99.3%) | 12/306 (3.9%) | 36/306 (11.8%) | 131/306 (42.8%) | 0 | 108/108 (100.0%) | 0 |
| PyMuPDF find_tables | 304/306 (99.3%) | 36/306 (11.8%) | 36/306 (11.8%) | 306/306 (100.0%) | 0 | 108/108 (100.0%) | 0 |

- PDF-local arithmetic checks passed 231, failed 0, skipped 15.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 378/378 (100.0%) |
| PyMuPDF raw | 12/378 (3.2%) |
| PyMuPDF find_tables | 36/378 (9.5%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 0 | 0 | 0 | 0 | 0 |
| After offline API checks | 0 | 0 | 0 | 0 | 0 |
Inputs fetched from the official Treasury sources on 2026-12-03 at 17:21 JST, after the last change to the pipeline code (17:02 JST). The extract, structure, verify and render code and pipeline.py have not changed since these months were fetched (git history); later commits added interfaces and documentation only.

Note added 2026-12-04: render/ later changed only the display names of the three states in the HTML result page ("Read, unchecked" and "Held", commit "Make state legend a three-item list; tidy check and retention text", 2026-12-04 14:37 JST). The extract, structure and verify code and pipeline.py are still unchanged since ee82e0d (17:02 JST), and the JSON output is the same (2026-09 output hash 0a34bf04bce2046a).
