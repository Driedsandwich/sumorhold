# Offline MTS evaluation

API amounts were converted from dollars to millions of dollars, rounded to whole millions using `Decimal` with `ROUND_HALF_UP`, and compared for equality with the values printed in the PDF. Exact halfway values are rounded to the integer with the greater absolute value. The API amounts for 2025-03 and 2026-06 include fractions of a million dollars. This change prevents apparent mismatches due to differences in precision and selects a unique integer for comparison even at rounding boundaries. The PDF uses the unit label `[$ millions]`.

The evaluation covers Table 1 and Table 4 from the bundled files. It used the PDFs and API snapshots for 2024-11 from `data/` and those for 2025-03 and 2026-06 from `heldout/`. Rows whose normalized leaf labels had matching occurrence counts were aligned in printed order. Columns were aligned by position from the left. The denominator for Value, Full header path, Row path, and Column path was the set of non-null API amount cells. Cells without a match counted as misses. For API-null slots, blanks, dashes, and no-transaction markers counted as matches. Following the Table 4 footnote `(**) Less than absolute value of $500,000`, `(**)` counted as a match if the absolute value of the unrounded API amount was below that threshold.

Both baselines used `page.find_tables()` with its default settings and selected the relevant range using the table titles in the PDF. The extracted fragment with the most rows in that range was used as the table body. `PyMuPDF raw` maps headers to the column positions returned by extraction. `PyMuPDF find_tables` builds each column's path by joining the text of the header cells that cover it, from top to bottom. Merged headers are assigned to the columns that fall within the horizontal span of the extracted cell. Each row path is formed from the text of the leftmost cell in that row. If no table is detected on a page, all target cells on that page count as misses.

Value mismatches in the hold table were counted among held cells aligned to non-null API amounts. The results were recorded at the PDF-local check stage and again after incorporating the API comparison into the evaluation. The script from before the change was also run for 2024-11 in the same environment. For both tables, the scores for the 2 existing methods, the arithmetic check counts, and the held cell counts matched.

```sh
python eval/run.py --month 202411
python eval/run.py --month 202503
python eval/run.py --month 202606
```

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
| Pipeline | 299/313 (95.5%) | 313/313 (100.0%) | 313/313 (100.0%) | 313/313 (100.0%) | 0 | 92/92 (100.0%) | 16 |
| PyMuPDF raw | 299/313 (95.5%) | 12/313 (3.8%) | 36/313 (11.5%) | 135/313 (43.1%) | 0 | 92/92 (100.0%) | 0 |
| PyMuPDF find_tables | 299/313 (95.5%) | 36/313 (11.5%) | 36/313 (11.5%) | 313/313 (100.0%) | 0 | 92/92 (100.0%) | 0 |

- PDF-local arithmetic checks passed 75, failed 32, skipped 142.
- PDF-local held cells 130. Of 41 held cells with non-null API amounts, 4 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 74. Held cells without an API-aligned slot 15.
- Held after offline API checks 141.

<details>
<summary>Pipeline disagreements with the API snapshot</summary>

- Individual Income Taxes › Withheld › This Month › Gross Receipts — PDF `1222,704`, API `222704.07955172` in USD millions, page 10 bbox `[247.6, 79.5, 275.1, 89.1]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Individual Income Taxes › Other › This Month › Gross Receipts — PDF `132,442`, API `32442.29360286` in USD millions, page 10 bbox `[251.4, 99.1, 275.1, 108.7]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Federal Insurance Contributions Act Taxes › This Month › Gross Receipts — PDF `194,927`, API `94927.00` in USD millions, page 10 bbox `[251.4, 161.9, 275.1, 171.5]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Self-Employment Contributions Act Taxes › This Month › Gross Receipts — PDF `11,479`, API `1479.00` in USD millions, page 10 bbox `[255.4, 171.7, 275.1, 181.3]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Adjustments Attributable to Prior Years-FICA › This Month › Gross Receipts — PDF `116`, API `16.31835897` in USD millions, page 10 bbox `[265.1, 181.5, 275.1, 191.1]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Adjustments Attrbutable to Prior Years-SECA › This Month › Gross Receipts — PDF `1-1`, API `-0.73568243` in USD millions, page 10 bbox `[266.6, 191.3, 275.1, 200.9]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Federal Insurance Contributions Act Taxes › This Month › Gross Receipts — PDF `116,119`, API `16119.00` in USD millions, page 10 bbox `[251.4, 222.7, 275.1, 232.3]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Self-Employment Contributions Act Taxes › This Month › Gross Receipts — PDF `1251`, API `251.00` in USD millions, page 10 bbox `[261.2, 232.5, 275.1, 242.1]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Adjustments Attributable to Prior Years-FICA › This Month › Gross Receipts — PDF `13`, API `3.13199246` in USD millions, page 10 bbox `[269.0, 242.3, 275.1, 251.9]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Adjustments Attributable to Prior Years-SECA › This Month › Gross Receipts — PDF `1(**)`, API `-0.12610169` in USD millions, page 10 bbox `[262.8, 252.1, 275.1, 261.7]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Federal Insurance Contributions Act Taxes › This Month › Gross Receipts — PDF `130,206`, API `30206.00` in USD millions, page 10 bbox `[251.4, 283.5, 275.1, 293.1]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Self-Employment Contributions Act Taxes › This Month › Gross Receipts — PDF `11,016`, API `1016.00` in USD millions, page 10 bbox `[255.4, 293.3, 275.1, 302.9]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Adjustments Attributable to Prior Years-FICA › This Month › Gross Receipts — PDF `12`, API `2.39470805` in USD millions, page 10 bbox `[269.0, 303.1, 275.1, 312.7]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Adjustments Attributable to Prior Years-SECA › This Month › Gross Receipts — PDF `1(**)`, API `0.27778348` in USD millions, page 10 bbox `[262.8, 312.9, 275.1, 322.5]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- PDF `Taxes,`, page 10 bbox `[258.5, 659.9, 279.5, 669.5]`. No unique API slot.
- PDF `year`, page 10 bbox `[303.2, 659.9, 316.8, 669.5]`. No unique API slot.
- PDF `2022 and prior.`, page 10 bbox `[318.7, 659.9, 365.8, 669.5]`. No unique API slot.
- PDF `Act Taxes`, page 10 bbox `[237.5, 669.3, 268.6, 678.9]`. No unique API slot.
- PDF `Note:`, page 10 bbox `[303.1, 669.3, 319.9, 678.9]`. No unique API slot.
- PDF `Details may not`, page 10 bbox `[321.8, 669.3, 370.1, 678.9]`. No unique API slot.
- PDF `add to totals`, page 10 bbox `[372.0, 669.3, 410.1, 678.9]`. No unique API slot.
- PDF `due to`, page 10 bbox `[412.1, 669.3, 431.5, 678.9]`. No unique API slot.
- PDF `rounding.`, page 10 bbox `[433.5, 669.3, 462.7, 678.9]`. No unique API slot.
- PDF `... No`, page 10 bbox `[303.1, 678.7, 319.9, 688.3]`. No unique API slot.
- PDF `Transactions`, page 10 bbox `[321.8, 678.7, 361.9, 688.3]`. No unique API slot.
- PDF `(**) Less`, page 10 bbox `[303.1, 688.1, 330.0, 697.7]`. No unique API slot.
- PDF `than absolute`, page 10 bbox `[331.9, 688.1, 374.0, 697.7]`. No unique API slot.
- PDF `value of`, page 10 bbox `[375.9, 688.1, 400.4, 697.7]`. No unique API slot.
- PDF `$500,000`, page 10 bbox `[402.4, 688.1, 431.6, 697.7]`. No unique API slot.
- PDF `for calendar`, page 10 bbox `[238.6, 697.5, 275.6, 707.1]`. No unique API slot.

</details>

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 359/373 (96.2%) |
| PyMuPDF raw | 12/373 (3.2%) |
| PyMuPDF find_tables | 36/373 (9.7%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 130 | 41 | 4 | 74 | 15 |
| After offline API checks | 141 | 51 | 14 | 74 | 16 |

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
| Pipeline | 305/319 (95.6%) | 319/319 (100.0%) | 319/319 (100.0%) | 319/319 (100.0%) | 0 | 95/95 (100.0%) | 18 |
| PyMuPDF raw | 305/319 (95.6%) | 12/319 (3.8%) | 36/319 (11.3%) | 138/319 (43.3%) | 0 | 95/95 (100.0%) | 0 |
| PyMuPDF find_tables | 305/319 (95.6%) | 36/319 (11.3%) | 36/319 (11.3%) | 319/319 (100.0%) | 0 | 95/95 (100.0%) | 0 |

- PDF-local arithmetic checks passed 67, failed 42, skipped 143.
- PDF-local held cells 145. Of 51 held cells with non-null API amounts, 8 were value-wrong and 0 had a wrong header path. Held cells aligned to API-null slots 77. Held cells without an API-aligned slot 17.
- Held after offline API checks 152.

<details>
<summary>Pipeline disagreements with the API snapshot</summary>

- Individual Income Taxes › Withheld › This Month › Gross Receipts — PDF `1169,738`, API `169738.18001177` in USD millions, page 9 bbox `[247.6, 79.3, 275.1, 88.9]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Individual Income Taxes › Other › This Month › Gross Receipts — PDF `1126,550`, API `126550.07852724` in USD millions, page 9 bbox `[247.6, 98.9, 275.1, 108.5]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Federal Insurance Contributions Act Taxes › This Month › Gross Receipts — PDF `1101,835`, API `101835.00` in USD millions, page 9 bbox `[247.6, 161.7, 275.1, 171.3]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Self-Employment Contributions Act Taxes › This Month › Gross Receipts — PDF `18,529`, API `8529.00` in USD millions, page 9 bbox `[255.4, 171.5, 275.1, 181.1]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Adjustments Attributable to Prior Years-FICA › This Month › Gross Receipts — PDF `1-5,601`, API `-5600.98747116` in USD millions, page 9 bbox `[253.0, 181.3, 275.0, 190.9]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Old-Age and Survivors Insurance Trust Fund: › Adjustments Attrbutable to Prior Years-SECA › This Month › Gross Receipts — PDF `1-1,367`, API `-1367.15162109` in USD millions, page 9 bbox `[253.0, 191.1, 275.0, 200.7]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Federal Insurance Contributions Act Taxes › This Month › Gross Receipts — PDF `117,293`, API `17293.00` in USD millions, page 9 bbox `[251.4, 222.5, 275.1, 232.1]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Self-Employment Contributions Act Taxes › This Month › Gross Receipts — PDF `11,448`, API `1448.00` in USD millions, page 9 bbox `[255.4, 232.3, 275.1, 241.9]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Adjustments Attributable to Prior Years-FICA › This Month › Gross Receipts — PDF `1-952`, API `-952.24489517` in USD millions, page 9 bbox `[258.9, 242.1, 275.1, 251.7]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Disability Insurance Trust Fund: › Adjustments Attributable to Prior Years-SECA › This Month › Gross Receipts — PDF `1-233`, API `-232.60238543` in USD millions, page 9 bbox `[258.9, 251.9, 275.1, 261.5]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Federal Insurance Contributions Act Taxes › This Month › Gross Receipts — PDF `133,746`, API `33746.00` in USD millions, page 9 bbox `[251.4, 283.3, 275.1, 292.9]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Self-Employment Contributions Act Taxes › This Month › Gross Receipts — PDF `13,959`, API `3959.00` in USD millions, page 9 bbox `[255.4, 293.1, 275.1, 302.7]`. Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Adjustments Attributable to Prior Years-FICA › This Month › Gross Receipts — PDF `1-14,160`, API `-14160.18768582` in USD millions, page 9 bbox `[249.1, 312.7, 275.0, 322.3]`. Unrecognized numeric token Offline API amount disagrees with the PDF token
- Social Insurance and Retirement Receipts: › Employment and General Retirement: › Federal Hospital Insurance Trust Fund: › Adjustments Attributable to Prior Years-SECA › This Month › Gross Receipts — PDF `18,833`, API `8832.93664563` in USD millions, page 9 bbox `[255.4, 322.5, 275.1, 332.1]`. Offline API amount disagrees with the PDF token
- PDF `Taxes,`, page 9 bbox `[258.5, 669.5, 279.5, 679.1]`. No unique API slot.
- PDF `calendar`, page 9 bbox `[303.2, 669.5, 330.0, 679.1]`. No unique API slot.
- PDF `year 2023`, page 9 bbox `[331.9, 669.5, 363.1, 679.1]`. No unique API slot.
- PDF `and prior.`, page 9 bbox `[365.0, 669.5, 394.6, 679.1]`. No unique API slot.
- PDF `Act Taxes`, page 9 bbox `[235.1, 678.9, 266.2, 688.5]`. No unique API slot.
- PDF `Note:`, page 9 bbox `[303.1, 678.9, 319.9, 688.5]`. No unique API slot.
- PDF `Details may not`, page 9 bbox `[321.8, 678.9, 370.1, 688.5]`. No unique API slot.
- PDF `add to totals`, page 9 bbox `[372.0, 678.9, 410.1, 688.5]`. No unique API slot.
- PDF `due to`, page 9 bbox `[412.1, 678.9, 431.5, 688.5]`. No unique API slot.
- PDF `rounding.`, page 9 bbox `[433.5, 678.9, 462.7, 688.5]`. No unique API slot.
- PDF `2025.`, page 9 bbox `[239.8, 688.3, 257.3, 697.9]`. No unique API slot.
- PDF `... No`, page 9 bbox `[303.1, 688.3, 319.9, 697.9]`. No unique API slot.
- PDF `Transactions`, page 9 bbox `[321.8, 688.3, 361.9, 697.9]`. No unique API slot.
- PDF `(**) Less`, page 9 bbox `[303.1, 697.7, 330.0, 707.3]`. No unique API slot.
- PDF `than absolute`, page 9 bbox `[331.9, 697.7, 374.0, 707.3]`. No unique API slot.
- PDF `value of`, page 9 bbox `[375.9, 697.7, 400.4, 707.3]`. No unique API slot.
- PDF `$500,000`, page 9 bbox `[402.4, 697.7, 431.6, 707.3]`. No unique API slot.
- PDF `for`, page 9 bbox `[242.5, 707.1, 250.7, 716.7]`. No unique API slot.

</details>

### Monthly totals for Tables 1 and 4

| Method | Value and full header path both match / Non-null API amounts |
| --- | ---: |
| Pipeline | 374/388 (96.4%) |
| PyMuPDF raw | 12/388 (3.1%) |
| PyMuPDF find_tables | 36/388 (9.3%) |

| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF-local | 145 | 51 | 8 | 77 | 17 |
| After offline API checks | 152 | 57 | 14 | 77 | 18 |
