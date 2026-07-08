"""
Module 4: Command Executor — AI Action Protocol
-------------------------------------------------
AI / user JSON commands ko mouse/keyboard actions mein convert karta hai.

JSON format:
{
  "actions": [
    {"action": "click", "x": 100, "y": 200},
    {"action": "click_element", "element_id": 5},
    {"action": "click_text", "text": "Publish", "source": "OCR"},
    {"action": "type", "text": "hello world"},
    {"action": "hotkey", "keys": ["ctrl", "s"]},
    {"action": "press", "key": "enter"},
    {"action": "scroll", "x": 500, "y": 500, "amount": 5, "direction": "down"},
    {"action": "move", "x": 100, "y": 200},
    {"action": "drag", "from_x": 100, "from_y": 200, "to_x": 300, "to_y": 400},
    {"action": "wait", "seconds": 1.0},
    {"action": "scan", "mode": "fast"},
    {"action": "scan_fullscreen", "mode": "deep"},
    {"action": "scan_taskbar", "mode": "deep"}
  ]
}

Usage:
    from modules.command_executor import CommandExecutor
    executor = CommandExecutor(bot, scraper)
    result = executor.execute_file("command.json")
    # ya
    result = executor.execute_json(json_string)
"""

from __future__ import annotations

import json
import time
import os
from typing import Optional, Callable

from modules.input_automation import InputAutomation


class CommandExecutor:
    """
    JSON command protocol executor.
    """

    def __init__(
        self,
        bot: InputAutomation,
        scraper=None,
        on_log: Optional[Callable[[str, str], None]] = None,
    ):
        self.bot = bot
        self.scraper = scraper
        self._on_log = on_log
        self._last_tree: dict = {}

    def _log(self, category: str, message: str):
        if self._on_log:
            self._on_log(category, message)
        else:
            print(f"[{category}] {message}")

    def set_last_tree(self, tree: dict):
        """Latest UI tree set karo — click_text / click_element ke liye."""
        self._last_tree = tree or {}

    def execute_file(self, filepath: str) -> dict:
        """JSON file load karke execute karo."""
        abs_path = os.path.abspath(filepath)
        with open(abs_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self._log("Command", f"Loaded JSON: {abs_path}")
        return self.execute_data(data)

    def execute_json(self, text: str) -> dict:
        """JSON string execute karo."""
        data = json.loads(text)
        return self.execute_data(data)

    def execute_data(self, data: dict) -> dict:
        """
        Dict format command execute karo.
        Returns summary dict with results.
        """
        actions = data.get("actions", [])
        if not isinstance(actions, list):
            raise ValueError("JSON mein 'actions' key list honi chahiye")

        results = []
        executed = 0
        failed = 0
        skipped = 0

        self._log("Command", f"Executing {len(actions)} actions...")

        for i, action in enumerate(actions, start=1):
            if self.bot.is_stopped:
                self._log("Command", "Emergency stop — aborting sequence")
                skipped += len(actions) - i + 1
                break

            try:
                result = self._execute_single_action(action)
                results.append(result)
                if result.get("status") in ("success", "done"):
                    executed += 1
                elif result.get("status") == "skipped":
                    skipped += 1
                else:
                    failed += 1
            except Exception as e:
                self._log("Command", f"Action {i} error: {e}")
                results.append({"action": action.get("action"), "status": "error", "error": str(e)})
                failed += 1

            # Delay between actions (default 0.2s)
            delay = action.get("delay_after", 0.2)
            if delay > 0:
                time.sleep(delay)

        summary = {
            "total": len(actions),
            "executed": executed,
            "failed": failed,
            "skipped": skipped,
            "emergency_stopped": self.bot.is_stopped,
            "results": results,
        }
        self._log("Command", f"Done: {executed} OK, {failed} fail, {skipped} skipped")
        return summary

    def _execute_single_action(self, action: dict) -> dict:
        """Single action dispatch."""
        action_type = action.get("action", "").lower()
        self._log("Action", f"→ {action_type}")

        # ─── Mouse actions ────────────────────────────────────────────────────
        if action_type == "click":
            x, y = action["x"], action["y"]
            res = self.bot.click(x, y, action.get("button", "left"))
            return {"action": "click", "status": res.get("status"), "x": x, "y": y}

        if action_type == "right_click":
            x, y = action["x"], action["y"]
            res = self.bot.right_click(x, y)
            return {"action": "right_click", "status": res.get("status"), "x": x, "y": y}

        if action_type == "double_click":
            x, y = action["x"], action["y"]
            res = self.bot.double_click(x, y)
            return {"action": "double_click", "status": res.get("status"), "x": x, "y": y}

        if action_type == "move":
            x, y = action["x"], action["y"]
            res = self.bot.move(x, y)
            return {"action": "move", "status": res.get("status"), "x": x, "y": y}

        if action_type == "drag":
            res = self.bot.drag(
                action["from_x"], action["from_y"],
                action["to_x"], action["to_y"]
            )
            return {"action": "drag", "status": res.get("status")}

        if action_type == "scroll":
            res = self.bot.scroll(
                action["x"], action["y"],
                action.get("amount", 3),
                action.get("direction", "down")
            )
            return {"action": "scroll", "status": res.get("status")}

        # ─── Keyboard actions ─────────────────────────────────────────────────
        if action_type == "type":
            res = self.bot.type_text(action["text"], action.get("clear_first", False))
            return {"action": "type", "status": res.get("status"), "text": action["text"]}

        if action_type == "hotkey":
            keys = action["keys"]
            res = self.bot.hotkey(*keys)
            return {"action": "hotkey", "status": res.get("status"), "keys": keys}

        if action_type == "press":
            res = self.bot.press_key(action["key"])
            return {"action": "press", "status": res.get("status"), "key": action["key"]}

        # ─── Smart element actions (need latest UI tree) ────────────────────
        if action_type == "click_element":
            element = self._find_element_by_id(action["element_id"])
            if not element:
                return {"action": "click_element", "status": "error",
                        "error": f"element_id {action['element_id']} not found"}
            res = self.bot.execute_from_element(element, "click")
            return {"action": "click_element", "status": res.get("status"),
                    "element_id": action["element_id"]}

        if action_type == "click_text":
            element = self._find_element_by_text(
                action["text"],
                source=action.get("source"),
                case_sensitive=action.get("case_sensitive", False)
            )
            if not element:
                return {"action": "click_text", "status": "error",
                        "error": f"text '{action['text']}' not found"}
            res = self.bot.execute_from_element(element, "click")
            return {"action": "click_text", "status": res.get("status"),
                    "text": action["text"], "matched_name": element.get("name")}

        # ─── Scan actions ────────────────────────────────────────────────────
        if action_type in ("scan", "scan_active"):
            return self._run_scan("active_window", action.get("mode", "fast"))

        if action_type == "scan_fullscreen":
            return self._run_scan("full_screen", action.get("mode", "fast"))

        if action_type == "scan_taskbar":
            return self._run_scan("taskbar", action.get("mode", "fast"))

        # ─── Utility ──────────────────────────────────────────────────────────
        if action_type == "wait":
            seconds = action.get("seconds", 1.0)
            self._log("Action", f"wait {seconds}s")
            time.sleep(seconds)
            return {"action": "wait", "status": "done", "seconds": seconds}

        return {"action": action_type, "status": "unknown",
                "error": f"Unknown action type: {action_type}"}

    def _run_scan(self, mode_name: str, mode: str) -> dict:
        """Internal scan action — updates _last_tree."""
        if not self.scraper:
            return {"action": f"scan_{mode_name}", "status": "error",
                    "error": "No scraper attached to executor"}

        fast = (mode == "fast")
        tree = self.scraper.capture(mode=mode_name, fast=fast)
        self._last_tree = tree
        self._log("Scan",
            f"{mode_name} scan: {tree['element_count']} elements  "
            f"({tree['capture_time_ms']:.0f}ms)")
        return {
            "action": f"scan_{mode_name}",
            "status": "done",
            "mode": mode_name,
            "element_count": tree.get("element_count", 0),
            "capture_time_ms": tree.get("capture_time_ms", 0),
        }

    def _find_element_by_id(self, element_id: int) -> Optional[dict]:
        for el in self._last_tree.get("elements", []):
            if el.get("element_id") == element_id:
                return el
        return None

    def _find_element_by_text(
        self,
        text: str,
        source: Optional[str] = None,
        case_sensitive: bool = False,
    ) -> Optional[dict]:
        target = text if case_sensitive else text.lower()
        best = None
        best_conf = 0.0

        for el in self._last_tree.get("elements", []):
            if source and el.get("source") != source:
                continue

            name = el.get("name", "")
            compare = name if case_sensitive else name.lower()

            # Exact match preferred
            if target == compare:
                conf = el.get("confidence", 1.0) or 1.0
                if best is None or conf > best_conf:
                    best = el
                    best_conf = conf
            # Substring match fallback
            elif best is None and target in compare:
                best = el

        return best


def validate_command_json(data: dict) -> tuple[bool, list[str]]:
    """JSON command ko validate karo. Returns (ok, errors)."""
    errors = []
    if not isinstance(data, dict):
        errors.append("Top-level JSON object hona chahiye")
        return False, errors

    actions = data.get("actions")
    if not isinstance(actions, list):
        errors.append("'actions' key list honi chahiye")
        return False, errors

    known_actions = {
        "click", "right_click", "double_click", "move", "drag", "scroll",
        "type", "hotkey", "press", "click_element", "click_text",
        "scan", "scan_active", "scan_fullscreen", "scan_taskbar", "wait",
    }

    def _need_number(prefix, key):
        if key in action and not isinstance(action[key], (int, float)):
            errors.append(f"{prefix} '{key}' number honi chahiye")

    def _need_string(prefix, key):
        if key in action and not isinstance(action[key], str):
            errors.append(f"{prefix} '{key}' string honi chahiye")

    for i, action in enumerate(actions, start=1):
        if not isinstance(action, dict):
            errors.append(f"Action {i}: dict hona chahiye")
            continue
        a_type = action.get("action", "").lower()
        if a_type not in known_actions:
            errors.append(f"Action {i}: unknown action '{a_type}'")
            continue

        prefix = f"Action {i}"

        if a_type in ("click", "right_click", "double_click", "move"):
            for k in ("x", "y"):
                if k not in action:
                    errors.append(f"{prefix}: '{a_type}' needs '{k}'")
                _need_number(prefix, k)
        elif a_type == "drag":
            for k in ("from_x", "from_y", "to_x", "to_y"):
                if k not in action:
                    errors.append(f"{prefix}: 'drag' needs '{k}'")
                _need_number(prefix, k)
        elif a_type == "scroll":
            for k in ("x", "y"):
                if k not in action:
                    errors.append(f"{prefix}: 'scroll' needs '{k}'")
                _need_number(prefix, k)
            if "amount" in action:
                _need_number(prefix, "amount")
            if "direction" in action and action["direction"] not in ("up", "down"):
                errors.append(f"{prefix}: 'direction' 'up' ya 'down' honi chahiye")
        elif a_type == "type":
            if "text" not in action:
                errors.append(f"{prefix}: 'type' needs 'text'")
            _need_string(prefix, "text")
        elif a_type == "hotkey":
            if "keys" not in action or not isinstance(action["keys"], list):
                errors.append(f"{prefix}: 'hotkey' needs 'keys' list")
            elif not all(isinstance(k, str) for k in action["keys"]):
                errors.append(f"{prefix}: 'keys' list mein sirf strings honi chahiye")
        elif a_type == "press":
            if "key" not in action:
                errors.append(f"{prefix}: 'press' needs 'key'")
            _need_string(prefix, "key")
        elif a_type == "click_element":
            if "element_id" not in action:
                errors.append(f"{prefix}: 'click_element' needs 'element_id'")
            elif not isinstance(action["element_id"], int):
                errors.append(f"{prefix}: 'element_id' integer honi chahiye")
        elif a_type == "click_text":
            if "text" not in action:
                errors.append(f"{prefix}: 'click_text' needs 'text'")
            _need_string(prefix, "text")
            if "source" in action and action["source"] not in ("UIA", "OCR"):
                errors.append(f"{prefix}: 'source' 'UIA' ya 'OCR' honi chahiye")
        elif a_type in ("scan", "scan_active", "scan_fullscreen", "scan_taskbar"):
            if "mode" in action and action["mode"] not in ("fast", "deep"):
                errors.append(f"{prefix}: 'mode' 'fast' ya 'deep' honi chahiye")
        elif a_type == "wait":
            if "seconds" not in action:
                errors.append(f"{prefix}: 'wait' needs 'seconds'")
            _need_number(prefix, "seconds")

        # Common delay_after validation
        if "delay_after" in action:
            _need_number(prefix, "delay_after")

    return len(errors) == 0, errors
