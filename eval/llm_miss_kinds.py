"""Classify one-shot LLM misses (same scoring as eval/llm_compare.py) into: no cell / value wrong / header path only / footnote-marked raw."""
import argparse, re, sys
from decimal import Decimal
from pathlib import Path
import pymupdf
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval import run as E
from eval.llm_compare import llm_rows

ROOT = Path(__file__).resolve().parents[1]

def main(month, answer_path):
    d = ROOT / "heldout"; pdf = (d / f"mts_{month}.pdf").read_bytes()
    answer = Path(answer_path).read_text()
    kinds = {"missing": 0, "value_wrong": 0, "header_only": 0}; fn_marked = 0; total = 0; ex = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        regions = E.target_regions(doc)
        for number in E.FIELDS:
            p, top, bottom = regions[number]; page = doc[p]
            text = page.get_text(clip=(page.rect.x0, top, page.rect.x1, bottom))
            b = re.search(r"\(\*\*\)\s*Less than absolute value of \$([\d,]+)", text)
            thr = Decimal(b[1].replace(",", "")) / 1_000_000 if b else None
            oracle = E.load_oracle(d / f"api_mts_table_{number}_{month}.json", number)
            checks, _ = E.compare(llm_rows(answer, number), oracle, number, rounding=True, threshold=thr)
            for c in checks:
                if c.expected is None: continue
                total += 1
                if c.value_and_headers_ok: continue
                if c.observed is None: k = "missing"
                elif not c.value_ok: k = "value_wrong"
                else: k = "header_only"
                kinds[k] += 1
                raw = c.observed.raw if c.observed else ""
                if re.search(r"\d\s*[/\\]?\d?\s*$", raw) and re.search(r"[A-Za-z*/]|\d{1,3}(,\d{3})+\d", raw): fn_marked += 1
                if len(ex) < 6: ex.append((number, k, " > ".join(c.row.path)[-60:], " > ".join(c.column)[-40:], str(c.expected), raw))
    print(f"{month} {Path(answer_path).name}: miss={sum(kinds.values())}/{total} {kinds}")
    for e in ex: print("   ", e)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("month"); ap.add_argument("answer"); a = ap.parse_args(); main(a.month, a.answer)
