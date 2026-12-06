[ue5_ai_prototype_orchestrator_readme.md](https://github.com/user-attachments/files/35926423/ue5_ai_prototype_orchestrator_readme.md)
# UE5 AI Prototype Orchestrator

A desktop GUI application and Unreal Engine 5 integration pipeline built to **shorten the time and lower the cost of creating a playable video game prototype**—not to generate a finished, shippable game on its own.

---

## 1. Quick Start: Launching the Desktop App

### Windows
1. Extract **`UE5_AI_Prototype_Orchestrator_v3.zip`** to any folder on your PC.
2. Double-click **`Launch_Prototype_Studio.bat`**.
   * On the first launch, it automatically sets up a local Python virtual environment (`.venv`), installs required packages (`jsonschema`, `pytest`, `pytest-asyncio`), and opens the **UE5 AI Prototype Orchestrator** window.
   * *(Optional)* If a developer double-clicks **`Build_Windows_EXE.bat`**, it compiles a standalone **`UE5_Prototype_Orchestrator.exe`** that can run on Windows without Python installed.

---

## 2. How to Use the Desktop Application

The app is organized into three tabs:

### Tab 1: GDD Upload & Prototype Queue
1. **Workspace Folder:** Defaults to `sample_workspace` (created automatically with a sample GDD, `state.json`, and schemas). You can click **Browse...** to select any other project workspace.
2. **Upload Your GDD:** Click **`Upload GDD...`** and select your Game Design Document (`.md`, `.txt`, or `.json`). The file is copied into your workspace's `gdd/` folder.
3. **Choose Your Local Lead Orchestrator:**
   * **Local Model (`/v1`):** Point the URL and model name at a local model server (such as Ollama at `http://localhost:11434/v1` or KoboldCpp at `http://localhost:5001/v1`).
   * **Offline Built-in GDD Parser:** Use this if no local LLM is running—it deterministically splits your GDD into a 4-ticket dependency graph (`architect` → `systems_coder` → `encounter_designer` + `asset_integrator`).
4. **Decompose GDD into Tasks:** Click **`Decompose GDD into Tasks`** to generate JSON task contracts in `tickets/`.
5. **Execute Prototype Pipeline:** Click **`▶ Execute Prototype Pipeline`** to run the dependency graph, acquire dot-path state locks, verify outputs, and commit updates to `state.json`.
   * Use **`↺ Reset Workspace`** to clear generated tickets/configs and start fresh.
   * Use **`✓ Run Automated Tests (pytest)`** to run the built-in unit and integration test suite right inside the GUI.

### Tab 2: AI Worker Routing (Local & API Keys)
Each specialized worker role can be routed independently:
* **`architect`** — Core systems and `UDataTable` schemas
* **`systems_coder`** — Gameplay movement, weapons, and C++/Blueprint starter specs
* **`economy_balancer`** — Progression, combat, and loot tables
* **`encounter_designer`** — Enemy AI behaviors, aggro ranges, and encounter waves
* **`asset_integrator`** — 3D meshes (`.fbx`), textures (`.png`/`.tga`), animations, and SFX (`.wav`/`.ogg`) import manifests
* **`qa_verifier`** — Automated acceptance validation

For each role, choose one of three modes:
* **`simulator`** *(Default)* — Runs the built-in offline prototype generator so anyone can test the full loop with zero setup.
* **`local_openai`** — Sends tasks to a local OpenAI-compatible `/v1` server (Ollama, LM Studio, KoboldCpp, etc.).
* **`api_key_openai`** — Sends tasks to a cloud OpenAI-compatible endpoint using your API key.

### Tab 3: Unreal Engine 5 Hook
Connects the pipeline to an actual Unreal Engine 5 project so generated assets and tables are imported and checked headlessly:
1. Browse to **`UnrealEditor-Cmd.exe`** (typically `<UE5_Install>/Engine/Binaries/Win64/UnrealEditor-Cmd.exe`).
2. Browse to your target **`.uproject`** file.
3. Click **`Install UE5 Python Scripts into Project`** to copy `init_unreal.py` and `sync_and_import_prototype.py` into `<ProjectRoot>/Content/Python/`.
4. Switch **Execution Target** from *Local Prototype Verification* to **`Live Unreal Engine 5 Headless Import & Validation`** before running the pipeline.

---

## 3. Important Setup Notes & Caveats

* **Required UE5 Plugins:** Inside Unreal Editor (**Edit → Plugins**), you must enable **Python Editor Script Plugin**, **Editor Scripting Utilities**, and **Data Validation**, then restart the editor before running Live UE5 mode.
* **What the UE5 Hook Automates:** During headless runs, `sync_and_import_prototype.py` imports placeholder `.fbx` models, `.png`/`.tga` textures, animations, and `.wav`/`.ogg` audio into `/Game/Prototype/...`, injects generated rows into `UDataTable` assets, writes C++ header stubs into `Saved/Orchestrator/GeneratedCode/`, and validates assets via `EditorValidatorSubsystem`.
* **API Keys Are Not Saved to Disk:** API keys entered in Tab 2 stay in memory for your active session so they are never accidentally committed to GitHub.
* **Keep Your Repo Private When Sharing API Workflows or Proprietary GDDs:** If uploading to GitHub for a collaborator, set the repository visibility to **Private** (or add an **MIT License** if making it public).

---

## 4. Project Scope & Philosophy: Rapid Prototyping, Not a "One-Click Full Game"

This tool is **not** intended to create a finished, shippable video game on its own. Its purpose is to **dramatically shorten the time and lower the cost of building a playable, testable game prototype**:

* **Automates Repetitive Prototype Setup:** Turns GDD sections into structured `UDataTable` configs, asset import manifests, enemy AI parameters, and starter code specs in minutes instead of days of manual setup.
* **Prevents Broken Assets Early:** Uses hierarchical dot-path locks, SHA-256 file integrity checks, and Unreal Engine 5's `EditorValidatorSubsystem` to catch bad data and retry automatically before committing state.
* **Clean Developer Handoff:** Delivers schema-verified contracts, cryptographic receipts, and engine-validated prototype assets so human developers and artists can focus on gameplay feel, custom C++/Blueprint mechanics, and polish.

---

## 5. Folder Structure

```text
├── Launch_Prototype_Studio.bat       # One-click Windows launcher (.venv + GUI)
├── Build_Windows_EXE.bat             # Compiles standalone UE5_Prototype_Orchestrator.exe
├── gui_app.py                        # Desktop GUI application (Tkinter)
├── requirements.txt                  # Python dependencies
├── orchestrator/                     # GDD decomposer, multi-AI router, DAG scheduler & UE5 runner
├── ue5_integration/Content/Python/   # UE5 startup validator & headless asset/table importer
└── tests/                            # Automated pytest & pytest-asyncio test suite
```

Note from "creator". I'm sorry but I'm not a programmer or software developer. I just had an idea and got Gemini to bring it to life. 
I'm just a baker and i hope someone finds this useful. 
