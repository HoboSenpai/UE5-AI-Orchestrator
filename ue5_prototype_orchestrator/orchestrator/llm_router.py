from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from urllib import error, request

from orchestrator.gdd_decomposer import extract_json_object
from orchestrator.validation import canonical_sha256, file_sha256_and_size


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _apply_ops(base_state: dict[str, Any], operations: list[dict[str, Any]]) -> dict[str, Any]:
    updated = deepcopy(base_state)
    for op_item in operations:
        op = op_item.get("op")
        key_path = op_item.get("key_path", "")
        if not key_path:
            continue
        parts = key_path.split(".")
        cursor: Any = updated
        for seg in parts[:-1]:
            if seg not in cursor or not isinstance(cursor[seg], dict):
                cursor[seg] = {}
            cursor = cursor[seg]
        leaf = parts[-1]
        if op in ("add", "replace"):
            cursor[leaf] = deepcopy(op_item.get("value"))
        elif op == "remove":
            cursor.pop(leaf, None)
    return updated


@dataclass
class RoleModelConfig:
    provider_type: str = "simulator"  # "simulator" | "local_openai" | "api_key_openai"
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen2.5-coder:14b"
    api_key: str = "local-llm"


class MultiRoleDispatcher:
    """Routes each ticket to the AI model (local, API key, or simulator) configured for its worker_role."""

    def __init__(
        self,
        workspace_root: Path,
        role_configs: dict[str, RoleModelConfig],
        default_config: RoleModelConfig | None = None,
        timeout_seconds: int = 120,
        log_fn: Any | None = None,
    ) -> None:
        self.workspace_root = workspace_root
        self.role_configs = role_configs
        self.default_config = default_config or RoleModelConfig()
        self.timeout_seconds = timeout_seconds
        self.log_fn = log_fn

    def _log(self, msg: str) -> None:
        if callable(self.log_fn):
            self.log_fn(msg)

    def _call_openai_compatible(
        self, cfg: RoleModelConfig, system_prompt: str, user_prompt: str
    ) -> str:
        url = f"{cfg.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": cfg.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.api_key or 'local-llm'}",
        }
        req = request.Request(
            url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:260]
            raise RuntimeError(f"Model HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise RuntimeError(f"Model connection failed ({url}): {exc.reason}") from exc

        data = json.loads(raw)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("Model response contained no choices.")
        content = (choices[0].get("message") or {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Model returned empty message content.")
        return content

    def _build_simulated_payload(self, contract: dict[str, Any]) -> dict[str, Any]:
        role = contract["worker_role"]
        tid = contract["ticket_id"]
        if role == "asset_integrator":
            return {
                "ticket_id": tid,
                "prototype_mode": True,
                "assets": [
                    {
                        "source_file": "raw_assets/SM_PrototypePlayer.fbx",
                        "dest_path": "/Game/Prototype/Meshes",
                        "asset_type": "static_mesh",
                    },
                    {
                        "source_file": "raw_assets/T_PrototypeGrid.png",
                        "dest_path": "/Game/Prototype/Textures",
                        "asset_type": "texture",
                    },
                    {
                        "source_file": "raw_assets/Anim_PrototypeRun.fbx",
                        "dest_path": "/Game/Prototype/Animations",
                        "asset_type": "animation",
                    },
                    {
                        "source_file": "raw_assets/SFX_PrototypeBlaster.wav",
                        "dest_path": "/Game/Prototype/Audio",
                        "asset_type": "sound",
                    },
                ],
                "code_stubs": [
                    {
                        "file": "Source/Prototype/Public/PrototypeCharacterConfig.h",
                        "summary": "Generated USTRUCT header for prototype combat & AI stats.",
                    }
                ],
                "rows": [
                    {"row_name": "player_proto", "hp": 100, "move_speed": 600.0},
                ],
            }
        if role == "encounter_designer":
            return {
                "ticket_id": tid,
                "prototype_mode": True,
                "rows": [
                    {"row_name": "grunt_ai", "aggro_radius": 1400.0, "attack_cooldown": 1.2, "hp": 80},
                    {"row_name": "rusher_ai", "aggro_radius": 1800.0, "attack_cooldown": 0.7, "hp": 50},
                ],
            }
        return {
            "ticket_id": tid,
            "prototype_mode": True,
            "rows": [
                {"row_name": "primary_weapon", "damage": 25.0, "fire_rate": 0.15, "tick_rate": 60},
                {"row_name": "heavy_weapon", "damage": 80.0, "fire_rate": 0.9, "tick_rate": 60},
            ],
        }

    async def run_ticket(
        self,
        contract: dict[str, Any],
        attempt: int,
        error_context: str | None,
    ) -> dict[str, Any]:
        started_at = _utc_now_iso()
        tid = contract["ticket_id"]
        role = contract["worker_role"]
        cfg = self.role_configs.get(role, self.default_config)

        expected = contract["expected_artifacts"][0]
        artifact_rel = expected["path"]
        base_hash = contract["shared_state_ref"]["state_hash"]
        locked_keys = contract["shared_state_ref"].get("locked_keys") or [f"systems.{role}"]

        state_file = self.workspace_root / contract["shared_state_ref"]["state_file"]
        current_state = (
            json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else {}
        )

        if cfg.provider_type == "simulator":
            self._log(f"[{tid}] ({role}) Running built-in prototype simulator (attempt {attempt})...")
            await asyncio.sleep(0.2)
            artifact_content: Any = self._build_simulated_payload(contract)
            raw_ops = [
                {
                    "op": "replace",
                    "key_path": f"{locked_keys[0]}.last_completed_ticket",
                    "value": tid,
                }
            ]
            assumptions: list[str] = []
            worker_id = f"simulator_{role}_{attempt}"
        else:
            mode_label = "Local Model" if cfg.provider_type == "local_openai" else "API Model"
            self._log(
                f"[{tid}] ({role}) Delegating to {mode_label} '{cfg.model}' @ {cfg.base_url} (attempt {attempt})..."
            )
            system_prompt = (
                f"You are a specialized '{role}' AI building a rapid playable Unreal Engine 5 prototype "
                "(not a finished game). Respond ONLY with a JSON object containing:\n"
                f'  "artifact_content": {{"ticket_id": "{tid}", "prototype_mode": true, "rows": [...], "assets": [...], "code_stubs": [...] }},\n'
                '  "state_operations": [{"op": "replace", "key_path": "<under locked_keys>", "value": <val>}],\n'
                '  "assumptions": [<optional strings>]'
            )
            user_prompt = json.dumps(
                {
                    "ticket_id": tid,
                    "worker_role": role,
                    "objective": contract["input_spec"]["objective"],
                    "gdd_excerpt": contract["input_spec"].get("gdd_excerpt", ""),
                    "constraints": contract["input_spec"].get("constraints", []),
                    "locked_keys": locked_keys,
                    "current_state": current_state,
                    "attempt": attempt,
                    "previous_error_context": error_context,
                },
                indent=2,
            )
            raw_reply = await asyncio.to_thread(
                self._call_openai_compatible, cfg, system_prompt, user_prompt
            )
            parsed = extract_json_object(raw_reply)
            artifact_content = parsed.get("artifact_content")
            if artifact_content is None:
                raise ValueError("AI worker JSON missing 'artifact_content'.")
            raw_ops = parsed.get("state_operations")
            if not isinstance(raw_ops, list) or not raw_ops:
                raw_ops = [
                    {
                        "op": "replace",
                        "key_path": f"{locked_keys[0]}.last_completed_ticket",
                        "value": tid,
                    }
                ]
            assumptions = list(parsed.get("assumptions") or [])
            worker_id = f"{cfg.model}_attempt_{attempt}"

        artifact_abs = self.workspace_root / artifact_rel
        artifact_abs.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(artifact_content, str):
            artifact_abs.write_text(artifact_content, encoding="utf-8")
        else:
            artifact_abs.write_text(
                json.dumps(artifact_content, indent=2) + "\n", encoding="utf-8"
            )

        sha_hex, size_bytes = file_sha256_and_size(artifact_abs)
        updated_state = _apply_ops(current_state, raw_ops)
        next_hash = canonical_sha256(updated_state)
        completed_at = _utc_now_iso()

        return {
            "status": "succeeded",
            "worker_id": worker_id,
            "started_at": started_at,
            "completed_at": completed_at,
            "produced_artifacts": [
                {
                    "path": artifact_rel,
                    "artifact_type": expected["artifact_type"],
                    "sha256": sha_hex,
                    "size_bytes": size_bytes,
                }
            ],
            "state_mutation_diff": {
                "base_state_hash": base_hash,
                "resulting_state_hash": next_hash,
                "operations": raw_ops,
            },
            "verification_report": {
                "overall_passed": True,
                "executed_at": completed_at,
                "checks": [],
            },
            "unresolved_assumptions": assumptions,
        }
