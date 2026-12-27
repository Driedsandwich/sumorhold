# Runs

The `runs` package records and replays work independently of the PDF endpoints. Recording and budget checks are opt-in for callers. The HTTP endpoints are read-only.

## Records

Create a `Run` with an ID, title and timezone-aware start time. Use `PublicInput` for public filenames and their SHA-256 digests. Run IDs use ASCII letters, digits, underscores and hyphens. The ID `budget` is reserved by the HTTP API.

`Run.append(step)` and `Run.finish(...)` return new snapshots. Steps are numbered starting at 1, and an optional parent points to an earlier step. Finish as `completed`, `stopped` or `failed`. Stopped and failed runs require a reason from `STOP_REASONS`. Use a null duration when the step was unmeasured. Step usage counts model calls and tokens, and run totals are calculated from the steps. USD amounts are decimal strings in JSON and are stored as `Decimal` in Python. Amounts must be nonnegative, below 10¹³ USD, and exact to 18 decimal places.

Pass only public data you want recorded in step inputs and outputs. These payloads are copied and made immutable. Fields whose names end in `authorization`, `api_key`, `token`, `secret`, `password` or `cookie` are redacted throughout both payloads, ignoring case and separators (for example `X-Api-Key` and `accessToken`). The caller is responsible for keeping secrets out of other fields and free text.

`Run.load(path)` and `Run.from_json(...)` validate the record schema and totals and accept up to 1 MiB and 500 steps. The store reads valid `runs/saved/*.json` records at initialization. It accepts `saved` and `injected_fault` origins for these files and skips invalid files. `RunStore.publish(run)` keeps the most recently published snapshots in memory, up to 16 runs. For the same ID a published running snapshot can be extended or finished.

## Budget

Call `Budget.start_run()` before starting a run, then use the returned run budget to reserve a `Work` allowance before each operation. Count all steps and calls you intend to perform, and reserve an upper bound on their cost. A `BudgetExceeded` exception carries the limit name, current usage including pending reservations, and the maximum. An amount equal to the limit is allowed.

After work returns or fails, call `reservation.settle(actual)` once, including any incurred calls and cost. Settle with `Work()` if the operation used nothing. If an actual amount exceeds the reservation, `settle` counts the full amount and then raises `ValueError`. The daily call limit combines model and tool calls. Reservations and their settlements belong to the UTC day of reservation, so settling across midnight leaves the new day's usage alone. The period total spans UTC day changes and lasts for the lifetime of the counter store.

The elapsed limit checks monotonic time since the run started plus the optional `seconds` argument to `reserve`. Use that argument to check whether a planned duration fits before starting an operation. The caller is responsible for enforcing a timeout on work it starts. Pass `now` and `elapsed_clock` to `Budget` to supply clocks.

`Limits` defines the defaults and hard ceilings. To lower a limit, set the corresponding `RUNS_` environment variable with the field name in uppercase. For example, `run_model_calls` uses `RUNS_RUN_MODEL_CALLS`. Values above the code ceiling are capped. Zero is allowed.

The default counter store is in-process memory. Usage resets when the process restarts, and separate workers or instances each have their own counters. This does not guarantee an aggregate limit across workers or instances. `CounterStore.transaction()` is the replacement interface for atomically reading and updating the daily and period counters. Per-run state lives with the run budget in the calling process.

Call `saved_fallback(error, store)` with a `BudgetExceeded` to obtain the limit name and the ID of a completed saved run, if one is available.

## Read-only HTTP API

| Route | Response |
| --- | --- |
| `GET /runs` | Metadata for saved and recent runs |
| `GET /runs/{id}` | Full run record |
| `GET /runs/{id}.html` | Self-contained HTML replay with Previous, Next, Play and Stop controls |
| `GET /runs/budget` | Effective limits and current UTC-day and period counters for this process |

The replay includes all steps in the page body. With JavaScript enabled, Left and Right move between steps, Space toggles playback, and Escape stops playback. Run IDs are looked up in the store, and unknown IDs return 404.

## Saved example

Run `python -m runs.make_sample` from the repository root to regenerate `runs/saved/mts-202411.json` from `data/mts_202411.pdf`. The script calls `process_pdf` with its default geometry-based structure inference. The extraction, structure, arithmetic checks and per-table cell counts come from its output. The sample records the pipeline start and end times and marks step durations as unmeasured. Model usage and cost are zero.
