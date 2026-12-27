# SumOrHold

SumOrHold turns U.S. Treasury Monthly Treasury Statement PDFs into accessible, traceable tables and checks their printed totals and differences.

## Scope

The PDF must be a *Monthly Treasury Statement* containing **Table 1** (monthly receipts, outlays, and deficit or surplus) and **Table 4** (receipts by source). Other tables in the statement are ignored. The extractor relies on the supported titles, headings, and layout. It refuses unsupported PDFs and returns a reason, such as a missing table title or a missing Period heading. Each check reports whether the printed amounts agree with a printed total or difference.

## Demo, video, and repository

| Resource | Address |
| --- | --- |
| Web demo | `https://sumorhold.vercel.app` |
| Walkthrough video | `https://youtu.be/BkByko0-CZc` |
| Repository | `https://github.com/Driedsandwich/sumorhold` |

## Why it matters

In the PDF, position and indentation tell you what a number means. Copying the text can strip away those cues, leaving an amount without its fiscal period, receipt category, or unit. Screen reader users can encounter the same problem as they move through the table. The HTML associates each data cell with its row and column headings, links to the unit with `aria-describedby`, and displays a text status. The JSON also preserves the PDF page and bounding box so you can trace an amount back to the statement.

## How it works

```mermaid
flowchart LR
    PDF["MTS PDF"] --> HTTP["api · HTTP and Web"]
    PDF --> MCP["mcp_server · stdio"]
    Month["Month YYYYMM"] --> HTTP
    HTTP --> Extract["extract"]
    MCP --> Extract
    Extract --> Structure["structure"]
    Structure --> Verify["verify"]
    Verify --> Render["render"]
    Render --> Output["HTML · JSON · trace"]
```

**`extract`** reads positioned words from the PDF text layer and builds candidate grids using right-aligned amounts. It separates raised footnote markers from amounts using font size, baseline lift, and proximity, and keeps the original text and evidence.

**`structure`** reconstructs full row and column heading paths from indentation and position and records the printed unit. An optional `HeaderProposer` can suggest relationships. Its proposals must reference existing headings by index. The default path runs without a model call.

**`verify`** parses amounts and checks printed component sums and differences, allowing for rounding when the statement documents it. A passing check records the cell's role and the heading paths of the printed result. A failed check holds the printed result cell and records why.

**`render`** turns the verified cells into HTML and JSON and appends a rendering step to the trace. It groups column headers and uses `headers` to associate data cells with the relevant row and column headings.

**`api`** accepts multipart PDF uploads and returns the tables, HTML, and trace with a result ID. Its interactive documentation provides a browser upload form. It also answers lookups by month: given `YYYYMM`, the server builds the official Treasury PDF address itself (it accepts no other URL), rebuilds the tables, and returns all cells, a short summary, one cell, or a search result. Every cell can be traced back to the page: `GET /statements/{YYYYMM}/page/{n}.png?bbox=x0,y0,x1,y1` returns the PDF page as a PNG with that box highlighted, `/cell` includes `source_image` (a link to the cell's page and box), and `POST /tables?include_pages=1` adds images of the pages that hold Tables 1 and 4. The web page at `/` uses these endpoints.

`GET /demo/altered` takes no arguments and returns a demonstration result in the same format as `POST /tables?include_pages=1`, with an extra `altered` field that identifies the change.

**`agent`** gives agents small answers instead of whole tables: a per-table summary, one cell by exact row and column heading paths (with value, printed text, unit, page, box, state, and the checks it passed), and a heading search. A path that does not match exactly is refused with up to 5 candidate paths; the tool never picks a near match on its own.

**`mcp_server`** exposes the same pipeline over stdio for MCP clients: `load_statement_file` (a local PDF path), `get_cell`, `find_cells`, `get_source_image` (a crop of the page around one cell), and the original whole-result tool `verified_table`.

## Cell states

| State | Meaning |
| --- | --- |
| `arithmetic_checked` | At least one printed total or difference that includes the cell, as the total or as a part, agreed with its parts. This checks the printed arithmetic, not the value against another source. |
| `read_unchecked` | The cell, printed or blank, was read with its headings and location, but no check on it passed. A blank cell has no number, so a check that needs it is not run. |
| `held` | The cell is a printed total or difference that did not agree with its parts (the parts keep the status their other checks give). A cell is also held if its text could not be read as a number, a blank, a dash or a known mark, if the table's unit is missing, conflicting or unsupported, or if a mark such as `(**)` lacks its footnote in the table's notes. The reasons and source coordinates are kept. |

## Measured results

A scored cell must match the Treasury Fiscal Data API on its value and both full heading paths. The API gives dollars, so its amounts are rounded to the millions that the statement prints. A `(**)` mark matches when the API amount is below the printed threshold. Headings are compared without regard to case, spacing or a trailing colon. The denominator includes only cells with an API amount. The archived baseline uses PyMuPDF 1.26.7's `find_tables` under the same criterion.

| Month | Role | Pipeline | PyMuPDF `find_tables` | Evaluation |
| --- | --- | ---: | ---: | --- |
| 2024-11 | Development | 324/324 | 36/324 | [2024-11](eval/RESULTS_202411.md) |
| 2025-03 | Held-out, used during the fix | 373/373 | 36/373 | [2025-03](eval/RESULTS_202503.md) |
| 2026-06 | Held-out, used during the fix | 388/388 | 36/388 | [2026-06](eval/RESULTS_202606.md) |
| 2026-09 | Held-out, unseen by the coding agent | 410/410 | 36/410 | [2026-09](eval/RESULTS_202609_FRESH.md) |
| 2025-08 | Fetched after the code was frozen | 381/381 | 36/381 | [2025-08](eval/RESULTS_202508_FRESH.md) |
| 2024-07 | Fetched after the code was frozen | 378/378 | 36/378 | [2024-07](eval/RESULTS_202407_FRESH.md) |

Before the footnote fix, the pipeline scored 359/373 and held 130 of 510 cells read in 2025-03, scored 374/388 and held 145 of 528 in 2026-06, and scored 395/410 and held 144 of 543 in 2026-09 (the fix now reads 465, 483 and 492 cells in those months and holds none; the earlier version also read the footnote text printed under the tables as extra table rows, 45 more cells in 2025-03 and 2026-06 and 51 in 2026-09). The fix uses font size, baseline lift, and adjacency to separate superscript footnote markers from amounts. The AI agent that wrote the brief for this fix had seen the 2026-09 score from before the fix; the brief contains no 2026-09 material. [Earlier results](eval/RESULTS.md) · [2026-09 results](eval/RESULTS_202609_FRESH.md)

Cell states below count all pipeline output, including cells with no API amount. For example, 2026-09 had 492 output cells and 410 scored cells.

| Month | `arithmetic_checked` | `read_unchecked` | `held` |
| --- | ---: | ---: | ---: |
| 2024-11 | 381 | 18 | 0 |
| 2025-03 | 447 | 18 | 0 |
| 2026-06 | 465 | 18 | 0 |
| 2026-09 | 474 | 18 | 0 |
| 2025-08 | 471 | 18 | 0 |
| 2024-07 | 468 | 18 | 0 |

In each month, the 18 cells marked `read_unchecked` (shown on the page as "Read, unchecked") are blank cells, always at the same positions: Table 4, Individual Income Taxes, the Withheld, Presidential Election Campaign Fund, and Other rows, in the Refunds and Receipts columns of each period. Nothing is printed there (the JSON marks them `kind: "blank"`, and the Fiscal Data API has no value for them either); those rows print only Gross Receipts. A check that needs one of these blanks is not run (15 such checks in each month), so no check on them passes. Every printed entry in Tables 1 and 4 of these 6 months, including the `(**)` mark (less than $500,000) and the `......` mark (no transactions), took part in a printed total or difference that agreed.

## Comparison with a language model given one prompt

Each month had 3 runs with `claude-sonnet-5-5`, the same prompt asking for values exactly as printed, the Read tool, and no loaded settings. The reporting format was fixed before the results of runs 2 and 3 were read. [Prompt](eval/llm_baseline/prompt.txt) · [Evaluation](eval/LLM_COMPARE_3RUNS.md)

| Month | Pipeline | LLM run 1 | LLM run 2 | LLM run 3 |
| --- | ---: | ---: | ---: | ---: |
| 2025-03 | 373/373 | 359/373 | 359/373 | 359/373 |
| 2026-06 | 388/388 | 388/388 | 374/388 | 388/388 |
| 2026-09 | 410/410 | 359/410 | 371/410 | 386/410 |

Two earlier 2026-09 runs were not Sonnet-only (the CLI also consulted a second, larger model during the run) and both scored 410/410. They are reported here and excluded from the table, which lists Sonnet-only runs.

Reading accuracy was close. Every value miss across the 9 runs came from a superscript footnote mark copied as requested, such as `¹526,812`. Header-path-only misses occurred in 2026-09, with 36, 24, and 9 per run as some `Total --` rows moved between parent headings. The pipeline separates footnote marks, ties cells to page coordinates, checks printed arithmetic, and runs without a model call. The recorded 2026-09 JSON had the same SHA-256 hash across 3 runs, with prefix `0a34bf04bce2046a`. [Comparison notes](eval/LLM_COMPARE_3RUNS.md)

## Repairing a reading rule

The extractor depends on a few layout rules, such as the word at the head of the first column and the size and height of a footnote mark. When a rule no longer fits, the tool holds numbers or refuses the table. Warden is a command-line workflow in which a model can propose a new rule and code tests it before a person decides.

| Role | Who does it | What it does |
| --- | --- | --- |
| Watch | Code | Opens an incident when the table is refused or a number is held |
| Repair | A language model | Reads evidence through three read-only tools and proposes new heading words or footnote measurements |
| Gate | Code | Reads the target and the reference months again with the proposed rule, and rejects it if a check fails, a reference month changes in any cell, or the target still has a held cell. A target that was readable before may not lose rows, cells or passing checks, and a changed value needs a passing check. In a target that was refused before, every number needs one |
| Approval | A person | Accepts or rejects a proposal that passed. The current rule stays in use until then |

The model cannot change the arithmetic checks, the rounding allowance or the reasons for holding a number. The proposal has no fields for them.

Both scenarios are experiments we set up. One uses the original March 2025 PDF with footnote recognition switched off on purpose. The other uses an altered copy of the August 2025 PDF in which `Period` was replaced with `Interval`.

| Scenario | With the starting rule | With the proposed rule |
| --- | --- | --- |
| Footnote recognition off, March 2025 | 13 cells held, 9 checks failed, 238 passed | 0 held, 0 failed, 254 passed |
| Renamed heading, altered August 2025 | Table 1 refused | 489 cells read, 0 held |

In the heading scenario we supplied the first proposal ourselves, as a control: accept only `Interval`. Gate rejected it because the other five months were refused. The model then proposed accepting either word, and all six months passed. In the footnote scenario the only reference month, November 2024, reads the same with or without footnote recognition, so the printed totals of March 2025 did the deciding. Gate also rejected six deliberately wrong sets of footnote limits.

Every run of these scenarios that we made with a model is counted here. Each setup ran each scenario three times. [How each run ended](eval/warden/RUNS.md)

| Setup | Runs that ended with a passing proposal waiting for approval |
| --- | ---: |
| GPT-6.2 Sol, medium effort, Codex CLI with its own tools disabled (the runs shown on the site) | 6/6 |
| GPT-6.2 Sol, Codex CLI with its own tools enabled (in one run it opened unrelated local files, so we disabled them) | 6/6 |
| DeepSeek V4.1 Flash through opencode with its tools enabled, 90-second limit | 0/6, mostly timeouts |

The web page at `/warden` replays one saved run of each scenario. It does not call a model or change a rule. The counts above describe the setups; six runs are too few to rank the models. [How Warden works](docs/WARDEN.md) · [Footnote run](web/warden/footnote_drift.json) · [Heading run](web/warden/heading_rename.json)

## Try it

**Web.** Open `https://sumorhold.vercel.app`. It loads the August 2025 statement and shows how many cells are in each state; `https://sumorhold.vercel.app/?month=202609` opens another tested month. Select a count to filter the list, then open a row (click or Enter) to see the table excerpt, the PDF page with the cell's box drawn on it, and the printed arithmetic the cell passed. To try your own file, choose a PDF and select Process PDF; non-MTS PDFs are refused with a message. Locally, the same page is at `http://localhost:8765/`.

**Try a held cell.** Select **Try an altered copy**, or call the demo endpoint below. The server makes an in-memory demonstration copy of the August 2025 statement and changes the printed Table 1 FY 2025 Year-to-Date Receipts total from `4,690,953` to `4,691,953` (millions of U.S. dollars). The result describes a copy made for demonstration. For the official figures, use the August 2025 month lookup. The demo copy has 469 arithmetic-checked cells, 18 unchecked cells, and 2 held cells (Year-to-Date Receipts and Deficit/Surplus).

```sh
curl --noproxy localhost --fail-with-body http://localhost:8765/demo/altered
```

**HTTP.** Send the PDF as the multipart field `file`. The response includes `id`, `tables`, `html`, and `trace`.

```sh
curl --noproxy localhost --fail-with-body -F 'file=@data/mts_202411.pdf' http://localhost:8765/tables
```

**Lookup by month.** The demo fetches the official statement for the month you name.

```sh
curl "https://sumorhold.vercel.app/statements/202508/summary"
curl -G "https://sumorhold.vercel.app/statements/202508/cell" \
  --data-urlencode "table=1" --data-urlencode "row_path=FY 2025" \
  --data-urlencode "row_path=August" --data-urlencode "column_path=Receipts"
```

The cell answer for that request is `344315` (printed `344,315`, millions of U.S. dollars, page 5, `arithmetic_checked`). Typed errors and status codes are listed in [the agent interface notes](docs/AGENT_INTERFACE.md).

**MCP.** In a client that accepts an `mcpServers` configuration, replace the example paths with absolute paths to your virtual environment's Python and the server script. Call `load_statement_file` with a local PDF path, then `get_cell` or `find_cells` with the returned `statement_id`. `verified_table` still returns the whole result (`tables`, `html`, `trace`) from a base64-encoded PDF. [A recorded agent run](eval/agent_run/AGENT_RUN_202508.md) shows a general-purpose LLM, given only these tools, answering a fixed question about the 2025-08 statement.

```json
{
  "mcpServers": {
    "sumorhold": {
      "command": "/absolute/path/to/repo/.venv/bin/python",
      "args": ["/absolute/path/to/repo/mcp_server.py"]
    }
  }
}
```

**One JSON cell.** This is the first arithmetic-checked number emitted for Table 1 of the [bundled July statement](heldout/mts_202407.pdf). The coordinates are PDF points from the top left of the unrotated page, and page numbering starts at one.

```json
{
  "value": 318500,
  "kind": "number",
  "source_text": "318,500",
  "footnote": null,
  "footnote_evidence": null,
  "row_header_path": [
    "FY 2023",
    "October"
  ],
  "column_header_path": [
    "Receipts"
  ],
  "unit": "millions of U.S. dollars",
  "page": 5,
  "bbox": [
    291.552978515625,
    59.675010681152344,
    316.8509826660156,
    69.29301452636719
  ],
  "bbox_kind": "text",
  "status": "arithmetic_checked",
  "reasons": [],
  "arithmetic_checks": [
    {
      "description": "Stated total vs component sum",
      "role": "component",
      "total_row_index": 13,
      "total_column_index": 0,
      "total_row_header_path": [
        "FY 2023",
        "Year-to-Date"
      ],
      "total_column_header_path": [
        "Receipts"
      ]
    },
    {
      "description": "Deficit/surplus vs outlays less receipts",
      "role": "component",
      "total_row_index": 1,
      "total_column_index": 2,
      "total_row_header_path": [
        "FY 2023",
        "October"
      ],
      "total_column_header_path": [
        "Deficit/Surplus (-)"
      ]
    }
  ]
}
```

## Run locally and reproduce the scores

From the repository root, create and activate an environment, install dependencies, run the tests, and start the HTTP server.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest
python -m uvicorn api.main:app --host localhost --port 8765
```

With the environment active, run the offline scorer against the bundled PDFs and API snapshots.

```sh
for month in 202411 202503 202606 202609 202508 202407; do
  python eval/run.py --month "$month"
done
```

Rescore the saved Sonnet responses locally. These commands make no model calls.

```sh
for run in _r1 _r2 _r3; do
  for month in 202503 202606 202609; do
    python eval/llm_compare.py --months "$month" --llm-dir eval/llm_baseline/bare --suffix "$run"
  done
done
```

## Limits

- Only MTS Tables 1 and 4 in the supported text layout are in scope. The parser needs a PDF text layer, and layout changes may cause an upload to be refused.
- The Fiscal Data API is derived from the same statements. Agreement measures extraction and heading association. The arithmetic checks cover relationships among the printed amounts.
- Warden has been tried on two scenarios we set up, with two kinds of rule. Approval changes the rules for that local command-line scenario only. The web, HTTP and MCP entry points keep the default rules.
- The evaluation covers 6 months from 2024-07 through 2026-09. The pipeline held no cells on those statements. The `mutated_total` test demonstrates a hold on an altered copy of a statement with a changed printed total.

## AI tool disclosure

AI assistance was used for these kinds of work: drafting the core code, the footnote fix and Warden from written specifications, producing layout sketches for the Warden page, writing tests, reviewing diffs, running and summarizing the measurements, drafting documentation, proposing candidate names, and synthesizing the demo video's narration voice. The reported numbers come from scripts and records in this repository. The language model in the comparison section (given one prompt to copy both tables) is a measured baseline, not part of the build. Warden's Repair role calls a language model when an operator runs it. The web demo does not.

## Sources and license

- The U.S. Treasury Monthly Treasury Statement PDFs and Fiscal Data API snapshots are U.S. government works. The inputs used for evaluation are included. [Development inputs](data/) · [Held-out inputs](heldout/) · [Fiscal Data API](https://api.fiscaldata.treasury.gov)
- Built with Python, FastAPI, Uvicorn, Pydantic, PyMuPDF, the MCP Python SDK, pytest, and Docker. [Dependencies](requirements.txt) · [Development dependencies](requirements-dev.txt) · [Container setup](deploy/README.md)
- The demo video's narration is synthesized speech from the open-weight Kokoro-82M model (weights Apache-2.0), run locally through kokoro-onnx (MIT). [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) · [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx)
- PyMuPDF is dual-licensed under GNU AGPL 3.0 or an Artifex commercial license. This repository uses the AGPL option and is released under AGPL-3.0. [PyMuPDF](https://github.com/pymupdf/PyMuPDF) · [LICENSE](LICENSE)
- [日本語の README](docs/README.ja.md)
