"""Render the two saved Warden runs as one self-contained page. Figures come from the run records."""

from base64 import b64encode
from html import escape
import json
from pathlib import Path

from app_info import REPO_URL, TOOL_NAME


WEB = Path(__file__).resolve().parent
SAVED = WEB / "warden"
MONTH_NAMES = {
    "202407": "Jul 2024", "202411": "Nov 2024", "202503": "Mar 2025",
    "202508": "Aug 2025", "202606": "Jun 2026", "202609": "Sep 2026",
}


def _picture(name: str, alt: str) -> str:
    data = b64encode((SAVED / f"{name}.png").read_bytes()).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" alt="{escape(alt)}">'


def _outputs(run: dict, name: str) -> list[dict]:
    return [step["output"] for step in run["steps"] if step["name"] == name]


def _table(head: list[str], rows: list[list[str]], caption: str) -> str:
    header = "".join(f'<th scope="col">{cell}</th>' for cell in head)
    body = "".join(
        f'<tr><th scope="row">{row[0]}</th>' + "".join(f"<td>{cell}</td>" for cell in row[1:]) + "</tr>" for row in rows
    )
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{escape(caption)}"><table>'
            f"<caption>{caption}</caption><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>")


def _tag(kind: str, text: str) -> str:
    return f'<span class="tag {kind}">{text}</span>'


def _step(role: str, actor: str, title: str, body: str) -> dict:
    return {"role": role, "actor": actor, "title": title, "body": body}


def _human() -> dict:
    return _step("Human", "a person", "Nothing changes until a person approves", """
      <p>The tests passed, and the rule in use is still the old one. The run stops here and waits.</p>
      <p>Approval happens on the operator's own machine, with the ID of a run made there:</p>
      <pre>python -m warden approve RUN_ID --output-dir files</pre>
      <p>We approved a copy of this run to test the next part. The same scenario then finished with no incident,
      and a second approval of the same run was refused.</p>""")


def _footnote(run: dict) -> dict:
    before = _outputs(run, "Read target month")[0]
    after = _outputs(run, "Test the patch")[-1]["months"]["202503"]
    spans = _outputs(run, "cell_spans")[0]["spans"]
    patch = _outputs(run, "Submit diagnosis")[-1]["patch"]["footnote"]
    mark, amount = spans[0], spans[1]
    broken = _outputs(run, "held")[0]["cells"][0]["text"]
    measures = [
        ["Size of the mark, compared with the number", f"at most {patch['max_size_ratio']}"],
        ["How far it is raised, compared with the number's size",
         f"{patch['min_rise_ratio']} to {patch['max_rise_ratio']}"],
        ["Gap between the mark and the number", f"at most {patch['max_gap_pt']} pt"],
    ]
    return {
        "id": "footnote", "tab": "A footnote stuck to a number", "run": run["id"],
        "setting": "Real Treasury PDF, March 2025. We switched off footnote recognition on purpose for this experiment.",
        "printed": _picture("footnote_drift_number", f"The PDF prints a small raised 1 directly before {amount['text']}"),
        "old": (escape(broken), _tag("held", "Held")), "new": (escape(amount["text"]), _tag("checked", "Arithmetic checked")),
        "steps": [
            _step("Watch", "code", f"{before['held']} numbers could not be confirmed", f"""
              <figure>{_picture('footnote_drift_context', 'Table 4 of the PDF, with raised footnote marks printed before two amounts')}
              <figcaption>Table 4, page 10 of the PDF. The raised 1 is a footnote mark.</figcaption></figure>
              <p>Without footnote recognition, the mark joined the amount: <b class="mono">{escape(broken)}</b>.
              As a result, {before['failed']} printed totals and differences no longer added up. The tool held the numbers it
              could not confirm and opened an incident.</p>"""),
            _step("Repair", "a language model", "The model looked at the page and proposed new limits", f"""
              <p>It asked for the held cells, then for the text around one of them.</p>
              {_table(['Text on the page', 'Size', 'Baseline'], [[f'<span class="mono">{escape(s["text"])}</span>', f'{s["size"]:g} pt', f'{s["baseline"]:.1f}'] for s in (mark, amount)], 'What the model was shown')}
              <p>A smaller baseline number sits higher on the page. From this it proposed when a small raised digit should be
              read as a footnote mark:</p>
              {_table(['Limit', 'Proposed value'], measures, 'The whole proposal: four numbers, no code')}
              <p>The model cannot change the arithmetic checks, the rounding allowance or the reasons for holding a number.</p>"""),
            _step("Gate", "code", "The proposal passed its tests", f"""
              {_table(['March 2025', 'Current rule', 'Proposed rule'], [['Numbers held', str(before['held']), str(after['held'])], ['Failed checks', str(before['failed']), str(after['failed'])], ['Passing checks', str(before['passed']), str(after['passed'])]], 'The same PDF, read with each rule')}
              <p>In this scenario the printed totals decide. November 2024 was also read again and every cell stayed the same,
              but that month reads the same with or without footnote recognition, so it is a weak test here.</p>
              <p>Separately, we gave Gate six wrong sets of limits. The March 2025 checks rejected all six.</p>"""),
            _human(),
        ],
    }


def _heading(run: dict) -> dict:
    tests = _outputs(run, "Test the patch")
    verdicts = []
    for test in tests:
        verdicts.append([
            _tag("held", "Refused") if test["months"][month]["rejection"] else _tag("checked", "Read") for month in MONTH_NAMES
        ])
    target = tests[-1]["months"]["202508"]
    refused = sum(bool(month["rejection"]) for month in tests[0]["months"].values())
    months = list(MONTH_NAMES.values())
    first = ["1. Accept only <b>Interval</b><small>supplied by us as a control</small>", *verdicts[0], "<b>Rejected</b>"]
    second = ["2. Accept <b>Period</b> or <b>Interval</b><small>proposed by the model</small>", *verdicts[1], "<b>Tests passed</b>"]
    head = ["Proposal", *months, "Gate"]
    return {
        "id": "heading", "tab": "A renamed column heading", "run": run["id"],
        "setting": "Altered copy of the August 2025 PDF. We changed one heading from Period to Interval on purpose.",
        "printed": _picture("heading_rename_number", "The altered PDF prints the heading Interval"),
        "old": ('<span class="words">Table 1 refused</span>', _tag("held", "No numbers returned")),
        "new": (f'<span class="words">{target["cells"]} cells read</span>', _tag("checked", f"{target['held']} held")),
        "steps": [
            _step("Watch", "code", "The table was refused", f"""
              <figure>{_picture('heading_rename_context', 'Table 1 of the altered PDF, whose first column heading reads Interval')}
              <figcaption>Table 1 of the altered copy, page 5. The Treasury's own heading is Period.</figcaption></figure>
              <p>The current rule looks for the word Period. It was missing, so the tool returned no numbers and opened an
              incident.</p>"""),
            _step("Gate", "code", f"The first proposal broke {refused} months that used to work", f"""
              {_table(head, [first], 'Every month is read again with the proposed rule')}
              <p>We supplied this first proposal to test Gate. It repairs August 2025 and breaks every other month, so Gate
              rejected it and passed the reasons to the model.</p>"""),
            _step("Repair", "a language model", "The model proposed accepting both words", """
              <p>It asked for the lines under the table title and cited this one as evidence:</p>
              <pre>Interval Receipts Outlays Deficit/Surplus (-)</pre>
              <p>Its proposal keeps the old word and adds the new one: <b class="mono">Period</b> or
              <b class="mono">Interval</b>. A proposal can only list heading words. It cannot contain code.</p>"""),
            _step("Gate", "code", "The second proposal passed in all six months", f"""
              {_table(head, [first, second], 'Every month is read again with each proposed rule')}
              <p>For the other five months, Gate also compared every cell with the reading before the change: value, headings,
              status and position. All were the same.</p>"""),
            _human(),
        ],
    }


def _scenario_html(scenario: dict) -> str:
    steps = "".join(f"""
      <li class="step" id="{scenario['id']}-{number}">
        <div class="who"><span class="dot" aria-hidden="true"></span><b>{step['role']}</b><span>{step['actor']}</span></div>
        <div class="evidence"><h4>{step['title']}</h4>{step['body']}</div>
      </li>""" for number, step in enumerate(scenario["steps"], 1))
    old, new = scenario["old"], scenario["new"]
    return f"""
    <section class="scenario" id="{scenario['id']}" aria-labelledby="{scenario['id']}-title">
      <div class="lead">
        <div><h2 id="{scenario['id']}-title">{scenario['tab']}</h2><p>{scenario['setting']}</p></div>
        <p class="status"><b>Waiting for human approval</b><span>The proposed rule is not in use.</span></p>
      </div>
      <h3 class="part">How this run ended</h3>
      <div class="readings">
        <div class="printed"><h4>Printed in the PDF</h4>{scenario['printed']}</div>
        <div><h4>With the current rule</h4><p class="reading">{old[0]}</p>{old[1]}</div>
        <div><h4>With the proposed rule, in testing</h4><p class="reading">{new[0]}</p>{new[1]}</div>
      </div>
      <h3 class="part">How it got there</h3>
      <ol class="steps">{steps}
      </ol>
    </section>"""


def warden_html() -> str:
    footnote, heading = (json.loads((SAVED / f"{name}.json").read_text(encoding="utf-8"))
                         for name in ("footnote_drift", "heading_rename"))
    scenarios = [_footnote(footnote), _heading(heading)]
    tabs = "".join(f'<a href="#{item["id"]}">{item["tab"]}</a>' for item in scenarios)
    return ((WEB / "warden.html").read_text(encoding="utf-8")
            .replace("/* PALETTE */", (WEB / "palettes" / "palette_2.css").read_text(encoding="utf-8"))
            .replace("{{REPO_URL}}", escape(REPO_URL))
            .replace("{{TOOL_NAME}}", escape(TOOL_NAME))
            .replace("{{TABS}}", tabs)
            .replace("{{SCENARIOS}}", "".join(_scenario_html(item) for item in scenarios)))
