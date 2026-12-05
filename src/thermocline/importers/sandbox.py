"""STUB for the RED checkpoint (ADR 0059): reads in this process; lock_down does nothing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import libdc
from .reading import ExportReading, InProcessReader


class ImportWorkerFailed(Exception):
    def __init__(self, message: str, detail: str = "", status: int = 422):
        super().__init__(message)
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class WorkerReader:
    libdc_path: str | None
    repo_root: str | None
    timeout_s: float = 120
    cpu_s: int = 60
    memory_mb: int = 1024
    output_mb: int = 256
    command: tuple[str, ...] | None = None

    def __call__(self, path: Path, known: frozenset[str]) -> ExportReading:
        return InProcessReader(lambda: libdc.load(self.libdc_path, self.repo_root))(path, known)


def reader_from_config(config) -> WorkerReader:
    return WorkerReader(config.get("LIBDC_PATH"), config.get("REPO_ROOT"))


def lock_down(memory_mb: int) -> None:
    pass
