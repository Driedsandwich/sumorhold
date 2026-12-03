Consider using the pymupdf_layout package for a greatly improved page layout analysis.
## 2024-11

Input `data/mts_202411.pdf` and matching API snapshots. PyMuPDF 1.26.7.

### Table 1

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 48/48 (100.0%) | 48/48 (100.0%) | 48/48 (100.0%) | 48/48 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF raw | 48/48 (100.0%) | 0/48 (0.0%) | 0/48 (0.0%) | 48/48 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF find_tables | 48/48 (100.0%) | 0/48 (0.0%) | 0/48 (0.0%) | 48/48 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |

- PDF-local arithmetic checks passed 22, failed 0, skipped 0.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Table 4

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 276/276 (100.0%) | 276/276 (100.0%) | 276/276 (100.0%) | 276/276 (100.0%) | 0 | 75/75 (100.0%) | 0 |
| PyMuPDF raw | 276/276 (100.0%) | 12/276 (4.3%) | 36/276 (13.0%) | 117/276 (42.4%) | 0 | 75/75 (100.0%) | 0 |
| PyMuPDF find_tables | 276/276 (100.0%) | 36/276 (13.0%) | 36/276 (13.0%) | 276/276 (100.0%) | 0 | 75/75 (100.0%) | 0 |

- PDF-local arithmetic checks passed 210, failed 0, skipped 15.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 324/324 (100.0%) |
| PyMuPDF raw | 12/324 (3.7%) |
| PyMuPDF find_tables | 36/324 (11.1%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 0 | 0 | 0 | 0 | 0 |
| After offline API checks | 0 | 0 | 0 | 0 | 0 |
