# Agent interface

SumOrHold exposes Tables 1 and 4 from a Monthly Treasury Statement.
Start with the summary to discover header paths, use search to narrow the choices,
and send both paths to retrieve a single cell and its PDF evidence.

## MCP over stdio

| Tool | Arguments | Result |
| --- | --- | --- |
| `load_statement_file` | `path` (string) | `statement_id` and a `summary` array |
| `get_cell` | `statement_id` (string), `table` (integer), `row_path` and `column_path` (arrays of strings) | A single cell with its provenance and passed arithmetic checks |
| `get_source_image` | `statement_id` (string), `page` (one-based integer), `bbox` (array of four numbers) | One `image/png` content item showing the highlighted cell and its surroundings |
| `find_cells` | `statement_id` (string), `query` (string) | A `cells` array of up to ten matches |
| `verified_table` | `pdf_base64` (string) | The original complete tables, HTML, and trace |

Use a local `.pdf` path relative to the server process or an absolute path. The
limit is 10 MiB. Each successful load creates a new ID. The server retains the
eight most recently loaded statements in insertion order. When an ID expires or
the process restarts, load the file again to obtain a new ID.

Example configuration for an MCP client that uses `mcpServers`. Replace the
paths with the Python interpreter that has the repository requirements installed
and the location of the server script.

```json
{
  "mcpServers": {
    "sumorhold": {
      "command": "/path/to/venv/bin/python",
      "args": ["/path/to/repo/mcp_server.py"]
    }
  }
}
```

### Examples from the November 2024 fixture

Calling `load_statement_file` with the path to `data/mts_202411.pdf` returned the
following excerpt. The full summary includes both tables and every row and column
header path, including headings for groups of rows.

```json
{
  "statement_id": "bfd04135-78d1-47b5-919e-c36b4d271b55",
  "summary": [
    {
      "number": 1,
      "caption": "Table 1. Summary of Receipts, Outlays, and the Deficit/Surplus of the U.S. Government, Fiscal Years 2024 and 2025, by Month",
      "unit": "millions of U.S. dollars",
      "page": 5,
      "status_counts": {
        "arithmetic_checked": 48,
        "read_unchecked": 0,
        "held": 0
      },
      "row_paths": [
        [
          "FY 2024"
        ],
        [
          "FY 2024",
          "October"
        ],
        [
          "FY 2024",
          "November"
        ]
      ],
      "column_paths": [
        [
          "Receipts"
        ],
        [
          "Outlays"
        ],
        [
          "Deficit/Surplus (-)"
        ]
      ]
    }
  ]
}
```

With that `statement_id`, `get_cell` for table `1`, row
`["FY 2025", "November"]`, and column `["Deficit/Surplus (-)"]` returned this cell.

```json
{
  "row_path": [
    "FY 2025",
    "November"
  ],
  "column_path": [
    "Deficit/Surplus (-)"
  ],
  "table": 1,
  "value": 366763,
  "unit": "millions of U.S. dollars",
  "page": 5,
  "status": "arithmetic_checked",
  "source_text": "366,763",
  "bbox": [
    516.904052734375,
    284.6039123535156,
    542.2022094726562,
    294.2218933105469
  ],
  "reasons": [],
  "arithmetic_checks": [
    {
      "description": "Stated total vs component sum",
      "role": "component",
      "peers": [
        {
          "row_path": [
            "FY 2025",
            "October"
          ],
          "column_path": [
            "Deficit/Surplus (-)"
          ],
          "role": "component"
        },
        {
          "row_path": [
            "FY 2025",
            "Year-to-Date"
          ],
          "column_path": [
            "Deficit/Surplus (-)"
          ],
          "role": "total"
        }
      ]
    },
    {
      "description": "Deficit/surplus vs outlays less receipts",
      "role": "total",
      "peers": [
        {
          "row_path": [
            "FY 2025",
            "November"
          ],
          "column_path": [
            "Receipts"
          ],
          "role": "component"
        },
        {
          "row_path": [
            "FY 2025",
            "November"
          ],
          "column_path": [
            "Outlays"
          ],
          "role": "component"
        }
      ]
    }
  ]
}
```

In a separate run, `get_cell` for Table 1, row `["FY 2025", "November"]`
and column `["Receipts"]` provided the page and box for this `get_source_image`
call. Use the ID from your own `load_statement_file` call.

```json
{
  "statement_id": "4b1e4519-54bb-4361-964c-5262bcc49be9",
  "page": 5,
  "bbox": [
    300.8980712890625,
    284.6039123535156,
    326.1960754394531,
    294.2218933105469
  ]
}
```

The response contained one content item with `type` set to `image` and
`mimeType` set to `image/png`. Its decoded `data` measured 196 × 164 pixels
and began with the bytes `89 50 4e 47 0d 0a 1a 0a` in hex. The crop uses
scale 2 (144 dpi) and includes up to 36 PDF points of margin on each side,
clipped at the page edges.

Using only `["November"]` for the row with Table 1 and
`["Deficit/Surplus (-)"]` returned this refusal. The excerpt shows the first
two candidates.

```json
{
  "error": {
    "code": "no_exact_match",
    "message": "The given table and header paths do not identify a unique cell.",
    "candidates": [
      {
        "row_path": [
          "FY 2024",
          "November"
        ],
        "column_path": [
          "Deficit/Surplus (-)"
        ]
      },
      {
        "row_path": [
          "FY 2025",
          "November"
        ],
        "column_path": [
          "Deficit/Surplus (-)"
        ]
      }
    ]
  }
}
```

Calling `find_cells` with that ID and `query="this month withheld refunds"`
returned this response.

```json
{
  "cells": [
    {
      "row_path": [
        "Individual Income Taxes",
        "Withheld"
      ],
      "column_path": [
        "This Month",
        "Refunds (Deduct)"
      ],
      "table": 4,
      "value": null,
      "unit": "millions of U.S. dollars",
      "page": 10,
      "status": "read_unchecked"
    }
  ]
}
```

## HTTP

Run `uvicorn api.main:app` with the repository requirements installed.

| Method and path | Query parameters | Success |
| --- | --- | --- |
| `GET /statements/{yyyymm}/summary` | None | 200 with a `summary` array |
| `GET /statements/{yyyymm}/tables` | None | 200 with a `tables` array in the same format as `POST /tables` |
| `GET /statements/{yyyymm}/cell` | `table` (integer), repeated `row_path` and `column_path` (strings) | 200 with the cell object and its relative `source_image` URL |
| `GET /statements/{yyyymm}/find` | `q` (string) | 200 with a `cells` array of up to ten matches |
| `GET /statements/{yyyymm}/page/{n}.png` | Optional `bbox` (four comma-separated numbers) and `scale` (1.0 through 3.0, default 2.0) | 200 with a full-page `image/png`, highlighted when `bbox` is supplied |
| `POST /tables` | Optional `include_pages=1` | 201 with the processed tables, HTML, and trace, plus `source_pages` when requested |
| `GET /tables/{result_id}.html` | None (use the `id` returned by `POST /tables`) | 200 with the result page as HTML |
| `GET /trace/{result_id}` | None (use the `id` returned by `POST /tables`) | 200 with the processing trace as JSON |
| `GET /demo/altered` | None | 200 with a demonstration result in the same format as `POST /tables?include_pages=1`, plus an `altered` field: the August 2025 statement with one printed total changed in memory (Table 1, FY 2025 → Year-to-Date, Receipts, 4,690,953 → 4,691,953). It is not a real statement. |

Use one query parameter per header level, ordered from the outermost heading
to the innermost. Values are URL-encoded by the HTTP client.

The month must be six ASCII digits, from `201501` through the server's current
calendar month, inclusive. The five monthly routes share an in-memory cache of
four months of PDFs and processed tables per server process. The server fetches
and processes the PDF when the month is absent from the cache. A fifth successful load evicts
the month inserted earliest, and lookups leave that order intact. Failed
downloads and rejected PDFs are fetched again on a later request. For a given
PDF the returned results are deterministic with or without a cache entry. The
only upstream address is derived from the validated month.

```text
https://fiscaldata.treasury.gov/static-data/published-reports/mts/MonthlyTreasuryStatement_{yyyymm}.pdf
```

Monthly requests use a 20-second HTTPX timeout and a 10 MiB PDF limit. The
monthly routes reject extra query parameters. An upstream redirect returns
`upstream_error`.
Each process permits ten actual upstream fetch attempts per rolling 60 seconds
across all five monthly routes, including attempts that fail. Cache hits use no
fetch quota. A request that needs a fetch after the quota is used receives a 429
response with `Retry-After` in seconds.

The page path uses a one-based page number `n`. The `source_image` URL from
`/cell` already contains the cell's page and box. The PNG follows the PDF's
viewing rotation. At the default scale of 2, one PDF point spans two pixels
(144 dpi).

For uploads, send the PDF in the multipart `file` field, up to 10 MiB. Add the
`include_pages=1` query parameter to receive `source_pages`. It contains one
entry per distinct page containing Table 1 or Table 4, in page order. Each entry
has `page`, `width_pt`, `height_pt`, and `png_base64`. The dimensions are in
PDF points in viewing orientation. Each image shows the whole page at scale 1.5
(108 dpi).

### HTTP examples

`GET /statements/202508/summary` returned 200 using the official PDF. This excerpt
shows the table numbers, page numbers, and status counts.

```json
{
  "summary": [
    {
      "number": 1,
      "page": 5,
      "status_counts": {
        "arithmetic_checked": 75,
        "read_unchecked": 0,
        "held": 0
      }
    },
    {
      "number": 4,
      "page": 10,
      "status_counts": {
        "arithmetic_checked": 396,
        "read_unchecked": 18,
        "held": 0
      }
    }
  ]
}
```

`GET /statements/202508/cell?table=1&row_path=FY+2025&row_path=August&column_path=Receipts`
returned 200 when HTTPX served the August 2025 fixture. This excerpt omits the
`arithmetic_checks` array.

```json
{
  "row_path": [
    "FY 2025",
    "August"
  ],
  "column_path": [
    "Receipts"
  ],
  "table": 1,
  "value": 344315,
  "unit": "millions of U.S. dollars",
  "page": 5,
  "status": "arithmetic_checked",
  "source_text": "344,315",
  "bbox": [
    302.8984680175781,
    332.0292053222656,
    328.19647216796875,
    341.5841979980469
  ],
  "reasons": [],
  "source_image": "/statements/202508/page/5.png?bbox=302.8984680175781,332.0292053222656,328.19647216796875,341.5841979980469"
}
```

Sending a GET to that `source_image` URL returned 200 with
`Content-Type: image/png`. The highlighted page measured 1224 × 1584 pixels
and began with the bytes `89 50 4e 47 0d 0a 1a 0a` in hex.

`POST /tables?include_pages=1` with `data/mts_202411.pdf` in the `file` field
returned 201 with the following `source_pages` entries. The table shows
measurements and leading bytes from each decoded `png_base64` field.

| `page` | `width_pt` | `height_pt` | Decoded PNG size (pixels) | First eight bytes (hex) |
| ---: | ---: | ---: | --- | --- |
| 5 | 612.0 | 792.0 | 918 × 1188 | `89 50 4e 47 0d 0a 1a 0a` |
| 10 | 612.0 | 792.0 | 918 × 1188 | `89 50 4e 47 0d 0a 1a 0a` |

`GET /statements/202411/find?q=this+month+withheld+refunds` returned 200 when
HTTPX served the November 2024 fixture. Its body matched the MCP `find_cells`
response above.

## Header paths and evidence

Exact lookup requires one cell with both arrays matching in order, spelling,
case, and whitespace. On refusal, candidates come from the selected table and
are ranked by the number of shared distinct heading words. Source order breaks
ties. Up to five candidates with positive overlap are returned.

Search ignores case and splits on punctuation and whitespace. Every distinct
query word must appear as a whole word somewhere in the combined row and column
paths. Matches appear in source order. A query without words returns an empty
list.

A cell's `value` is a JSON integer in the range from −(2⁵³ − 1) to 2⁵³ − 1,
an exact decimal string for other amounts, or `null`. Its `source_text`
preserves the PDF token as read. The `unit` can be `null` when
unconfirmed. Pages are one-based, and `bbox` is
`[left, top, right, bottom]` in PDF points from the unrotated top-left of the
page. Check `status` and `reasons` when using a value. A passed arithmetic check
identifies the selected cell and each peer as either the printed result
(`total`) or an input (`component`).

## Refusals

MCP tool refusals appear under `error` in `structuredContent`. HTTP service
refusals appear under `detail` with the indicated status. Both have a
`code` and `message`. PDF and source-image rejections also carry
`missing_tables`, and `no_exact_match` carries `candidates`.

| Code | HTTP status | Meaning |
| --- | --- | --- |
| `invalid_month` | 400 | The month has invalid syntax or is outside the allowed range. |
| `invalid_bbox` | 400 | The box must have four finite numbers, positive width and height, and lie within the unrotated page. |
| `invalid_scale` | 400 | Scale must be a number from 1.0 through 3.0, inclusive. |
| `no_exact_match` | 404 | The table and paths failed to identify a unique cell. |
| `page_not_found` | 404 | The page number is outside the PDF. |
| `statement_not_found` | 404 | Treasury returned HTTP 404 for the month. |
| `pdf_too_large` | 413 | The PDF exceeds 10 MiB. |
| `invalid_pdf` | 422 | The PDF could not be opened or its format was invalid. |
| `encrypted_pdf` | 422 | The PDF requires a password. |
| `pdf_too_many_pages` | 422 | The PDF exceeds the pipeline's 100-page limit. |
| `missing_supported_tables` | 422 | One or both supported tables are missing. |
| `unsupported_table_layout` | 422 | The pipeline could not resolve the table layout. |
| `rate_limited` | 429 | The process has used its fetch quota for the rolling window. |
| `upstream_error` | 502 | The Treasury download failed, including redirects and other upstream HTTP errors. |
| `upstream_timeout` | 504 | The Treasury request timed out. |
| `invalid_file_path` | MCP only | Supply a local path with a `.pdf` extension. |
| `file_unreadable` | MCP only | The local PDF path could not be read as a regular file. |
| `unknown_statement_id` | MCP only | The ID is unknown, expired, or belongs to a different process. |

FastAPI returns its validation response (HTTP 422 with a `detail` array of
issues) for invalid query parameters. For example, an extra parameter produces
an issue with `type="extra_forbidden"`. MCP reports malformed tool arguments
through its SDK validation errors.
