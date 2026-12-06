from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, SchemaError

from orchestrator.models import (
    ArtifactContractMismatchError,
    ArtifactFileIntegrityError,
    ArtifactSchemaValidationError,
    HandoffValidationError,
    ReceiptSchemaValidationError,
    StagedCommit,
    WORKER_ROLES,
)

CONTRACT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "MultiAITaskHandoffContract",
    "type": "object",
    "required": [
        "contract_version",
        "ticket_id",
        "dependencies",
        "worker_role",
        "shared_state_ref",
        "input_spec",
        "expected_artifacts",
        "acceptance_gates",
        "handoff_receipt",
    ],
    "properties": {
        "contract_version": {"type": "string", "const": "orchestrator.v1"},
        "ticket_id": {"type": "string", "pattern": "^TICKET-[0-9]{3,}$"},
        "dependencies": {
            "type": "array",
            "items": {"type": "string", "pattern": "^TICKET-[0-9]{3,}$"},
        },
        "worker_role": {
            "type": "string",
            "enum": list(WORKER_ROLES),
        },
        "shared_state_ref": {
            "type": "object",
            "required": ["state_file", "state_hash", "locked_keys"],
            "properties": {
                "state_file": {"type": "string"},
                "state_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                "locked_keys": {"type": "array", "items": {"type": "string"}},
            },
        },
        "input_spec": {
            "type": "object",
            "required": ["gdd_section_ids", "objective", "constraints"],
            "properties": {
                "gdd_section_ids": {"type": "array", "items": {"type": "string"}},
                "objective": {"type": "string"},
                "constraints": {"type": "array", "items": {"type": "string"}},
                "gdd_excerpt": {"type": "string"},
                "asset_bundle": {"type": "object"},
            },
        },
        "expected_artifacts": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["path", "artifact_type", "schema_ref"],
                "properties": {
                    "path": {"type": "string"},
                    "artifact_type": {
                        "type": "string",
                        "enum": ["code", "test", "config", "spec", "ci_workflow", "asset_manifest"],
                    },
                    "schema_ref": {"type": "string"},
                },
            },
        },
        "acceptance_gates": {
            "type": "object",
            "required": ["automated_checks", "max_repair_attempts", "escalation_policy"],
            "properties": {
                "automated_checks": {"type": "array", "items": {"type": "string"}},
                "max_repair_attempts": {"type": "integer", "minimum": 0, "maximum": 5},
                "escalation_policy": {
                    "type": "string",
                    "enum": ["retry_with_error_log", "route_to_architect", "human_review"],
                },
            },
        },
        "handoff_receipt": {
            "type": ["object", "null"],
            "required": [
                "status",
                "worker_id",
                "started_at",
                "completed_at",
                "produced_artifacts",
                "state_mutation_diff",
                "verification_report",
                "unresolved_assumptions",
            ],
            "properties": {
                "status": {
                    "type": "string",
                    "enum": [
                        "succeeded",
                        "failed_validation",
                        "failed_execution",
                        "blocked_dependency",
                        "escalated",
                    ],
                },
                "worker_id": {"type": "string", "minLength": 1},
                "started_at": {"type": "string", "format": "date-time"},
                "completed_at": {"type": "string", "format": "date-time"},
                "produced_artifacts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["path", "artifact_type", "sha256", "size_bytes"],
                        "properties": {
                            "path": {"type": "string"},
                            "artifact_type": {
                                "type": "string",
                                "enum": ["code", "test", "config", "spec", "ci_workflow", "asset_manifest"],
                            },
                            "sha256": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                            "size_bytes": {"type": "integer", "minimum": 0},
                        },
                    },
                },
                "state_mutation_diff": {
                    "type": "object",
                    "required": ["base_state_hash", "resulting_state_hash", "operations"],
                    "properties": {
                        "base_state_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                        "resulting_state_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                        "operations": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["op", "key_path"],
                                "properties": {
                                    "op": {
                                        "type": "string",
                                        "enum": ["add", "replace", "remove"],
                                    },
                                    "key_path": {
                                        "type": "string",
                                        "minLength": 1,
                                        "pattern": "^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$",
                                    },
                                    "value": {},
                                },
                            },
                        },
                    },
                },
                "verification_report": {
                    "type": "object",
                    "required": ["overall_passed", "executed_at", "checks"],
                    "properties": {
                        "overall_passed": {"type": "boolean"},
                        "executed_at": {"type": "string", "format": "date-time"},
                        "checks": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": [
                                    "check_name",
                                    "passed",
                                    "exit_code",
                                    "duration_ms",
                                ],
                                "properties": {
                                    "check_name": {"type": "string", "minLength": 1},
                                    "passed": {"type": "boolean"},
                                    "exit_code": {"type": "integer"},
                                    "duration_ms": {"type": "integer", "minimum": 0},
                                    "summary": {"type": ["string", "null"]},
                                },
                            },
                        },
                    },
                },
                "unresolved_assumptions": {"type": "array"},
            },
        },
    },
}


def canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def file_sha256_and_size(file_path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total_bytes = 0
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            total_bytes += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), total_bytes


def normalize_posix_path(raw_path: Any) -> str:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ArtifactContractMismatchError("Artifact path must be a non-empty string.")
    normalized = PurePosixPath(raw_path.replace("\\", "/")).as_posix()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def validate_handoff_receipt(
    receipt: Any,
    contract_schema: dict[str, Any] = CONTRACT_SCHEMA,
    parent_contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(receipt, dict):
        raise ReceiptSchemaValidationError(
            f"handoff_receipt must be a JSON object, got {type(receipt).__name__}."
        )

    props = contract_schema.get("properties")
    if not isinstance(props, dict) or "handoff_receipt" not in props:
        raise ReceiptSchemaValidationError("Contract schema missing 'properties.handoff_receipt'.")

    receipt_subschema = deepcopy(props["handoff_receipt"])
    receipt_subschema["type"] = "object"
    for defs_key in ("$defs", "definitions"):
        if defs_key in contract_schema and defs_key not in receipt_subschema:
            receipt_subschema[defs_key] = deepcopy(contract_schema[defs_key])

    try:
        Draft202012Validator.check_schema(receipt_subschema)
    except SchemaError as exc:
        raise ReceiptSchemaValidationError(f"Invalid receipt subschema: {exc.message}") from exc

    validator = Draft202012Validator(receipt_subschema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(receipt), key=lambda e: [str(p) for p in e.path])
    if errors:
        details = "; ".join(
            f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in errors
        )
        raise ReceiptSchemaValidationError(f"handoff_receipt failed schema validation: {details}")

    if parent_contract is not None:
        assembled = deepcopy(parent_contract)
        assembled["handoff_receipt"] = receipt
        full_validator = Draft202012Validator(contract_schema, format_checker=FormatChecker())
        full_errors = sorted(
            full_validator.iter_errors(assembled), key=lambda e: [str(p) for p in e.path]
        )
        if full_errors:
            details = "; ".join(
                f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}"
                for e in full_errors
            )
            raise ReceiptSchemaValidationError(
                f"Contract with handoff_receipt failed schema validation: {details}"
            )

    return receipt


def validate_produced_artifacts_match_expected(
    contract: dict[str, Any],
    receipt: dict[str, Any],
) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    expected_by_path: dict[str, dict[str, Any]] = {}
    for item in contract.get("expected_artifacts", []):
        norm_p = normalize_posix_path(item["path"])
        expected_by_path[norm_p] = item

    matched: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for idx, prod in enumerate(receipt.get("produced_artifacts", [])):
        norm_p = normalize_posix_path(prod["path"])
        if norm_p not in expected_by_path:
            raise ArtifactContractMismatchError(
                f"produced_artifacts[{idx}] path '{norm_p}' not in expected_artifacts."
            )
        exp = expected_by_path[norm_p]
        if prod["artifact_type"] != exp["artifact_type"]:
            raise ArtifactContractMismatchError(
                f"produced_artifacts[{idx}] path '{norm_p}' type '{prod['artifact_type']}' "
                f"!= expected '{exp['artifact_type']}'."
            )
        matched[norm_p] = (exp, prod)
    return matched


def _apply_operations(
    base_state: dict[str, Any], operations: list[dict[str, Any]]
) -> dict[str, Any]:
    updated = deepcopy(base_state)
    for op_item in operations:
        op = op_item["op"]
        parts = op_item["key_path"].split(".")
        cursor: Any = updated
        for segment in parts[:-1]:
            if segment not in cursor:
                cursor[segment] = {}
            cursor = cursor[segment]
        leaf = parts[-1]
        if op in ("add", "replace"):
            cursor[leaf] = deepcopy(op_item.get("value"))
        elif op == "remove":
            cursor.pop(leaf, None)
    return updated


def stage_and_validate_handoff(
    contract: dict[str, Any],
    schema: dict[str, Any],
    current_state: dict[str, Any],
    workspace_root: Path = Path("."),
) -> StagedCommit:
    receipt = contract.get("handoff_receipt")
    if not isinstance(receipt, dict):
        raise HandoffValidationError("Missing handoff_receipt before staging.")

    matched = validate_produced_artifacts_match_expected(contract, receipt)

    for norm_path, (exp_entry, prod_entry) in sorted(matched.items()):
        disk_file = (workspace_root / Path(norm_path)).resolve()
        if not disk_file.is_file():
            raise ArtifactFileIntegrityError(f"Missing artifact file on disk: '{disk_file}'.")
        actual_sha, actual_size = file_sha256_and_size(disk_file)
        if actual_size != prod_entry["size_bytes"]:
            raise ArtifactFileIntegrityError(
                f"Size mismatch for '{norm_path}': declared {prod_entry['size_bytes']}, actual {actual_size}."
            )
        if actual_sha != prod_entry["sha256"].lower():
            raise ArtifactFileIntegrityError(
                f"SHA-256 mismatch for '{norm_path}': declared {prod_entry['sha256']}, actual {actual_sha}."
            )

        schema_ref = exp_entry.get("schema_ref")
        if schema_ref:
            schema_file = (workspace_root / Path(schema_ref)).resolve()
            if schema_file.is_file():
                art_schema = json.loads(schema_file.read_text(encoding="utf-8"))
                Draft202012Validator.check_schema(art_schema)
                art_data = json.loads(disk_file.read_text(encoding="utf-8"))
                errs = list(
                    Draft202012Validator(art_schema, format_checker=FormatChecker()).iter_errors(
                        art_data
                    )
                )
                if errs:
                    raise ArtifactSchemaValidationError(
                        f"Artifact '{norm_path}' failed schema '{schema_ref}': {errs[0].message}"
                    )

    diff = receipt["state_mutation_diff"]
    base_hash = canonical_sha256(current_state)
    if diff["base_state_hash"] != base_hash:
        raise HandoffValidationError(
            f"base_state_hash mismatch: expected {base_hash}, got {diff['base_state_hash']}."
        )

    updated_state = _apply_operations(current_state, diff["operations"])
    next_hash = canonical_sha256(updated_state)
    if diff["resulting_state_hash"] != next_hash:
        raise HandoffValidationError(
            f"resulting_state_hash mismatch: expected {next_hash}, got {diff['resulting_state_hash']}."
        )

    return StagedCommit(
        updated_state=updated_state,
        previous_state_hash=base_hash,
        new_state_hash=next_hash,
    )
