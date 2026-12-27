import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from hashlib import sha256
from html.parser import HTMLParser
import json
from threading import Barrier

import httpx
import pytest

from api import main
from pipeline import process_pdf
from runs.budget import Budget, BudgetExceeded, Limits, MemoryCounters, Work
from runs.make_sample import PDF
from runs.record import MAX_BYTES, MAX_STEPS, PublicInput, Run, Step, Usage
from runs.replay import replay_html
from runs.store import MAX_RECENT, RunStore, saved_fallback


START = datetime(2026, 12, 22, 23, 59, 59, tzinfo=timezone.utc)


def step(seq=1, **changes):
    return replace(Step(seq, "checker", "check", "Check", {}, {}, "ok", "Checks passed", 7), **changes)


def run(**changes):
    return replace(Run("example", "Example", START), **changes)


def test_record_round_trip():
    original = run(inputs=[PublicInput("fixture.pdf", "0" * 64)])
    recorded = original.append(step(input={"table": [1, "Prévision"]},
                                    usage=Usage(1, 10, 2, Decimal("0.0123"))))
    recorded = recorded.append(step(2, parent_seq=1, usage=Usage(1, 5, 6, Decimal("0.0007"))))
    recorded = recorded.finish("stopped", START + timedelta(seconds=2), stop_reason="human_gate")
    recovered = Run.from_json(recorded.to_json().encode("utf-8"))
    assert recovered == recorded
    assert recovered.to_dict() == recorded.to_dict()
    assert recovered.totals == Usage(2, 15, 8, Decimal("0.013"))


@pytest.mark.parametrize("changes", [
    {"schema_version": True}, {"schema_version": 2}, {"id": "../example"}, {"id": "budget"},
    {"status": "finished"}, {"status": "completed"}, {"origin": "unknown"},
    {"ended_at": START}, {"status": "failed", "ended_at": START, "stop_reason": "free text"},
    {"status": "stopped", "ended_at": START}, {"status": "completed", "ended_at": START - timedelta(seconds=1)},
    {"started_at": datetime(2026, 12, 22)}, {"inputs": [{"name": "fixture.pdf", "sha256": "0" * 64}]},
    {"steps": (step(2),)},
])
def test_run_rejects_invalid_values(changes):
    with pytest.raises(ValueError):
        run(**changes)


@pytest.mark.parametrize("changes", [
    {"seq": 0}, {"role": ""}, {"kind": "other"}, {"outcome": "passed"}, {"reason": None},
    {"duration_ms": -1}, {"parent_seq": 1}, {"input": {1: "wrong key"}},
    {"output": object()}, {"output": {"number": float("nan")}}, {"usage": {"calls": 1}},
])
def test_step_rejects_invalid_values(changes):
    with pytest.raises(ValueError):
        step(**changes)


def test_record_rejects_invalid_usage_and_digest():
    with pytest.raises(ValueError):
        Usage(calls=True)
    with pytest.raises(ValueError):
        Usage(cost_usd=Decimal("-0.01"))
    with pytest.raises(ValueError):
        PublicInput("fixture.pdf", "invalid")


@pytest.mark.parametrize("raw", ["null", "[]", '{"id":"one","id":"two"}', b"\xff", "{" * 2000])
def test_external_json_rejects_invalid_objects(raw):
    with pytest.raises(ValueError):
        Run.from_json(raw)


def test_external_record_validates_shape_totals_and_limits(tmp_path):
    original = run(steps=(step(),))
    invalid = original.to_dict()
    invalid["steps"][0]["extra"] = "unexpected"
    with pytest.raises(ValueError):
        Run.from_json(json.dumps(invalid))
    invalid = original.to_dict()
    invalid["totals"]["calls"] = 1
    with pytest.raises(ValueError, match="totals"):
        Run.from_json(json.dumps(invalid))
    invalid = original.to_dict()
    del invalid["steps"][0]["output"]
    with pytest.raises(ValueError):
        Run.from_json(json.dumps(invalid))
    invalid = original.to_dict()
    invalid["steps"][0]["input"] = {"password": float("nan")}
    with pytest.raises(ValueError, match="Invalid JSON number"):
        Run.from_json(json.dumps(invalid))

    path = tmp_path / "record.json"
    raw = original.to_json().encode("utf-8")
    path.write_bytes(raw.ljust(MAX_BYTES))
    assert Run.load(path) == original
    path.write_bytes(raw.ljust(MAX_BYTES + 1))
    with pytest.raises(ValueError, match="1 MiB"):
        Run.load(path)
    with pytest.raises(ValueError, match="1 MiB"):
        run(steps=(step(output="x" * MAX_BYTES),))

    full = run(steps=tuple(step(seq) for seq in range(1, MAX_STEPS + 1)))
    assert Run.from_json(full.to_json()) == full
    with pytest.raises(ValueError, match="at most"):
        full.append(step(MAX_STEPS + 1))
    invalid = full.to_dict()
    invalid["steps"].append(step(MAX_STEPS + 1).to_dict())
    with pytest.raises(ValueError, match="at most"):
        Run.from_json(json.dumps(invalid))


def test_steps_are_append_only_and_payloads_are_redacted():
    original = run()
    inp = {"headers": {"Authorization": "bearer private", "Cookie": "cookie value"},
           "nested": [{"Api_Key": "key", "Token": "a token", "public": "keep"}]}
    out = {"nested": [{"secret": "secret value", "Password": "a password"}]}
    recorded = original.append(step(input=inp, output=out))
    inp["nested"][0]["public"] = "modified"
    inp["headers"]["Authorization"] = "modified"
    out["nested"].append("modified")
    snapshot = recorded.to_dict()
    assert not original.steps
    assert snapshot["steps"][0]["input"] == {
        "headers": {"Authorization": "[redacted]", "Cookie": "[redacted]"},
        "nested": [{"Api_Key": "[redacted]", "Token": "[redacted]", "public": "keep"}],
    }
    assert snapshot["steps"][0]["output"] == {"nested": [{"secret": "[redacted]", "Password": "[redacted]"}]}
    snapshot["steps"][0]["input"]["nested"][0]["public"] = "modified"
    assert recorded.steps[0].input["nested"][0]["public"] == "keep"
    with pytest.raises(FrozenInstanceError):
        recorded.steps = ()
    with pytest.raises(FrozenInstanceError):
        recorded.steps[0].reason = "modified"
    with pytest.raises(TypeError):
        recorded.steps[0].input["nested"][0]["public"] = "modified"
    with pytest.raises(ValueError):
        recorded.append(step())
    with pytest.raises(ValueError):
        recorded.finish("completed", START).append(step(2))

    snapshot["steps"][0]["output"]["nested"][0]["secret"] = "from file"
    assert Run.from_json(json.dumps(snapshot)).steps[0].output["nested"][0]["secret"] == "[redacted]"


@pytest.mark.parametrize(("limit", "work", "level"), [
    ("run_steps", Work(steps=1), 1),
    ("run_model_calls", Work(model_calls=1), 1),
    ("run_tool_calls", Work(tool_calls=1), 1),
    ("run_cost_usd", Work(cost_usd=1), Decimal(1)),
    ("day_calls", Work(model_calls=1, tool_calls=1), 2),
    ("day_cost_usd", Work(cost_usd=1), Decimal(1)),
    ("period_cost_usd", Work(cost_usd=1), Decimal(1)),
])
def test_budget_reservation_boundaries(limit, work, level):
    budget = Budget(Limits(**{limit: level}), now=lambda: START, elapsed_clock=lambda: 0)
    active = budget.start_run()
    active.reserve(work)
    if limit.startswith(("day_", "period_")):
        active = budget.start_run()
    extra = Work(tool_calls=1) if limit == "day_calls" else work
    before = budget.snapshot()
    with pytest.raises(BudgetExceeded) as raised:
        active.reserve(extra)
        pytest.fail("Work would have been called past the limit")
    error = raised.value
    assert (error.limit, error.current, error.maximum) == (limit, level, level)
    assert budget.snapshot() == before


def test_run_and_elapsed_boundaries():
    seconds = [0]
    budget = Budget(Limits(day_runs=1, run_elapsed_seconds=2), now=lambda: START, elapsed_clock=lambda: seconds[0])
    active = budget.start_run()
    with pytest.raises(BudgetExceeded) as raised:
        budget.start_run()
    assert (raised.value.limit, raised.value.current, raised.value.maximum) == ("day_runs", 1, 1)
    seconds[0] = 1
    active.reserve(Work(steps=1), seconds=1)
    with pytest.raises(BudgetExceeded) as raised:
        active.reserve(Work(steps=1), seconds=2)
    assert (raised.value.limit, raised.value.current, raised.value.maximum) == ("run_elapsed_seconds", 1, 2)
    seconds[0] = 2
    active.reserve(Work(steps=1))
    seconds[0] = 3
    with pytest.raises(BudgetExceeded, match="run_elapsed_seconds"):
        active.reserve(Work())


def test_budget_settles_exact_decimal_and_cancellation_once():
    budget = Budget(Limits(run_steps=2, run_model_calls=2, run_tool_calls=2),
                    now=lambda: START, elapsed_clock=lambda: 0)
    active = budget.start_run()
    with localcontext() as context:
        context.prec = 2
        reservation = active.reserve(Work(2, 2, 2, "0.123456789012345678"))
        reservation.settle(Work(1, 1, 1, "0.000000000000000001"))
        with pytest.raises(ValueError, match="already settled"):
            reservation.settle(Work())
        active.reserve(Work(1, 1, 1, "0.999999999999999999")).settle(Work())
    current = budget.snapshot()["current"]
    assert current["day_calls"] == 2
    assert Decimal(current["day_cost_usd"]) == Decimal(current["period_cost_usd"]) == Decimal("1e-18")
    with pytest.raises(BudgetExceeded, match="run_steps"):
        active.reserve(Work(steps=2))


def test_overrun_is_counted_before_it_is_reported():
    budget = Budget(Limits(run_cost_usd=1, day_calls=3), now=lambda: START, elapsed_clock=lambda: 0)
    active = budget.start_run()
    reservation = active.reserve(Work(model_calls=1, cost_usd="0.1"))
    with pytest.raises(ValueError, match="exceeds"):
        reservation.settle(Work(model_calls=3, cost_usd="0.9"))
    current = budget.snapshot()["current"]
    assert (current["day_calls"], current["day_cost_usd"], current["period_cost_usd"]) == (3, "0.9", "0.9")
    with pytest.raises(ValueError, match="already settled"):
        reservation.settle(Work())
    with pytest.raises(BudgetExceeded, match="run_cost_usd"):
        active.reserve(Work(cost_usd="0.2"))
    with pytest.raises(BudgetExceeded, match="day_calls"):
        active.reserve(Work(tool_calls=1))


@pytest.mark.parametrize(("name", "hidden"), [
    ("X-Api-Key", True), ("accessToken", True), ("Set-Cookie", True), ("client_secret", True),
    ("Proxy-Authorization", True), ("input_tokens", False), ("token_count", False), ("page", False),
])
def test_credential_like_names_are_redacted(name, hidden):
    assert step(input={name: "value"}).to_dict()["input"][name] == ("[redacted]" if hidden else "value")


def test_budget_utc_rollover_and_settlement_on_reservation_day():
    clock = [START.astimezone(timezone(timedelta(hours=9)))]
    counters = MemoryCounters()
    limits = Limits(day_runs=1, day_calls=1, day_cost_usd=1, period_cost_usd="1.5")
    budget = Budget(limits, counters=counters, now=lambda: clock[0], elapsed_clock=lambda: 0)
    reservation = budget.start_run().reserve(Work(model_calls=1, cost_usd=1))
    assert budget.snapshot()["utc_date"] == "2026-12-22"
    clock[0] += timedelta(seconds=1)
    peer = Budget(limits, counters=counters, now=lambda: clock[0], elapsed_clock=lambda: 0)
    assert peer.snapshot()["utc_date"] == "2026-12-23"
    assert peer.snapshot()["current"] == {
        "day_runs": 0, "day_calls": 0, "day_cost_usd": "0", "period_cost_usd": "1",
    }
    active = peer.start_run()
    active.reserve(Work(tool_calls=1, cost_usd="0.5"))
    with pytest.raises(BudgetExceeded, match="period_cost_usd"):
        active.reserve(Work(cost_usd="0.1"))
    reservation.settle(Work(cost_usd="0.5"))
    assert peer.snapshot()["current"] == {
        "day_runs": 1, "day_calls": 1, "day_cost_usd": "0.5", "period_cost_usd": "1.0",
    }
    with counters.transaction() as state:
        assert state.days[START.date()].calls == 0
        assert state.days[START.date()].cost_usd == Decimal("0.5")


@pytest.mark.parametrize("scope", ["run_steps", "day_calls"])
def test_32_threads_cannot_overreserve(scope):
    budget = Budget(Limits(**{scope: 8}), now=lambda: START, elapsed_clock=lambda: 0)
    shared_run = budget.start_run()
    ready = Barrier(32)

    def reserve():
        active = shared_run if scope == "run_steps" else budget.start_run()
        ready.wait(timeout=10)
        try:
            active.reserve(Work(steps=1, tool_calls=1))
            return "reserved"
        except BudgetExceeded as exc:
            return exc.limit

    with ThreadPoolExecutor(max_workers=32) as threads:
        outcomes = list(threads.map(lambda _: reserve(), range(32)))
    assert outcomes.count("reserved") == 8
    assert outcomes.count(scope) == 24
    assert budget.snapshot()["current"]["day_calls"] == 8


def test_environment_can_only_lower_code_ceilings(monkeypatch):
    defaults = Limits()
    for name, value in vars(defaults).items():
        monkeypatch.setenv(f"RUNS_{name.upper()}", str(value + 1))
    assert Limits.from_env() == defaults
    monkeypatch.setenv("RUNS_RUN_STEPS", "0")
    monkeypatch.setenv("RUNS_DAY_COST_USD", "0.0123")
    limits = Limits.from_env()
    assert limits.run_steps == 0
    assert limits.day_cost_usd == Decimal("0.0123")
    with pytest.raises(ValueError, match="ceiling"):
        Limits(run_steps=defaults.run_steps + 1)


def test_store_uses_record_ids_and_keeps_recent_snapshots(tmp_path):
    saved = run(id="saved-record", origin="saved").finish("completed", START)
    (tmp_path / "different-filename.json").write_text(saved.to_json(), encoding="utf-8")
    (tmp_path / "invalid.json").write_text("{}", encoding="utf-8")
    store = RunStore(tmp_path)
    assert store.get("saved-record") == saved
    assert store.get("different-filename") is None
    assert store.get("../different-filename") is None
    with pytest.raises(ValueError, match="saved run"):
        store.publish(saved)

    original = run()
    store.publish(original)
    appended = original.append(step(input={"flag": True}))
    store.publish(appended)
    with pytest.raises(ValueError, match="rewrite"):
        store.publish(original.append(step(reason="rewrite")))
    with pytest.raises(ValueError, match="rewrite"):
        store.publish(original.append(step(input={"flag": 1})))
    store.publish(appended.finish("completed", START))
    for index in range(MAX_RECENT):
        store.publish(run(id=f"recent-{index}"))
    assert store.get(original.id) is None
    assert len(store.list()) == MAX_RECENT + 1
    assert store.list()[0]["id"] == f"recent-{MAX_RECENT - 1}"
    limit = BudgetExceeded("run_steps", 1, 1)
    assert saved_fallback(limit, store) == ("run_steps", "saved-record")
    assert saved_fallback(limit, RunStore(tmp_path / "empty")) == ("run_steps", None)


class ReplayMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.steps = []
        self.buttons = []
        self.scripts = 0
        self.in_step = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "li" and "step" in attrs.get("class", "").split():
            assert "hidden" not in attrs
            self.steps.append("")
            self.in_step = True
        elif tag == "script":
            self.scripts += 1
            assert "src" not in attrs
        elif tag == "button":
            self.buttons.append(attrs["id"])

    def handle_endtag(self, tag):
        if tag == "li":
            self.in_step = False

    def handle_data(self, data):
        if self.in_step:
            self.steps[-1] += data


def test_runs_api_and_html_without_javascript(monkeypatch, tmp_path):
    store = RunStore()
    injected = run(id="budget-replay", origin="injected_fault", title="<Replay>").append(
        step(reason="<script>alert('reason')</script>", outcome="rejected", input={"value": "<img src=x>"}))
    injected = injected.append(step(2, outcome="held", name="Held check"))
    injected = injected.append(step(3, outcome="error", name="Failed check"))
    (tmp_path / "hidden.json").write_text(injected.to_json(), encoding="utf-8")
    store.publish(injected)
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "run_budget", Budget(Limits(), now=lambda: START))
    monkeypatch.setenv("RUNS_TEST_SECRET", "must stay private")

    async def check():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            listing = await client.get("/runs")
            assert listing.status_code == 200
            assert [item["id"] for item in listing.json()["runs"]] == [injected.id, "mts-202411"]
            detail = await client.get(f"/runs/{injected.id}")
            assert detail.status_code == 200
            assert detail.json() == injected.to_dict()
            saved = await client.get("/runs/mts-202411.html")
            assert saved.status_code == 200
            assert "This replay shows a saved run." in saved.text
            replay = await client.get(f"/runs/{injected.id}.html")
            assert replay.status_code == 200
            assert replay.headers["content-type"].startswith("text/html")
            assert "This run includes an injected fault." in replay.text
            assert "&lt;Replay&gt;" in replay.text
            assert "&lt;script&gt;" in replay.text
            assert "&lt;img src=x&gt;" in replay.text
            markup = ReplayMarkup()
            markup.feed(replay.text)
            assert markup.scripts == 1
            assert markup.buttons == ["previous", "next", "play", "stop"]
            assert len(markup.steps) == 3
            assert "Rejected" in markup.steps[0] and "<script>alert('reason')</script>" in markup.steps[0]
            assert "Held" in markup.steps[1] and "Error" in markup.steps[2]

            budget = await client.get("/runs/budget")
            assert budget.status_code == 200
            assert budget.json() == main.run_budget.snapshot()
            assert "must stay private" not in budget.text
            for path in ("/runs/missing", "/runs/missing.html", "/runs/%2e%2e%2fhidden",
                         "/runs/%2e%2e%2fhidden.html"):
                assert (await client.get(path)).status_code == 404

    asyncio.run(check())


def test_saved_sample_matches_the_pdf_pipeline():
    saved = RunStore().get("mts-202411")
    pdf = PDF.read_bytes()
    tables, trace = process_pdf(pdf)
    assert saved.inputs == (PublicInput(PDF.name, sha256(pdf).hexdigest()),)
    assert saved.status == "completed" and saved.origin == "saved"
    assert saved.totals == Usage()
    assert [step.role for step in saved.steps[:len(trace)]] == [
        {"extract": "extractor", "structure": "structurer", "verify": "verifier"}[entry["step"]]
        for entry in trace
    ]
    for step, table in zip(saved.steps[len(trace):], tables, strict=True):
        assert step.input == {"table": table.structured.grid.number}
        assert step.output == {"cells": len(table.cells), "status_counts": table.status_counts}
    assert "Model calls 0 · Cost (USD) 0" in replay_html(saved)
