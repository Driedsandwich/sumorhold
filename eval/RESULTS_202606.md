Consider using the pymupdf_layout package for a greatly improved page layout analysis.
## 2026-06

Input `heldout/mts_202606.pdf` and matching API snapshots. PyMuPDF 1.26.7.

### Table 1

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 69/69 (100.0%) | 69/69 (100.0%) | 69/69 (100.0%) | 69/69 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF raw | 69/69 (100.0%) | 0/69 (0.0%) | 0/69 (0.0%) | 69/69 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF find_tables | 69/69 (100.0%) | 0/69 (0.0%) | 0/69 (0.0%) | 69/69 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |

- PDF-local arithmetic checks passed 29, failed 0, skipped 0.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Table 4

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 319/319 (100.0%) | 319/319 (100.0%) | 319/319 (100.0%) | 319/319 (100.0%) | 0 | 95/95 (100.0%) | 0 |
| PyMuPDF raw | 305/319 (95.6%) | 12/319 (3.8%) | 36/319 (11.3%) | 138/319 (43.3%) | 0 | 95/95 (100.0%) | 0 |
| PyMuPDF find_tables | 305/319 (95.6%) | 36/319 (11.3%) | 36/319 (11.3%) | 319/319 (100.0%) | 0 | 95/95 (100.0%) | 0 |

- PDF-local arithmetic checks passed 231, failed 0, skipped 15.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 388/388 (100.0%) |
| PyMuPDF raw | 12/388 (3.1%) |
| PyMuPDF find_tables | 36/388 (9.3%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 0 | 0 | 0 | 0 | 0 |
| After offline API checks | 0 | 0 | 0 | 0 | 0 |
