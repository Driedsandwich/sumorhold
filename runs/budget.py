"""Reserve budget before work and settle against the reserved upper bound."""

import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field, fields
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from math import isfinite
from threading import Lock
from time import monotonic
from typing import Protocol

from runs.record import _MONEY_CONTEXT, _count, usd


@dataclass(frozen=True)
class Limits:
    # The defaults are also the code ceilings.
    run_steps: int = 100
    run_model_calls: int = 16
    run_tool_calls: int = 50
    run_cost_usd: Decimal = Decimal("1")
    run_elapsed_seconds: int = 120
    day_runs: int = 50
    day_calls: int = 500
    day_cost_usd: Decimal = Decimal("2")
    period_cost_usd: Decimal = Decimal("5")

    def __post_init__(self):
        for item in fields(self):
            ceiling = item.default
            value = getattr(self, item.name)
            if isinstance(ceiling, Decimal):
                value = usd(value)
                object.__setattr__(self, item.name, value)
            else:
                _count(value, item.name)
            if value > ceiling:
                raise ValueError(f"{item.name} exceeds its code ceiling")

    @classmethod
    def from_env(cls) -> "Limits":
        overrides = {}
        for item in fields(cls):
            name = f"RUNS_{item.name.upper()}"
            raw = os.environ.get(name)
            if raw is None:
                continue
            ceiling = item.default
            try:
                value = Decimal(raw) if isinstance(ceiling, Decimal) else int(raw)
                if isinstance(value, Decimal) and not value.is_finite():
                    raise ValueError
                overrides[item.name] = min(value, ceiling)
            except (ArithmeticError, ValueError):
                raise ValueError(f"Invalid run limit in {name}") from None
        return cls(**overrides)


class BudgetExceeded(Exception):
    def __init__(self, limit: str, current: int | float | Decimal, maximum: int | Decimal):
        self.limit = limit
        self.current = current
        self.maximum = maximum
        super().__init__(f"{limit}: current usage {current}, limit {maximum}")


@dataclass(frozen=True)
class Work:
    steps: int = 0
    model_calls: int = 0
    tool_calls: int = 0
    cost_usd: Decimal = Decimal(0)

    def __post_init__(self):
        for name in ("steps", "model_calls", "tool_calls"):
            _count(getattr(self, name), name)
        object.__setattr__(self, "cost_usd", usd(self.cost_usd))

    @property
    def calls(self) -> int:
        return self.model_calls + self.tool_calls


@dataclass
class DayUsage:
    runs: int = 0
    calls: int = 0
    cost_usd: Decimal = Decimal(0)


@dataclass
class Counters:
    days: dict[date, DayUsage] = field(default_factory=dict)
    period_cost_usd: Decimal = Decimal(0)


class CounterStore(Protocol):
    def transaction(self) -> AbstractContextManager[Counters]:
        """Lock and yield the counters, committing changes on normal exit."""
        ...


class MemoryCounters:
    def __init__(self):
        self._lock = Lock()
        self._counters = Counters()

    @contextmanager
    def transaction(self) -> Iterator[Counters]:
        with self._lock:
            yield self._counters


class Budget:
    def __init__(
        self, limits: Limits | None = None, *, counters: CounterStore | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        elapsed_clock: Callable[[], float] = monotonic,
    ):
        self.limits = Limits.from_env() if limits is None else limits
        self._counters = MemoryCounters() if counters is None else counters
        self._now = now
        self._elapsed_clock = elapsed_clock

    def _day(self) -> date:
        now = self._now()
        if now.utcoffset() is None:
            raise ValueError("The budget clock must include a timezone")
        return now.astimezone(timezone.utc).date()

    def _check(self, name: str, current: int | float | Decimal, added: int | float | Decimal):
        maximum = getattr(self.limits, name)
        if added > maximum - current:
            raise BudgetExceeded(name, current, maximum)

    def start_run(self) -> "_RunBudget":
        with self._counters.transaction() as counters:
            day = self._day()
            daily = counters.days.get(day, DayUsage())
            self._check("day_runs", daily.runs, 1)
            run = _RunBudget(self, self._elapsed_clock())
            daily.runs += 1
            counters.days[day] = daily
            return run

    def snapshot(self) -> dict:
        with self._counters.transaction() as counters:
            day = self._day()
            daily = counters.days.get(day, DayUsage())
            limits = {}
            for item in fields(self.limits):
                value = getattr(self.limits, item.name)
                limits[item.name] = str(value) if isinstance(value, Decimal) else value
            return {
                "utc_date": day.isoformat(),
                "current": {"day_runs": daily.runs, "day_calls": daily.calls,
                            "day_cost_usd": str(daily.cost_usd), "period_cost_usd": str(counters.period_cost_usd)},
                "limits": limits,
            }


class _RunBudget:
    def __init__(self, budget: Budget, started: float):
        self._budget = budget
        self._started = started
        self._work = Work()

    def reserve(self, work: Work, *, seconds: int | float = 0) -> "_Reservation":
        if type(work) is not Work:
            raise ValueError("Expected Work to reserve budget")
        if type(seconds) not in (int, float) or seconds < 0 or (type(seconds) is float and not isfinite(seconds)):
            raise ValueError("Reserved seconds must be finite and nonnegative")
        budget = self._budget
        with budget._counters.transaction() as counters, localcontext(_MONEY_CONTEXT):
            day = budget._day()
            daily = counters.days.get(day, DayUsage())
            elapsed = budget._elapsed_clock() - self._started
            current = self._work
            budget._check("run_steps", current.steps, work.steps)
            budget._check("run_model_calls", current.model_calls, work.model_calls)
            budget._check("run_tool_calls", current.tool_calls, work.tool_calls)
            budget._check("run_cost_usd", current.cost_usd, work.cost_usd)
            budget._check("run_elapsed_seconds", elapsed, seconds)
            budget._check("day_calls", daily.calls, work.calls)
            budget._check("day_cost_usd", daily.cost_usd, work.cost_usd)
            budget._check("period_cost_usd", counters.period_cost_usd, work.cost_usd)
            self._work = Work(current.steps + work.steps, current.model_calls + work.model_calls,
                              current.tool_calls + work.tool_calls, current.cost_usd + work.cost_usd)
            daily.calls += work.calls
            daily.cost_usd += work.cost_usd
            counters.days[day] = daily
            counters.period_cost_usd += work.cost_usd
            return _Reservation(self, day, work)


class _Reservation:
    def __init__(self, run: _RunBudget, day: date, reserved: Work):
        self._run = run
        self._day = day
        self._reserved = reserved
        self._settled = False

    def settle(self, actual: Work) -> None:
        if type(actual) is not Work:
            raise ValueError("Expected actual Work to settle budget")
        reserved = self._reserved
        run = self._run
        with run._budget._counters.transaction() as counters, localcontext(_MONEY_CONTEXT):
            if self._settled:
                raise ValueError("Reservation already settled")
            current = run._work
            daily = counters.days[self._day]
            refund = reserved.cost_usd - actual.cost_usd
            run._work = Work(
                current.steps - reserved.steps + actual.steps,
                current.model_calls - reserved.model_calls + actual.model_calls,
                current.tool_calls - reserved.tool_calls + actual.tool_calls,
                current.cost_usd - refund,
            )
            daily.calls -= reserved.calls - actual.calls
            daily.cost_usd -= refund
            counters.period_cost_usd -= refund
            self._settled = True
        # Count an overrun before reporting it, so later reservations see the real usage.
        if any(getattr(actual, item.name) > getattr(reserved, item.name) for item in fields(Work)):
            raise ValueError("Actual work exceeds the reservation and has been counted")
