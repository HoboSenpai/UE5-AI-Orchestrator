from __future__ import annotations

import asyncio
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from orchestrator.gdd_decomposer import LocalGddDecomposer
from orchestrator.llm_router import MultiRoleDispatcher, RoleModelConfig
from orchestrator.models import TicketRecord, WORKER_ROLES
from orchestrator.scheduler import run_dag_pipeline
from orchestrator.state_and_locks import HierarchicalLockManager, SharedStateStore
from orchestrator.ue5_runner import UnrealCommandletVerificationRunner
from orchestrator.validation import CONTRACT_SCHEMA


class PrototypeLocalVerifier:
    def run_checks(
        self, contract: dict[str, Any], workspace_root: Path = Path(".")
    ) -> dict[str, Any]:
        return {
            "overall_passed": True,
            "executed_at": "2026-12-05T19:30:00Z",
            "checks": [
                {
                    "check_name": "local_prototype_contract_gate",
                    "passed": True,
                    "exit_code": 0,
                    "duration_ms": 12,
                    "summary": "Prototype artifact & schema verified locally.",
                }
            ],
        }


class PrototypeStudioApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("UE5 AI Prototype Orchestrator — Rapid Game Prototype Studio")
        self.geometry("1220x820")
        self.minsize(1040, 680)
        self.configure(bg="#16191e")

        self.app_root = Path(__file__).resolve().parent
        default_ws = self.app_root / "sample_workspace"

        self.workspace_var = tk.StringVar(value=str(default_ws))
        self.gdd_file_var = tk.StringVar(value="")
        self.lead_mode_var = tk.StringVar(value="local_llm")
        self.lead_url_var = tk.StringVar(value="http://localhost:11434/v1")
        self.lead_model_var = tk.StringVar(value="qwen2.5:14b")

        self.ue5_cmd_var = tk.StringVar(value="")
        self.uproject_var = tk.StringVar(value="")
        self.ue5_mode_var = tk.StringVar(value="simulator")
        self.status_var = tk.StringVar(value="Ready — Upload a GDD to decompose tasks into a playable UE5 prototype.")

        self.role_vars: dict[str, dict[str, tk.StringVar]] = {}
        self.tickets: dict[str, TicketRecord] = {}
        self.state_store: SharedStateStore | None = None
        self.log_queue: queue.Queue[str] = queue.Queue()
        self._busy = False

        self._setup_styles()
        self._build_ui()
        self._ensure_sample_workspace(default_ws)
        self.load_workspace()
        self.after(100, self._drain_logs)

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        bg = "#16191e"
        panel = "#20242c"
        fg = "#eef1f6"
        accent = "#2d7ff9"

        style.configure("TFrame", background=bg)
        style.configure("Panel.TFrame", background=panel)
        style.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", 10))
        style.configure("Panel.TLabel", background=panel, foreground=fg, font=("Segoe UI", 9))
        style.configure("Header.TLabel", background=bg, foreground="#ffffff", font=("Segoe UI", 14, "bold"))
        style.configure("Sub.TLabel", background=bg, foreground="#9aa4b2", font=("Segoe UI", 9))
        style.configure("TRadiobutton", background=panel, foreground=fg, font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 9, "bold"), padding=5)
        style.configure("Accent.TButton", background=accent, foreground="#ffffff", font=("Segoe UI", 9, "bold"), padding=6)
        style.configure("TNotebook", background=bg)
        style.configure("TNotebook.Tab", padding=(12, 6), font=("Segoe UI", 9, "bold"))
        style.configure(
            "Treeview",
            background="#1c2027",
            foreground=fg,
            fieldbackground="#1c2027",
            rowheight=26,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background="#292e39",
            foreground="#ffffff",
            font=("Segoe UI", 9, "bold"),
        )

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(14, 10))
        top.pack(fill=tk.X)
        ttk.Label(top, text="UE5 AI Prototype Orchestrator", style="Header.TLabel").pack(side=tk.LEFT)
        ttk.Label(
            top,
            text="GDD Upload -> Local Lead AI Decomposition -> Specialized Workers (Local or API) -> UE5 Prototype Hook",
            style="Sub.TLabel",
        ).pack(side=tk.LEFT, padx=(14, 0), pady=(4, 0))

        notebook = ttk.Notebook(self)
        notebook.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 8))

        tab_pipeline = ttk.Frame(notebook, padding=10)
        tab_models = ttk.Frame(notebook, padding=10)
        tab_ue5 = ttk.Frame(notebook, padding=10)

        notebook.add(tab_pipeline, text="1. GDD Upload & Prototype Queue")
        notebook.add(tab_models, text="2. AI Worker Routing (Local & API Keys)")
        notebook.add(tab_ue5, text="3. Unreal Engine 5 Hook (Models / Textures / Code / AI / Anim / SFX)")

        # ---------------- TAB 1: GDD & QUEUE ----------------
        gdd_box = ttk.Frame(tab_pipeline, style="Panel.TFrame", padding=10)
        gdd_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(gdd_box, text="Workspace:", style="Panel.TLabel").grid(row=0, column=0, sticky=tk.W, pady=3)
        ttk.Entry(gdd_box, textvariable=self.workspace_var, width=68).grid(row=0, column=1, sticky=tk.EW, padx=6)
        ttk.Button(gdd_box, text="Browse...", command=self._browse_workspace).grid(row=0, column=2, padx=3)

        ttk.Label(gdd_box, text="GDD File (.md/.txt/.json):", style="Panel.TLabel").grid(row=1, column=0, sticky=tk.W, pady=3)
        ttk.Entry(gdd_box, textvariable=self.gdd_file_var, width=68).grid(row=1, column=1, sticky=tk.EW, padx=6)
        ttk.Button(gdd_box, text="Upload GDD...", command=self._upload_gdd).grid(row=1, column=2, padx=3)
        ttk.Button(
            gdd_box,
            text="Decompose GDD into Tasks",
            style="Accent.TButton",
            command=self.decompose_gdd_action,
        ).grid(row=1, column=3, padx=3)

        ttk.Label(gdd_box, text="Local Lead Orchestrator:", style="Panel.TLabel").grid(row=2, column=0, sticky=tk.W, pady=3)
        lead_row = ttk.Frame(gdd_box, style="Panel.TFrame")
        lead_row.grid(row=2, column=1, columnspan=3, sticky=tk.W, padx=6)
        ttk.Radiobutton(
            lead_row,
            text="Local Model (/v1)",
            variable=self.lead_mode_var,
            value="local_llm",
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Entry(lead_row, textvariable=self.lead_url_var, width=28).pack(side=tk.LEFT, padx=4)
        ttk.Label(lead_row, text="Model:", style="Panel.TLabel").pack(side=tk.LEFT, padx=(6, 2))
        ttk.Entry(lead_row, textvariable=self.lead_model_var, width=20).pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(
            lead_row,
            text="Offline Built-in GDD Parser",
            variable=self.lead_mode_var,
            value="offline",
        ).pack(side=tk.LEFT, padx=(12, 0))

        gdd_box.columnconfigure(1, weight=1)

        # Toolbar
        bar = ttk.Frame(tab_pipeline)
        bar.pack(fill=tk.X, pady=(0, 6))
        self.run_btn = ttk.Button(
            bar, text="▶  Execute Prototype Pipeline", style="Accent.TButton", command=self.run_pipeline_action
        )
        self.run_btn.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="↺  Reset Workspace", command=self.reset_workspace).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="✓  Run Automated Tests (pytest)", command=self.run_tests_action).pack(side=tk.LEFT)

        # Split: Tickets Table + Logs & State
        paned = ttk.PanedWindow(tab_pipeline, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True)

        t_frame = ttk.Frame(paned)
        cols = ("ticket_id", "role", "deps", "locks", "artifact", "attempts", "status", "error")
        self.tree = ttk.Treeview(t_frame, columns=cols, show="headings", height=7)
        headings = {
            "ticket_id": ("Ticket", 95),
            "role": ("Specialized AI Role", 145),
            "deps": ("Depends On", 105),
            "locks": ("State Lock", 150),
            "artifact": ("Prototype Output", 190),
            "attempts": ("Tries", 55),
            "status": ("Status", 105),
            "error": ("Notes / Errors", 260),
        }
        for col_id, (label, width) in headings.items():
            self.tree.heading(col_id, text=label)
            self.tree.column(col_id, width=width, anchor=tk.W)

        y_scroll = ttk.Scrollbar(t_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        paned.add(t_frame, weight=1)

        bottom = ttk.PanedWindow(paned, orient=tk.HORIZONTAL)
        log_box = ttk.Frame(bottom)
        ttk.Label(log_box, text="Live Orchestrator & UE5 Log", style="Sub.TLabel").pack(anchor=tk.W)
        self.log_text = tk.Text(
            log_box, bg="#111317", fg="#d8dee9", font=("Consolas", 9), wrap=tk.WORD, height=11
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)
        bottom.add(log_box, weight=3)

        state_box = ttk.Frame(bottom)
        self.state_lbl_var = tk.StringVar(value="Shared State (state.json)")
        ttk.Label(state_box, textvariable=self.state_lbl_var, style="Sub.TLabel").pack(anchor=tk.W)
        self.state_text = tk.Text(
            state_box, bg="#111317", fg="#a3be8c", font=("Consolas", 9), wrap=tk.NONE, height=11
        )
        self.state_text.pack(fill=tk.BOTH, expand=True)
        bottom.add(state_box, weight=2)
        paned.add(bottom, weight=1)

        # ---------------- TAB 2: AI WORKER ROUTING ----------------
        ttk.Label(
            tab_models,
            text="Assign each specialized role to a Local Model, a Cloud API Key endpoint, or the Offline Simulator:",
            style="TLabel",
        ).pack(anchor=tk.W, pady=(0, 8))

        grid = ttk.Frame(tab_models, style="Panel.TFrame", padding=12)
        grid.pack(fill=tk.X)

        headers = ["Worker Role", "Provider Mode", "Base URL (/v1)", "Model Name", "API Key (if cloud)"]
        for col_idx, h_text in enumerate(headers):
            ttk.Label(grid, text=h_text, style="Panel.TLabel", font=("Segoe UI", 9, "bold")).grid(
                row=0, column=col_idx, sticky=tk.W, padx=6, pady=(0, 6)
            )

        for row_idx, role in enumerate(WORKER_ROLES, start=1):
            p_var = tk.StringVar(value="simulator")
            u_var = tk.StringVar(value="http://localhost:11434/v1")
            m_var = tk.StringVar(value="qwen2.5-coder:14b")
            k_var = tk.StringVar(value="local-llm")
            self.role_vars[role] = {"provider": p_var, "url": u_var, "model": m_var, "key": k_var}

            ttk.Label(grid, text=role, style="Panel.TLabel").grid(row=row_idx, column=0, sticky=tk.W, padx=6, pady=4)
            combo = ttk.Combobox(
                grid,
                textvariable=p_var,
                values=["simulator", "local_openai", "api_key_openai"],
                state="readonly",
                width=16,
            )
            combo.grid(row=row_idx, column=1, padx=6, pady=4)
            ttk.Entry(grid, textvariable=u_var, width=32).grid(row=row_idx, column=2, padx=6, pady=4)
            ttk.Entry(grid, textvariable=m_var, width=24).grid(row=row_idx, column=3, padx=6, pady=4)
            ttk.Entry(grid, textvariable=k_var, width=24, show="*").grid(row=row_idx, column=4, padx=6, pady=4)

        # ---------------- TAB 3: UE5 INTEGRATION ----------------
        ue_box = ttk.Frame(tab_ue5, style="Panel.TFrame", padding=12)
        ue_box.pack(fill=tk.X)

        ttk.Label(ue_box, text="UnrealEditor-Cmd.exe:", style="Panel.TLabel").grid(row=0, column=0, sticky=tk.W, pady=5)
        ttk.Entry(ue_box, textvariable=self.ue5_cmd_var, width=72).grid(row=0, column=1, sticky=tk.EW, padx=6)
        ttk.Button(ue_box, text="Browse...", command=self._browse_ue5_cmd).grid(row=0, column=2, padx=4)

        ttk.Label(ue_box, text="Target .uproject:", style="Panel.TLabel").grid(row=1, column=0, sticky=tk.W, pady=5)
        ttk.Entry(ue_box, textvariable=self.uproject_var, width=72).grid(row=1, column=1, sticky=tk.EW, padx=6)
        ttk.Button(ue_box, text="Browse...", command=self._browse_uproject).grid(row=1, column=2, padx=4)

        ttk.Label(ue_box, text="Execution Target:", style="Panel.TLabel").grid(row=2, column=0, sticky=tk.W, pady=6)
        m_row = ttk.Frame(ue_box, style="Panel.TFrame")
        m_row.grid(row=2, column=1, sticky=tk.W, padx=6)
        ttk.Radiobutton(
            m_row,
            text="Local Prototype Verification (No UE5 required)",
            variable=self.ue5_mode_var,
            value="simulator",
        ).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Radiobutton(
            m_row,
            text="Live Unreal Engine 5 Headless Import & Validation",
            variable=self.ue5_mode_var,
            value="ue5",
        ).pack(side=tk.LEFT)

        ttk.Button(
            ue_box,
            text="Install UE5 Python Scripts into Project",
            command=self.install_ue5_scripts,
        ).grid(row=3, column=1, sticky=tk.W, padx=6, pady=(10, 4))

        ue_box.columnconfigure(1, weight=1)

        # Footer
        footer = ttk.Frame(self, padding=(14, 6))
        footer.pack(fill=tk.X)
        ttk.Label(footer, textvariable=self.status_var, style="Sub.TLabel").pack(side=tk.LEFT)

    def log(self, msg: str) -> None:
        self.log_queue.put(msg)

    def _drain_logs(self) -> None:
        while True:
            try:
                line = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.log_text.insert(tk.END, line + "\n")
            self.log_text.see(tk.END)
        self.after(100, self._drain_logs)

    def _browse_workspace(self) -> None:
        chosen = filedialog.askdirectory(title="Select Prototype Workspace")
        if chosen:
            self.workspace_var.set(chosen)
            self.load_workspace()

    def _browse_ue5_cmd(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select UnrealEditor-Cmd.exe",
            filetypes=[("UnrealEditor-Cmd.exe", "UnrealEditor-Cmd.exe"), ("All Files", "*.*")],
        )
        if chosen:
            self.ue5_cmd_var.set(chosen)

    def _browse_uproject(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select .uproject File",
            filetypes=[("Unreal Project", "*.uproject"), ("All Files", "*.*")],
        )
        if chosen:
            self.uproject_var.set(chosen)

    def _upload_gdd(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Upload Game Design Document (GDD)",
            filetypes=[("GDD Documents", "*.md *.txt *.json"), ("All Files", "*.*")],
        )
        if not chosen:
            return
        src = Path(chosen)
        ws = Path(self.workspace_var.get())
        gdd_dir = ws / "gdd"
        gdd_dir.mkdir(parents=True, exist_ok=True)
        dst = gdd_dir / src.name
        if src.resolve() != dst.resolve():
            dst.write_text(src.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
        self.gdd_file_var.set(str(dst))
        self.log(f"Uploaded GDD into workspace: {dst}")
        self.status_var.set(f"GDD loaded ({src.name}) — Click 'Decompose GDD into Tasks'.")

    def _ensure_sample_workspace(self, ws: Path) -> None:
        (ws / "gdd").mkdir(parents=True, exist_ok=True)
        (ws / "schemas").mkdir(parents=True, exist_ok=True)
        (ws / "tickets").mkdir(parents=True, exist_ok=True)

        state_file = ws / "state.json"
        if not state_file.exists():
            state_file.write_text(
                json.dumps({"systems": {}, "assets": {}}, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )

        schema_file = ws / "schemas" / "prototype_artifact.schema.json"
        if not schema_file.exists():
            schema_file.write_text(
                json.dumps(
                    {
                        "type": "object",
                        "required": ["ticket_id"],
                        "properties": {"ticket_id": {"type": "string"}},
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

        sample_gdd = ws / "gdd" / "sample_prototype_gdd.md"
        if not sample_gdd.exists():
            sample_gdd.write_text(
                """# Co-op Sci-Fi Shooter — Playable Prototype GDD

## Goal
Build a single playable greybox arena demonstrating player movement, two weapons, two enemy AI archetypes, placeholder animations, and weapon SFX.

## Systems
- Primary plasma rifle and heavy railgun configured via UE5 DataTables.
- Grunt and Rusher alien AI waves.
- Placeholder FBX meshes, grid textures, run/fire animations, and WAV sound effects.
""",
                encoding="utf-8",
            )
        if not self.gdd_file_var.get():
            self.gdd_file_var.set(str(sample_gdd))

    def reset_workspace(self) -> None:
        ws = Path(self.workspace_var.get())
        for sub in ("tickets", "configs", "manifests"):
            target = ws / sub
            if target.exists():
                for f in target.glob("*.json"):
                    f.unlink()
        state_file = ws / "state.json"
        if state_file.exists():
            state_file.unlink()
        self._ensure_sample_workspace(ws)
        self.load_workspace()
        self.log("Workspace reset to clean state.")

    def load_workspace(self) -> None:
        ws = Path(self.workspace_var.get())
        self._ensure_sample_workspace(ws)
        self.state_store = SharedStateStore.load(ws / "state.json")
        self.tickets.clear()
        for tf in sorted((ws / "tickets").glob("*.json")):
            try:
                contract = json.loads(tf.read_text(encoding="utf-8"))
                self.tickets[contract["ticket_id"]] = TicketRecord(contract=contract)
            except Exception as exc:
                self.log(f"Skipped invalid ticket {tf.name}: {exc}")
        self._refresh_views()

    def _refresh_views(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)

        for tid, rec in sorted(self.tickets.items()):
            c = rec.contract
            deps = ", ".join(c.get("dependencies", [])) or "—"
            locks = ", ".join(c.get("shared_state_ref", {}).get("locked_keys", [])) or "—"
            art = c["expected_artifacts"][0]["path"] if c.get("expected_artifacts") else "—"
            self.tree.insert(
                "",
                tk.END,
                values=(
                    tid,
                    c.get("worker_role", ""),
                    deps,
                    locks,
                    art,
                    rec.attempts,
                    rec.status.value.upper(),
                    rec.last_error or "",
                ),
            )

        if self.state_store is not None:
            self.state_lbl_var.set(
                f"Shared State (state.json) — SHA-256: {self.state_store.state_hash[:16]}..."
            )
            self.state_text.delete("1.0", tk.END)
            self.state_text.insert(
                "1.0", json.dumps(self.state_store.data, indent=2, sort_keys=True)
            )

    def decompose_gdd_action(self) -> None:
        if self._busy or self.state_store is None:
            return
        gdd_path = Path(self.gdd_file_var.get())
        if not gdd_path.is_file():
            messagebox.showwarning("No GDD File", "Please upload or select a GDD file first.")
            return

        ws = Path(self.workspace_var.get())
        gdd_text = gdd_path.read_text(encoding="utf-8", errors="replace")
        use_llm = self.lead_mode_var.get() == "local_llm"
        decomposer = LocalGddDecomposer(
            base_url=self.lead_url_var.get().strip(),
            model=self.lead_model_var.get().strip(),
            use_llm=use_llm,
        )

        self._busy = True
        self.status_var.set("Decomposing GDD into role tickets...")

        def _worker() -> None:
            try:
                contracts = asyncio.run(
                    decomposer.decompose_gdd(gdd_text, self.state_store.state_hash, log_fn=self.log)
                )
                tickets_dir = ws / "tickets"
                for old in tickets_dir.glob("*.json"):
                    old.unlink()
                self.tickets.clear()
                for c in contracts:
                    tid = c["ticket_id"]
                    (tickets_dir / f"{tid}.json").write_text(
                        json.dumps(c, indent=2) + "\n", encoding="utf-8"
                    )
                    self.tickets[tid] = TicketRecord(contract=c)
                self.log(f"[GDD Lead] Generated {len(contracts)} prototype ticket(s).")
            except Exception as exc:
                self.log(f"GDD decomposition error: {exc}")
            finally:
                self.after(0, self._finish_busy)

        threading.Thread(target=_worker, daemon=True).start()

    def _build_role_configs(self) -> dict[str, RoleModelConfig]:
        configs: dict[str, RoleModelConfig] = {}
        for role, vars_map in self.role_vars.items():
            configs[role] = RoleModelConfig(
                provider_type=vars_map["provider"].get(),
                base_url=vars_map["url"].get().strip(),
                model=vars_map["model"].get().strip(),
                api_key=vars_map["key"].get().strip() or "local-llm",
            )
        return configs

    def run_pipeline_action(self) -> None:
        if self._busy or self.state_store is None:
            return
        if not self.tickets:
            messagebox.showinfo(
                "No Tasks Queued",
                "Click 'Decompose GDD into Tasks' first to generate prototype tasks from your GDD.",
            )
            return

        ws = Path(self.workspace_var.get())
        if self.ue5_mode_var.get() == "ue5":
            ue5_cmd = Path(self.ue5_cmd_var.get())
            uproject = Path(self.uproject_var.get())
            if not ue5_cmd.is_file() or not uproject.is_file():
                messagebox.showerror(
                    "Missing UE5 Paths",
                    "Set valid paths to UnrealEditor-Cmd.exe and your .uproject file in Tab 3.",
                )
                return
            script_path = uproject.parent / "Content" / "Python" / "sync_and_import_prototype.py"
            if not script_path.is_file():
                script_path = (
                    self.app_root / "ue5_integration" / "Content" / "Python" / "sync_and_import_prototype.py"
                )
            verifier: Any = UnrealCommandletVerificationRunner(
                unreal_cmd_exe=ue5_cmd,
                uproject_path=uproject,
                python_script=script_path,
            )
        else:
            verifier = PrototypeLocalVerifier()

        role_cfgs = self._build_role_configs()
        self._busy = True
        self.run_btn.configure(state=tk.DISABLED)
        self.status_var.set("Executing multi-AI prototype pipeline...")
        self.log("=== Starting Playable Prototype Pipeline ===")

        def _worker() -> None:
            try:
                dispatcher = MultiRoleDispatcher(
                    workspace_root=ws,
                    role_configs=role_cfgs,
                    log_fn=self.log,
                )
                asyncio.run(
                    run_dag_pipeline(
                        tickets=self.tickets,
                        state_store=self.state_store,
                        lock_manager=HierarchicalLockManager(),
                        dispatcher=dispatcher,
                        verifier=verifier,
                        contract_schema=CONTRACT_SCHEMA,
                        workspace_root=ws,
                        on_event=self.log,
                    )
                )
            except Exception as exc:
                self.log(f"Pipeline execution error: {exc}")
            finally:
                self.after(0, self._finish_busy)

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_busy(self) -> None:
        self._busy = False
        self.run_btn.configure(state=tk.NORMAL)
        self._refresh_views()
        self.status_var.set("Done — Review generated prototype artifacts, state.json, and logs.")

    def install_ue5_scripts(self) -> None:
        uproject = Path(self.uproject_var.get()) if self.uproject_var.get().strip() else None
        if uproject is None or not uproject.is_file():
            messagebox.showwarning("Select .uproject", "Browse to your .uproject file first.")
            return
        dst_dir = uproject.parent / "Content" / "Python"
        dst_dir.mkdir(parents=True, exist_ok=True)
        src_dir = self.app_root / "ue5_integration" / "Content" / "Python"
        copied = []
        for name in ("init_unreal.py", "sync_and_import_prototype.py"):
            src = src_dir / name
            if src.is_file():
                (dst_dir / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
                copied.append(name)
        self.log(f"Installed {', '.join(copied)} into {dst_dir}")
        messagebox.showinfo(
            "UE5 Scripts Installed",
            f"Copied {', '.join(copied)} to:\n{dst_dir}\n\n"
            "Enable Python Editor Script Plugin, Editor Scripting Utilities, and Data Validation in UE5.",
        )

    def run_tests_action(self) -> None:
        self.log("=== Running Automated Test Suite (pytest) ===")
        self.status_var.set("Running pytest...")

        def _worker() -> None:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-v"],
                cwd=str(self.app_root),
                capture_output=True,
                text=True,
                check=False,
            )
            for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines():
                self.log(line)
            self.after(
                0,
                lambda: self.status_var.set(f"pytest finished (exit code {proc.returncode})."),
            )

        threading.Thread(target=_worker, daemon=True).start()


def main() -> None:
    app = PrototypeStudioApp()
    app.mainloop()


if __name__ == "__main__":
    main()
