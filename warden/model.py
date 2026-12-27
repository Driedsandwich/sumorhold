"""Run a configured model command with bounded stdout and a deadline."""

from dataclasses import dataclass
import os
from pathlib import Path
import selectors
import shlex
import signal
import subprocess
from tempfile import TemporaryFile
from time import monotonic
from typing import Protocol


MAX_OUTPUT_BYTES = 8192
TIMEOUT_SECONDS = 30


class Model(Protocol):
    def complete(self, prompt: str, timeout: float) -> str: ...


class ModelError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandModel:
    argv: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "CommandModel":
        try:
            return cls(tuple(shlex.split(os.environ.get("WARDEN_MODEL_COMMAND", ""))))
        except ValueError:
            raise ModelError("Invalid WARDEN_MODEL_COMMAND quoting") from None

    def complete(self, prompt: str, timeout: float) -> str:
        if not self.argv:
            raise ModelError("WARDEN_MODEL_COMMAND is unset")
        name = Path(self.argv[0]).name
        deadline = monotonic() + timeout
        try:
            with TemporaryFile() as stdin:
                stdin.write(prompt.encode("utf-8"))
                stdin.seek(0)
                with subprocess.Popen(self.argv, stdin=stdin, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, start_new_session=True) as process:
                    output = bytearray()
                    try:
                        with selectors.DefaultSelector() as selector:
                            selector.register(process.stdout, selectors.EVENT_READ)
                            while True:
                                remaining = deadline - monotonic()
                                if remaining <= 0 or not selector.select(remaining):
                                    raise subprocess.TimeoutExpired(name, timeout)
                                chunk = os.read(process.stdout.fileno(), MAX_OUTPUT_BYTES + 1 - len(output))
                                if not chunk:
                                    break
                                output.extend(chunk)
                                if len(output) > MAX_OUTPUT_BYTES:
                                    raise ModelError("Model stdout exceeded its byte limit")
                        code = process.wait(timeout=max(0, deadline - monotonic()))
                        if code:
                            raise ModelError(f"Model command exited with status {code}")
                        return output.decode("utf-8")
                    finally:
                        if process.returncode is None:
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
        except subprocess.TimeoutExpired:
            raise ModelError("Model command timed out") from None
        except (OSError, ValueError):
            raise ModelError("Could not run the model command or decode its stdout") from None
