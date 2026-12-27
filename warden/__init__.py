"""Watch a statement, ask for a repair, and gate the patch before human review."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

from rules import LayoutRules, RulePatch
from runs.budget import Budget, BudgetExceeded, Work
from runs.record import PublicInput, Run, Step, Usage
from warden.gate import Baseline, gate as check_patch, read, watch
from warden.model import CommandModel, Model, ModelError
from warden.repair import repair as propose_repair
from warden.scenarios import Scenario


class Ledger:
    def __init__(self, run: Run):
        self.run = run
        self.budget = None

    @contextmanager
    def charge(self, work: Work, *, seconds: float = 0):
        reservation = self.budget.reserve(work, seconds=seconds)
        try:
            yield
        finally:
            reservation.settle(work)

    def add(self, role, kind, name, inputs, outputs, outcome, reason, *, parent=None, usage=Usage(), start=None):
        seq = len(self.run.steps) + 1
        duration = None if start is None else round((monotonic() - start) * 1000)
        self.run = self.run.append(Step(seq, role, kind, name, inputs, outputs, outcome, reason,
                                        duration, usage=usage, parent_seq=parent))
        return seq

    def finish(self, status: str, reason: str | None = None) -> Run:
        return self.run.finish(status, datetime.now(timezone.utc), stop_reason=reason)


def run_scenario(
    scenario: Scenario, rules: LayoutRules, model: Model, *,
    control: RulePatch | None = None, budget: Budget | None = None,
) -> Run:
    statements = (scenario.target, *scenario.references)
    ledger = Ledger(Run(
        uuid4().hex, f"Warden · {scenario.name}", datetime.now(timezone.utc), origin=scenario.origin,
        inputs=tuple(PublicInput(item.name, sha256(item.pdf).hexdigest()) for item in statements),
    ))
    model_command = None
    if isinstance(model, CommandModel) and model.argv:
        model_command = {"executable": Path(model.argv[0]).name,
                         "argv_sha256": sha256(json.dumps(model.argv).encode()).hexdigest()}
    ledger.add("Watch", "decision", "Start scenario",
               {"command": f"warden run --scenario {scenario.name}" + (" --control-patch" if control else ""),
                "rules": rules.model_dump(mode="json"), "rules_sha256": rules.digest,
                "schema": "LayoutRules / RulePatch / Warden JSON turn v1",
                "model_adapter": type(model).__name__, "model_command": model_command,
                "usage": "Model calls are counted. Tokens and USD are unavailable."},
               {"candidate_baseline_months": [item.month for item in scenario.references]}, "ok", scenario.description)

    parent = 1
    try:
        ledger.budget = (budget if budget is not None else Budget()).start_run()
        with ledger.charge(Work(steps=2)):
            start = monotonic()
            reading, incident = watch(scenario.target, rules)
            parent = ledger.add("Watch", "handoff" if incident else "check", "Read target month",
                                {"month": scenario.target.month}, reading.counts(), "held" if incident else "ok",
                                "Incident handed to Repair and Gate." if incident else "No incident.",
                                parent=parent, start=start)
        if incident is None:
            return ledger.finish("completed")

        with ledger.charge(Work(steps=1)):
            start = monotonic()
            baselines = []
            excluded = {}
            for item in scenario.references:
                before = read(item, rules)
                if before.rejection is None and before.held == 0:
                    baselines.append(Baseline(item, before))
                else:
                    excluded[item.month] = before.counts()
            parent = ledger.add("Gate", "check", "Select clean baseline months", {},
                                {"months": [base.statement.month for base in baselines], "excluded": excluded}, "ok",
                                "Reran each reference PDF under the starting rules.", parent=parent, start=start)
        if not baselines:
            with ledger.charge(Work(steps=1)):
                ledger.add("Gate", "human_gate", "Hand off without a reference month", {}, {"excluded": excluded}, "held",
                           "No reference month reads cleanly under the starting rules. Handed to human review.",
                           parent=parent)
            return ledger.finish("stopped", "human_gate")
        baseline_months = tuple(baselines)

        failures = ()
        patch = None
        for attempt in (1, 2):
            is_control = attempt == 1 and control is not None
            if is_control:
                patch = control
                diagnosis = {"patch": patch.model_dump(mode="json", exclude_unset=True)}
            else:
                result = propose_repair(incident, model, ledger, patch, failures, parent=parent)
                parent = len(ledger.run.steps)
                patch = result.patch
                diagnosis = result.model_dump(mode="json", exclude_unset=True)
            with ledger.charge(Work(steps=1)):
                parent = ledger.add("Repair", "handoff" if patch else "human_gate", "Submit diagnosis",
                                    {"attempt": attempt, "source": "control" if is_control else "model"}, diagnosis,
                                    "ok" if patch else "held",
                                    "The first patch was supplied for the control test." if is_control else
                                    "Handed a patch to Gate." if patch else "Unknown cause. Handed to human review.",
                                    parent=parent)
            if patch is None:
                return ledger.finish("stopped", "human_gate")
            with ledger.charge(Work(steps=1)):
                start = monotonic()
                verdict = check_patch(incident, baseline_months, patch)
                failures = verdict.reasons
                parent = ledger.add("Gate", "check", "Test the patch",
                                    {"attempt": attempt, "baseline_months": [base.statement.month for base in baselines]},
                                    {"reasons": failures, "months": {month: report.counts()
                                                                    for month, report in verdict.months}},
                                    "rejected" if failures else "ok",
                                    "Patch rejected." if failures else "Patch passed all checks.",
                                    parent=parent, start=start)
            if verdict.rules is not None:
                with ledger.charge(Work(steps=1)):
                    ledger.add("Gate", "human_gate", "Await human approval", {},
                               {"status": "awaiting_approval", "scenario": scenario.name,
                                "patch": patch.model_dump(mode="json", exclude_unset=True),
                                "candidate": verdict.rules.model_dump(mode="json")}, "held",
                               "Candidate ready for a human decision.", parent=parent)
                return ledger.finish("stopped", "human_gate")

        with ledger.charge(Work(steps=1)):
            ledger.add("Gate", "human_gate", "Hand off rejected repairs", {}, {"attempts": 2}, "held",
                       "Two proposals were rejected. Handed to human review.", parent=parent)
        return ledger.finish("stopped", "human_gate")
    except BudgetExceeded as exc:
        ledger.add("Warden", "decision", "Stop at budget limit", {}, {"limit": exc.limit}, "held", str(exc),
                   parent=len(ledger.run.steps))
        return ledger.finish("stopped", "budget_exceeded")
    except ModelError as exc:
        ledger.add("Repair", "error", "Hand off repair error", {}, {}, "error", str(exc),
                   parent=len(ledger.run.steps))
        return ledger.finish("failed", "error")
