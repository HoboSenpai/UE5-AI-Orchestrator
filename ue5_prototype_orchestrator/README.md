# UE5 AI Prototype Orchestrator

A desktop GUI application and Unreal Engine 5 integration pipeline built to **shorten the time and lower the cost of creating a playable video game prototype**—not to generate a finished, shippable game on its own.

## What It Does

1. **Upload a GDD (`.md`, `.txt`, or `.json`):** Load your Game Design Document directly inside the desktop GUI.
2. **Local Orchestrator AI Decomposition:** A local lead model (via Ollama, KoboldCpp, LM Studio, or any OpenAI-compatible local `/v1` server—with an offline built-in fallback) reads your GDD and delegates structured task tickets across specialized roles:
   - `architect` — core systems & DataTable schemas
   - `systems_coder` — gameplay C++ / Blueprint specs & configs
   - `economy_balancer` — progression, combat, and loot tables
   - `encounter_designer` — enemy waves, AI behavior specs, & level triggers
   - `asset_integrator` — 3D meshes, textures, animations, & SFX import manifests
   - `qa_verifier` — automated acceptance checks
3. **Per-Role AI Model Routing (Local or API Key):** Assign each specialized role to either a **local model** (`http://localhost:11434/v1`, `http://localhost:5001/v1`, etc.) or a **cloud API endpoint + API key**, or test the entire workflow immediately using the built-in offline simulator.
4. **Unreal Engine 5 Asset & DataTable Hook:** Syncs generated DataTables and imports prototype assets (**3D models/FBX, textures/PNG, animations, audio/SFX, code specs, and AI config tables**) into Unreal Engine 5, then runs `EditorValidatorSubsystem` headlessly via `UnrealEditor-Cmd.exe` before committing shared state.

---

## One-Click Launch (No Coding Required)

### Windows
Double-click **`Launch_Prototype_Studio.bat`**.
- On first launch, it creates a local `.venv`, installs dependencies, and opens the GUI.
- If a developer has run **`Build_Windows_EXE.bat`**, double-clicking **`UE5_Prototype_Orchestrator.exe`** launches immediately without Python installed.

### macOS
Double-click **`Launch_Prototype_Studio.command`**.

---

## Setting Up Unreal Engine 5 (For Developer Handoff)

1. Open the desktop GUI, browse to your **`.uproject`** file, and click **Install UE5 Scripts to Project** (copies `init_unreal.py` and `sync_and_import_prototype.py` into `<ProjectRoot>/Content/Python/`).
2. In Unreal Editor (**Edit -> Plugins**), enable:
   - **Python Editor Script Plugin**
   - **Editor Scripting Utilities**
   - **Data Validation**
3. Restart Unreal Editor.

---

## Project Scope & Philosophy: Rapid Prototyping, Not a "One-Click Full Game"

This tool is **not** intended to create a full, shippable video game by itself. Its goal is to **dramatically cut the time and cost required to build a playable, testable game prototype**:

* **Automates Repetitive Prototype Setup:** Turns GDD sections into structured DataTables, asset import manifests, AI behavior parameters, and starter code specs in minutes instead of days of manual setup.
* **Catches Broken Assets Early:** Locks shared state keys and verifies every task through schema checks and Unreal Engine 5's `EditorValidatorSubsystem` before committing changes.
* **Clean Engineering Handoff:** Produces deterministic JSON contracts, SHA-256 receipts, and validated UE5 assets so human developers and artists can focus on gameplay feel, custom mechanics, and polish.
