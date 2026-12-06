from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

from orchestrator.models import StagedCommit
from orchestrator.validation import canonical_sha256


def _keys_conflict(a: str, b: str) -> bool:
    return a == b or a.startswith(f"{b}.") or b.startswith(f"{a}.")


class HierarchicalLockManager:
    """Prevents overlapping or parent/child dot-path state locks from running concurrently."""

    def __init__(self) -> None:
        self._held: set[str] = set()
        self._guard = asyncio.Lock()

    async def try_acquire_all(self, keys: list[str]) -> bool:
        async with self._guard:
            for candidate in keys:
                for held in self._held:
                    if _keys_conflict(candidate, held):
                        return False
            for candidate in keys:
                self._held.add(candidate)
            return True

    async def release_all(self, keys: list[str]) -> None:
        async with self._guard:
            for key in keys:
                self._held.discard(key)


@dataclass
class SharedStateStore:
    state_path: Path
    data: dict[str, Any]
    state_hash: str
    commit_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @classmethod
    def load(cls, state_path: Path) -> SharedStateStore:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return cls(state_path=state_path, data=data, state_hash=canonical_sha256(data))

    async def get_snapshot(self) -> tuple[dict[str, Any], str]:
        async with self.commit_lock:
            return deepcopy(self.data), self.state_hash

    async def commit_validated_stage(self, staged: StagedCommit) -> str:
        async with self.commit_lock:
            if staged.previous_state_hash != self.state_hash:
                raise RuntimeError(
                    f"State hash changed before commit: expected {staged.previous_state_hash}, "
                    f"live is {self.state_hash}."
                )
            computed_next = canonical_sha256(staged.updated_state)
            if computed_next != staged.new_state_hash:
                raise ValueError(
                    f"Staged new_state_hash mismatch: expected {staged.new_state_hash}, "
                    f"got {computed_next}."
                )
            self.data = deepcopy(staged.updated_state)
            self.state_hash = computed_next
            tmp_path = self.state_path.with_suffix(f"{self.state_path.suffix}.tmp")
            tmp_path.write_text(
                json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            tmp_path.replace(self.state_path)
            return self.state_hash
