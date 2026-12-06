from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from typing import Any


class UnrealCommandletVerificationRunner:
    """Runs UE5 headless Python script to import prototype assets, sync DataTables, and validate."""

    def __init__(
        self,
        unreal_cmd_exe: Path,
        uproject_path: Path,
        python_script: Path | None = None,
        commandlet: str = "pythonscript",
        report_rel_path: str = "Saved/Orchestrator/ue5_pipeline_report.json",
        timeout_seconds: int = 180,
    ) -> None:
        self.unreal_cmd_exe = unreal_cmd_exe
        self.uproject_path = uproject_path
        self.python_script = python_script
        self.commandlet = commandlet
        self.report_rel_path = report_rel_path
        self.timeout_seconds = timeout_seconds

    def _build_command(self) -> list[str]:
        cmd = [
            str(self.unreal_cmd_exe),
            str(self.uproject_path),
            f"-run={self.commandlet}",
            "-unattended",
            "-nopause",
        ]
        if self.commandlet == "pythonscript" and self.python_script is not None:
            cmd.append(f"-script={self.python_script}")
        return cmd

    def run_checks(
        self, contract: dict[str, Any], workspace_root: Path = Path(".")
    ) -> dict[str, Any]:
        project_root = self.uproject_path.parent
        # Write active ticket context so UE5 script knows which artifact/manifest to import & validate
        context_file = project_root / "Saved" / "Orchestrator" / "active_ticket.json"
        context_file.parent.mkdir(parents=True, exist_ok=True)
        context_file.write_text(
            json.dumps(
                {
                    "ticket_id": contract.get("ticket_id"),
                    "worker_role": contract.get("worker_role"),
                    "workspace_root": str(workspace_root.resolve()),
                    "expected_artifacts": contract.get("expected_artifacts", []),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        report_file = project_root / self.report_rel_path
        if report_file.exists():
            report_file.unlink()

        start_ns = time.perf_counter_ns()
        proc = subprocess.run(
            self._build_command(),
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            check=False,
        )
        elapsed_ms = max(0, (time.perf_counter_ns() - start_ns) // 1_000_000)
        fallback_code = int(proc.returncode if proc.returncode != 0 else 1)

        if report_file.is_file():
            try:
                payload = json.loads(report_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                check_entry = {
                    "check_name": "ue5_sync_and_import_prototype",
                    "passed": False,
                    "exit_code": fallback_code,
                    "duration_ms": int(elapsed_ms),
                    "summary": f"Malformed JSON in report: {exc}"[:240],
                }
            else:
                if not isinstance(payload, dict):
                    check_entry = {
                        "check_name": "ue5_sync_and_import_prototype",
                        "passed": False,
                        "exit_code": fallback_code,
                        "duration_ms": int(elapsed_ms),
                        "summary": "Malformed JSON report: top-level value must be an object.",
                    }
                else:
                    report_passed = bool(payload.get("passed", proc.returncode == 0))
                    raw_exit = int(payload.get("exit_code", proc.returncode))
                    effective_passed = report_passed and proc.returncode == 0
                    effective_exit = (
                        raw_exit
                        if (effective_passed and raw_exit == 0)
                        else (raw_exit if raw_exit != 0 else fallback_code)
                    )
                    check_entry = {
                        "check_name": str(
                            payload.get("check_name", "ue5_sync_and_import_prototype")
                        ),
                        "passed": effective_passed,
                        "exit_code": effective_exit,
                        "duration_ms": int(elapsed_ms),
                        "summary": str(payload.get("summary", ""))[:240],
                    }
        else:
            fallback = (
                proc.stderr or proc.stdout or "UE5 script exited without report"
            ).strip()
            check_entry = {
                "check_name": "ue5_sync_and_import_prototype",
                "passed": False,
                "exit_code": fallback_code,
                "duration_ms": int(elapsed_ms),
                "summary": fallback[-240:],
            }

        overall_passed = bool(check_entry["passed"]) and proc.returncode == 0
        return {
            "overall_passed": overall_passed,
            "executed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "checks": [check_entry],
        }
