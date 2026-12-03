# One-shot LLM vs. pipeline — 3 runs per month (generated 2026-12-03 17:20 JST)

Reporting form fixed before reading runs 2–3 (eval/llm_baseline/bare/FIXED_AT.txt). Same prompt (eval/llm_baseline/prompt.txt), model claude-sonnet-5-5 only (checked per run in the stream log), tools=Read, settings not loaded. Scoring = eval/llm_compare.py (value and both header paths must match the Treasury API).

```
## 202503 run 1
202503 Table 1 Pipeline (held=miss): 60/60
202503 Table 1 One-shot LLM (Sonnet 5.5): 60/60
202503 Table 4 Pipeline (held=miss): 313/313
202503 Table 4 One-shot LLM (Sonnet 5.5): 299/313
## 202503 run 2
202503 Table 1 Pipeline (held=miss): 60/60
202503 Table 1 One-shot LLM (Sonnet 5.5): 60/60
202503 Table 4 Pipeline (held=miss): 313/313
202503 Table 4 One-shot LLM (Sonnet 5.5): 299/313
## 202503 run 3
202503 Table 1 Pipeline (held=miss): 60/60
202503 Table 1 One-shot LLM (Sonnet 5.5): 60/60
202503 Table 4 Pipeline (held=miss): 313/313
202503 Table 4 One-shot LLM (Sonnet 5.5): 299/313
## 202606 run 1
202606 Table 1 Pipeline (held=miss): 69/69
202606 Table 1 One-shot LLM (Sonnet 5.5): 69/69
202606 Table 4 Pipeline (held=miss): 319/319
202606 Table 4 One-shot LLM (Sonnet 5.5): 319/319
## 202606 run 2
202606 Table 1 Pipeline (held=miss): 69/69
202606 Table 1 One-shot LLM (Sonnet 5.5): 69/69
202606 Table 4 Pipeline (held=miss): 319/319
202606 Table 4 One-shot LLM (Sonnet 5.5): 305/319
## 202606 run 3
202606 Table 1 Pipeline (held=miss): 69/69
202606 Table 1 One-shot LLM (Sonnet 5.5): 69/69
202606 Table 4 Pipeline (held=miss): 319/319
202606 Table 4 One-shot LLM (Sonnet 5.5): 319/319
## 202609 run 1
202609 Table 1 Pipeline (held=miss): 78/78
202609 Table 1 One-shot LLM (Sonnet 5.5): 77/78
202609 Table 4 Pipeline (held=miss): 332/332
202609 Table 4 One-shot LLM (Sonnet 5.5): 282/332
## 202609 run 2
202609 Table 1 Pipeline (held=miss): 78/78
202609 Table 1 One-shot LLM (Sonnet 5.5): 77/78
202609 Table 4 Pipeline (held=miss): 332/332
202609 Table 4 One-shot LLM (Sonnet 5.5): 294/332
## 202609 run 3
202609 Table 1 Pipeline (held=miss): 78/78
202609 Table 1 One-shot LLM (Sonnet 5.5): 77/78
202609 Table 4 Pipeline (held=miss): 332/332
202609 Table 4 One-shot LLM (Sonnet 5.5): 309/332
```

Earlier runs kept for the record: subscription CLI, settings loaded, 1 run each — 202503 358/373, 202606 374/388 (eval/LLM_COMPARE.md); 202609 runs in which the CLI also consulted a second, larger model: 410/410 twice (not Sonnet-only).

## What the misses are (eval/llm_miss_kinds.py)

- Every value miss in all 9 runs is a printed superscript footnote mark (e.g. ¹526,812) that the model copied as the prompt asked ("copy exactly as printed"). These are not misreadings.
- Header-path-only misses appear only in 2026-09 and vary by run (36, 24, 9): the model nests some 'Total --' rows under a different heading path from run to run.
- So reading accuracy is close. The pipeline's difference is that it separates footnote marks, gives the same output every run, ties each cell to its page coordinates, and checks sums.
- Determinism check: the pipeline's full JSON output for 2026-09 hashed identically in 3 consecutive runs (sha256 prefix 0a34bf04bce2046a, 2026-12-03 17:20).
