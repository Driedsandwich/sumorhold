# Offline evaluation

Inputs are the supplied November 2024 MTS PDF and API snapshots. Baseline uses PyMuPDF 1.26.7 `find_tables()` with its default raw output.

Value and header scores use non-null API amounts. Amounts are scaled from dollars to the PDF-declared millions. Printed values allow half a displayed unit of rounding when the PDF states rounding. The PDF footnote defines the strict magnitude bound for `(**)`.

Rows align by normalized leaf label and printed occurrence when both sides have equal label multiplicity. Columns align by left-to-right position. Unaligned slots score as misses. Header scoring independently requires the full row and column paths from the API hierarchy and field mappings. The raw baseline retains printed header fragment values in their own slots.

API-null slots on data rows are counted separately. Blank, dash and no-transaction tokens can agree with API null. Additional observed nonblank tokens with no API position are counted as extras. PDF-local holds are measured before API disagreements are applied in this process.

## Table 1

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 48/48 (100.0%) | 48/48 (100.0%) | 48/48 (100.0%) | 48/48 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |
| PyMuPDF raw | 48/48 (100.0%) | 0/48 (0.0%) | 0/48 (0.0%) | 48/48 (100.0%) | 0 | unconfirmed (0 eligible) | 0 |

- PDF-local arithmetic checks passed 22, failed 0, skipped 0.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.

## Table 4

| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pipeline | 276/276 (100.0%) | 276/276 (100.0%) | 276/276 (100.0%) | 276/276 (100.0%) | 0 | 75/75 (100.0%) | 0 |
| PyMuPDF raw | 276/276 (100.0%) | 12/276 (4.3%) | 36/276 (13.0%) | 117/276 (42.4%) | 0 | 75/75 (100.0%) | 0 |

- PDF-local arithmetic checks passed 210, failed 0, skipped 15.
- PDF-local held cells 0. Of 0 held cells with non-null API amounts, 0 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 0. Held cells without an API-aligned slot 0.
- Held after offline API checks 0.
