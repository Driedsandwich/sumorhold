"""Same-yardstick comparison (fixed 12/03 16:26): value and full header path both match / non-null API cells.
Pipeline held cells count as misses (same rule as case 1). LLM blanks/missing count as misses."""
import json, re, sys
from decimal import Decimal
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import pymupdf
from eval import run as E
from pipeline import process_pdf

def llm_rows(answer: str, number: int):
    t = answer[answer.index("{"): answer.rindex("}") + 1]
    tables = {tb["number"]: tb for tb in json.loads(t)["tables"]}
    tb = tables.get(number)
    if not tb: return []
    cols = [tuple(p) for p in tb["column_header_paths"]]
    rows = []
    for r in tb["rows"]:
        vals = r.get("values") or []
        cells = tuple(E.Observed(v or "", E.parse_baseline_amount(v or ""), cols[j] if j < len(cols) else (), None)
                      for j, v in enumerate(vals))
        if r.get("row_header_path"): rows.append(E.OutputRow(tuple(" ".join(x.split()) for x in r["row_header_path"]), cells))
    return rows

def main(months=("202503", "202606"), llm_dir=None, suffix=""):
    tot = {"Pipeline (held=hit if right)": [0, 0], "Pipeline (held=miss)": [0, 0], "One-shot LLM (Sonnet 5.5)": [0, 0], "PyMuPDF find_tables": [0, 0]}
    for month in months:
        d = ROOT / "heldout"; pdf = (d / f"mts_{month}.pdf").read_bytes()
        tables, _ = process_pdf(pdf); pt = {t.structured.grid.number: t for t in tables}
        answer = (Path(llm_dir) if llm_dir else ROOT / "eval/llm_baseline").joinpath(f"answer_{month}{suffix}.txt").read_text()
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            regions = E.target_regions(doc)
            for number in E.FIELDS:
                p, top, bottom = regions[number]; page = doc[p]
                text = page.get_text(clip=(page.rect.x0, top, page.rect.x1, bottom))
                b = re.search(r"\(\*\*\)\s*Less than absolute value of \$([\d,]+)", text)
                thr = Decimal(b[1].replace(",", "")) / 1_000_000 if b else None
                oracle = E.load_oracle(d / f"api_mts_table_{number}_{month}.json", number)
                res = {}
                for name, rows in (("pipe", E.pipeline_rows(pt[number])), ("llm", llm_rows(answer, number)),
                                   ("ft", E.find_tables_rows(E.table_fragments(page, top, bottom)))):
                    checks, _ = E.compare(rows, oracle, number, rounding=True, threshold=thr)
                    res[name] = [c for c in checks if c.expected is not None]
                n = len(res["pipe"])
                for key, checks, held_miss in (("Pipeline (held=hit if right)", res["pipe"], False), ("Pipeline (held=miss)", res["pipe"], True),
                                               ("One-shot LLM (Sonnet 5.5)", res["llm"], False), ("PyMuPDF find_tables", res["ft"], False)):
                    ok = sum(c.value_and_headers_ok and not (held_miss and c.held_before_oracle) for c in checks)
                    tot[key][0] += ok; tot[key][1] += n
                    print(f"{month} Table {number} {key}: {ok}/{n}")
    print("\n| Method | " + " + ".join(months) + " |\n|---|---:|")
    for k, (a, b) in tot.items(): print(f"| {k} | {a}/{b} ({a/b:.1%}) |")

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", nargs="+", default=["202503", "202606"], help="heldout months to compare (scoring unchanged)")
    ap.add_argument("--llm-dir", default=None, help="folder holding answer_<month><suffix>.txt (default eval/llm_baseline)")
    ap.add_argument("--suffix", default="", help="answer file suffix, e.g. _r1")
    a = ap.parse_args()
    main(tuple(a.months), a.llm_dir, a.suffix)
