from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
from typing import Any
from urllib import error, request

from orchestrator.models import WORKER_ROLES


def extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Model JSON top-level value must be an object.")
    return parsed


class LocalGddDecomposer:
    """Uses a local lead LLM (with deterministic fallback) to split a GDD into role tickets."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434/v1",
        model: str = "qwen2.5:14b",
        api_key: str = "local-llm",
        use_llm: bool = True,
        timeout_seconds: int = 120,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.use_llm = use_llm
        self.timeout_seconds = timeout_seconds

    def _call_local_lead_model(self, gdd_text: str) -> list[dict[str, Any]]:
        url = f"{self.base_url}/chat/completions"
        system_prompt = """You are a Lead Technical Producer breaking down a Game Design Document (GDD) into a rapid playable Unreal Engine 5 prototype pipeline—NOT a shippable game. Return ONLY a JSON object with key 'tasks', where each item has:
  "title": short string,
  "worker_role": one of ["architect", "systems_coder", "economy_balancer", "encounter_designer", "asset_integrator", "qa_verifier"],
  "section_id": string like "SEC-01",
  "objective": clear playable-prototype deliverable,
  "locked_key": dot-path like "systems.combat" or "assets.characters",
  "artifact_path": relative path like "configs/combat_table.json" or "manifests/prototype_assets.json",
  "artifact_type": "config" | "code" | "spec" | "asset_manifest",
  "depends_on_index": integer index of upstream task in the list or null,
  "excerpt": relevant GDD snippet."""
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"GDD CONTENT:\n\n{gdd_text[:18000]}"},
            ],
        }
        req = request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:250]
            raise RuntimeError(f"Local Lead LLM HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise RuntimeError(f"Could not reach local lead model at {url}: {exc.reason}") from exc

        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
        parsed = extract_json_object(content)
        tasks = parsed.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            raise ValueError("Lead model returned no 'tasks' list.")
        return tasks

    def _heuristic_fallback_tasks(self, gdd_text: str) -> list[dict[str, Any]]:
        headings = re.findall(r"^#{1,3}\s+(.+)$", gdd_text, flags=re.MULTILINE)
        summary_hint = headings[0] if headings else "Core Prototype Loop"
        return [
            {
                "title": "Prototype Architecture & DataTable Schemas",
                "worker_role": "architect",
                "section_id": "SEC-ARCH-01",
                "objective": f"Define core UE5 prototype DataTable schemas for '{summary_hint}'.",
                "locked_key": "systems.architecture",
                "artifact_path": "configs/architecture_spec.json",
                "artifact_type": "spec",
                "depends_on_index": None,
                "excerpt": gdd_text[:600],
            },
            {
                "title": "Player & Combat Gameplay Prototype Parameters",
                "worker_role": "systems_coder",
                "section_id": "SEC-GAMEPLAY-01",
                "objective": "Generate player movement, weapon, and combat DataTable rows + UE5 C++/BP hook spec.",
                "locked_key": "systems.combat",
                "artifact_path": "configs/combat_table.json",
                "artifact_type": "config",
                "depends_on_index": 0,
                "excerpt": gdd_text[:800],
            },
            {
                "title": "Enemy AI & Encounter Wave Prototype Config",
                "worker_role": "encounter_designer",
                "section_id": "SEC-AI-01",
                "objective": "Define enemy AI behavior weights, aggro ranges, and prototype encounter table.",
                "locked_key": "systems.ai_encounters",
                "artifact_path": "configs/enemy_ai_table.json",
                "artifact_type": "config",
                "depends_on_index": 1,
                "excerpt": gdd_text[:800],
            },
            {
                "title": "3D Models, Textures, Animations & SFX Prototype Import Manifest",
                "worker_role": "asset_integrator",
                "section_id": "SEC-ASSETS-01",
                "objective": "Prepare UE5 import manifest for placeholder meshes (FBX), textures (PNG), animations, and SFX (WAV).",
                "locked_key": "assets.prototype_bundle",
                "artifact_path": "manifests/prototype_assets.json",
                "artifact_type": "asset_manifest",
                "depends_on_index": 0,
                "excerpt": gdd_text[:800],
            },
        ]

    async def decompose_gdd(
        self,
        gdd_text: str,
        state_hash: str,
        log_fn: Any | None = None,
    ) -> list[dict[str, Any]]:
        raw_tasks: list[dict[str, Any]]
        if self.use_llm:
            if callable(log_fn):
                log_fn(f"[GDD Lead] Sending GDD to local model '{self.model}' at {self.base_url}...")
            try:
                raw_tasks = await asyncio.to_thread(self._call_local_lead_model, gdd_text)
            except Exception as exc:
                if callable(log_fn):
                    log_fn(f"[GDD Lead] Local LLM unavailable ({exc}); using built-in GDD parser fallback.")
                raw_tasks = self._heuristic_fallback_tasks(gdd_text)
        else:
            if callable(log_fn):
                log_fn("[GDD Lead] Using built-in GDD parser to generate prototype tickets...")
            raw_tasks = self._heuristic_fallback_tasks(gdd_text)

        contracts: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_tasks):
            tid = f"TICKET-{idx + 1:03d}"
            role = str(item.get("worker_role", "systems_coder"))
            if role not in WORKER_ROLES:
                role = "systems_coder"

            dep_idx = item.get("depends_on_index")
            deps: list[str] = []
            if isinstance(dep_idx, int) and 0 <= dep_idx < idx:
                deps.append(f"TICKET-{dep_idx + 1:03d}")

            art_type = str(item.get("artifact_type", "config"))
            if art_type not in ("code", "test", "config", "spec", "ci_workflow", "asset_manifest"):
                art_type = "config"

            art_path = str(item.get("artifact_path") or f"configs/task_{idx + 1:03d}.json")
            locked_key = str(item.get("locked_key") or f"systems.task_{idx + 1:03d}")

            contracts.append(
                {
                    "contract_version": "orchestrator.v1",
                    "ticket_id": tid,
                    "dependencies": deps,
                    "worker_role": role,
                    "shared_state_ref": {
                        "state_file": "state.json",
                        "state_hash": state_hash,
                        "locked_keys": [locked_key],
                    },
                    "input_spec": {
                        "gdd_section_ids": [str(item.get("section_id") or f"SEC-{idx + 1:02d}")],
                        "objective": str(item.get("objective") or item.get("title") or "Prototype task"),
                        "constraints": ["Target rapid playable prototype only"],
                        "gdd_excerpt": str(item.get("excerpt") or "")[:1200],
                    },
                    "expected_artifacts": [
                        {
                            "path": art_path,
                            "artifact_type": art_type,
                            "schema_ref": "schemas/prototype_artifact.schema.json",
                        }
                    ],
                    "acceptance_gates": {
                        "automated_checks": ["ue5_sync_and_import_prototype"],
                        "max_repair_attempts": 2,
                        "escalation_policy": "route_to_architect",
                    },
                    "handoff_receipt": None,
                }
            )
        return contracts
