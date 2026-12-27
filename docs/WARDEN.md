# Warden

Warden is an offline CLI for diagnosing layout drift in Tables 1 and 4 of the Monthly Treasury Statement. Run it from the repository root with the project dependencies available.

## Scenarios and commands

| Scenario | Target | Baseline candidates | Starting rules |
| --- | --- | --- | --- |
| `footnote_drift` | Original March 2025 Treasury PDF | November 2024 | Superscript recognition deliberately disabled for the experiment |
| `heading_rename` | In-memory copy of the August 2025 PDF with Table 1's `Period` replaced by `Interval` | Other five bundled months | Default rules |

The footnote scenario simulates a rule failure against an original PDF. The numbered-note boundary detector still uses the default geometry. This setup reproduces disabling the superscript match at the cell and is independent of the earlier parser revision described in the README. The heading scenario redacts the isolated word and inserts replacement text on its original baseline, using the same PDF operations as the altered demo. The record identifies the copy as an injected fault. With `--control-patch`, the first proposal replaces `Period` with `Interval`. The CLI supplies that proposal for the regression test. Repair receives the rejected patch and Gate's reasons for its next proposal.

```sh
export WARDEN_MODEL_COMMAND='/path/to/model-wrapper --json'
python -m warden run --scenario footnote_drift --output-dir files
python -m warden run --scenario heading_rename --control-patch --output-dir files
python -m warden approve RUN_ID --output-dir files
python -m warden reject RUN_ID --output-dir files
python -m warden eval --output-dir files
```

The output directory defaults to the current directory. Use the same directory for a run and its human decision. The scenario starts with its initial rules in a fresh directory. Later runs of that scenario use its approved rules from that directory.

## Roles and evidence

- **Watch** runs the target through the deterministic pipeline with the current rules. A refusal or a held cell creates an incident. A clean target completes the run.
- **Repair** asks the command for one JSON object per turn. The prompt includes the turn schema, which carries field ranges and no working values. A tool turn names one of the three read-only tools below. A final turn gives a cause (`raised_footnote`, `row_heading`, or `unknown`), a list of evidence IDs, and a patch for a known cause. Warden validates all model replies and discards diagnoses that cite IDs absent from the returned evidence.
- **Gate** applies the proposed patch to a copy of the starting layout rules and reruns the target and every selected reference PDF. A reference qualifies when the starting rules can read it with zero held cells. The record lists the selected and excluded months. If no reference qualifies, the run goes to human review before any model call.

| Tool | Evidence |
| --- | --- |
| `held` | The refusal reason or up to 20 held cells, with zero-based indices and bounded text and reasons |
| `cell_spans` | Up to 12 nearby spans for one cell, with page, font size, baseline, and box |
| `heading_lines` | Up to eight lines below a table title, with page and boxes, including when the target was refused |

The command receives a JSON prompt on stdin and returns UTF-8 JSON on stdout. Warden starts it without a shell, allows 30 seconds per call, and caps stdout at 8 KiB. Treat the configured command as trusted local code. PDF text travels inside tool output fields as untrusted evidence. The command has no tool dispatch authority beyond returning a validated tool turn.

`LayoutRules` contains exact heading words for the two tables and the four superscript geometry bounds, or a disabled superscript setting. A patch carries the SHA-256 of its base and only the fields being replaced. The schema has no fields for changing verifier tolerances, rounding, or hold conditions.

## Gate and human review

A proposal must pass all of these checks:

1. Every baseline must preserve the complete set of cells and each cell's value, heading paths, status, source text, page, and bounding box.
2. The target must be readable with zero held cells and zero failed arithmetic checks. If the target was readable before the change, each table must retain at least its previous number of rows, cells, and passing arithmetic checks.
3. When the previous reading is available, every cell whose value changed must participate in at least one passing arithmetic check. Source coordinates identify the same printed cell when row indices shift, and the row and column indices are used when the box itself changed.
4. When the target was refused before the change, there is no earlier reading to compare. Each table must then have passing arithmetic checks, and every numeric value must take part in at least one.

The saved runs were recorded before check 4 was added and before the reply schema refused `footnote: null`. A test applies every recorded proposal to the current Gate and compares the reasons and counts with the record.

Gate returns reasons for a rejected proposal. Warden stops after two proposals, including any control proposal. An unknown cause goes to human review without a patch. A malformed turn, a timeout, or a command error gets one retry. A failed retry or an invalid evidence citation ends repair with an error for human review. The existing `RUNS_*` budget reserves and settles the steps, tool calls, model calls, and time allowance. A refused reservation stops the run before the next operation. The time allowance is checked at that point, so PDF work already in progress runs to its end. The records that open a run and report a budget stop are outside the step allowance. The command interface measures calls and elapsed time. Tokens and USD are unavailable and appear as JSON `null` in the affected usage and totals. Command spend cannot be enforced by the monetary counters.

A passing patch enters `awaiting_approval`. Warden writes a `Run` JSON and a standalone HTML file using the existing replay renderer under `warden-runs/`. A human approves or rejects by run ID. Approval checks that the patch still matches the active rule digest. The output directory is trusted: anyone who can write to it can change a saved proposal or the active rules, so keep it private to the operator. Both decisions record the time, previous rules, candidate, and any approved rules in the scenario's state JSON. A file lock and atomic replacement serialize the state write.

## Saved runs on the web page

`GET /warden` renders the two records in `web/warden/` as a step-by-step page, and `GET /warden/footnote_drift.json` and `GET /warden/heading_rename.json` return them unchanged. The page takes its counts, readings and proposed values from those records. `python -m web.make_warden_crops` redraws the PDF details from the bundled statements. The page makes no model call and has no approval control.

## Offline evaluation and scope

`eval` uses both the default and footnote-disabled rules on all six original PDFs. It writes `warden-eval.json` and `warden-eval.md` with held cells, passing arithmetic checks, and API matches. The score uses the existing evaluator's non-null API amounts, printed rounding and threshold conventions, and full heading paths. Only the offline scorer opens the bundled API snapshots. Gate's arithmetic checks use the PDF.

Warden covers the two local scenarios and only the supported text-layer tables. Its approved state applies to that CLI scenario. The HTTP and MCP entry points continue to use their existing defaults. Warden has no image diagnosis, run resumption, or repository automation.
