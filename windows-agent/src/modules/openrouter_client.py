"""
Module 8: OpenRouter AI Client — OpenAI-compatible API
--------------------------------------------------------
OpenRouter (openrouter.ai) ke through koi bhi LLM use karo —
Gemini, Claude, GPT-4o, Llama, etc. sab ek hi API key se.

OpenRouter OpenAI-compatible API deta hai, isliye `openai` Python SDK
base_url override karke use karta hoon.

Required setup:
    pip install openai

API key kabhi source code mein nahi likhi jaati — modules/agent_config.py
se (env var OPENROUTER_API_KEY ya local config file) load hoti hai.

OpenRouter requires these extra headers for app attribution:
    HTTP-Referer: <site url>
    X-OpenRouter-Title: <app name>

Same interface hai jaise GeminiClient, isliye AIAgent donon se kaam karta hai.
"""

from __future__ import annotations

import json
import re
import traceback
from typing import Optional, Callable

try:
    from openai import OpenAI, APIError, APIStatusError
    OPENAI_SDK_OK = True
except ImportError:
    OPENAI_SDK_OK = False
    APIError = Exception
    APIStatusError = Exception

from modules.agent_config import (
    get_openrouter_api_key,
    get_openrouter_model,
    OPENROUTER_DEFAULT_MODEL,
)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
APP_NAME = "Windows Control Agent"
APP_URL = "https://github.com/"

_SYSTEM_PROMPT = """You are an autonomous Windows Desktop AI Agent.

Each step you receive:
- screen_elements: UI elements from full-screen OCR+UIA scan (id, type, name, bbox coords, clickable flag)
- task: the goal to accomplish
- step: current step number / max steps
- history: previous steps summary

You MUST return ONLY a strict JSON object — NO markdown, NO extra text:
{
  "reasoning": "brief: what you see, what you will do and why",
  "actions": [ ... ],
  "done": false,
  "scan_next": "full_screen"
}

═══════════════════════════════════════════
ACTIONS — exact formats:
═══════════════════════════════════════════

MOUSE:
  {"action": "click",        "x": int, "y": int}
  {"action": "double_click", "x": int, "y": int}
  {"action": "right_click",  "x": int, "y": int}
  {"action": "move",         "x": int, "y": int}
  {"action": "drag",         "from_x": int, "from_y": int, "to_x": int, "to_y": int}
  {"action": "scroll",       "x": int, "y": int, "amount": int, "direction": "up"|"down"}

SMART TARGETING (prefer these over raw coords when element is in JSON):
  {"action": "click_element", "element_id": int}
  {"action": "click_text",    "text": "exact text", "source": "OCR"|"UIA"}

KEYBOARD:
  {"action": "type",   "text": "string to type", "clear_first": false}
  {"action": "hotkey", "keys": ["ctrl", "t"]}
  {"action": "press",  "key": "enter"}

WAIT (use after actions that open menus, dialogs, pages — let UI settle):
  {"action": "wait", "seconds": 1.5}

SCAN CONTROL (use mid-step if you need fresh screen data before next action):
  {"action": "scan_fullscreen", "mode": "deep"}
  {"action": "scan_active",     "mode": "deep"}
  {"action": "scan_taskbar",    "mode": "deep"}

═══════════════════════════════════════════
RESPONSE FIELDS:
═══════════════════════════════════════════

"reasoning"  (required): What you see on screen + why you chose these actions. Be brief.
"actions"    (required): List of 1-5 actions. EMPTY LIST [] is valid (if just waiting).
"done"       (required): true only when the ENTIRE task is fully complete.
"scan_next"  (optional): Which scan for the NEXT step — "full_screen" | "active_window" | "taskbar"
                         Default is full_screen. Use "active_window" when focused on one app.
"error"      (optional): Set this INSTEAD of actions if task is impossible.

═══════════════════════════════════════════
STRATEGY RULES:
═══════════════════════════════════════════

1. PREFER click_text / click_element over raw x,y — element IDs are reliable.
2. Send 1-5 actions per step. System auto-rescans after each step.
3. After click that opens menu/dialog/new tab: add {"action": "wait", "seconds": 1.0}
4. To open Chrome: look for Chrome in taskbar OCR elements, click_text "Google Chrome".
   If not visible, use hotkey ["meta", "s"] to open search, type "chrome", press enter.
5. To open YouTube in Chrome: after Chrome opens, click address bar, type "youtube.com", press enter.
6. If previous step failed: try a different element or approach — never repeat same failed action.
7. DONE condition: task is visually confirmed complete (you can see the result on screen).
8. Coordinates in bbox: {"x": left, "y": top, "width": w, "height": h}
   Click center = x + width/2, y + height/2

WHEN STUCK: use {"action": "hotkey", "keys": ["win"]} to open Start Menu,
then type the app name, then press enter — works for any app.
"""


def _mask_key(key: str) -> str:
    """API key ka last 4 characters dikhao, baaki mask karo."""
    if not key:
        return "<empty>"
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "..." + key[-4:]


class OpenRouterClient:
    """OpenRouter API ka wrapper — same interface as GeminiClient."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        on_log: Optional[Callable[[str, str], None]] = None,
    ):
        if not OPENAI_SDK_OK:
            raise RuntimeError(
                "openai package installed nahi hai. "
                "pip install openai"
            )

        key = api_key or get_openrouter_api_key()
        if not key:
            raise RuntimeError(
                "OpenRouter API key nahi mili. GUI Settings mein daalo, ya "
                "OPENROUTER_API_KEY environment variable set karo."
            )

        self.model_name = model or get_openrouter_model()
        self._on_log = on_log
        self._api_key = key
        self._client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=key,
            default_headers={
                "HTTP-Referer": APP_URL,
                "X-OpenRouter-Title": APP_NAME,
                "X-Title": APP_NAME,
            },
        )
        self._log(
            "OpenRouter",
            f"Client initialized — model={self.model_name}, key={_mask_key(key)}, "
            f"base_url={OPENROUTER_BASE_URL}, headers=HTTP-Referer/X-OpenRouter-Title"
        )

    def _log(self, category: str, message: str):
        if self._on_log:
            self._on_log(category, message)
        else:
            print(f"[{category}] {message}")

    def _log_error(self, label: str, exc: Exception) -> str:
        """
        Exception se detailed debug string banao.
        OpenAI SDK error body bhi extract karo.
        """
        lines = [f"{label}: {type(exc).__name__}: {exc}"]

        # OpenAI SDK ke APIStatusError se response body nikaalo
        body = None
        if hasattr(exc, "response") and exc.response is not None:
            try:
                body = exc.response.text
            except Exception:
                pass
        if not body and hasattr(exc, "body"):
            try:
                body = json.dumps(exc.body) if exc.body else None
            except Exception:
                body = str(exc.body)
        if not body and hasattr(exc, "message"):
            body = str(exc.message)

        if body:
            lines.append(f"Response body: {body}")

        # status code
        code = None
        if hasattr(exc, "status_code"):
            code = exc.status_code
        elif hasattr(exc, "code"):
            code = exc.code
        if code:
            lines.append(f"HTTP status: {code}")

        # OpenRouter-specific error interpretation
        if code == 401:
            lines.append(
                "Diagnosis: 401 'User not found' usually means the OpenRouter API key is "
                "invalid, expired, or was deleted. Go to openrouter.ai/keys and create a fresh key."
            )
        elif code == 402:
            lines.append(
                "Diagnosis: 402 means account/API key ke paas credits nahi hain. "
                "OpenRouter dashboard mein credits add karo."
            )
        elif code == 429:
            lines.append(
                "Diagnosis: 429 rate limit hit. Thodi der ruko ya paid model use karo."
            )

        # traceback (last 5 frames) — detailed log ke liye
        tb = traceback.format_exc().strip()
        if tb and tb != "NoneType: None":
            lines.append("Traceback (last 5 lines):")
            lines.extend(tb.splitlines()[-5:])

        full = "\n  · ".join(lines)
        self._log("OpenRouter", full)
        return full

    def verify_key(self) -> dict:
        """
        OpenRouter API key validate karo by calling /models (cheap endpoint).
        Returns dict: {"ok": bool, "status": "...", "details": "..."}
        """
        self._log("OpenRouter", f"Verifying API key: {_mask_key(self._api_key)}")
        try:
            # /models is lightweight and does not consume credits
            models = self._client.models.list()
            count = len(getattr(models, "data", []) or [])
            self._log("OpenRouter", f"Key verification OK — /models returned {count} models")
            return {
                "ok": True,
                "status": "ok",
                "details": f"API key valid. {count} models available.",
            }
        except Exception as e:
            details = self._log_error("Key verification failed", e)
            return {
                "ok": False,
                "status": "error",
                "details": details,
            }

    def call(self, prompt_text: str) -> dict:
        """
        PRIMARY method — compact prompt (built by ai_agent._build_compact_prompt) → JSON.

        max_tokens=1024 prevents 402 "not enough credits" on large models.
        Falls back from json_object mode to plain text if model doesn't support it.
        """
        self._log("OpenRouter",
                  f"call() model={self.model_name}, chars={len(prompt_text)}")

        raw_text = None
        for attempt, use_json_fmt in enumerate([True, False]):
            kwargs: dict = {
                "model":       self.model_name,
                "messages":    [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user",   "content": prompt_text},
                ],
                "temperature": 0.1,
                "max_tokens":  1024,   # ← Stops 402 "max_tokens too large" errors
            }
            if use_json_fmt:
                kwargs["response_format"] = {"type": "json_object"}

            try:
                response = self._client.chat.completions.create(**kwargs)
                raw_text = (response.choices[0].message.content or "").strip()
                usage    = getattr(response, "usage", None)
                tok_info = ""
                if usage:
                    tok_info = (f" tok={getattr(usage,'prompt_tokens','?')}"
                                f"+{getattr(usage,'completion_tokens','?')}")
                self._log("OpenRouter",
                          f"← attempt={attempt+1} json={use_json_fmt}{tok_info}"
                          f" raw={len(raw_text)}")
                if raw_text:
                    break
                if use_json_fmt:
                    self._log("OpenRouter",
                              "Empty with json_object — retrying plain text ...")
            except Exception as e:
                self._log_error(
                    f"call() failed (attempt {attempt+1}, json={use_json_fmt})", e)
                if attempt == 0:
                    self._log("OpenRouter", "Retrying without response_format ...")
                    continue
                return {
                    "actions": [], "done": True,
                    "error": f"OpenRouter error after 2 attempts: {e}",
                }

        if not raw_text:
            return {
                "actions": [], "done": True,
                "error": "OpenRouter empty response on both attempts",
            }
        return self._parse_response(raw_text)

    def decide_next_actions(
        self,
        task: str,
        ui_tree: dict,
        history: Optional[list[dict]] = None,
        step: int = 1,
        max_steps: int = 15,
    ) -> dict:
        """Legacy interface — builds compact prompt then calls call()."""
        from modules.ai_agent import _build_compact_prompt
        prompt = _build_compact_prompt(task, ui_tree, history or [], step, max_steps, 0)
        return self.call(prompt)

    @staticmethod
    def _parse_response(text: str) -> dict:
        """Response se JSON nikaalo (markdown fences hata ke)."""
        cleaned = text.strip()
        fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
        if fence_match:
            cleaned = fence_match.group(1)

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as e:
            return {
                "actions": [],
                "done": True,
                "error": f"OpenRouter response invalid JSON: {e}",
                "raw": text[:500],
            }

        if not isinstance(data, dict):
            return {"actions": [], "done": True, "error": "OpenRouter response object nahi tha"}

        data.setdefault("actions", [])
        data.setdefault("done", False)
        return data
