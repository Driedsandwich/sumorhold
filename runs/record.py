"""Validated, append-only snapshots of a run."""

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timezone
from decimal import Context, Decimal, InvalidOperation, localcontext
from pathlib import Path
from types import MappingProxyType


MAX_BYTES = 1024 * 1024
MAX_STEPS = 500
STOP_REASONS = frozenset({"budget_exceeded", "cancelled", "human_gate", "error"})
_SECRET_KEY = re.compile(r"(authorization|apikey|token|secret|password|cookie)$")
_KINDS = {"tool_call", "decision", "check", "handoff", "human_gate", "error"}
_OUTCOMES = {"ok", "rejected", "held", "error"}
_STATUSES = {"running", "completed", "stopped", "failed"}
_ORIGINS = {"live", "saved", "injected_fault"}
_MONEY_CONTEXT = Context(prec=40)


def usd(value: Decimal | str | int) -> Decimal:
    """Validate USD values within the precision used for exact accounting."""
    if type(value) not in (Decimal, str, int):
        raise ValueError("USD must be a decimal string, Decimal or integer")
    try:
        amount = Decimal(value)
        if (amount.is_finite() and 0 <= amount < Decimal("1e13")
                and _MONEY_CONTEXT.copy().quantize(amount, Decimal("1e-18")) == amount):
            return amount
    except InvalidOperation:
        pass
    raise ValueError("USD must be nonnegative, below 1e13 and exact to 18 decimal places")


def _count(value: int, name: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")


def _choice(value: str, choices: set[str] | frozenset[str], name: str) -> None:
    if type(value) is not str or value not in choices:
        raise ValueError(f"Invalid {name}")


def _text(value: str, name: str, *, nonempty: bool = True) -> None:
    if type(value) is not str or (nonempty and not value.strip()):
        raise ValueError(f"{name} must be a {'nonempty ' if nonempty else ''}string")


def _utc(value: datetime) -> datetime:
    if type(value) is not datetime or value.utcoffset() is None:
        raise ValueError("Timestamps must include a timezone")
    return value.astimezone(timezone.utc)


def _is_secret(key: str) -> bool:
    """Match names that end in a credential word, such as X-Api-Key or accessToken."""
    return _SECRET_KEY.search(re.sub(r"[^a-z]", "", key.casefold())) is not None


def _payload(value):
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            _text(key, "Payload key", nonempty=False)
            result[key] = "[redacted]" if _is_secret(key) else _payload(item)
        return MappingProxyType(result)
    if type(value) in (list, tuple):
        return tuple(_payload(item) for item in value)
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float and float("-inf") < value < float("inf"):
        return value
    raise ValueError("Step payloads must contain JSON values")


def _plain(value):
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if type(value) is tuple:
        return [_plain(item) for item in value]
    return value


def _object(value, keys: set[str], optional: set[str] | frozenset[str] = frozenset()) -> dict:
    if type(value) is not dict or not keys <= value.keys() <= keys | optional:
        raise ValueError("Unexpected or missing record fields")
    return value


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def _invalid_number(value: str):
    raise ValueError(f"Invalid JSON number: {value}")


@dataclass(frozen=True, slots=True)
class Usage:
    calls: int = 0
    input_tokens: int | None = 0
    output_tokens: int | None = 0
    cost_usd: Decimal | None = Decimal(0)

    def __post_init__(self):
        _count(self.calls, "calls")
        for name in ("input_tokens", "output_tokens"):
            value = getattr(self, name)
            if value is not None:
                _count(value, name)
        if self.cost_usd is not None:
            object.__setattr__(self, "cost_usd", usd(self.cost_usd))

    def to_dict(self) -> dict:
        return {**asdict(self), "cost_usd": str(self.cost_usd) if self.cost_usd is not None else None}

    @classmethod
    def _from_dict(cls, value) -> "Usage":
        data = _object(value, {field.name for field in fields(cls)})
        if data["cost_usd"] is not None:
            _text(data["cost_usd"], "cost_usd")
        return cls(**data)


@dataclass(frozen=True, slots=True)
class PublicInput:
    name: str
    sha256: str

    def __post_init__(self):
        _text(self.name, "Public input name")
        if type(self.sha256) is not str or not re.fullmatch("[0-9a-f]{64}", self.sha256):
            raise ValueError("A public input must have a lowercase SHA-256 digest")


@dataclass(frozen=True, slots=True)
class Step:
    seq: int
    role: str
    kind: str
    name: str
    input: object
    output: object
    outcome: str
    reason: str
    duration_ms: int | None
    usage: Usage = Usage()
    parent_seq: int | None = None

    def __post_init__(self):
        _count(self.seq, "seq")
        if not self.seq:
            raise ValueError("Step sequence starts at 1")
        _text(self.role, "role")
        _text(self.name, "name")
        _text(self.reason, "reason", nonempty=False)
        _choice(self.kind, _KINDS, "kind")
        _choice(self.outcome, _OUTCOMES, "outcome")
        if self.duration_ms is not None:
            _count(self.duration_ms, "duration_ms")
        if self.parent_seq is not None:
            _count(self.parent_seq, "parent_seq")
            if not 1 <= self.parent_seq < self.seq:
                raise ValueError("A parent must be an earlier step")
        if type(self.usage) is not Usage:
            raise ValueError("Invalid step usage")
        try:
            object.__setattr__(self, "input", _payload(self.input))
            object.__setattr__(self, "output", _payload(self.output))
        except RecursionError as exc:
            raise ValueError("Invalid step payload nesting") from exc

    def to_dict(self) -> dict:
        return {**{field.name: getattr(self, field.name) for field in fields(self)},
                "input": _plain(self.input), "output": _plain(self.output),
                "usage": self.usage.to_dict()}

    @classmethod
    def _from_dict(cls, value) -> "Step":
        data = _object(value, {field.name for field in fields(cls)} - {"parent_seq"}, {"parent_seq"})
        return cls(**{**data, "usage": Usage._from_dict(data["usage"])})


@dataclass(frozen=True, slots=True)
class Run:
    id: str
    title: str
    started_at: datetime
    ended_at: datetime | None = None
    status: str = "running"
    stop_reason: str | None = None
    origin: str = "live"
    inputs: tuple[PublicInput, ...] = ()
    steps: tuple[Step, ...] = ()
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported schema version")
        if type(self.id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self.id) or self.id == "budget":
            raise ValueError("Invalid run id")
        _text(self.title, "title")
        _choice(self.status, _STATUSES, "status")
        _choice(self.origin, _ORIGINS, "origin")
        object.__setattr__(self, "started_at", _utc(self.started_at))
        if self.status == "running":
            if self.ended_at is not None:
                raise ValueError("A running run cannot have an end time")
        else:
            ended_at = _utc(self.ended_at)
            if ended_at < self.started_at:
                raise ValueError("End time precedes start time")
            object.__setattr__(self, "ended_at", ended_at)
        if self.status in {"stopped", "failed"}:
            _choice(self.stop_reason, STOP_REASONS, "stop_reason")
        elif self.stop_reason is not None:
            raise ValueError("Only stopped or failed runs have a stop reason")
        if type(self.inputs) not in (list, tuple) or any(type(item) is not PublicInput for item in self.inputs):
            raise ValueError("Invalid public inputs")
        if type(self.steps) not in (list, tuple) or len(self.steps) > MAX_STEPS:
            raise ValueError(f"A run can have at most {MAX_STEPS} steps")
        for seq, step in enumerate(self.steps, 1):
            if type(step) is not Step or step.seq != seq:
                raise ValueError("Steps must have consecutive sequence numbers")
        object.__setattr__(self, "inputs", tuple(self.inputs))
        object.__setattr__(self, "steps", tuple(self.steps))
        try:
            if len(self.to_json().encode("utf-8")) > MAX_BYTES:
                raise ValueError("Run record exceeds 1 MiB")
        except (RecursionError, UnicodeError) as exc:
            raise ValueError("Run record cannot be encoded as JSON") from exc

    @property
    def totals(self) -> Usage:
        def total(name, zero=0):
            values = [getattr(step.usage, name) for step in self.steps]
            return None if None in values else sum(values, zero)

        with localcontext(_MONEY_CONTEXT):
            return Usage(
                calls=sum(step.usage.calls for step in self.steps),
                input_tokens=total("input_tokens"),
                output_tokens=total("output_tokens"),
                cost_usd=total("cost_usd", Decimal(0)),
            )

    def append(self, step: Step) -> "Run":
        if self.status != "running":
            raise ValueError("Only running runs can append steps")
        return replace(self, steps=(*self.steps, step))

    def finish(self, status: str, ended_at: datetime, *, stop_reason: str | None = None) -> "Run":
        if self.status != "running" or status == "running":
            raise ValueError("A run can only finish once")
        return replace(self, status=status, ended_at=ended_at, stop_reason=stop_reason)

    def metadata(self) -> dict:
        return {
            "id": self.id, "title": self.title, "origin": self.origin, "status": self.status,
            "started_at": self.started_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at is not None else None,
            "stop_reason": self.stop_reason,
        }

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version, **self.metadata(),
            "inputs": [asdict(item) for item in self.inputs],
            "steps": [step.to_dict() for step in self.steps], "totals": self.totals.to_dict(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=2)

    @classmethod
    def from_json(cls, raw: str | bytes) -> "Run":
        try:
            if type(raw) is str:
                raw = raw.encode("utf-8")
            if type(raw) is not bytes or len(raw) > MAX_BYTES:
                raise ValueError("Expected a JSON run record of at most 1 MiB")
            data = _object(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                                      parse_constant=_invalid_number),
                           {field.name for field in fields(cls)} | {"totals"})
            if type(data["steps"]) is not list or len(data["steps"]) > MAX_STEPS:
                raise ValueError(f"A run can have at most {MAX_STEPS} steps")
            if type(data["inputs"]) is not list:
                raise ValueError("Public inputs must be an array")
            totals = Usage._from_dict(data.pop("totals"))
            _text(data["started_at"], "started_at")
            data["started_at"] = datetime.fromisoformat(data["started_at"])
            if data["ended_at"] is not None:
                _text(data["ended_at"], "ended_at")
                data["ended_at"] = datetime.fromisoformat(data["ended_at"])
            data["inputs"] = tuple(PublicInput(**_object(item, {"name", "sha256"})) for item in data["inputs"])
            data["steps"] = tuple(Step._from_dict(step) for step in data["steps"])
            run = cls(**data)
            if run.totals != totals:
                raise ValueError("Run totals do not match steps")
            return run
        except (RecursionError, UnicodeError, OverflowError) as exc:
            raise ValueError("Invalid JSON run record") from exc

    @classmethod
    def load(cls, path: Path) -> "Run":
        with path.open("rb") as stream:
            return cls.from_json(stream.read(MAX_BYTES + 1))
