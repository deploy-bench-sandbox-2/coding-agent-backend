import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


PROGRAMS = Path(__file__).parent / "programs"


@dataclass
class SandboxResult:
    stdout: str
    stderr: str
    exit_code: int


class Sandbox(Protocol):
    def run(self, code: str, timeout_ms: int) -> SandboxResult: ...


def as_text(value):
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return value or ""


class LocalProcessSandbox:
    def run(self, code: str, timeout_ms: int) -> SandboxResult:
        try:
            done = subprocess.run(
                [sys.executable, "-c", code], capture_output=True, text=True, timeout=timeout_ms / 1000
            )
        except subprocess.TimeoutExpired as error:
            return SandboxResult(as_text(error.stdout), as_text(error.stderr) + "\ntimed out", -1)
        return SandboxResult(done.stdout, done.stderr, done.returncode)


def program(name, payload):
    source = (PROGRAMS / f"{name}.py").read_text()
    return f"{source}\nmain(json.loads({json.dumps(payload)!r}))\n"


def marked_output(stdout, marker):
    for line in reversed(stdout.splitlines()):
        if line.startswith(marker + " "):
            return json.loads(line[len(marker) + 1:])
    return None
