"""
GUI Dashboard — Main Tkinter Application
-----------------------------------------
Windows Control Agent ka visual control panel.
Yahan se UI tree dekh sako, elements click karo, aur JSON export karo.
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog
import threading
import json
import time
import os
import sys

# Parent directory mein modules hain
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from modules.admin_check import check_and_report, is_admin
from modules.screen_scraper import ScreenScraper
from modules.input_automation import InputAutomation
from modules.command_executor import CommandExecutor, validate_command_json
from modules.agent_config import (
    # Gemini
    get_gemini_api_key, save_gemini_api_key, has_gemini_api_key,
    # OpenRouter
    get_openrouter_api_key, save_openrouter_api_key, has_openrouter_api_key,
    get_openrouter_model, set_openrouter_model,
    # Provider preference
    get_ai_provider, set_ai_provider,
    # Model list
    OPENROUTER_MODELS,
)
from modules.chat_session import ChatSession, ChatMessage


# ─── Color Theme ──────────────────────────────────────────────────────────────
COLORS = {
    "bg_dark":      "#0d1117",
    "bg_panel":     "#161b22",
    "bg_card":      "#21262d",
    "bg_hover":     "#30363d",
    "accent":       "#58a6ff",
    "accent_green": "#3fb950",
    "accent_red":   "#f85149",
    "accent_yellow":"#d29922",
    "accent_purple":"#bc8cff",
    "text_primary": "#e6edf3",
    "text_secondary":"#8b949e",
    "text_muted":   "#484f58",
    "border":       "#30363d",
    "btn_primary":  "#238636",
    "btn_hover":    "#2ea043",
    "btn_danger":   "#da3633",
    "btn_blue":     "#1f6feb",
}

TYPE_COLORS = {
    "Button":      "#58a6ff",
    "TextBox":     "#3fb950",
    "Edit":        "#3fb950",
    "MenuItem":    "#d29922",
    "MenuBar":     "#d29922",
    "CheckBox":    "#bc8cff",
    "RadioButton": "#bc8cff",
    "TabItem":     "#39d353",
    "Window":      "#f85149",
    "Pane":        "#8b949e",
    "Label":       "#8b949e",
    "Text":        "#8b949e",
    "List":        "#ff7b72",
    "ListItem":    "#ff7b72",
    "TreeItem":    "#ffa657",
    "ComboBox":    "#79c0ff",
    "Link":        "#58a6ff",
}


def type_color(control_type: str) -> str:
    return TYPE_COLORS.get(control_type, COLORS["text_secondary"])


class StatusBar(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=COLORS["bg_panel"], height=28)
        self.pack_propagate(False)

        self._status_var = tk.StringVar(value="Ready")
        self._admin_var  = tk.StringVar(value="")
        self._count_var  = tk.StringVar(value="")
        self._cursor_var = tk.StringVar(value="")

        tk.Label(self, textvariable=self._status_var,
                 bg=COLORS["bg_panel"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9), anchor="w", padx=10).pack(side="left")

        tk.Label(self, textvariable=self._count_var,
                 bg=COLORS["bg_panel"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9)).pack(side="right", padx=10)

        tk.Label(self, textvariable=self._cursor_var,
                 bg=COLORS["bg_panel"], fg=COLORS["text_muted"],
                 font=("Consolas", 9)).pack(side="right", padx=10)

        tk.Label(self, textvariable=self._admin_var,
                 bg=COLORS["bg_panel"], fg=COLORS["accent_green"],
                 font=("Consolas", 9, "bold")).pack(side="right", padx=20)

    def set_status(self, msg: str, color: str = None):
        self._status_var.set(msg)
        # Optionally color the label (simplified)

    def set_admin(self, is_admin_val: bool):
        if is_admin_val:
            self._admin_var.set("⬤ ADMIN")
        else:
            self._admin_var.set("⬤ USER")

    def set_count(self, count: int):
        self._count_var.set(f"{count} elements")

    def set_cursor(self, x: int, y: int):
        self._cursor_var.set(f"cursor: ({x}, {y})")


def _parse_color(color_val) -> dict:
    """Element color field ko normalize karo (dict ya None)."""
    if isinstance(color_val, dict):
        return color_val
    return {"hex": "#000000", "name": "Unknown", "rgb": [0, 0, 0]}


class ElementCard(tk.Frame):
    """Single UI element ka card — color swatch, OCR/UIA badge, action buttons."""

    def __init__(self, parent, element: dict, on_click_action, on_highlight, *args, **kwargs):
        super().__init__(parent, bg=COLORS["bg_card"], relief="flat",
                         bd=0, *args, **kwargs)
        self.element = element
        self._on_click_action = on_click_action
        self._on_highlight = on_highlight
        self._setup_ui()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _setup_ui(self):
        el        = self.element
        bbox      = el.get("bbox", {})
        ctrl_type = el.get("type", "Unknown")
        source    = el.get("source", "UIA")        # "UIA" or "OCR"
        color_d   = _parse_color(el.get("color"))
        type_bg   = type_color(ctrl_type)

        # ── Row 1: source badge | type badge | name | clickable ──────────────
        top = tk.Frame(self, bg=COLORS["bg_card"])
        top.pack(fill="x", padx=8, pady=(6, 2))

        # Source badge (UIA = blue, OCR = orange)
        src_bg = COLORS["btn_blue"] if source == "UIA" else COLORS["accent_yellow"]
        src_fg = COLORS["text_primary"] if source == "UIA" else COLORS["bg_dark"]
        tk.Label(top, text=f" {source} ",
                 bg=src_bg, fg=src_fg,
                 font=("Consolas", 7, "bold"), relief="flat", padx=3
                 ).pack(side="left", padx=(0, 4))

        tk.Label(top, text=f"#{el.get('element_id', '?')}",
                 bg=COLORS["bg_card"], fg=COLORS["text_muted"],
                 font=("Consolas", 8)).pack(side="left")

        tk.Label(top, text=f" {ctrl_type} ",
                 bg=type_bg, fg=COLORS["bg_dark"],
                 font=("Consolas", 8, "bold"), relief="flat", padx=4
                 ).pack(side="left", padx=5)

        name = el.get("name", "(no name)")[:38]
        tk.Label(top, text=name,
                 bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                 font=("Consolas", 9, "bold"), anchor="w").pack(side="left")

        # OCR confidence (agar available ho)
        if source == "OCR" and "confidence" in el:
            conf_pct = int(el["confidence"] * 100)
            tk.Label(top, text=f"{conf_pct}%",
                     bg=COLORS["bg_card"], fg=COLORS["text_muted"],
                     font=("Consolas", 8)).pack(side="right", padx=4)

        if el.get("clickable"):
            tk.Label(top, text="●",
                     bg=COLORS["bg_card"], fg=COLORS["accent_green"],
                     font=("Consolas", 9)).pack(side="right")
        elif not el.get("enabled", True):
            tk.Label(top, text="●",
                     bg=COLORS["bg_card"], fg=COLORS["accent_red"],
                     font=("Consolas", 9)).pack(side="right")

        # ── Row 2: coords + color swatch ─────────────────────────────────────
        row2 = tk.Frame(self, bg=COLORS["bg_card"])
        row2.pack(fill="x", padx=12, pady=(0, 3))

        coords_text = (
            f"x:{bbox.get('x',0)}  y:{bbox.get('y',0)}  "
            f"w:{bbox.get('width',0)}  h:{bbox.get('height',0)}"
        )
        tk.Label(row2, text=coords_text,
                 bg=COLORS["bg_card"], fg=COLORS["text_muted"],
                 font=("Consolas", 8)).pack(side="left")

        # Color swatch: small square + name + hex
        hex_val   = color_d.get("hex", "#000000")
        color_name = color_d.get("name", "Unknown")
        if hex_val and hex_val != "N/A":
            try:
                tk.Label(row2, text="  ", bg=hex_val,
                         relief="flat", width=2).pack(side="right", padx=(0, 2))
            except Exception:
                pass
            tk.Label(row2, text=f"{color_name} {hex_val}",
                     bg=COLORS["bg_card"], fg=COLORS["text_muted"],
                     font=("Consolas", 8)).pack(side="right", padx=(0, 4))

        # ── Row 3: action buttons (clickable elements only) ───────────────────
        if el.get("clickable"):
            btn_row = tk.Frame(self, bg=COLORS["bg_card"])
            btn_row.pack(fill="x", padx=8, pady=(0, 6))

            for label, action in [
                ("▶ Click", "click"),
                ("⋯ R-Click", "right_click"),
                ("▶▶ Dbl", "double_click"),
            ]:
                b = tk.Button(
                    btn_row, text=label,
                    bg=COLORS["bg_hover"], fg=COLORS["text_primary"],
                    font=("Consolas", 8), relief="flat",
                    padx=6, pady=2, cursor="hand2",
                    command=lambda a=action: self._on_click_action(self.element, a)
                )
                b.pack(side="left", padx=(0, 4))
                b.bind("<Enter>", lambda e, btn=b: btn.config(bg=COLORS["accent"]))
                b.bind("<Leave>", lambda e, btn=b: btn.config(bg=COLORS["bg_hover"]))
        else:
            tk.Frame(self, bg=COLORS["bg_card"], height=4).pack()

    def _on_enter(self, event):
        self.config(bg=COLORS["bg_hover"])
        self._on_highlight(self.element)

    def _on_leave(self, event):
        self.config(bg=COLORS["bg_card"])


class ChatPanel(tk.Frame):
    """
    Embedded AI chat panel — replaces the old single-line task entry + action log.

    Shows conversation history (user tasks + agent step summaries) in a
    chat-style scrollable view. Input bar at the bottom.
    """

    _TAGS = {
        "user_task": dict(foreground="#bc8cff", font=("Consolas", 9, "bold")),
        "step":      dict(foreground="#58a6ff", font=("Consolas", 9)),
        "scan":      dict(foreground="#484f58", font=("Consolas", 8)),
        "action":    dict(foreground="#3fb950", font=("Consolas", 8)),
        "stuck":     dict(foreground="#d29922", font=("Consolas", 8, "bold")),
        "done":      dict(foreground="#39d353", font=("Consolas", 9, "bold")),
        "error":     dict(foreground="#f85149", font=("Consolas", 8)),
        "info":      dict(foreground="#8b949e", font=("Consolas", 8)),
    }

    def __init__(self, parent, on_send, on_stop, on_clear, on_minimize=None):
        super().__init__(parent, bg=COLORS["bg_panel"])
        self._on_send  = on_send
        self._on_stop  = on_stop

        # ── Header ─────────────────────────────────────────────────────────────
        hdr = tk.Frame(self, bg=COLORS["bg_panel"])
        hdr.pack(fill="x")

        self._provider_label = tk.Label(
            hdr, text="🧠 AI Chat",
            bg=COLORS["bg_panel"], fg=COLORS["accent_purple"],
            font=("Consolas", 9, "bold"), padx=12, pady=6)
        self._provider_label.pack(side="left")

        clr_btn = tk.Button(
            hdr, text="Clear Chat", bg=COLORS["bg_hover"],
            fg=COLORS["text_primary"], font=("Consolas", 8),
            relief="flat", padx=8, pady=2, cursor="hand2", command=on_clear)
        clr_btn.pack(side="right", padx=8, pady=4)
        clr_btn.bind("<Enter>", lambda e: clr_btn.config(bg=COLORS["accent"]))
        clr_btn.bind("<Leave>", lambda e: clr_btn.config(bg=COLORS["bg_hover"]))

        if on_minimize:
            min_btn = tk.Button(
                hdr, text="🗕 Mini Mode", bg=COLORS["bg_hover"],
                fg=COLORS["text_primary"], font=("Consolas", 8),
                relief="flat", padx=8, pady=2, cursor="hand2", command=on_minimize)
            min_btn.pack(side="right", padx=4, pady=4)
            min_btn.bind("<Enter>", lambda e: min_btn.config(bg=COLORS["accent_purple"]))
            min_btn.bind("<Leave>", lambda e: min_btn.config(bg=COLORS["bg_hover"]))

        # ── Chat history ────────────────────────────────────────────────────────
        self._chat_text = scrolledtext.ScrolledText(
            self, bg=COLORS["bg_dark"], fg=COLORS["text_secondary"],
            font=("Consolas", 9), wrap="word", height=12,
            state="disabled", relief="flat"
        )
        self._chat_text.pack(fill="both", expand=True)
        for tag, cfg in self._TAGS.items():
            self._chat_text.tag_configure(tag, **cfg)

        # ── Input bar ──────────────────────────────────────────────────────────
        bar = tk.Frame(self, bg=COLORS["bg_card"])
        bar.pack(fill="x")

        self._task_var = tk.StringVar()
        self._entry = tk.Entry(
            bar, textvariable=self._task_var,
            bg=COLORS["bg_dark"], fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"], relief="flat",
            font=("Consolas", 9), width=1)
        self._entry.pack(side="left", fill="x", expand=True, padx=8, pady=8, ipady=4)
        self._entry.bind("<Return>", lambda e: self._on_send())

        tk.Label(bar, text="Steps:", bg=COLORS["bg_card"],
                 fg=COLORS["text_secondary"], font=("Consolas", 8)
                 ).pack(side="left", padx=(4, 2))
        self.max_steps_var = tk.IntVar(value=0)
        tk.Spinbox(bar, from_=0, to=50, width=3, textvariable=self.max_steps_var,
                   bg=COLORS["bg_dark"], fg=COLORS["text_primary"],
                   insertbackground=COLORS["text_primary"], relief="flat",
                   font=("Consolas", 9)).pack(side="left", padx=(0, 6), pady=8)

        self._run_btn = tk.Button(
            bar, text="▶ Run", bg=COLORS["accent_purple"],
            fg=COLORS["text_primary"], font=("Consolas", 8, "bold"),
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._on_send)
        self._run_btn.pack(side="left", padx=(0, 4), pady=8)
        self._run_btn.bind("<Enter>",
                           lambda e: self._run_btn.config(bg=COLORS["accent"]))
        self._run_btn.bind("<Leave>",
                           lambda e: self._run_btn.config(bg=COLORS["accent_purple"]))

        self._stop_btn = tk.Button(
            bar, text="■ Stop", bg=COLORS["btn_danger"],
            fg=COLORS["text_primary"], font=("Consolas", 8, "bold"),
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._on_stop)
        self._stop_btn.pack(side="left", padx=(0, 8), pady=8)
        self._stop_btn.bind("<Enter>",
                            lambda e: self._stop_btn.config(bg=COLORS["accent_red"]))
        self._stop_btn.bind("<Leave>",
                            lambda e: self._stop_btn.config(bg=COLORS["btn_danger"]))

    # ── Public API ─────────────────────────────────────────────────────────────

    def get_task(self) -> str:
        return self._task_var.get().strip()

    def clear_input(self):
        self._task_var.set("")

    def set_provider(self, label: str):
        self._provider_label.config(text=label)

    def add_message(self, msg: "ChatMessage"):
        """Append a structured ChatMessage to the history."""
        tag = msg.msg_type if msg.msg_type in self._TAGS else "info"
        ts  = time.strftime("%H:%M:%S", time.localtime(msg.timestamp))

        self._chat_text.config(state="normal")
        if msg.msg_type == "user_task":
            self._chat_text.insert("end", f"\n[{ts}] ", "info")
            self._chat_text.insert("end", f"{msg.text}\n", tag)
        else:
            self._chat_text.insert("end", f"{msg.text}\n", tag)
        self._chat_text.see("end")
        self._chat_text.config(state="disabled")

    def clear(self):
        self._chat_text.config(state="normal")
        self._chat_text.delete("1.0", "end")
        self._chat_text.config(state="disabled")


class MiniChatWindow(tk.Toplevel):
    """
    Small always-on-top floating chat widget.
    Stays visible & functional even after the main ControlAgentApp window
    is minimized to the taskbar — it is an independent top-level window,
    not a child that gets iconified with the main window.
    """

    _TAGS = ChatPanel._TAGS

    def __init__(self, master, on_stop, on_restore, on_close):
        super().__init__(master)
        self._on_stop = on_stop
        self._on_restore = on_restore
        self._on_close = on_close

        self.title("AI Agent — running")
        self.geometry("360x260+80+80")
        self.minsize(260, 160)
        self.configure(bg=COLORS["bg_panel"])
        self.attributes("-topmost", True)
        # Independent of main window's minimize state — do NOT call transient(master),
        # so this Toplevel keeps its own taskbar entry and stays visible.
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        hdr = tk.Frame(self, bg=COLORS["bg_panel"])
        hdr.pack(fill="x")
        tk.Label(hdr, text="🧠 AI Agent (mini)",
                 bg=COLORS["bg_panel"], fg=COLORS["accent_purple"],
                 font=("Consolas", 9, "bold"), padx=8, pady=4).pack(side="left")

        restore_btn = tk.Button(
            hdr, text="⤢ Restore", bg=COLORS["bg_hover"],
            fg=COLORS["text_primary"], font=("Consolas", 8),
            relief="flat", padx=6, pady=2, cursor="hand2", command=self._on_restore)
        restore_btn.pack(side="right", padx=4, pady=4)

        self._chat_text = scrolledtext.ScrolledText(
            self, bg=COLORS["bg_dark"], fg=COLORS["text_secondary"],
            font=("Consolas", 8), wrap="word",
            state="disabled", relief="flat"
        )
        self._chat_text.pack(fill="both", expand=True)
        for tag, cfg in self._TAGS.items():
            self._chat_text.tag_configure(tag, **cfg)

        bar = tk.Frame(self, bg=COLORS["bg_card"])
        bar.pack(fill="x")
        stop_btn = tk.Button(
            bar, text="■ Stop", bg=COLORS["btn_danger"],
            fg=COLORS["text_primary"], font=("Consolas", 8, "bold"),
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._on_stop)
        stop_btn.pack(side="left", padx=6, pady=6)
        stop_btn.bind("<Enter>", lambda e: stop_btn.config(bg=COLORS["accent_red"]))
        stop_btn.bind("<Leave>", lambda e: stop_btn.config(bg=COLORS["btn_danger"]))

    def add_message(self, msg: "ChatMessage"):
        tag = msg.msg_type if msg.msg_type in self._TAGS else "info"
        self._chat_text.config(state="normal")
        self._chat_text.insert("end", f"{msg.text}\n", tag)
        self._chat_text.see("end")
        self._chat_text.config(state="disabled")
        # Keep the widget lean — trim history so it never grows unbounded.
        try:
            n_lines = int(self._chat_text.index("end-1c").split(".")[0])
            if n_lines > 300:
                self._chat_text.config(state="normal")
                self._chat_text.delete("1.0", f"{n_lines - 200}.0")
                self._chat_text.config(state="disabled")
        except Exception:
            pass


class ControlAgentApp(tk.Tk):
    """Main application window."""

    def __init__(self):
        super().__init__()

        self.title("Windows Control Agent — Phase 1")
        self.geometry("1280x800")
        self.minsize(900, 600)
        self.configure(bg=COLORS["bg_dark"])

        # Try to set icon
        try:
            self.iconbitmap(default="")
        except Exception:
            pass

        self._fast_mode = tk.BooleanVar(value=True)
        # ocr_backend="winocr" — sirf Windows native OCR use karo (user requirement),
        # EasyOCR/PaddleOCR par silently fallback nahi hona chahiye.
        self._scraper  = ScreenScraper(max_depth=6, fast_mode=True, ocr_backend="winocr")
        self._bot      = InputAutomation(
            move_duration=0.3,
            on_emergency_stop=self._on_emergency_stop
        )
        self._executor = CommandExecutor(
            self._bot, self._scraper,
            on_log=lambda c, m: self._log(c, m)
        )
        self._current_tree: dict = {}
        self._elements: list[dict] = []
        self._scan_countdown = 0
        self._is_scanning = False
        self._ai_agent   = None       # Lazily created (needs AI key + SDK)
        self._ai_running = False
        self._chat_session: ChatSession | None = None
        self._mini_chat: "MiniChatWindow | None" = None

        self._build_ui()
        self._update_admin_status()
        self._start_cursor_tracker()

        # Style
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TScrollbar",
                        troughcolor=COLORS["bg_panel"],
                        background=COLORS["bg_hover"])

    # ─── UI Build ─────────────────────────────────────────────────────────────

    def _build_ui(self):
        """Main UI layout banao."""

        # ── Header ──
        header = tk.Frame(self, bg=COLORS["bg_panel"], height=52)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(header, text="⚡ Windows Control Agent",
                 bg=COLORS["bg_panel"], fg=COLORS["text_primary"],
                 font=("Segoe UI", 14, "bold")).pack(side="left", padx=16, pady=12)

        tk.Label(header, text="Phase 1 — Local Engine",
                 bg=COLORS["bg_panel"], fg=COLORS["text_secondary"],
                 font=("Segoe UI", 9)).pack(side="left", pady=16)

        # Admin badge
        self._admin_badge = tk.Label(
            header, text="Checking...",
            bg=COLORS["accent_yellow"], fg=COLORS["bg_dark"],
            font=("Consolas", 9, "bold"), padx=8, pady=2
        )
        self._admin_badge.pack(side="right", padx=16, pady=14)

        # ── Toolbar ──
        toolbar = tk.Frame(self, bg=COLORS["bg_dark"], pady=8)
        toolbar.pack(fill="x", padx=12)

        self._scan_btn = self._make_btn(toolbar, "🔍  Scan Active Window",
                                         COLORS["btn_primary"], self._start_scan)
        self._scan_btn.pack(side="left", padx=(0, 8))

        self._make_btn(toolbar, "🖥  Full Screen",
                       COLORS["accent_purple"], self._start_fullscreen_scan).pack(side="left", padx=(0, 8))

        self._make_btn(toolbar, "⬛  Taskbar",
                       COLORS["accent_yellow"], self._start_taskbar_scan).pack(side="left", padx=(0, 8))

        self._make_btn(toolbar, "🤖  Run JSON",
                       COLORS["accent_green"], self._run_json_file).pack(side="left", padx=(0, 8))

        self._make_btn(toolbar, "💾  Export JSON",
                       COLORS["btn_blue"], self._export_json).pack(side="left", padx=(0, 8))

        self._make_btn(toolbar, "🗑  Clear",
                       COLORS["bg_hover"], self._clear_results).pack(side="left", padx=(0, 8))

        self._make_btn(toolbar, "⚙  Settings",
                       COLORS["bg_hover"], self._open_settings_dialog).pack(side="right", padx=(8, 0))

        # ── Fast / Deep mode toggle ──────────────────────────────────────────
        tk.Frame(toolbar, bg=COLORS["border"], width=1, height=22).pack(
            side="left", padx=10, fill="y")

        tk.Label(toolbar, text="Mode:",
                 bg=COLORS["bg_dark"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9)).pack(side="left", padx=(0, 4))

        self._mode_btn = tk.Button(
            toolbar, text="⚡ FAST",
            bg=COLORS["btn_blue"], fg=COLORS["text_primary"],
            font=("Consolas", 9, "bold"), relief="flat",
            padx=8, pady=4, cursor="hand2",
            command=self._toggle_mode
        )
        self._mode_btn.pack(side="left", padx=(0, 4))

        self._mode_label = tk.Label(
            toolbar, text="UIA + Color",
            bg=COLORS["bg_dark"], fg=COLORS["text_muted"],
            font=("Consolas", 8)
        )
        self._mode_label.pack(side="left")

        tk.Frame(toolbar, bg=COLORS["border"], width=1, height=22).pack(
            side="left", padx=10, fill="y")

        # Countdown timer label
        self._countdown_label = tk.Label(toolbar, text="",
                                          bg=COLORS["bg_dark"], fg=COLORS["accent_yellow"],
                                          font=("Consolas", 11, "bold"))
        self._countdown_label.pack(side="left", padx=4)

        # Filter
        tk.Label(toolbar, text="Filter:",
                 bg=COLORS["bg_dark"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9)).pack(side="left", padx=(16, 4))

        self._filter_var = tk.StringVar()
        self._filter_var.trace_add("write", self._apply_filter)
        filter_entry = tk.Entry(toolbar, textvariable=self._filter_var,
                                bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                                insertbackground=COLORS["text_primary"],
                                font=("Consolas", 9), relief="flat",
                                width=18)
        filter_entry.pack(side="left")

        # Type filter dropdown
        self._type_filter_var = tk.StringVar(value="All Types")
        self._type_options = ["All Types"]
        self._type_menu = ttk.Combobox(toolbar, textvariable=self._type_filter_var,
                                        values=self._type_options,
                                        state="readonly", width=14,
                                        font=("Consolas", 9))
        self._type_menu.pack(side="left", padx=8)
        self._type_menu.bind("<<ComboboxSelected>>", self._apply_filter)

        # ── Main Content ──
        content = tk.Frame(self, bg=COLORS["bg_dark"])
        content.pack(fill="both", expand=True, padx=0, pady=0)

        # Left panel: element cards
        left = tk.Frame(content, bg=COLORS["bg_dark"], width=480)
        left.pack(side="left", fill="both", expand=True)
        left.pack_propagate(False)

        # Elements header
        el_header = tk.Frame(left, bg=COLORS["bg_panel"])
        el_header.pack(fill="x")
        tk.Label(el_header, text="UI Elements",
                 bg=COLORS["bg_panel"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9, "bold"), padx=12, pady=6).pack(side="left")
        self._el_count_label = tk.Label(el_header, text="0 elements",
                                         bg=COLORS["bg_panel"], fg=COLORS["accent"],
                                         font=("Consolas", 9))
        self._el_count_label.pack(side="right", padx=12)

        # Scrollable element list
        self._canvas_frame = tk.Canvas(left, bg=COLORS["bg_dark"],
                                        highlightthickness=0)
        scrollbar = ttk.Scrollbar(left, orient="vertical",
                                   command=self._canvas_frame.yview)
        self._el_container = tk.Frame(self._canvas_frame, bg=COLORS["bg_dark"])

        self._el_container.bind("<Configure>",
            lambda e: self._canvas_frame.configure(
                scrollregion=self._canvas_frame.bbox("all")))
        self._canvas_frame.create_window((0, 0), window=self._el_container, anchor="nw")
        self._canvas_frame.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self._canvas_frame.pack(side="left", fill="both", expand=True)

        # Mouse wheel scroll
        self._canvas_frame.bind("<MouseWheel>", self._on_mousewheel)
        self._el_container.bind("<MouseWheel>", self._on_mousewheel)

        # Separator
        sep = tk.Frame(content, bg=COLORS["border"], width=1)
        sep.pack(side="left", fill="y")

        # Right panel: JSON + action log
        right = tk.Frame(content, bg=COLORS["bg_dark"], width=520)
        right.pack(side="right", fill="both")
        right.pack_propagate(False)

        # JSON Output
        json_header = tk.Frame(right, bg=COLORS["bg_panel"])
        json_header.pack(fill="x")
        tk.Label(json_header, text="JSON Output",
                 bg=COLORS["bg_panel"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9, "bold"), padx=12, pady=6).pack(side="left")
        self._make_btn(json_header, "Copy", COLORS["bg_hover"],
                       self._copy_json, font=("Consolas", 8), pady=2).pack(side="right", padx=8, pady=4)

        self._json_text = scrolledtext.ScrolledText(
            right, bg=COLORS["bg_panel"], fg=COLORS["accent_green"],
            font=("Consolas", 9), wrap="none",
            insertbackground=COLORS["text_primary"],
            height=10
        )
        self._json_text.pack(fill="both")
        self._json_text.config(state="disabled")

        # Command JSON Editor
        cmd_header = tk.Frame(right, bg=COLORS["bg_panel"])
        cmd_header.pack(fill="x", pady=(1, 0))
        tk.Label(cmd_header, text="Command JSON",
                 bg=COLORS["bg_panel"], fg=COLORS["text_secondary"],
                 font=("Consolas", 9, "bold"), padx=12, pady=6).pack(side="left")
        self._make_btn(cmd_header, "▶ Execute", COLORS["accent_green"],
                       self._execute_json_editor, font=("Consolas", 8, "bold"),
                       pady=2).pack(side="right", padx=8, pady=4)
        self._make_btn(cmd_header, "Load", COLORS["bg_hover"],
                       self._load_json_into_editor, font=("Consolas", 8), pady=2).pack(
                           side="right", padx=4, pady=4)

        self._cmd_json_text = scrolledtext.ScrolledText(
            right, bg=COLORS["bg_panel"], fg=COLORS["text_primary"],
            font=("Consolas", 9), wrap="word",
            insertbackground=COLORS["text_primary"],
            height=8
        )
        self._cmd_json_text.pack(fill="both")
        # Default sample command
        self._cmd_json_text.insert("1.0", json.dumps({
            "actions": [
                {"action": "scan", "mode": "fast"},
                {"action": "click_text", "text": "Publish"},
                {"action": "type", "text": "Hello AI"},
                {"action": "hotkey", "keys": ["ctrl", "a"]},
                {"action": "press", "key": "delete"}
            ]
        }, indent=2))

        # ── AI Chat Panel (Phase 2 — replaces old task entry + log) ──────────
        self._chat_panel = ChatPanel(
            right,
            on_send=self._start_ai_task,
            on_stop=self._stop_ai_task,
            on_clear=self._clear_chat,
            on_minimize=self._enter_mini_mode,
        )
        self._chat_panel.pack(fill="both", expand=True)
        self._chat_panel.set_provider(self._ai_provider_label())

        # ── Debug Log (small — technical output) ───────────────────────────────
        log_header = tk.Frame(right, bg=COLORS["bg_panel"])
        log_header.pack(fill="x", pady=(1, 0))
        tk.Label(log_header, text="Debug Log",
                 bg=COLORS["bg_panel"], fg=COLORS["text_muted"],
                 font=("Consolas", 8, "bold"), padx=12, pady=4).pack(side="left")
        self._make_btn(log_header, "Clear", COLORS["bg_hover"],
                       self._clear_log, font=("Consolas", 8), pady=1).pack(
                           side="right", padx=8, pady=3)

        self._log_text = scrolledtext.ScrolledText(
            right, bg=COLORS["bg_panel"], fg=COLORS["text_muted"],
            font=("Consolas", 8), wrap="word", height=4
        )
        self._log_text.pack(fill="x")
        self._log_text.config(state="disabled")

        # ── Status Bar ──
        self._status_bar = StatusBar(self)
        self._status_bar.pack(fill="x", side="bottom")

        # Tag for JSON syntax coloring
        self._json_text.tag_configure("key", foreground=COLORS["accent"])
        self._json_text.tag_configure("string", foreground=COLORS["accent_green"])
        self._json_text.tag_configure("number", foreground=COLORS["accent_purple"])
        self._json_text.tag_configure("bool", foreground=COLORS["accent_yellow"])

        # Welcome message
        self._log("System", "Windows Control Agent started — Phase 1 Local Engine")
        self._log("System", "Click 'Scan Active Window' to capture UI elements")
        self._log("Tip", "Admin mode mein chalao for full Task Manager access")

    def _make_btn(self, parent, text, bg, command, font=("Consolas", 9, "bold"),
                  pady=6, **kwargs):
        btn = tk.Button(parent, text=text, bg=bg, fg=COLORS["text_primary"],
                        font=font, relief="flat", padx=12, pady=pady,
                        cursor="hand2", command=command, **kwargs)
        btn.bind("<Enter>", lambda e: btn.config(bg=COLORS["accent"]))
        btn.bind("<Leave>", lambda e: btn.config(bg=bg))
        return btn

    # ─── Scan Logic ──────────────────────────────────────────────────────────

    def _start_scan(self):
        self._start_any_scan("active_window")

    def _start_fullscreen_scan(self):
        self._start_any_scan("full_screen")

    def _start_taskbar_scan(self):
        self._start_any_scan("taskbar")

    def _start_any_scan(self, mode: str):
        """5 second countdown ke baad scan karo."""
        if self._is_scanning:
            return

        self._pending_scan_mode = mode
        self._is_scanning = True
        self._scan_btn.config(state="disabled")
        self._scan_countdown = 5

        label = {"active_window": "active window",
                 "full_screen": "FULL SCREEN",
                 "taskbar": "TASKBAR"}.get(mode, mode)
        self._log("Scan", f"5 seconds mein {label} scan shuru hoga!")
        self._status_bar.set_status(f"Scanning {label} in 5 seconds...")
        self._do_countdown()

    def _do_countdown(self):
        if self._scan_countdown > 0:
            self._countdown_label.config(text=f"⏱  {self._scan_countdown}s")
            self._scan_countdown -= 1
            self.after(1000, self._do_countdown)
        else:
            self._countdown_label.config(text="Scanning...")
            threading.Thread(target=self._run_scan, daemon=True).start()

    def _run_scan(self):
        """Background thread mein scan karo."""
        try:
            mode = getattr(self, "_pending_scan_mode", "active_window")
            self._scraper.set_capture_mode(mode)
            tree = self._scraper.capture()
            self._executor.set_last_tree(tree)
            self.after(0, self._on_scan_complete, tree)
        except Exception as e:
            self.after(0, self._on_scan_error, str(e))

    def _on_scan_complete(self, tree: dict):
        self._current_tree = tree
        self._elements = tree.get("elements", [])
        self._is_scanning = False
        self._scan_btn.config(state="normal")
        self._countdown_label.config(text="")

        title     = tree.get("active_window_title", "?")
        count     = tree.get("element_count", 0)
        uia_cnt   = tree.get("uia_count", count)
        ocr_cnt   = tree.get("ocr_count", 0)
        time_ms   = tree.get("capture_time_ms", 0)
        mode      = tree.get("mode", "fast")
        win_rect  = tree.get("window_rect")

        self._log("Scan",
            f"✓ '{title}' — {count} elements  "
            f"(UIA:{uia_cnt}  OCR:{ocr_cnt})  {time_ms:.0f}ms  [{mode}]")
        self._status_bar.set_status(
            f"Scanned: {title}  |  {time_ms:.0f}ms")
        self._status_bar.set_count(count)
        self._el_count_label.config(
            text=f"{count} total  (UIA:{uia_cnt}  OCR:{ocr_cnt})")

        if win_rect:
            self._log("Scan", f"  region: {win_rect}")

        # Update type filter options — include source filter
        types = sorted(set(el.get("type", "Unknown") for el in self._elements))
        self._type_options = ["All Types", "── Source ──", "UIA", "OCR"] + types
        self._type_menu["values"] = self._type_options
        self._type_filter_var.set("All Types")

        self._render_elements(self._elements)
        self._update_json(tree)

    def _on_scan_error(self, error: str):
        self._is_scanning = False
        self._scan_btn.config(state="normal")
        self._countdown_label.config(text="")
        self._log("Error", f"Scan failed: {error}")
        messagebox.showerror("Scan Error", f"Scan fail ho gayi:\n{error}")

    # ─── Element Rendering ────────────────────────────────────────────────────

    def _render_elements(self, elements: list[dict]):
        """Element cards render karo."""
        for widget in self._el_container.winfo_children():
            widget.destroy()

        if not elements:
            tk.Label(self._el_container,
                     text="No elements found.\nKoi window active karo aur scan karo.",
                     bg=COLORS["bg_dark"], fg=COLORS["text_muted"],
                     font=("Consolas", 10), justify="center").pack(pady=40)
            return

        for el in elements:
            card = ElementCard(
                self._el_container, el,
                on_click_action=self._execute_action,
                on_highlight=self._highlight_element
            )
            card.pack(fill="x", padx=8, pady=3)
            # Propagate scroll to canvas
            card.bind("<MouseWheel>", self._on_mousewheel)

        self._canvas_frame.yview_moveto(0)

    def _toggle_mode(self):
        """Fast ↔ Deep (OCR) mode toggle karo."""
        is_fast = self._fast_mode.get()
        new_fast = not is_fast
        self._fast_mode.set(new_fast)
        self._scraper.set_mode(new_fast)

        if new_fast:
            self._mode_btn.config(text="⚡ FAST",  bg=COLORS["btn_blue"])
            self._mode_label.config(text="UIA + Color")
            self._log("Mode", "⚡ Fast mode — UIA + color only (~100-300ms)")
        else:
            self._mode_btn.config(text="🔬 DEEP",  bg=COLORS["accent_purple"])
            self._mode_label.config(text="UIA + OCR + Color")
            self._log("Mode",
                "🔬 Deep mode — UIA + OCR + color (1-3s, captures Chrome text)")
            self._log("Mode",
                "OCR model pehli baar 3-5s mein load hoga, baad mein fast hoga")

    def _apply_filter(self, *args):
        """Name, type, aur source (UIA/OCR) filter lagao."""
        query       = self._filter_var.get().lower()
        type_filter = self._type_filter_var.get()

        filtered = self._elements

        # Source filter (UIA / OCR)
        if type_filter in ("UIA", "OCR"):
            filtered = [el for el in filtered if el.get("source") == type_filter]
        elif type_filter and type_filter not in ("All Types", "── Source ──"):
            filtered = [el for el in filtered if el.get("type") == type_filter]

        if query:
            filtered = [
                el for el in filtered
                if query in el.get("name", "").lower()
                or query in el.get("type", "").lower()
                or query in (el.get("color") or {}).get("name", "").lower()
            ]

        self._render_elements(filtered)
        self._el_count_label.config(
            text=f"{len(filtered)} / {len(self._elements)}")

    # ─── Actions ─────────────────────────────────────────────────────────────

    def _execute_action(self, element: dict, action: str):
        """Element par action execute karo."""
        bbox = element.get("bbox", {})
        cx = bbox.get("x", 0) + bbox.get("width", 0) // 2
        cy = bbox.get("y", 0) + bbox.get("height", 0) // 2
        name = element.get("name", "?")

        self._log("Action", f"{action.upper()} '{name}' at ({cx}, {cy})")
        self._status_bar.set_status(f"Executing: {action} on '{name}'")

        def run():
            self._bot.execute_from_element(element, action)
            self.after(0, lambda: self._status_bar.set_status("Action complete"))

        threading.Thread(target=run, daemon=True).start()

    def _highlight_element(self, element: dict):
        """Status bar mein element coordinates show karo."""
        bbox = element.get("bbox", {})
        cx = bbox.get("x", 0) + bbox.get("width", 0) // 2
        cy = bbox.get("y", 0) + bbox.get("height", 0) // 2
        self._status_bar.set_cursor(cx, cy)

    def _export_json(self):
        """JSON file save karo."""
        if not self._current_tree:
            messagebox.showinfo("No Data", "Pehle scan karo!")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialfile="ui_tree.json"
        )
        if path:
            self._scraper.save_json(self._current_tree, path)
            self._log("Export", f"JSON saved: {path}")
            messagebox.showinfo("Saved", f"JSON saved to:\n{path}")

    def _run_json_file(self):
        """JSON command file load karke execute karo."""
        path = filedialog.askopenfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialfile="command.json"
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("JSON Error", f"File read failed:\n{e}")
            return

        self._execute_json_data(data, source=f"file:{path}")

    def _load_json_into_editor(self):
        """JSON file ko editor mein load karo."""
        path = filedialog.askopenfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialfile="command.json"
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            self._cmd_json_text.delete("1.0", "end")
            self._cmd_json_text.insert("1.0", text)
            self._log("Command", f"Loaded into editor: {path}")
        except Exception as e:
            messagebox.showerror("JSON Error", f"File read failed:\n{e}")

    def _execute_json_editor(self):
        """Editor mein likha hua JSON execute karo."""
        text = self._cmd_json_text.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Empty", "Editor mein JSON paste karo!")
            return
        try:
            data = json.loads(text)
        except Exception as e:
            messagebox.showerror("JSON Error", f"Invalid JSON:\n{e}")
            return
        self._execute_json_data(data, source="editor")

    def _execute_json_data(self, data: dict, source: str = "editor"):
        """Validate aur execute JSON command data."""
        ok, errors = validate_command_json(data)
        if not ok:
            messagebox.showerror("Invalid JSON", "\n".join(errors))
            return

        self._log("Command", f"Executing from {source}")
        self._executor.set_last_tree(self._current_tree)
        self._status_bar.set_status("Executing JSON commands...")

        def run():
            summary = self._executor.execute_data(data)
            self.after(0, lambda: self._status_bar.set_status(
                f"JSON done: {summary['executed']} OK, {summary['failed']} fail"))
            self.after(0, lambda: self._log("Command",
                f"Summary: {summary['executed']} OK, {summary['failed']} fail, "
                f"{summary['skipped']} skipped"))

        threading.Thread(target=run, daemon=True).start()

    # ─── Settings (AI Provider + API Keys) ───────────────────────────────────

    def _ai_provider_label(self) -> str:
        provider = get_ai_provider()
        if provider == "openrouter":
            model = get_openrouter_model()
            short = model.split("/")[-1][:22]
            return f"🧠 AI Task (OpenRouter · {short})"
        return "🧠 AI Task (Gemini)"

    def _open_settings_dialog(self):
        """AI provider + API keys dialog — local machine par save hoti hain,
        kabhi source code ya Replit secrets mein nahi jaati."""
        dialog = tk.Toplevel(self)
        dialog.title("Settings — AI Provider & API Keys")
        dialog.geometry("520x460")
        dialog.configure(bg=COLORS["bg_dark"])
        dialog.transient(self)
        dialog.grab_set()

        # ── Section header helper ──────────────────────────────────────────
        def section_label(text):
            f = tk.Frame(dialog, bg=COLORS["bg_panel"])
            f.pack(fill="x", padx=0, pady=(10, 0))
            tk.Label(f, text=text, bg=COLORS["bg_panel"],
                     fg=COLORS["accent"], font=("Consolas", 9, "bold"),
                     padx=14, pady=5).pack(anchor="w")

        def hint(text):
            tk.Label(dialog, text=text, bg=COLORS["bg_dark"],
                     fg=COLORS["text_secondary"], font=("Consolas", 8),
                     justify="left").pack(anchor="w", padx=14, pady=(2, 0))

        def key_entry(current_val):
            var = tk.StringVar(value=current_val or "")
            e = tk.Entry(dialog, textvariable=var, show="•",
                         bg=COLORS["bg_panel"], fg=COLORS["text_primary"],
                         insertbackground=COLORS["text_primary"], relief="flat",
                         font=("Consolas", 10))
            e.pack(fill="x", padx=14, pady=(4, 0), ipady=5)
            return var

        # ── 1. Provider selection ──────────────────────────────────────────
        section_label("  AI Provider  (kaunsa use karna hai)")

        provider_var = tk.StringVar(value=get_ai_provider())
        prov_frame = tk.Frame(dialog, bg=COLORS["bg_dark"])
        prov_frame.pack(fill="x", padx=14, pady=6)

        for val, lbl, col in [
            ("gemini",     "Gemini  (Google AI Studio — direct)",             COLORS["accent"]),
            ("openrouter", "OpenRouter  (Gemini / Claude / GPT-4o / Llama…)", COLORS["accent_purple"]),
        ]:
            tk.Radiobutton(
                prov_frame, text=lbl, variable=provider_var, value=val,
                bg=COLORS["bg_dark"], fg=col, selectcolor=COLORS["bg_panel"],
                activebackground=COLORS["bg_dark"], activeforeground=col,
                font=("Consolas", 9),
            ).pack(anchor="w", pady=1)

        # ── 2. Gemini API Key ──────────────────────────────────────────────
        section_label("  Gemini API Key")
        hint("  aistudio.google.com/apikey  →  Create API key  (free)")
        gemini_var = key_entry(get_gemini_api_key())
        gemini_saved = has_gemini_api_key()
        tk.Label(dialog,
                 text="✓ Key saved" if gemini_saved else "Key nahi set hai",
                 bg=COLORS["bg_dark"],
                 fg=COLORS["accent_green"] if gemini_saved else COLORS["text_muted"],
                 font=("Consolas", 8)).pack(anchor="w", padx=14, pady=(2, 0))

        # ── 3. OpenRouter API Key ──────────────────────────────────────────
        section_label("  OpenRouter API Key")
        hint("  openrouter.ai/keys  →  Create Key  (free tier available)")
        or_var = key_entry(get_openrouter_api_key())
        or_saved = has_openrouter_api_key()
        tk.Label(dialog,
                 text="✓ Key saved" if or_saved else "Key nahi set hai",
                 bg=COLORS["bg_dark"],
                 fg=COLORS["accent_green"] if or_saved else COLORS["text_muted"],
                 font=("Consolas", 8)).pack(anchor="w", padx=14, pady=(2, 0))

        # OpenRouter model selector
        mf = tk.Frame(dialog, bg=COLORS["bg_dark"])
        mf.pack(fill="x", padx=14, pady=(6, 0))
        tk.Label(mf, text="Model:", bg=COLORS["bg_dark"],
                 fg=COLORS["text_secondary"], font=("Consolas", 8)).pack(side="left")
        saved_model = get_openrouter_model()
        model_options = list(OPENROUTER_MODELS)
        if saved_model not in model_options:
            model_options.insert(0, saved_model)
        model_var = tk.StringVar(value=saved_model)
        ttk.Combobox(
            mf, textvariable=model_var, values=model_options,
            font=("Consolas", 8), width=38, state="normal",
        ).pack(side="left", padx=(6, 0))

        # ── Save / Cancel ──────────────────────────────────────────────────
        btn_row = tk.Frame(dialog, bg=COLORS["bg_dark"])
        btn_row.pack(fill="x", padx=14, pady=14)

        def do_save():
            errors = []

            gkey = gemini_var.get().strip()
            if gkey:
                try:
                    save_gemini_api_key(gkey)
                    self._log("Settings", "Gemini API key saved locally")
                except Exception as e:
                    errors.append(f"Gemini: {e}")

            okey = or_var.get().strip()
            if okey:
                try:
                    save_openrouter_api_key(okey)
                    self._log("Settings", "OpenRouter API key saved locally")
                except Exception as e:
                    errors.append(f"OpenRouter: {e}")

            mval = model_var.get().strip()
            if mval:
                try:
                    set_openrouter_model(mval)
                except Exception as e:
                    errors.append(f"Model: {e}")

            # Provider sirf tab set karo jab pehle koi save error na ho
            if not errors:
                chosen = provider_var.get()
                if chosen == "gemini" and not (gkey or has_gemini_api_key()):
                    errors.append("Gemini select kiya hai par Gemini key nahi di.")
                elif chosen == "openrouter" and not (okey or has_openrouter_api_key()):
                    errors.append("OpenRouter select kiya hai par OpenRouter key nahi di.")
                else:
                    try:
                        set_ai_provider(chosen)
                        self._log("Settings", f"AI provider set: {chosen}")
                    except Exception as e:
                        errors.append(f"Provider: {e}")

            if errors:
                messagebox.showerror("Settings Error", "\n".join(errors))
                return

            # AI Task panel header update karo
            self._chat_panel.set_provider(self._ai_provider_label())
            dialog.destroy()

        def do_test():
            """OpenRouter key test karo bina credits spend kiye."""
            okey = or_var.get().strip()
            if okey:
                try:
                    save_openrouter_api_key(okey)
                except Exception as e:
                    messagebox.showerror("OpenRouter Key", f"Key save failed: {e}")
                    return
            if not has_openrouter_api_key():
                messagebox.showwarning("OpenRouter Key", "Pehle OpenRouter API key daalo.")
                return

            try:
                from modules.openrouter_client import OpenRouterClient
            except Exception as e:
                messagebox.showerror("Missing dependency", f"openai install nahi hai:\n{e}")
                return

            self._log("Settings", "Testing OpenRouter connection...")

            def run_test():
                try:
                    client = OpenRouterClient(
                        on_log=lambda c, m: self.after(0, lambda: self._log(c, m))
                    )
                    result = client.verify_key()
                    if result["ok"]:
                        self.after(0, lambda: messagebox.showinfo(
                            "OpenRouter OK", result["details"]))
                    else:
                        self.after(0, lambda: messagebox.showerror(
                            "OpenRouter Failed", result["details"]))
                except Exception as e:
                    self.after(0, lambda: messagebox.showerror(
                        "OpenRouter Test Error", str(e)))

            threading.Thread(target=run_test, daemon=True).start()

        self._make_btn(btn_row, "Test OpenRouter", COLORS["btn_blue"], do_test,
                       font=("Consolas", 9), pady=4).pack(side="left")
        self._make_btn(btn_row, "Save", COLORS["accent_green"], do_save,
                       font=("Consolas", 9, "bold"), pady=4).pack(side="right")
        self._make_btn(btn_row, "Cancel", COLORS["bg_hover"], dialog.destroy,
                       font=("Consolas", 9), pady=4).pack(side="right", padx=8)

    # ─── AI Task (Phase 2) ────────────────────────────────────────────────────

    def _start_ai_task(self):
        task = self._chat_panel.get_task()
        if not task:
            messagebox.showinfo(
                "Empty", "Task type karo pehle\n(e.g. 'YouTube pe Round2Hell ki latest video chalao')")
            return
        if self._ai_running:
            messagebox.showinfo("Busy", "Ek AI task already chal raha hai — pehle Stop karo")
            return

        provider = get_ai_provider()

        # ── Provider: create AI client ─────────────────────────────────────────
        if provider == "openrouter":
            if not has_openrouter_api_key():
                messagebox.showwarning(
                    "OpenRouter key missing",
                    "Settings mein OpenRouter API key daalo.\n(openrouter.ai/keys)")
                return
            try:
                from modules.openrouter_client import OpenRouterClient
                from modules.ai_agent import AIAgent
            except Exception as e:
                messagebox.showerror("Dependency missing", f"pip install openai\n\n{e}")
                return
            try:
                ai_client = OpenRouterClient(
                    on_log=lambda c, m: self.after(0, lambda: self._log(c, m)))
                provider_label = f"🧠 AI Chat  [OpenRouter · {ai_client.model_name.split('/')[-1][:20]}]"
            except Exception as e:
                messagebox.showerror("OpenRouter Error", str(e))
                return
        else:
            if not has_gemini_api_key():
                messagebox.showwarning(
                    "Gemini key missing",
                    "Settings mein Gemini API key daalo.\n(aistudio.google.com/apikey)")
                return
            try:
                from modules.gemini_client import GeminiClient
                from modules.ai_agent import AIAgent
            except Exception as e:
                messagebox.showerror("Dependency missing", f"pip install google-genai\n\n{e}")
                return
            try:
                ai_client = GeminiClient()
                provider_label = f"🧠 AI Chat  [Gemini · {ai_client.model_name}]"
            except Exception as e:
                messagebox.showerror("Gemini Error", str(e))
                return

        # Update chat panel header with provider info
        self.after(0, lambda: self._chat_panel.set_provider(provider_label))
        self._chat_panel.clear_input()

        # ── ChatSession — structured events → chat panel (+ mini widget) ────────
        def _on_chat_msg(msg: ChatMessage):
            def _deliver(m=msg):
                self._chat_panel.add_message(m)
                if self._mini_chat is not None:
                    try:
                        self._mini_chat.add_message(m)
                    except tk.TclError:
                        self._mini_chat = None
            self.after(0, _deliver)

        self._chat_session = ChatSession(on_message=_on_chat_msg)
        self._chat_session.add_user_task(task)   # show user bubble immediately

        # ── Create AIAgent with ChatSession ────────────────────────────────────
        self._ai_agent = AIAgent(
            self._scraper, self._executor, ai_client,
            chat=self._chat_session,
            on_log=lambda c, m: self.after(0, lambda: self._log(c, m)),
        )
        self._ai_running = True
        self._status_bar.set_status(f"AI running: {task}")

        def run():
            try:
                max_steps_raw = self._chat_panel.max_steps_var.get()
                max_steps = max_steps_raw if max_steps_raw > 0 else None
                result = self._ai_agent.run_task(
                    task,
                    max_steps=max_steps,
                    scan_mode="full_screen",
                    deep_scan=True,
                    step_delay=0.5,
                )
                st  = result.get("status", "?")
                stp = result.get("steps", "?")
                self.after(0, lambda: self._status_bar.set_status(
                    f"AI {st} — {stp} steps"))
            except Exception as e:
                self.after(0, lambda: self._log("AI", f"Crash: {e}"))
                self.after(0, lambda: self._status_bar.set_status("AI error"))
            finally:
                self.after(0, lambda: setattr(self, "_ai_running", False))

        threading.Thread(target=run, daemon=True).start()

        # Auto-minimize: jab command chalti hai, chatbot mini-mode mein chala jaye
        # aur main window minimize ho jaye — mini widget desktop par visible/working rahega.
        self.after(150, self._enter_mini_mode)

    def _stop_ai_task(self):
        if self._ai_agent and self._ai_running:
            self._ai_agent.stop()
            self._log("AI", "Stop requested")
            if self._chat_session:
                self._chat_session.add_info("⏹ Stop requested by user")
        else:
            self._log("AI", "Koi AI task nahi chal raha")

    def _clear_chat(self):
        self._chat_panel.clear()

    # ─── Mini chat mode ─────────────────────────────────────────────────────────

    def _enter_mini_mode(self):
        """Chat panel ko mini floating widget mein minimize karo, aur main window
        ko taskbar mein minimize kar do. Mini widget independent Toplevel hai,
        isliye main window minimize hone ke baad bhi screen par visible/working rehta hai."""
        if self._mini_chat is None:
            self._mini_chat = MiniChatWindow(
                self,
                on_stop=self._stop_ai_task,
                on_restore=self._exit_mini_mode,
                on_close=self._close_mini_mode,
            )
            # Seed mini window with existing history so nothing is lost.
            if self._chat_session:
                for msg in self._chat_session.history:
                    self._mini_chat.add_message(msg)
        else:
            self._mini_chat.deiconify()
            self._mini_chat.lift()

        self.iconify()

    def _exit_mini_mode(self):
        """Restore button: main window wapas dikhado, mini widget hide karo."""
        self.deiconify()
        self.lift()
        if self._mini_chat is not None:
            self._mini_chat.withdraw()

    def _close_mini_mode(self):
        """Mini widget ki [x] dabane par: widget destroy karo, main window restore karo."""
        if self._mini_chat is not None:
            self._mini_chat.destroy()
            self._mini_chat = None
        self.deiconify()
        self.lift()

    def _copy_json(self):
        """JSON clipboard mein copy karo."""
        if not self._current_tree:
            return
        self.clipboard_clear()
        self.clipboard_append(json.dumps(self._current_tree, indent=2))
        self._log("Copy", "JSON copied to clipboard")

    def _clear_results(self):
        self._elements = []
        self._current_tree = {}
        for widget in self._el_container.winfo_children():
            widget.destroy()
        self._update_json({})
        self._el_count_label.config(text="0 elements")
        self._status_bar.set_count(0)
        self._log("Clear", "Results cleared")

    def _clear_log(self):
        self._log_text.config(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.config(state="disabled")

    # ─── JSON Display ─────────────────────────────────────────────────────────

    def _update_json(self, data: dict):
        self._json_text.config(state="normal")
        self._json_text.delete("1.0", "end")
        text = json.dumps(data, indent=2, ensure_ascii=False)
        self._json_text.insert("1.0", text)
        self._json_text.config(state="disabled")

    # ─── Logging ──────────────────────────────────────────────────────────────

    def _log(self, category: str, message: str):
        timestamp = time.strftime("%H:%M:%S")
        line = f"[{timestamp}] [{category}] {message}\n"

        self._log_text.config(state="normal")
        self._log_text.insert("end", line)
        self._log_text.see("end")
        self._log_text.config(state="disabled")

    # ─── Admin Status ─────────────────────────────────────────────────────────

    def _update_admin_status(self):
        report = check_and_report()
        if report["is_admin"]:
            self._admin_badge.config(
                text="🔒 ADMIN MODE",
                bg=COLORS["accent_green"], fg=COLORS["bg_dark"]
            )
        else:
            self._admin_badge.config(
                text="⚠ USER MODE",
                bg=COLORS["accent_yellow"], fg=COLORS["bg_dark"]
            )
        self._status_bar.set_admin(report["is_admin"])
        self._log("Admin", report["status"] + f" | PID: {report['pid']}")

    # ─── Emergency Stop ──────────────────────────────────────────────────────

    def _on_emergency_stop(self):
        self.after(0, self._show_emergency_dialog)

    def _show_emergency_dialog(self):
        self._log("⚠ EMERGENCY", "Mouse corner detected — automation STOPPED!")
        result = messagebox.askyesno(
            "Emergency Stop",
            "🚨 Emergency Stop!\n\nAutomation ruk gayi.\n\nKya aap dobara enable karna chahte hain?"
        )
        if result:
            self._bot.reset_emergency_stop()
            self._log("System", "Automation re-enabled")

    # ─── Cursor Tracker ───────────────────────────────────────────────────────

    def _start_cursor_tracker(self):
        def track():
            while True:
                try:
                    pos = self._bot.get_cursor_position()
                    self.after(0, lambda p=pos: self._status_bar.set_cursor(p[0], p[1]))
                except Exception:
                    pass
                time.sleep(0.3)

        threading.Thread(target=track, daemon=True).start()

    # ─── Scroll ──────────────────────────────────────────────────────────────

    def _on_mousewheel(self, event):
        self._canvas_frame.yview_scroll(int(-1 * (event.delta / 120)), "units")
