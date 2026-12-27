# Warden runs with a model

All 18 runs behind the counts in the README, made on 24 December 2026 in UTC, which is 25 December in Japan, the date shown on the site. Each row is taken from that run's own record. In `heading_rename` the first proposal is the control that we supplied, so its first Gate result is always "rejected".

The site shows run 1 of each scenario in the first setup, and those two records are published in full: [footnote](../../web/warden/footnote_drift.json) and [heading](../../web/warden/heading_rename.json). The other 16 are summarized here only.

- **Codex, tools off**: GPT-6.2 Sol at medium effort through the Codex CLI, with the CLI's own tools disabled.
- **Codex, tools on**: the same model and effort, with the CLI's own tools enabled. In one of these runs the model opened unrelated local files, so we disabled the tools and ran the scenarios again.
- **opencode, tools on**: DeepSeek V4.1 Flash through opencode, with a 90-second limit per call.

The published code allows 30 seconds per call. The longest Codex call in these runs took 17 seconds.

| Setup | Scenario | Run | Gate results in order | Timeouts | How it ended | Proposal waiting for approval |
| --- | --- | ---: | --- | ---: | --- | --- |
| Codex, tools off | `footnote_drift` | 1 | passed | 0 | passing proposal, waiting for approval | 0.65/0.3/0.5/0.5 |
| Codex, tools off | `footnote_drift` | 2 | passed | 0 | passing proposal, waiting for approval | 0.6/0.35/0.45/0.25 |
| Codex, tools off | `footnote_drift` | 3 | passed | 0 | passing proposal, waiting for approval | 0.65/0.3/0.5/0.5 |
| Codex, tools off | `heading_rename` | 1 | rejected, passed | 0 | passing proposal, waiting for approval | Period, Interval |
| Codex, tools off | `heading_rename` | 2 | rejected, passed | 0 | passing proposal, waiting for approval | Period, Interval |
| Codex, tools off | `heading_rename` | 3 | rejected, passed | 0 | passing proposal, waiting for approval | Period, Interval |
| Codex, tools on | `footnote_drift` | 1 | passed | 0 | passing proposal, waiting for approval | 0.65/0.3/0.5/0.5 |
| Codex, tools on | `footnote_drift` | 2 | passed | 0 | passing proposal, waiting for approval | 0.65/0.3/0.5/0.5 |
| Codex, tools on | `footnote_drift` | 3 | passed | 0 | passing proposal, waiting for approval | 0.65/0.3/0.5/0.5 |
| Codex, tools on | `heading_rename` | 1 | rejected, passed | 0 | passing proposal, waiting for approval | Period, Interval |
| Codex, tools on | `heading_rename` | 2 | rejected, passed | 0 | passing proposal, waiting for approval | Period, Interval |
| Codex, tools on | `heading_rename` | 3 | rejected, passed | 0 | passing proposal, waiting for approval | Period, Interval |
| opencode, tools on | `footnote_drift` | 1 | no proposal | 2 | a call and its retry both timed out, handed to a person | – |
| opencode, tools on | `footnote_drift` | 2 | no proposal | 1 | model reported an unknown cause, handed to a person | – |
| opencode, tools on | `footnote_drift` | 3 | no proposal | 4 | a call and its retry both timed out, handed to a person | – |
| opencode, tools on | `heading_rename` | 1 | rejected, rejected | 1 | two proposals rejected, handed to a person | – |
| opencode, tools on | `heading_rename` | 2 | rejected | 3 | a call and its retry both timed out, handed to a person | – |
| opencode, tools on | `heading_rename` | 3 | rejected | 2 | a call and its retry both timed out, handed to a person | – |

The footnote proposals list the largest size ratio, smallest rise, largest rise and largest gap in points.

After these runs, the reply schema was tightened: `footnote: null`, which would switch footnote recognition off, is now refused. None of the 18 runs proposed it. The schema that the model sees therefore differs from the one used in these runs.

## Wrong limits, without a model

On 25 December 2026 (Japan time) we also gave Gate nine sets of footnote limits by hand, in the order size, lowest rise, highest rise, gap.

| Limits | What we tried | Gate | Cells held in March 2025 | Failed checks |
| --- | --- | --- | ---: | ---: |
| 0.8/0.2/0.75/1.0 | the limits in use | passed | 0 | 0 |
| 0.6/0.35/0.45/0.25 | narrower, still right | passed | 0 | 0 |
| 0.9/0.1/0.8/2.0 | wider, still right | passed | 0 | 0 |
| 0.3/0.2/0.75/1.0 | size too small | rejected | 13 | 9 |
| 0.8/0.6/0.8/1.0 | rise too high | rejected | 13 | 9 |
| 0.8/0.1/0.2/1.0 | rise too low | rejected | 13 | 9 |
| 0.8/0.2/0.75/0.0 | no gap allowed | rejected | 13 | 9 |
| 0.55/0.35/0.4/0.1 | range too narrow | rejected | 13 | 9 |
| 0.62/0.33/0.36/0.05 | range too narrow | rejected | 13 | 9 |

Gate rejected the six wrong sets. With each of the three sets that passed, all 2,814 cells in the six months read the same as under the default rules. `test_gate_rejects_wrong_footnote_limits` in [tests/test_warden.py](../../tests/test_warden.py) repeats the six rejections.
