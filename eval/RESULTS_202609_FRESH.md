# Fresh held-out month (2026-09)

This month was fetched after the fix job was sent and was never shown to the code author. Before the fix: 395/410 matched, 144 held (PDF-local). After the fix (output below): 410/410 matched, 0 held (PDF-local); cell states 474 arithmetic_checked, 18 read_unchecked, 0 held.

Consider using the pymupdf_layout package for a greatly improved page layout analysis.
## 2026-09

Input `heldout/mts_202609.pdf` and matching API snapshots. PyMuPDF 1.26.7.

### Table 1

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 78/78 (100.0%) | 78/78 (100.0%) | 78/78 (100.0%) | 78/78 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF raw | 77/78 (98.7%) | 0/78 (0.0%) | 0/78 (0.0%) | 78/78 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF find_tables | 77/78 (98.7%) | 0/78 (0.0%) | 0/78 (0.0%) | 78/78 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |

- PDF-local arithmetic checks passed 32, failed 0, skipped 0.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Table 4

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 332/332 (100.0%) | 332/332 (100.0%) | 332/332 (100.0%) | 332/332 (100.0%) | 0 | 82/82 (100.0%) | 0 |
| PyMuPDF raw | 318/332 (95.8%) | 12/332 (3.6%) | 36/332 (10.8%) | 137/332 (41.3%) | 0 | 82/82 (100.0%) | 0 |
| PyMuPDF find_tables | 318/332 (95.8%) | 36/332 (10.8%) | 36/332 (10.8%) | 332/332 (100.0%) | 0 | 82/82 (100.0%) | 0 |

- PDF-local arithmetic checks passed 231, failed 0, skipped 15.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 410/410 (100.0%) |
| PyMuPDF raw | 12/410 (2.9%) |
| PyMuPDF find_tables | 36/410 (8.8%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 0 | 0 | 0 | 0 | 0 |
| After offline API checks | 0 | 0 | 0 | 0 | 0 |
