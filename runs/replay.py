"""Render a self-contained replay of a validated run."""

import json
from html import escape
from pathlib import Path

from runs.record import Run, Step


_PALETTE = (Path(__file__).resolve().parents[1] / "web" / "palettes" / "palette_1.css").read_text(encoding="utf-8")
_NOTICES = {
    "saved": "This replay shows a saved run.",
    "injected_fault": "This run includes an injected fault.",
}


def _step_html(step: Step) -> str:
    data = step.to_dict()
    payloads = [
        escape(json.dumps(data[key], ensure_ascii=False, allow_nan=False, indent=2)) for key in ("input", "output")
    ]
    duration = "Unmeasured" if step.duration_ms is None else f"{step.duration_ms} ms"
    return f"""
      <li class="step {escape(step.outcome)}">
        <h2>{escape(step.name)}</h2>
        <dl>
          <dt>Role</dt><dd>{escape(step.role)}</dd>
          <dt>Kind</dt><dd>{escape(step.kind)}</dd>
          <dt>Outcome</dt><dd class="outcome">{escape(step.outcome.capitalize())}</dd>
          <dt>Reason</dt><dd>{escape(step.reason) or "None given"}</dd>
          <dt>Duration</dt><dd>{escape(duration)}</dd>
          <dt>Cost (USD)</dt><dd>{escape(str(step.usage.cost_usd))}</dd>
        </dl>
        <h3>Input</h3><pre>{payloads[0]}</pre>
        <h3>Output</h3><pre>{payloads[1]}</pre>
      </li>"""


def replay_html(run: Run) -> str:
    title = escape(run.title)
    notice = _NOTICES.get(run.origin)
    banner = f'<p class="notice">{escape(notice)}</p>' if notice else ""
    stop = f'<p>Stop reason <code>{escape(run.stop_reason)}</code></p>' if run.stop_reason else ""
    times = f'<p>Started <time>{escape(run.started_at.isoformat())}</time>'
    if run.ended_at is not None:
        times += f' · Ended <time>{escape(run.ended_at.isoformat())}</time>'
    times += "</p>"
    totals = run.totals
    steps = "".join(_step_html(step) for step in run.steps)
    body = f'<ol id="steps">{steps}</ol>' if steps else "<p>No steps recorded.</p>"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
{_PALETTE}
    body {{ background: var(--background); color: var(--text); font: 1rem/1.5 system-ui, sans-serif; }}
    main {{ max-width: 52rem; margin: 2rem auto; padding: 0 1rem; overflow-wrap: anywhere; }}
    h1, h2, h3 {{ color: var(--result); }}
    .notice, .step {{ padding: .75rem 1rem; border: 1px solid var(--border); background: var(--surface); }}
    .step {{ margin-block: 1rem; }}
    .step h2 {{ margin-top: 0; }}
    .rejected .outcome, .error .outcome {{ color: var(--danger); font-weight: bold; }}
    .held .outcome {{ color: var(--warning); font-weight: bold; }}
    dl {{ display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: .25rem 1rem; }}
    dd {{ margin: 0; }}
    pre {{ white-space: pre-wrap; overflow-wrap: anywhere; background: var(--surface-strong); padding: .5rem; }}
    button {{ font: inherit; color: var(--text); background: var(--surface); border: 1px solid var(--border); }}
    button:disabled {{ color: var(--text-muted); }}
    button:focus-visible {{ outline: 2px solid var(--focus); outline-offset: 2px; }}
  </style>
</head>
<body>
<main>
  <h1>{title}</h1>
  {banner}
  <p>Status <strong>{escape(run.status.capitalize())}</strong></p>
  {stop}
  {times}
  <p>Model calls {escape(str(totals.calls))} · Cost (USD) {escape(str(totals.cost_usd))}</p>
  <div id="controls" hidden>
    <button type="button" id="previous">Previous</button>
    <button type="button" id="next">Next</button>
    <button type="button" id="play">Play</button>
    <button type="button" id="stop">Stop</button>
    <output id="position" aria-live="polite"></output>
    <p>Use the arrow keys to move, Space to play or stop, and Escape to stop.</p>
  </div>
  {body}
</main>
<script>
  const steps = Array.from(document.querySelectorAll(".step"));
  if (steps.length) {{
    const controls = document.getElementById("controls");
    const previous = document.getElementById("previous");
    const next = document.getElementById("next");
    const play = document.getElementById("play");
    const stop = document.getElementById("stop");
    const position = document.getElementById("position");
    let index = 0;
    let timer = null;

    function show(target) {{
      index = Math.max(0, Math.min(steps.length - 1, target));
      steps.forEach((step, number) => {{ step.hidden = number !== index; }});
      steps[index].value = index + 1;
      previous.disabled = index === 0;
      next.disabled = index === steps.length - 1;
      position.textContent = `Step ${{index + 1}} of ${{steps.length}}`;
    }}

    function stopPlayback() {{
      window.clearInterval(timer);
      timer = null;
    }}

    function startPlayback() {{
      if (timer !== null || steps.length < 2) return;
      if (index === steps.length - 1) show(0);
      timer = window.setInterval(() => {{
        show(index + 1);
        if (index === steps.length - 1) stopPlayback();
      }}, 1400);
    }}

    function move(delta) {{
      stopPlayback();
      show(index + delta);
    }}

    previous.addEventListener("click", () => move(-1));
    next.addEventListener("click", () => move(1));
    play.addEventListener("click", startPlayback);
    stop.addEventListener("click", stopPlayback);
    document.addEventListener("keydown", (event) => {{
      if (event.altKey || event.ctrlKey || event.metaKey || event.defaultPrevented) return;
      if (event.key === "ArrowLeft") move(-1);
      else if (event.key === "ArrowRight") move(1);
      else if (event.key === "Escape") stopPlayback();
      else if (event.key === " " && event.target.tagName !== "BUTTON") {{
        if (timer === null) startPlayback();
        else stopPlayback();
      }} else return;
      event.preventDefault();
    }});
    play.disabled = steps.length < 2;
    show(0);
    controls.hidden = false;
  }}
</script>
</body>
</html>"""
