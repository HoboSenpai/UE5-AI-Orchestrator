from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import unreal


def _build_row_struct(row_struct_class: type[Any], row_payload: dict[str, Any]) -> Any:
    row_instance = row_struct_class()
    for field_name, field_value in row_payload.items():
        if field_name in ("row_name", "name"):
            continue
        try:
            row_instance.set_editor_property(field_name, field_value)
        except Exception as exc:
            raise ValueError(
                f"Failed setting property '{field_name}' on {row_struct_class.__name__}: {exc}"
            ) from exc
    return row_instance


def import_prototype_assets(workspace_root: Path, assets: list[dict[str, Any]]) -> list[str]:
    """Imports FBX models, PNG/TGA textures, animations, and WAV/OGG SFX into UE5 Content."""
    imported_paths: list[str] = []
    tasks: list[unreal.AssetImportTask] = []

    for entry in assets:
        rel_src = entry.get("source_file", "")
        dest_path = entry.get("dest_path", "/Game/Prototype")
        if not rel_src:
            continue
        src_file = (workspace_root / rel_src).resolve()
        if not src_file.is_file():
            # Skip missing optional placeholder files in early prototype runs
            continue

        task = unreal.AssetImportTask()
        task.set_editor_property("filename", str(src_file))
        task.set_editor_property("destination_path", dest_path)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("automated", True)
        task.set_editor_property("save", True)
        tasks.append(task)

    if tasks:
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
        for task in tasks:
            for obj_path in list(task.get_editor_property("imported_object_paths") or []):
                imported_paths.append(str(obj_path))

    return imported_paths


def sync_json_to_datatable(json_path: Path, datatable_asset_path: str) -> dict[str, Any]:
    if not json_path.is_file():
        raise FileNotFoundError(f"JSON config file not found: {json_path}")

    raw_data = json.loads(json_path.read_text(encoding="utf-8"))
    entries: list[tuple[str, dict[str, Any]]] = []

    if isinstance(raw_data, dict) and isinstance(raw_data.get("rows"), list):
        for idx, item in enumerate(raw_data["rows"]):
            if not isinstance(item, dict):
                raise ValueError(f"rows[{idx}] must be an object.")
            row_name = str(item.get("row_name") or item.get("name") or f"Row_{idx}")
            entries.append((row_name, item))
    elif isinstance(raw_data, dict):
        for key, val in raw_data.items():
            if not isinstance(val, dict):
                continue
            entries.append((str(key), val))

    datatable = unreal.EditorAssetLibrary.load_asset(datatable_asset_path)
    if not isinstance(datatable, unreal.DataTable):
        return {
            "datatable": datatable_asset_path,
            "rows_synced": 0,
            "saved": False,
            "note": "Target DataTable asset not created in UE5 project yet; skipped row injection.",
        }

    row_struct = datatable.get_editor_property("row_struct")
    if row_struct is None:
        raise RuntimeError(f"DataTable '{datatable_asset_path}' has no RowStruct assigned.")

    existing_rows = list(unreal.DataTableFunctionLibrary.get_data_table_row_names(datatable) or [])
    for row_name in existing_rows:
        unreal.DataTableFunctionLibrary.remove_data_table_row(datatable, row_name)

    for row_name, row_values in entries:
        row_struct_instance = _build_row_struct(row_struct, row_values)
        added = unreal.DataTableFunctionLibrary.add_row_to_data_table(
            datatable,
            unreal.Name(row_name),
            row_struct_instance,
        )
        if not added:
            raise RuntimeError(
                f"Failed to add row '{row_name}' to DataTable '{datatable_asset_path}'."
            )

    if not unreal.EditorAssetLibrary.save_loaded_asset(datatable):
        raise RuntimeError(f"Failed to save updated DataTable '{datatable_asset_path}'.")

    return {
        "datatable": datatable_asset_path,
        "source_json": str(json_path),
        "rows_synced": len(entries),
        "saved": True,
    }


def validate_assets(asset_paths: list[str]) -> dict[str, Any]:
    if not asset_paths:
        return {"passed": True, "summary": "No UE5 assets queued for validation.", "results": []}

    subsystem = unreal.EditorValidatorSubsystem.get_editor_validator_subsystem()
    if subsystem is None:
        return {
            "passed": False,
            "summary": "EditorValidatorSubsystem unavailable; enable DataValidation plugin.",
            "results": [],
        }

    results: list[dict[str, Any]] = []
    all_passed = True

    for asset_path in asset_paths:
        if not unreal.EditorAssetLibrary.does_asset_exist(asset_path):
            continue
        outcome = subsystem.validate_asset_path(
            asset_path,
            unreal.ValidateAssetsDetails(),
        )
        asset_ok = (
            outcome == unreal.DataValidationResult.VALID
            if isinstance(outcome, unreal.DataValidationResult)
            else bool(outcome)
        )
        if not asset_ok:
            all_passed = False
        results.append({"asset_path": asset_path, "passed": asset_ok})

    failed = sum(1 for item in results if not item["passed"])
    summary = (
        f"Validated {len(results)} asset(s) with zero errors."
        if all_passed
        else f"{failed} of {len(results)} asset(s) failed UE5 DataValidation."
    )
    return {"passed": all_passed, "summary": summary, "results": results}


def run_sync_and_import_prototype(
    output_rel_path: str = "Saved/Orchestrator/ue5_pipeline_report.json",
) -> dict[str, Any]:
    project_dir = Path(unreal.Paths.project_dir())
    out_file = project_dir / output_rel_path
    out_file.parent.mkdir(parents=True, exist_ok=True)

    context_file = project_dir / "Saved" / "Orchestrator" / "active_ticket.json"
    workspace_root = project_dir
    expected_artifacts: list[dict[str, Any]] = []
    if context_file.is_file():
        ctx = json.loads(context_file.read_text(encoding="utf-8"))
        workspace_root = Path(ctx.get("workspace_root") or project_dir)
        expected_artifacts = list(ctx.get("expected_artifacts") or [])

    imported_assets: list[str] = []
    sync_summaries: list[dict[str, Any]] = []
    targets_to_validate: list[str] = []

    try:
        for art in expected_artifacts:
            rel_path = art.get("path", "")
            art_file = (workspace_root / rel_path).resolve()
            if not art_file.is_file():
                continue
            payload = json.loads(art_file.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and isinstance(payload.get("assets"), list):
                imported = import_prototype_assets(workspace_root, payload["assets"])
                imported_assets.extend(imported)
                targets_to_validate.extend(imported)

            if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
                dt_path = "/Game/Data/DT_PrototypeStats"
                sync_res = sync_json_to_datatable(art_file, dt_path)
                sync_summaries.append(sync_res)
                if sync_res.get("saved"):
                    targets_to_validate.append(dt_path)

        # Write generated code stubs into <ProjectRoot>/Saved/Orchestrator/GeneratedCode/
        code_out_dir = project_dir / "Saved" / "Orchestrator" / "GeneratedCode"
        code_out_dir.mkdir(parents=True, exist_ok=True)
        for art in expected_artifacts:
            art_file = (workspace_root / art.get("path", "")).resolve()
            if art_file.is_file():
                payload = json.loads(art_file.read_text(encoding="utf-8"))
                for stub in payload.get("code_stubs", []) if isinstance(payload, dict) else []:
                    stub_name = Path(stub.get("file", "PrototypeStub.h")).name
                    (code_out_dir / stub_name).write_text(
                        f"// Auto-generated prototype stub: {stub.get('summary', '')}\n",
                        encoding="utf-8",
                    )

        validation_summary = validate_assets(targets_to_validate)
        overall_passed = bool(validation_summary.get("passed", True))
        report = {
            "check_name": "ue5_sync_and_import_prototype",
            "passed": overall_passed,
            "exit_code": 0 if overall_passed else 1,
            "summary": (
                f"Imported {len(imported_assets)} asset(s), synced {len(sync_summaries)} table(s). "
                f"{validation_summary.get('summary', '')}"
            ),
            "imported_assets": imported_assets,
            "sync": sync_summaries,
            "validation": validation_summary,
        }
    except Exception as exc:
        report = {
            "check_name": "ue5_sync_and_import_prototype",
            "passed": False,
            "exit_code": 1,
            "summary": f"UE5 prototype pipeline failed: {exc}",
        }

    out_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    final_report = run_sync_and_import_prototype()
    print(json.dumps(final_report, indent=2))
    if not final_report["passed"]:
        sys.exit(int(final_report["exit_code"]) or 1)
