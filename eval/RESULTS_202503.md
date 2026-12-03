Consider using the pymupdf_layout package for a greatly improved page layout analysis.
## 2025-03

Input `heldout/mts_202503.pdf` and matching API snapshots. PyMuPDF 1.26.7.

### Table 1

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 60/60 (100.0%) | 60/60 (100.0%) | 60/60 (100.0%) | 60/60 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF raw | 60/60 (100.0%) | 0/60 (0.0%) | 0/60 (0.0%) | 60/60 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF find_tables | 60/60 (100.0%) | 0/60 (0.0%) | 0/60 (0.0%) | 60/60 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |

- PDF-local arithmetic checks passed 26, failed 0, skipped 0.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Table 4

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 313/313 (100.0%) | 313/313 (100.0%) | 313/313 (100.0%) | 313/313 (100.0%) | 0 | 92/92 (100.0%) | 0 |
| PyMuPDF raw | 299/313 (95.5%) | 12/313 (3.8%) | 36/313 (11.5%) | 135/313 (43.1%) | 0 | 92/92 (100.0%) | 0 |
| PyMuPDF find_tables | 299/313 (95.5%) | 36/313 (11.5%) | 36/313 (11.5%) | 313/313 (100.0%) | 0 | 92/92 (100.0%) | 0 |

- PDF-local arithmetic checks passed 228, failed 0, skipped 15.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 373/373 (100.0%) |
| PyMuPDF raw | 12/373 (3.2%) |
| PyMuPDF find_tables | 36/373 (9.7%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 0 | 0 | 0 | 0 | 0 |
| After offline API checks | 0 | 0 | 0 | 0 | 0 |
