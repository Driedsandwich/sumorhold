"""Load saved records and keep a bounded collection of recent snapshots."""

import json
import logging
from collections import OrderedDict
from pathlib import Path
from threading import Lock

from runs.budget import BudgetExceeded
from runs.record import Run


SAVED = Path(__file__).with_name("saved")
MAX_RECENT = 16
logger = logging.getLogger(__name__)


class RunStore:
    def __init__(self, directory: Path = SAVED):
        self._saved: dict[str, Run] = {}
        self._recent: OrderedDict[str, Run] = OrderedDict()
        self._lock = Lock()
        for path in sorted(directory.glob("*.json")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                run = Run.load(path)
                if run.id in self._saved or run.origin not in {"saved", "injected_fault"}:
                    raise ValueError("Invalid saved run id or origin")
                self._saved[run.id] = run
            except (OSError, ValueError):
                logger.warning("Skipping invalid saved run file %r", path.name)

    def publish(self, run: Run) -> None:
        with self._lock:
            if run.id in self._saved:
                raise ValueError("Cannot replace a saved run")
            previous = self._recent.get(run.id)
            if previous is not None and previous is not run:
                if previous.status == "running":
                    if ((previous.title, previous.started_at, previous.origin, previous.inputs)
                            != (run.title, run.started_at, run.origin, run.inputs)
                            or len(run.steps) < len(previous.steps)):
                        raise ValueError("A published snapshot can only append or finish")
                    for old, new in zip(previous.steps, run.steps):
                        if old is not new and json.dumps(old.to_dict()) != json.dumps(new.to_dict()):
                            raise ValueError("Cannot rewrite a published step")
                elif previous.to_json() != run.to_json():
                    raise ValueError("A finished run cannot be changed")
            self._recent[run.id] = run
            self._recent.move_to_end(run.id)
            if len(self._recent) > MAX_RECENT:
                self._recent.popitem(last=False)

    def get(self, run_id: str) -> Run | None:
        with self._lock:
            return self._recent.get(run_id) or self._saved.get(run_id)

    def list(self) -> list[dict]:
        with self._lock:
            runs = [*reversed(self._recent.values()), *self._saved.values()]
        return [run.metadata() for run in runs]


def saved_fallback(error: BudgetExceeded, store: RunStore) -> tuple[str, str | None]:
    """Return the limit name and a completed saved run id, when available."""
    saved = next((run.id for run in store._saved.values()
                  if run.origin == "saved" and run.status == "completed"), None)
    return error.limit, saved
