"""Full standalone tabbed desktop GUI for Xbox KBM Bridge."""

from __future__ import annotations

import os
import subprocess
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

from controller_bridge import (
    ALL_CONTROL_TARGETS,
    IS_WINDOWS,
    MouseLookProcessor,
    XboxKbmBridge,
    format_binding_display,
    get_bindings_for_target,
)

# Modern Xbox-inspired dark palette
BG = "#0f1217"
PANEL = "#171b24"
CARD = "#1d2230"
BORDER = "#2a3142"
TEXT = "#f4f6fa"
MUTED = "#909ab0"
GREEN = "#10b981"
GREEN_DARK = "#0b8a60"
AMBER = "#f59e0b"
BLUE = "#3b82f6"
RED = "#ef4444"
PILL_BG = "#252c3d"


MOUSE_PRESETS: dict[str, dict[str, float]] = {
    "Precision Aim": {
        "sensitivity": 0.012,
        "smoothing": 0.45,
        "curve_exponent": 1.65,
        "deadzone": 0.07,
        "decay_rate": 0.14,
    },
    "Balanced (GTA)": {
        "sensitivity": 0.018,
        "smoothing": 0.35,
        "curve_exponent": 1.35,
        "deadzone": 0.08,
        "decay_rate": 0.18,
    },
    "Snappy / Fast": {
        "sensitivity": 0.030,
        "smoothing": 0.18,
        "curve_exponent": 1.15,
        "deadzone": 0.10,
        "decay_rate": 0.12,
    },
}


class XboxKbmApp:
    """User-friendly desktop app with interactive remapping, visualizer, and mini HUD."""

    def __init__(self, bridge: XboxKbmBridge) -> None:
        self.bridge = bridge
        self.root = tk.Tk()
        self.root.title("Xbox KBM Bridge")
        self.root.configure(bg=BG)
        self.root.geometry("760x640")
        self.root.minsize(700, 560)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self._mini_mode = False
        self._saved_geometry = "760x640"
        self._capturing_label: str | None = None
        self._capture_target_id: str | None = None
        self._capture_hotkey_role: str | None = None
        self._remap_profile_var = tk.StringVar(value=self.bridge.profile_id)
        self._search_var = tk.StringVar(value="")
        self._test_proc = MouseLookProcessor()
        self._last_test_pos: tuple[float, float] | None = None
        self._test_dot_xy: tuple[float, float] = (0.0, 0.0)
        self._status_text = tk.StringVar(value="Ready — click Start or press F8 when Xbox Remote Play is open.")

        self.bridge.on_status = self._threadsafe_status

        always_on_top = bool(self.bridge.config.get("always_on_top", False))
        self.always_on_top_var = tk.BooleanVar(value=always_on_top)
        self.sound_cues_var = tk.BooleanVar(value=bool(self.bridge.config.get("sound_cues", True)))
        self.root.attributes("-topmost", always_on_top)

        self._configure_ttk_styles()
        self._build_shell()
        self._build_mini_overlay()
        self._build_play_tab()
        self._build_remap_tab()
        self._build_mouse_tab()
        self._build_settings_tab()
        self._refresh_remap_list()
        self._refresh_hotkey_labels()
        self._schedule_refresh()

    def _threadsafe_status(self, msg: str) -> None:
        try:
            self.root.after(0, lambda m=msg: self._status_text.set(m))
        except Exception:
            pass

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=PANEL,
            foreground=MUTED,
            padding=(16, 8),
            borderwidth=0,
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", CARD)],
            foreground=[("selected", TEXT)],
        )
        style.configure("TFrame", background=BG)
        style.configure(
            "TCombobox",
            fieldbackground=CARD,
            background=PANEL,
            foreground=TEXT,
            bordercolor=BORDER,
            arrowcolor=TEXT,
        )

    def _build_shell(self) -> None:
        self.main_container = tk.Frame(self.root, bg=BG)
        self.main_container.pack(fill="both", expand=True)

        # Header
        header = tk.Frame(self.main_container, bg=PANEL, padx=18, pady=12, highlightbackground=BORDER, highlightthickness=1)
        header.pack(fill="x")

        left = tk.Frame(header, bg=PANEL)
        left.pack(side="left")
        tk.Label(left, text="XBOX KBM BRIDGE", bg=PANEL, fg=TEXT, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(
            left,
            text="Virtual Xbox 360 Controller for Remote Play",
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        right = tk.Frame(header, bg=PANEL)
        right.pack(side="right")

        self.status_badge = tk.Label(
            right,
            text="PAUSED",
            bg=AMBER,
            fg="#111318",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=4,
        )
        self.status_badge.pack(side="left", padx=(0, 8))

        self.btn_mini = tk.Button(
            right,
            text="Mini HUD",
            command=self.toggle_mini_mode,
            bg=PILL_BG,
            fg=TEXT,
            activebackground=BORDER,
            activeforeground=TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.btn_mini.pack(side="left", padx=(0, 8))

        self.btn_toggle_main = tk.Button(
            right,
            text="Start (F8)",
            command=self.bridge.toggle_active,
            bg=GREEN,
            fg="#07160f",
            activebackground=GREEN_DARK,
            activeforeground=TEXT,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=5,
            cursor="hand2",
        )
        self.btn_toggle_main.pack(side="left")

        # Notebook tabs
        self.notebook = ttk.Notebook(self.main_container)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(10, 6))

        self.tab_play = tk.Frame(self.notebook, bg=BG)
        self.tab_remap = tk.Frame(self.notebook, bg=BG)
        self.tab_mouse = tk.Frame(self.notebook, bg=BG)
        self.tab_settings = tk.Frame(self.notebook, bg=BG)

        self.notebook.add(self.tab_play, text="  Play  ")
        self.notebook.add(self.tab_remap, text="  Remap Keys  ")
        self.notebook.add(self.tab_mouse, text="  Mouse & Feel  ")
        self.notebook.add(self.tab_settings, text="  Settings  ")

        # Bottom status bar
        bar = tk.Frame(self.main_container, bg=PANEL, padx=14, pady=6, highlightbackground=BORDER, highlightthickness=1)
        bar.pack(fill="x", side="bottom")
        tk.Label(bar, textvariable=self._status_text, bg=PANEL, fg=MUTED, font=("Segoe UI", 8), anchor="w").pack(
            side="left", fill="x", expand=True
        )
        self.hz_label = tk.Label(bar, text="0 Hz", bg=PANEL, fg=MUTED, font=("Consolas", 8))
        self.hz_label.pack(side="right")

    def _build_mini_overlay(self) -> None:
        self.mini_frame = tk.Frame(self.root, bg=PANEL, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
        top = tk.Frame(self.mini_frame, bg=PANEL)
        top.pack(fill="x")
        self.mini_badge = tk.Label(top, text="PAUSED", bg=AMBER, fg="#111318", font=("Segoe UI", 8, "bold"), padx=8, pady=2)
        self.mini_badge.pack(side="left")
        self.mini_prof = tk.Label(top, text="GTA On-Foot", bg=PANEL, fg=TEXT, font=("Segoe UI", 9, "bold"))
        self.mini_prof.pack(side="left", padx=8)
        tk.Button(
            top,
            text="Expand",
            command=self.toggle_mini_mode,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            pady=2,
            cursor="hand2",
        ).pack(side="right")

        self.mini_canvas = tk.Canvas(self.mini_frame, width=250, height=90, bg=CARD, highlightthickness=0)
        self.mini_canvas.pack(pady=(8, 4))

        self.mini_btns = tk.Label(self.mini_frame, text="Buttons: —", bg=PANEL, fg=MUTED, font=("Consolas", 8))
        self.mini_btns.pack(anchor="w")

    def toggle_mini_mode(self) -> None:
        self._mini_mode = not self._mini_mode
        if self._mini_mode:
            self._saved_geometry = self.root.geometry()
            self.main_container.pack_forget()
            self.mini_frame.pack(fill="both", expand=True)
            self.root.geometry("280x165")
            self.root.minsize(260, 150)
            self.root.attributes("-topmost", True)
        else:
            self.mini_frame.pack_forget()
            self.main_container.pack(fill="both", expand=True)
            self.root.minsize(700, 560)
            self.root.geometry(self._saved_geometry)
            self.root.attributes("-topmost", bool(self.always_on_top_var.get()))

    # ------------------------------------------------------------------ PLAY TAB
    def _build_play_tab(self) -> None:
        # Driver check card
        self.driver_card = tk.Frame(self.tab_play, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        self.driver_card.pack(fill="x", padx=8, pady=(10, 8))

        self.driver_status_lbl = tk.Label(
            self.driver_card,
            text="",
            bg=CARD,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        self.driver_status_lbl.pack(side="left")

        self.driver_btn_box = tk.Frame(self.driver_card, bg=CARD)
        self.driver_btn_box.pack(side="right")

        tk.Button(
            self.driver_btn_box,
            text="Install ViGEmBus",
            command=self._install_vigembus,
            bg=BLUE,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            self.driver_btn_box,
            text="Retry",
            command=self._retry_driver,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left")

        self._update_driver_banner()

        # Profiles row
        prof_card = tk.Frame(self.tab_play, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        prof_card.pack(fill="x", padx=8, pady=(0, 8))

        tk.Label(prof_card, text="ACTIVE PROFILE", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.profile_buttons_frame = tk.Frame(prof_card, bg=CARD)
        self.profile_buttons_frame.pack(fill="x", pady=(6, 0))
        self._rebuild_profile_buttons()

        # Live Xbox 360 Controller Visualizer
        vis_card = tk.Frame(self.tab_play, bg=CARD, padx=14, pady=12, highlightbackground=BORDER, highlightthickness=1)
        vis_card.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        top_vis = tk.Frame(vis_card, bg=CARD)
        top_vis.pack(fill="x")
        tk.Label(top_vis, text="LIVE VIRTUAL XBOX 360 CONTROLLER", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(
            side="left"
        )
        self.pressed_keys_lbl = tk.Label(top_vis, text="Pressed: —", bg=CARD, fg=MUTED, font=("Consolas", 8))
        self.pressed_keys_lbl.pack(side="right")

        self.controller_canvas = tk.Canvas(vis_card, width=680, height=225, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        self.controller_canvas.pack(fill="both", expand=True, pady=(8, 0))

        # Quick Actions Row
        quick = tk.Frame(self.tab_play, bg=BG)
        quick.pack(fill="x", padx=8, pady=(0, 6))

        tk.Button(
            quick,
            text="Open Xbox App",
            command=self._open_xbox_app,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            quick,
            text="Test Controller (joy.cpl)",
            command=self._open_joy_cpl,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            quick,
            text="Save All Settings",
            command=self._save_all,
            bg=GREEN,
            fg="#07160f",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="right")

    def _update_driver_banner(self) -> None:
        if self.bridge.driver_ok:
            self.driver_status_lbl.configure(text="●  ViGEmBus Virtual Controller Ready", fg=GREEN)
        elif not IS_WINDOWS:
            self.driver_status_lbl.configure(text="●  Preview Mode (Windows required for ViGEmBus driver)", fg=AMBER)
        else:
            self.driver_status_lbl.configure(
                text="●  ViGEmBus driver not detected — click Install ViGEmBus first",
                fg=AMBER,
            )

    def _rebuild_profile_buttons(self) -> None:
        for child in self.profile_buttons_frame.winfo_children():
            child.destroy()

        cur = self.bridge.profile_id
        pk = {v: k.upper() for k, v in self.bridge.config.get("profile_keys", {}).items()}
        for pid, label in self.bridge.list_profiles():
            hotkey = pk.get(pid, "")
            txt = f"{label} [{hotkey}]" if hotkey else label
            is_sel = pid == cur
            btn = tk.Button(
                self.profile_buttons_frame,
                text=txt,
                command=lambda p=pid: self._select_profile(p),
                bg=GREEN if is_sel else PILL_BG,
                fg="#07160f" if is_sel else TEXT,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=12,
                pady=6,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 6))

        tk.Button(
            self.profile_buttons_frame,
            text="+ New Profile",
            command=self._new_profile_dialog,
            bg=BORDER,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=6,
            cursor="hand2",
        ).pack(side="right")

    def _select_profile(self, pid: str) -> None:
        self.bridge.set_profile(pid)
        self._remap_profile_var.set(pid)
        self._rebuild_profile_buttons()
        self._refresh_remap_list()

    def _new_profile_dialog(self) -> None:
        name = simpledialog.askstring("New Profile", "Enter a name for your new profile:", parent=self.root)
        if not name or not name.strip():
            return
        new_id = self.bridge.create_profile(name.strip(), clone_from=self.bridge.profile_id)
        self._select_profile(new_id)
        self._refresh_profile_dropdown()
        self.bridge.save_settings()

    # ------------------------------------------------------------------ REMAP TAB
    def _build_remap_tab(self) -> None:
        top = tk.Frame(self.tab_remap, bg=CARD, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x", padx=8, pady=(10, 8))

        tk.Label(top, text="Profile:", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.remap_combo = ttk.Combobox(top, textvariable=self._remap_profile_var, state="readonly", width=22)
        self.remap_combo.pack(side="left", padx=(6, 12))
        self.remap_combo.bind("<<ComboboxSelected>>", lambda _e: self._refresh_remap_list())
        self._refresh_profile_dropdown()

        self.smooth_steer_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            top,
            text="Smooth A/D steering",
            variable=self.smooth_steer_var,
            command=self._toggle_smooth_steer,
            bg=CARD,
            fg=TEXT,
            selectcolor=BG,
            activebackground=CARD,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
        ).pack(side="left", padx=(0, 10))

        tk.Button(
            top,
            text="Reset Default",
            command=self._reset_current_profile,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="right", padx=(6, 0))

        tk.Button(
            top,
            text="Save",
            command=self._save_all,
            bg=GREEN,
            fg="#07160f",
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        # Search + banner
        search_row = tk.Frame(self.tab_remap, bg=BG)
        search_row.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(search_row, text="Filter:", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side="left")
        entry = tk.Entry(search_row, textvariable=self._search_var, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat", width=26)
        entry.pack(side="left", padx=(6, 12), ipady=3)
        self._search_var.trace_add("write", lambda *_a: self._refresh_remap_list())

        self.capture_banner = tk.Label(
            search_row,
            text="Click 'Rebind' next to any button, then press any key or mouse button.",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 8),
        )
        self.capture_banner.pack(side="right")

        # Scrollable list of bindings
        list_outer = tk.Frame(self.tab_remap, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        list_outer.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.remap_canvas = tk.Canvas(list_outer, bg=CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_outer, orient="vertical", command=self.remap_canvas.yview)
        self.remap_inner = tk.Frame(self.remap_canvas, bg=CARD)

        self.remap_inner.bind("<Configure>", lambda _e: self.remap_canvas.configure(scrollregion=self.remap_canvas.bbox("all")))
        self.remap_canvas.create_window((0, 0), window=self.remap_inner, anchor="nw")
        self.remap_canvas.configure(yscrollcommand=scrollbar.set)

        self.remap_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _refresh_profile_dropdown(self) -> None:
        pids = [pid for pid, _label in self.bridge.list_profiles()]
        self.remap_combo["values"] = pids
        if self._remap_profile_var.get() not in pids and pids:
            self._remap_profile_var.set(pids[0])

    def _toggle_smooth_steer(self) -> None:
        self.bridge.set_profile_smooth_steering(self._remap_profile_var.get(), self.smooth_steer_var.get())

    def _reset_current_profile(self) -> None:
        pid = self._remap_profile_var.get()
        if self.bridge.reset_profile_to_default(pid):
            self._refresh_remap_list()
        else:
            messagebox.showinfo("Custom Profile", "Only built-in profiles have factory defaults.", parent=self.root)

    def _refresh_remap_list(self) -> None:
        for child in self.remap_inner.winfo_children():
            child.destroy()

        pid = self._remap_profile_var.get()
        prof = self.bridge.config.get("profiles", {}).get(pid, {})
        self.smooth_steer_var.set(bool(prof.get("smooth_steering", pid == "gta_driving")))

        query = self._search_var.get().strip().lower()
        row_idx = 0
        last_cat = None

        for target_id, label, category in ALL_CONTROL_TARGETS:
            if query and query not in label.lower() and query not in target_id.lower() and query not in category.lower():
                continue

            if category != last_cat:
                last_cat = category
                tk.Label(
                    self.remap_inner,
                    text=category.upper(),
                    bg=CARD,
                    fg=GREEN,
                    font=("Segoe UI", 8, "bold"),
                    anchor="w",
                ).grid(row=row_idx, column=0, columnspan=4, sticky="w", padx=12, pady=(10, 4))
                row_idx += 1

            bindings = get_bindings_for_target(prof, target_id)
            bound_str = ", ".join(format_binding_display(s, n) for s, n in bindings) if bindings else "Unbound"

            tk.Label(
                self.remap_inner,
                text=label,
                bg=CARD,
                fg=TEXT,
                font=("Segoe UI", 9),
                width=24,
                anchor="w",
            ).grid(row=row_idx, column=0, sticky="w", padx=(12, 8), pady=3)

            badge_fg = TEXT if bindings else MUTED
            tk.Label(
                self.remap_inner,
                text=bound_str,
                bg=PILL_BG,
                fg=badge_fg,
                font=("Consolas", 8, "bold"),
                width=26,
                anchor="w",
                padx=8,
                pady=4,
            ).grid(row=row_idx, column=1, sticky="w", padx=(0, 8), pady=3)

            tk.Button(
                self.remap_inner,
                text="Rebind",
                command=lambda t=target_id, l=label: self._start_rebind(t, l),
                bg=BLUE,
                fg=TEXT,
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                padx=10,
                pady=3,
                cursor="hand2",
            ).grid(row=row_idx, column=2, padx=(0, 4), pady=3)

            tk.Button(
                self.remap_inner,
                text="Clear",
                command=lambda t=target_id: self._clear_target(t),
                bg=BORDER,
                fg=MUTED,
                relief="flat",
                font=("Segoe UI", 8),
                padx=8,
                pady=3,
                cursor="hand2",
            ).grid(row=row_idx, column=3, padx=(0, 12), pady=3)

            row_idx += 1

    def _start_rebind(self, target_id: str, label: str) -> None:
        self._capture_target_id = target_id
        self._capture_hotkey_role = None
        self._capturing_label = label
        self.capture_banner.configure(
            text=f"Listening for '{label}'… press any key or mouse button (Esc cancels)",
            fg=AMBER,
        )
        self.bridge.begin_input_capture(self._on_captured_input)

    def _on_captured_input(self, source: str, input_name: str) -> None:
        def _apply() -> None:
            if input_name == "esc":
                self.capture_banner.configure(text="Rebind cancelled.", fg=MUTED)
                self._capture_target_id = None
                self._capture_hotkey_role = None
                return

            if self._capture_target_id is not None:
                pid = self._remap_profile_var.get()
                self.bridge.set_binding(pid, self._capture_target_id, source, input_name)
                pretty = format_binding_display(source, input_name)
                self.capture_banner.configure(
                    text=f"Bound {pretty} → {self._capturing_label}! Click Save to keep.",
                    fg=GREEN,
                )
                self._capture_target_id = None
                self._refresh_remap_list()
            elif self._capture_hotkey_role is not None and source == "key":
                self.bridge.set_global_hotkey(self._capture_hotkey_role, input_name)
                self._capture_hotkey_role = None
                self._refresh_hotkey_labels()
                self._rebuild_profile_buttons()
                self._threadsafe_status(f"Updated hotkey to {input_name.upper()}. Click Save to keep.")

        self.root.after(0, _apply)

    def _clear_target(self, target_id: str) -> None:
        self.bridge.clear_target_bindings(self._remap_profile_var.get(), target_id)
        self._refresh_remap_list()

    # ------------------------------------------------------------------ MOUSE TAB
    def _build_mouse_tab(self) -> None:
        mcfg: dict[str, Any] = self.bridge.config.get("mouse", {})
        scfg: dict[str, Any] = self.bridge.config.get("steering", {})

        # Presets row
        preset_card = tk.Frame(self.tab_mouse, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        preset_card.pack(fill="x", padx=8, pady=(10, 8))
        tk.Label(preset_card, text="QUICK PRESETS", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 12))
        for name, values in MOUSE_PRESETS.items():
            tk.Button(
                preset_card,
                text=name,
                command=lambda v=values, n=name: self._apply_preset(n, v),
                bg=PILL_BG,
                fg=TEXT,
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side="left", padx=(0, 6))

        body = tk.Frame(self.tab_mouse, bg=BG)
        body.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        left = tk.Frame(body, bg=CARD, padx=14, pady=12, highlightbackground=BORDER, highlightthickness=1)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))

        self.sens_var = tk.DoubleVar(value=float(mcfg.get("sensitivity", 0.018)))
        self.smooth_var = tk.DoubleVar(value=float(mcfg.get("smoothing", 0.35)))
        self.curve_var = tk.DoubleVar(value=float(mcfg.get("curve_exponent", 1.35)))
        self.dz_var = tk.DoubleVar(value=float(mcfg.get("deadzone", 0.08)))
        self.decay_var = tk.DoubleVar(value=float(mcfg.get("decay_rate", 0.18)))
        self.invert_var = tk.BooleanVar(value=bool(mcfg.get("invert_y", False)))
        self.ramp_var = tk.DoubleVar(value=float(scfg.get("ramp_speed", 6.0)))
        self.ret_var = tk.DoubleVar(value=float(scfg.get("return_speed", 10.0)))

        self._add_slider(left, "Mouse Sensitivity", self.sens_var, 0.004, 0.06, 0.001, self._apply_feel)
        self._add_slider(left, "Smoothing", self.smooth_var, 0.0, 0.85, 0.01, self._apply_feel)
        self._add_slider(left, "Response Curve", self.curve_var, 0.6, 2.5, 0.05, self._apply_feel)
        self._add_slider(left, "Anti-Deadzone", self.dz_var, 0.0, 0.35, 0.01, self._apply_feel)
        self._add_slider(left, "Snap-Back Decay", self.decay_var, 0.0, 0.85, 0.01, self._apply_feel)
        self._add_slider(left, "Steer Ramp Speed", self.ramp_var, 2.0, 15.0, 0.5, self._apply_feel)
        self._add_slider(left, "Steer Return Speed", self.ret_var, 2.0, 20.0, 0.5, self._apply_feel)

        row_b = tk.Frame(left, bg=CARD)
        row_b.pack(fill="x", pady=(8, 0))
        tk.Checkbutton(
            row_b,
            text="Invert Mouse Y-Axis",
            variable=self.invert_var,
            command=self._apply_feel,
            bg=CARD,
            fg=TEXT,
            selectcolor=BG,
            activebackground=CARD,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
        ).pack(side="left")

        tk.Button(
            row_b,
            text="Save",
            command=self._save_all,
            bg=GREEN,
            fg="#07160f",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        # Live mouse feel test pad
        right = tk.Frame(body, bg=CARD, padx=14, pady=12, highlightbackground=BORDER, highlightthickness=1)
        right.pack(side="right", fill="y")
        tk.Label(right, text="MOUSE TEST PAD", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(right, text="Move cursor inside to preview\nRight Stick response.", bg=CARD, fg=MUTED, font=("Segoe UI", 8), justify="left").pack(anchor="w", pady=(2, 8))

        self.test_canvas = tk.Canvas(right, width=210, height=210, bg=PANEL, highlightthickness=1, highlightbackground=BORDER, cursor="crosshair")
        self.test_canvas.pack()
        self.test_canvas.bind("<Motion>", self._on_test_pad_move)
        self.test_canvas.bind("<Leave>", self._on_test_pad_leave)

        self.test_readout = tk.Label(right, text="RS: (+0.00, +0.00)", bg=CARD, fg=GREEN, font=("Consolas", 9, "bold"))
        self.test_readout.pack(pady=(8, 0))

    def _add_slider(self, parent: tk.Widget, label: str, var: tk.DoubleVar, frm: float, to: float, res: float, cmd: Any) -> None:
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, bg=CARD, fg=TEXT, font=("Segoe UI", 9), width=18, anchor="w").pack(side="left")
        tk.Scale(
            row,
            variable=var,
            from_=frm,
            to=to,
            resolution=res,
            orient="horizontal",
            showvalue=True,
            length=220,
            bg=CARD,
            fg=MUTED,
            troughcolor=BG,
            highlightthickness=0,
            font=("Consolas", 8),
            command=lambda _v: cmd(),
        ).pack(side="right", fill="x", expand=True)

    def _apply_preset(self, name: str, values: dict[str, float]) -> None:
        self.sens_var.set(values["sensitivity"])
        self.smooth_var.set(values["smoothing"])
        self.curve_var.set(values["curve_exponent"])
        self.dz_var.set(values["deadzone"])
        self.decay_var.set(values["decay_rate"])
        self._apply_feel()
        self._threadsafe_status(f"Applied preset: {name}")

    def _apply_feel(self) -> None:
        self.bridge.update_mouse_settings(
            sensitivity=self.sens_var.get(),
            smoothing=self.smooth_var.get(),
            curve_exponent=self.curve_var.get(),
            deadzone=self.dz_var.get(),
            decay_rate=self.decay_var.get(),
            invert_y=self.invert_var.get(),
        )
        self.bridge.update_steering_settings(
            ramp_speed=self.ramp_var.get(),
            return_speed=self.ret_var.get(),
        )
        self._test_proc.sensitivity = self.sens_var.get()
        self._test_proc.smoothing = self.smooth_var.get()
        self._test_proc.curve_exponent = self.curve_var.get()
        self._test_proc.deadzone = self.dz_var.get()
        self._test_proc.decay_rate = self.decay_var.get()
        self._test_proc.invert_y = self.invert_var.get()

    def _on_test_pad_move(self, event: tk.Event[Any]) -> None:
        if self._last_test_pos is not None:
            dx = float(event.x) - self._last_test_pos[0]
            dy = float(event.y) - self._last_test_pos[1]
            self._test_dot_xy = self._test_proc.update(dx, dy)
        self._last_test_pos = (float(event.x), float(event.y))

    def _on_test_pad_leave(self, _event: tk.Event[Any]) -> None:
        self._last_test_pos = None

    # ------------------------------------------------------------------ SETTINGS TAB
    def _build_settings_tab(self) -> None:
        hk_card = tk.Frame(self.tab_settings, bg=CARD, padx=14, pady=12, highlightbackground=BORDER, highlightthickness=1)
        hk_card.pack(fill="x", padx=8, pady=(10, 8))
        tk.Label(hk_card, text="GLOBAL HOTKEYS", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 8))

        self.hotkey_labels: dict[str, tk.Label] = {}
        for role, title in [
            ("toggle_key", "Toggle Active / Paused"),
            ("quit_key", "Quit App"),
            ("profile:gta_on_foot", "Switch to GTA On-Foot"),
            ("profile:gta_driving", "Switch to GTA Driving"),
        ]:
            row = tk.Frame(hk_card, bg=CARD)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=title, bg=CARD, fg=TEXT, font=("Segoe UI", 9), width=26, anchor="w").pack(side="left")
            lbl = tk.Label(row, text="—", bg=PILL_BG, fg=TEXT, font=("Consolas", 9, "bold"), width=12, pady=3)
            lbl.pack(side="left", padx=(0, 8))
            self.hotkey_labels[role] = lbl
            tk.Button(
                row,
                text="Change",
                command=lambda r=role: self._start_hotkey_rebind(r),
                bg=BLUE,
                fg=TEXT,
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                padx=10,
                pady=3,
                cursor="hand2",
            ).pack(side="left")

        qol_card = tk.Frame(self.tab_settings, bg=CARD, padx=14, pady=12, highlightbackground=BORDER, highlightthickness=1)
        qol_card.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(qol_card, text="QUALITY OF LIFE", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 6))

        tk.Checkbutton(
            qol_card,
            text="Play gentle beep when toggling Active/Paused or switching profiles",
            variable=self.sound_cues_var,
            command=self._toggle_sound_cues,
            bg=CARD,
            fg=TEXT,
            selectcolor=BG,
            activebackground=CARD,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=2)

        tk.Checkbutton(
            qol_card,
            text="Keep main window always on top",
            variable=self.always_on_top_var,
            command=self._toggle_topmost,
            bg=CARD,
            fg=TEXT,
            selectcolor=BG,
            activebackground=CARD,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=2)

        io_card = tk.Frame(self.tab_settings, bg=CARD, padx=14, pady=12, highlightbackground=BORDER, highlightthickness=1)
        io_card.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(io_card, text="BACKUP & SHARE PROFILES", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 8))

        btn_row = tk.Frame(io_card, bg=CARD)
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text="Export Config (.json)",
            command=self._export_config,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            btn_row,
            text="Import Config (.json)",
            command=self._import_config,
            bg=PILL_BG,
            fg=TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            btn_row,
            text="Save Settings",
            command=self._save_all,
            bg=GREEN,
            fg="#07160f",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="right")

        tk.Label(
            io_card,
            text=f"Config file: {self.bridge.config_path}",
            bg=CARD,
            fg=MUTED,
            font=("Consolas", 8),
        ).pack(anchor="w", pady=(8, 0))

    def _start_hotkey_rebind(self, role: str) -> None:
        self._capture_target_id = None
        self._capture_hotkey_role = role
        self._threadsafe_status("Press a new key for that hotkey (Esc to cancel)…")
        self.bridge.begin_input_capture(self._on_captured_input)

    def _refresh_hotkey_labels(self) -> None:
        pk_inv = {v: k.upper() for k, v in self.bridge.config.get("profile_keys", {}).items()}
        for role, lbl in self.hotkey_labels.items():
            if role in ("toggle_key", "quit_key"):
                lbl.configure(text=str(self.bridge.config.get(role, "")).upper())
            elif role.startswith("profile:"):
                pid = role.split(":", 1)[1]
                lbl.configure(text=pk_inv.get(pid, "Unbound"))

    def _toggle_sound_cues(self) -> None:
        self.bridge.set_sound_cues(self.sound_cues_var.get())

    def _toggle_topmost(self) -> None:
        val = bool(self.always_on_top_var.get())
        self.bridge.config["always_on_top"] = val
        if not self._mini_mode:
            self.root.attributes("-topmost", val)

    def _export_config(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Xbox KBM Bridge Config",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            initialfile="xbox-kbm-config.json",
        )
        if path:
            self.bridge.save_settings(path)

    def _import_config(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Import Xbox KBM Bridge Config",
            filetypes=[("JSON files", "*.json")],
        )
        if path:
            try:
                self.bridge.load_settings_from(path)
                self._refresh_profile_dropdown()
                self._rebuild_profile_buttons()
                self._refresh_remap_list()
                self._refresh_hotkey_labels()
                self.bridge.save_settings()
            except Exception as exc:
                messagebox.showerror("Import Error", str(exc), parent=self.root)

    def _save_all(self) -> None:
        self._apply_feel()
        self.bridge.set_sound_cues(self.sound_cues_var.get())
        self.bridge.config["always_on_top"] = bool(self.always_on_top_var.get())
        self.bridge.save_settings()

    def _install_vigembus(self) -> None:
        if IS_WINDOWS:
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "cmd", "/k", "winget install --id Nefarius.ViGEmBus -e"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                self._threadsafe_status("Launching ViGEmBus installer via winget — click Retry once done.")
                return
            except Exception:
                pass
        webbrowser.open("https://github.com/nefarius/ViGEmBus/releases/latest")
        self._threadsafe_status("Opened ViGEmBus releases page in browser.")

    def _retry_driver(self) -> None:
        ok = self.bridge.try_connect_driver()
        self._update_driver_banner()
        if ok:
            messagebox.showinfo("Connected", "Virtual Xbox 360 controller is ready!", parent=self.root)

    def _open_xbox_app(self) -> None:
        if IS_WINDOWS:
            try:
                os.startfile("xbox:")  # type: ignore[attr-defined]
            except Exception:
                webbrowser.open("https://www.xbox.com/en-US/apps/xbox-app-for-pc")
        else:
            webbrowser.open("https://www.xbox.com/play")

    def _open_joy_cpl(self) -> None:
        if IS_WINDOWS:
            try:
                subprocess.Popen(["control", "joy.cpl"])
            except Exception:
                pass
        else:
            messagebox.showinfo("Windows Tool", "joy.cpl opens the Windows Game Controllers tester.", parent=self.root)

    # ------------------------------------------------------------------ DRAWING
    def _draw_controller_visual(self, canvas: tk.Canvas, snap: Any) -> None:
        canvas.delete("all")
        w = max(canvas.winfo_width(), 640)
        h = max(canvas.winfo_height(), 210)
        cx = w // 2
        active_set = set(snap.buttons)

        # Triggers (LT / RT)
        self._draw_trigger_bar(canvas, 44, 24, 24, 140, snap.lt, "LT")
        self._draw_trigger_bar(canvas, w - 68, 24, 24, 140, snap.rt, "RT")

        # Bumpers (LB / RB)
        self._draw_pill(canvas, cx - 190, 26, 92, 24, "LB", "LB" in active_set)
        self._draw_pill(canvas, cx + 98, 26, 92, 24, "RB", "RB" in active_set)

        # Start / Back
        self._draw_pill(canvas, cx - 54, 72, 46, 20, "BACK", "BACK" in active_set)
        self._draw_pill(canvas, cx + 8, 72, 46, 20, "MENU", "START" in active_set)

        # Left Stick
        self._draw_stick(canvas, cx - 144, 108, 44, snap.lx, snap.ly, "LS", "LS_CLICK" in active_set)

        # D-Pad
        dx, dy = cx - 64, 152
        self._draw_dpad_btn(canvas, dx, dy - 18, "U", "DPAD_UP" in active_set)
        self._draw_dpad_btn(canvas, dx, dy + 18, "D", "DPAD_DOWN" in active_set)
        self._draw_dpad_btn(canvas, dx - 18, dy, "L", "DPAD_LEFT" in active_set)
        self._draw_dpad_btn(canvas, dx + 18, dy, "R", "DPAD_RIGHT" in active_set)

        # Right Stick
        self._draw_stick(canvas, cx + 64, 152, 36, snap.rx, snap.ry, "RS", "RS_CLICK" in active_set)

        # ABXY Face buttons
        bx, by = cx + 148, 104
        self._draw_face_btn(canvas, bx, by - 26, "Y", "#eab308", "Y" in active_set)
        self._draw_face_btn(canvas, bx + 26, by, "B", "#ef4444", "B" in active_set)
        self._draw_face_btn(canvas, bx - 26, by, "X", "#3b82f6", "X" in active_set)
        self._draw_face_btn(canvas, bx, by + 26, "A", "#22c55e", "A" in active_set)

    def _draw_stick(self, c: tk.Canvas, cx: int, cy: int, r: int, x: float, y: float, label: str, clicked: bool) -> None:
        ring = GREEN if clicked else BORDER
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=ring, width=2, fill=CARD)
        c.create_line(cx - r + 6, cy, cx + r - 6, cy, fill="#242b3b")
        c.create_line(cx, cy - r + 6, cx, cy + r - 6, fill="#242b3b")
        px = cx + x * (r - 10)
        py = cy - y * (r - 10)
        dot_color = GREEN if (abs(x) > 0.04 or abs(y) > 0.04 or clicked) else MUTED
        c.create_oval(px - 10, py - 10, px + 10, py + 10, fill=dot_color, outline="")
        c.create_text(cx, cy + r + 13, text=f"{label} ({x:+.2f}, {y:+.2f})", fill=MUTED, font=("Consolas", 7))

    def _draw_trigger_bar(self, c: tk.Canvas, x: int, y: int, w: int, h: int, val: float, label: str) -> None:
        c.create_rectangle(x, y, x + w, y + h, outline=BORDER, fill=BG)
        fill_h = int(h * max(0.0, min(1.0, val)))
        if fill_h > 0:
            c.create_rectangle(x + 1, y + h - fill_h, x + w - 1, y + h - 1, fill=GREEN, outline="")
        c.create_text(x + w // 2, y + h + 14, text=label, fill=TEXT if val > 0.05 else MUTED, font=("Consolas", 8, "bold"))

    def _draw_pill(self, c: tk.Canvas, x: int, y: int, w: int, h: int, text: str, active: bool) -> None:
        c.create_rectangle(x, y, x + w, y + h, fill=GREEN if active else CARD, outline=GREEN if active else BORDER, width=1)
        c.create_text(x + w // 2, y + h // 2, text=text, fill="#07160f" if active else MUTED, font=("Segoe UI", 8, "bold"))

    def _draw_dpad_btn(self, c: tk.Canvas, cx: int, cy: int, text: str, active: bool) -> None:
        c.create_rectangle(cx - 10, cy - 10, cx + 10, cy + 10, fill=GREEN if active else CARD, outline=BORDER)
        c.create_text(cx, cy, text=text, fill="#07160f" if active else MUTED, font=("Consolas", 7, "bold"))

    def _draw_face_btn(self, c: tk.Canvas, cx: int, cy: int, text: str, color: str, active: bool) -> None:
        c.create_oval(cx - 14, cy - 14, cx + 14, cy + 14, fill=color if active else CARD, outline=color, width=2)
        c.create_text(cx, cy, text=text, fill="#0b0e12" if active else TEXT, font=("Segoe UI", 9, "bold"))

    def _schedule_refresh(self) -> None:
        snap = self.bridge.snapshot()
        toggle_k = str(self.bridge.config.get("toggle_key", "F8")).upper()

        if snap.active:
            self.status_badge.configure(text="ACTIVE", bg=GREEN, fg="#07160f")
            self.btn_toggle_main.configure(text=f"Pause ({toggle_k})", bg=RED, fg=TEXT)
            self.mini_badge.configure(text="ACTIVE", bg=GREEN, fg="#07160f")
        else:
            self.status_badge.configure(text="PAUSED", bg=AMBER, fg="#111318")
            self.btn_toggle_main.configure(text=f"Start ({toggle_k})", bg=GREEN, fg="#07160f")
            self.mini_badge.configure(text="PAUSED", bg=AMBER, fg="#111318")

        self.hz_label.configure(text=f"{snap.loop_hz:.0f} Hz")
        keys_str = ", ".join(snap.pressed_keys[:6]) if snap.pressed_keys else "—"
        self.pressed_keys_lbl.configure(text=f"Pressed: {keys_str}")

        if self._mini_mode:
            self.mini_prof.configure(text=snap.profile_label)
            self.mini_canvas.delete("all")
            self._draw_trigger_bar(self.mini_canvas, 8, 8, 12, 64, snap.lt, "LT")
            self._draw_stick(self.mini_canvas, 78, 40, 26, snap.lx, snap.ly, "LS", "LS_CLICK" in snap.buttons)
            self._draw_stick(self.mini_canvas, 172, 40, 26, snap.rx, snap.ry, "RS", "RS_CLICK" in snap.buttons)
            self._draw_trigger_bar(self.mini_canvas, 230, 8, 12, 64, snap.rt, "RT")
            self.mini_btns.configure(text="Buttons: " + (", ".join(snap.buttons) if snap.buttons else "—"))
        else:
            self._draw_controller_visual(self.controller_canvas, snap)

            # Decay test pad dot smoothly
            if self._last_test_pos is not None:
                self._test_dot_xy = self._test_proc.update(0.0, 0.0)
            else:
                self._test_dot_xy = self._test_proc.update(0.0, 0.0)
            tx, ty = self._test_dot_xy
            self.test_canvas.delete("all")
            self.test_canvas.create_oval(15, 15, 195, 195, outline=BORDER, width=2)
            self.test_canvas.create_line(105, 15, 105, 195, fill="#222938")
            self.test_canvas.create_line(15, 105, 195, 105, fill="#222938")
            px = 105 + tx * 80
            py = 105 - ty * 80
            self.test_canvas.create_oval(px - 8, py - 8, px + 8, py + 8, fill=GREEN if (abs(tx) > 0.03 or abs(ty) > 0.03) else MUTED, outline="")
            self.test_readout.configure(text=f"RS: ({tx:+.2f}, {ty:+.2f})")

        self.root.after(33, self._schedule_refresh)

    def run(self) -> None:
        self.root.mainloop()

    def close(self) -> None:
        self.bridge.stop()
        self.root.destroy()


# Backwards-compatible alias
BridgeHUD = XboxKbmApp
