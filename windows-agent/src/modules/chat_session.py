"""
Module: ChatSession — Conversation State + Agent Memory
---------------------------------------------------------
Chat history aur task memory track karta hai.
ai_agent.py isse use karta hai structured events bhejne ke liye.
app.py isse use karta hai chat panel mein messages display karne ke liye.
"""

from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class ChatMessage:
    """Single chat message."""
    role: str           # "user" | "agent" | "system"
    msg_type: str       # "user_task" | "step" | "action" | "done" | "error" | "stuck" | "info"
    text: str
    data: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


class ChatSession:
    """
    Manages conversation + memory across multiple tasks.

    Callers register an `on_message` callback — called every time a new
    message is added so the UI can update without polling.
    """

    def __init__(self, on_message: Optional[Callable[[ChatMessage], None]] = None):
        self._messages: list[ChatMessage] = []
        self._on_message = on_message

        # Agent memory across tasks
        self.memory: dict[str, Any] = {
            "last_task": None,
            "last_result": None,
            "last_steps": 0,
            "important_facts": [],   # list of str — things AI learned
        }

    # ── Public API ─────────────────────────────────────────────────────────────

    @property
    def history(self) -> list["ChatMessage"]:
        """Read-only view of all messages emitted so far this session."""
        return list(self._messages)

    def add_user_task(self, task: str):
        self._emit("user", "user_task", f"► {task}", {"task": task})

    def add_step(self, step: int, max_steps: int, reasoning: str,
                 goal_check: str = "", mode: str = ""):
        text = f"◆ Step {step}/{max_steps}"
        if mode:
            text += f" [{mode}]"
        if reasoning:
            text += f"\n  {reasoning}"
        if goal_check:
            text += f"\n  ✓ {goal_check}"
        self._emit("agent", "step", text,
                   {"step": step, "reasoning": reasoning, "goal_check": goal_check})

    def add_scan(self, step: int, mode: str, elements: int,
                 changed: bool, prev_elements: int = 0):
        change_str = ""
        if prev_elements:
            diff = elements - prev_elements
            change_str = f" {'▲' if diff > 0 else '▼' if diff < 0 else '─'}{abs(diff)}"
        text = f"  📷 Scan {mode} → {elements}{change_str} elements"
        if prev_elements and not changed:
            text += "  [SAME SCREEN]"
        self._emit("agent", "info", text,
                   {"step": step, "elements": elements, "changed": changed})

    def add_actions(self, step: int, actions: list[dict], ok: int, failed: int):
        parts = []
        for a in actions[:5]:
            act = a.get("action", "?")
            detail = (a.get("text") or a.get("element_id") or
                      a.get("keys") or a.get("key") or "")
            if detail:
                parts.append(f"{act}({str(detail)[:20]})")
            else:
                parts.append(act)
        acts_str = " → ".join(parts) or "(no actions)"
        result_str = f"✓ {ok} OK" if not failed else f"✓ {ok} OK  ✗ {failed} failed"
        self._emit("agent", "action",
                   f"  {acts_str}\n  {result_str}",
                   {"step": step, "ok": ok, "failed": failed})

    def add_stuck(self, step: int, count: int, same_action: str):
        text = (f"  ⚠ STUCK ×{count}: Same action '{same_action}' repeated with no "
                f"screen change — forcing different strategy")
        self._emit("agent", "stuck", text, {"step": step, "count": count})

    def add_done(self, steps: int, elapsed: float, status: str = "done"):
        icons = {"done": "✔", "stopped": "⏹", "max_steps_reached": "⏱",
                 "error": "✖", "ai_refused": "✖"}
        icon = icons.get(status, "•")
        text = f"{icon} Task {status} — {steps} steps, {elapsed:.1f}s"
        self._emit("agent", "done", text,
                   {"steps": steps, "elapsed": elapsed, "status": status})
        # Save to memory
        self.memory["last_result"] = status
        self.memory["last_steps"] = steps

    def add_error(self, message: str):
        self._emit("agent", "error", f"  ✖ {message}", {"error": message})

    def add_info(self, message: str):
        self._emit("system", "info", f"  {message}", {})

    def set_task(self, task: str):
        self.memory["last_task"] = task

    def get_context_for_ai(self) -> str:
        """
        Last 2 task summaries as compact context string for AI memory section.
        Keeps prompt small.
        """
        parts = []
        if self.memory.get("last_task"):
            parts.append(f"PREV TASK: {self.memory['last_task']}")
        if self.memory.get("last_result"):
            parts.append(f"PREV RESULT: {self.memory['last_result']} "
                         f"({self.memory.get('last_steps', '?')} steps)")
        facts = self.memory.get("important_facts", [])[-3:]
        if facts:
            parts.append("MEMORY: " + " | ".join(facts))
        return "\n".join(parts)

    def learn(self, fact: str):
        """Store a key fact from the current task for future context."""
        if fact and fact not in self.memory["important_facts"]:
            self.memory["important_facts"].append(fact)
            # Keep only last 10 facts
            self.memory["important_facts"] = self.memory["important_facts"][-10:]

    @property
    def messages(self) -> list[ChatMessage]:
        return list(self._messages)

    # ── Internal ───────────────────────────────────────────────────────────────

    def _emit(self, role: str, msg_type: str, text: str, data: dict):
        msg = ChatMessage(role=role, msg_type=msg_type, text=text, data=data)
        self._messages.append(msg)
        if self._on_message:
            self._on_message(msg)
