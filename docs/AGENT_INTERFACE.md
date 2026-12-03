# Agent interface

The `mts-tables` service exposes Tables 1 and 4 from a Monthly Treasury Statement.
Start with the summary to discover header paths, use search to narrow the choices,
and send both paths to retrieve a single cell and its PDF evidence.

## MCP over stdio

| Tool | Arguments | Result |
| --- | --- | --- |
| `load_statement_file` | `path` (string) | `statement_id` and a `summary` array |
| `get_cell` | `statement_id` (string), `table` (integer), `row_path` and `column_path` (arrays of strings) | A single cell with its provenance and passed arithmetic checks |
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
    "mts-tables": {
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

Using only `["November"]` for the row with the same table and column returned
this refusal. The excerpt shows the first two candidates.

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
| `GET /statements/{yyyymm}/cell` | `table` (integer), repeated `row_path` and `column_path` (strings) | 200 with the cell object |
| `GET /statements/{yyyymm}/find` | `q` (string) | 200 with a `cells` array of up to ten matches |

Use one query parameter per header level, ordered from the outermost heading
to the innermost. Values are URL-encoded by the HTTP client.

The month must be six ASCII digits, from `201501` through the server's current
calendar month, inclusive. The three routes share an in-memory cache of four
months of processed tables per server process. The server fetches and processes
the PDF when the month is absent from the cache. A fifth successful load evicts
the month inserted earliest, and lookups leave that order intact. Failed
downloads and rejected PDFs are fetched again on a later request. For a given
PDF the returned results are deterministic with or without a cache entry. The
only upstream address is derived from the validated month.

```text
https://fiscaldata.treasury.gov/static-data/published-reports/mts/MonthlyTreasuryStatement_{yyyymm}.pdf
```

Requests use a 20-second HTTPX timeout and a 10 MiB PDF limit. Extra query
parameters are rejected. An upstream redirect returns `upstream_error`.
Each process permits ten actual upstream fetch attempts per rolling 60 seconds
across all three routes, including attempts that fail. Cache hits use no fetch
quota. A request that needs a fetch after the quota is used receives a 429
response with `Retry-After` in seconds.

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
returned 200 using the official PDF. This excerpt omits the `arithmetic_checks`
array.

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
  "reasons": []
}
```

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

A cell's `value` is an integer, an exact decimal string, or `null`. Its
`source_text` preserves the PDF token as read. The `unit` can be `null` when
unconfirmed. Pages are one-based, and `bbox` is
`[left, top, right, bottom]` in PDF points from the unrotated top-left of the
page. Check `status` and `reasons` when using a value. A passed arithmetic check
identifies the selected cell and each peer as either the printed result
(`total`) or an input (`component`).

## Refusals

MCP tool refusals appear under `error` in `structuredContent`. HTTP service
refusals appear under `detail` with the indicated status. Both have a
`code` and `message`. PDF rejections also carry `missing_tables`, and
`no_exact_match` carries `candidates`.

| Code | HTTP status | Meaning |
| --- | --- | --- |
| `invalid_month` | 400 | The month has invalid syntax or is outside the allowed range. |
| `no_exact_match` | 404 | The table and paths failed to identify a unique cell. |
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
