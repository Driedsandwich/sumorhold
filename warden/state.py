"""Persist run replays and serialize human decisions in atomic JSON snapshots."""

from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from rules import LayoutRules, RulePatch
from runs.record import Run
from runs.replay import replay_html
from warden.scenarios import ScenarioName, initial_rules


class StateValue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Decision(StateValue):
    run_id: str
    action: Literal["approved", "rejected"]
    at: AwareDatetime
    previous: LayoutRules
    candidate: LayoutRules
    approved: LayoutRules | None


class ScenarioState(StateValue):
    current: LayoutRules
    decisions: tuple[Decision, ...] = ()


class Pending(StateValue):
    status: Literal["awaiting_approval"]
    scenario: ScenarioName
    patch: RulePatch
    candidate: LayoutRules


def _replace(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        pending = Path(temp.name)
        try:
            temp.write(text)
            temp.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def save_run(directory: Path, run: Run) -> Path:
    path = directory / "warden-runs" / f"{run.id}.json"
    _replace(path.with_suffix(".html"), replay_html(run))
    _replace(path, run.to_json())
    return path


def _read_state(path: Path, scenario: ScenarioName) -> ScenarioState:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return ScenarioState(current=initial_rules(scenario))
    return ScenarioState.model_validate_json(raw)


def current_rules(directory: Path, scenario: ScenarioName) -> LayoutRules:
    return _read_state(directory / f"warden-{scenario}-state.json", scenario).current


def decide(directory: Path, run_id: str, action: Literal["approved", "rejected"]) -> Decision:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", run_id):
        raise ValueError("Invalid run id")
    run = Run.load(directory / "warden-runs" / f"{run_id}.json")
    if run.id != run_id or run.status != "stopped" or run.stop_reason != "human_gate" or not run.steps:
        raise ValueError("Run is not awaiting approval")
    step = run.steps[-1]
    output = step.to_dict()["output"]
    if (step.role != "Gate" or step.kind != "human_gate"
            or not isinstance(output, dict) or output.get("status") != "awaiting_approval"):
        raise ValueError("Run is not awaiting approval")
    proposal = Pending.model_validate_json(json.dumps(output))
    path = directory / f"warden-{proposal.scenario}-state.json"
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = _read_state(path, proposal.scenario)
        if any(decision.run_id == run_id for decision in state.decisions):
            raise ValueError("This run already has a human decision")
        approved = None
        if action == "approved":
            approved = proposal.patch.apply(state.current)
            if approved != proposal.candidate:
                raise ValueError("Patch result does not match the gated candidate")
        decision = Decision(run_id=run_id, action=action, at=datetime.now(timezone.utc),
                            previous=state.current, candidate=proposal.candidate, approved=approved)
        new_state = ScenarioState(current=approved or state.current, decisions=(*state.decisions, decision))
        _replace(path, new_state.model_dump_json(indent=2))
    return decision
