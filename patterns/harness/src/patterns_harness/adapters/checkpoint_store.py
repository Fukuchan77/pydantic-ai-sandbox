"""Atomic monotonic file-backed checkpoint anchor independent of PostgreSQL (H-4, R4.1)."""

from __future__ import annotations

import fcntl
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from patterns_harness.domain import CheckpointError, CheckpointRegressionError, LedgerCheckpoint

if TYPE_CHECKING:
    from collections.abc import Callable


def _fsync_directory(directory: Path) -> None:
    dir_fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


class FileCheckpointStore:
    """Persists ``LedgerCheckpoint`` atomically under ``fcntl.flock`` exclusivity."""

    def __init__(
        self,
        path: Path,
        *,
        before_write_hook: Callable[[], None] | None = None,
    ) -> None:
        self._path = path
        self._lock_path = path.with_name(f"{path.name}.lock")
        self._before_write_hook = before_write_hook

    def _read_unlocked(self) -> LedgerCheckpoint | None:
        if not self._path.exists():
            return None
        try:
            raw = self._path.read_text(encoding="utf-8")
            return LedgerCheckpoint.model_validate_json(raw)
        except (OSError, ValidationError, ValueError) as exc:
            msg = f"failed to read or validate checkpoint at {self._path}: {exc}"
            raise CheckpointError(msg) from exc

    def load(self) -> LedgerCheckpoint | None:
        """Load the latest persisted checkpoint under shared lock, failing closed on corruption."""
        try:
            if not self._path.exists():
                return None
            if not self._lock_path.exists():
                return self._read_unlocked()

            with self._lock_path.open("r", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_SH)
                try:
                    return self._read_unlocked()
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            msg = f"failed to lock or read checkpoint at {self._path}: {exc}"
            raise CheckpointError(msg) from exc

    def save(self, checkpoint: LedgerCheckpoint) -> None:
        """Atomically persist a non-regressing checkpoint under an exclusive file lock."""
        self._path.parent.mkdir(parents=True, exist_ok=True)

        with self._lock_path.open("a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                existing = self._read_unlocked()
                if existing is not None:
                    if existing.last_seq > checkpoint.last_seq:
                        msg = (
                            f"checkpoint regression rejected: existing last_seq="
                            f"{existing.last_seq} > new last_seq={checkpoint.last_seq}"
                        )
                        raise CheckpointRegressionError(msg)
                    if (
                        existing.last_seq == checkpoint.last_seq
                        and existing.head_hash != checkpoint.head_hash
                    ):
                        msg = (
                            f"checkpoint fork rejected at last_seq={checkpoint.last_seq}: "
                            f"existing head_hash differs from new head_hash"
                        )
                        raise CheckpointRegressionError(msg)

                if self._before_write_hook is not None:
                    self._before_write_hook()

                self._write_atomic(checkpoint)
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _write_atomic(self, checkpoint: LedgerCheckpoint) -> None:
        payload = checkpoint.model_dump_json() + "\n"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = Path(tmp.name)
                tmp.write(payload)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_path, self._path)
            tmp_path = None
            _fsync_directory(self._path.parent)
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink()
