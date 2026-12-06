from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import subprocess
from typing import Any

import pytest

from orchestrator.dag import DagCycleError, MissingDependencyError, get_ready_tickets, validate_dag
from orchestrator.executor import execute_single_ticket
from orchestrator.gdd_decomposer import LocalGddDecomposer
from orchestrator.llm_router import MultiRoleDispatcher, RoleModelConfig
from orchestrator.models import TicketRecord, TicketStatus
from orchestrator.scheduler import run_dag_pipeline
from orchestrator.state_and_locks import HierarchicalLockManager, SharedStateStore
from orchestrator.ue5_runner import UnrealCommandletVerificationRunner
from orchestrator.validation import CONTRACT_SCHEMA, canonical_sha256, file_sha256_and_size


class _DummyCompletedProcess:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class _ScriptedVerifier:
    def __init__(self, reports: list[dict[str, Any]]) -> None:
        self._reports = list(reports)
        self.calls = 0

    def run_checks(
        self, contract: dict[str, Any], workspace_root: Path = Path(".")
    ) -> dict[str, Any]:
        idx = min(self.calls, len(self._reports) - 1)
        self.calls += 1
        return deepcopy(self._reports[idx])


def _setup_workspace(tmp_path: Path) -> tuple[SharedStateStore, Path]:
    schema_file = tmp_path / "schemas" / "prototype_artifact.schema.json"
    schema_file.parent.mkdir(parents=True, exist_ok=True)
    schema_file.write_text(
        json.dumps(
            {
                "type": "object",
                "required": ["ticket_id"],
                "properties": {"ticket_id": {"type": "string"}},
            }
        ),
        encoding="utf-8",
    )
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps({"systems": {}}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return SharedStateStore.load(state_file), state_file


@pytest.mark.asyncio
async def test_gdd_decomposition_and_multi_role_pipeline(tmp_path: Path) -> None:
    store, state_file = _setup_workspace(tmp_path)
    decomposer = LocalGddDecomposer(use_llm=False)
    contracts = await decomposer.decompose_gdd(
        "# Sci-Fi Co-op Shooter Prototype\nPlayers fight alien waves with plasma rifles.",
        state_hash=store.state_hash,
    )
    assert len(contracts) == 4
    tickets = {c["ticket_id"]: TicketRecord(contract=c) for c in contracts}
    assert get_ready_tickets(tickets) == ["TICKET-001"]

    role_cfgs = {
        role: RoleModelConfig(provider_type="simulator")
        for role in (
            "architect",
            "systems_coder",
            "economy_balancer",
            "encounter_designer",
            "asset_integrator",
            "qa_verifier",
        )
    }
    dispatcher = MultiRoleDispatcher(workspace_root=tmp_path, role_configs=role_cfgs)
    verifier = _ScriptedVerifier(
        [
            {
                "overall_passed": True,
                "executed_at": "2026-12-05T19:30:00Z",
                "checks": [
                    {
                        "check_name": "ue5_sync_and_import_prototype",
                        "passed": True,
                        "exit_code": 0,
                        "duration_ms": 10,
                        "summary": "OK",
                    }
                ],
            }
        ]
    )

    results = await run_dag_pipeline(
        tickets, store, HierarchicalLockManager(), dispatcher, verifier, CONTRACT_SCHEMA, tmp_path
    )
    assert all(status == TicketStatus.COMPLETED for status in results.values())
    persisted = json.loads(state_file.read_text(encoding="utf-8"))
    assert "systems" in persisted
    assert "assets" in persisted


def test_ue5_runner_writes_context_and_parses_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project_dir = tmp_path / "ProtoGame"
    project_dir.mkdir(parents=True)
    uproject = project_dir / "ProtoGame.uproject"
    uproject.write_text('{"FileVersion": 3}\n', encoding="utf-8")
    unreal_cmd = tmp_path / "UnrealEditor-Cmd.exe"
    unreal_cmd.write_text("", encoding="utf-8")
    script = project_dir / "Content" / "Python" / "sync_and_import_prototype.py"
    script.parent.mkdir(parents=True)
    script.write_text("# mock\n", encoding="utf-8")

    def fake_run(cmd: list[str], **kwargs: Any) -> _DummyCompletedProcess:
        ctx = json.loads((project_dir / "Saved" / "Orchestrator" / "active_ticket.json").read_text())
        assert ctx["ticket_id"] == "TICKET-004"
        out = project_dir / "Saved" / "Orchestrator" / "ue5_pipeline_report.json"
        out.write_text(
            json.dumps(
                {
                    "check_name": "ue5_sync_and_import_prototype",
                    "passed": True,
                    "exit_code": 0,
                    "summary": "Imported 4 prototype assets.",
                }
            ),
            encoding="utf-8",
        )
        return _DummyCompletedProcess(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    runner = UnrealCommandletVerificationRunner(
        unreal_cmd_exe=unreal_cmd,
        uproject_path=uproject,
        python_script=script,
    )
    report = runner.run_checks({"ticket_id": "TICKET-004", "worker_role": "asset_integrator"}, tmp_path)
    assert report["overall_passed"] is True
    assert report["checks"][0]["exit_code"] == 0
