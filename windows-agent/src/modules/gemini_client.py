"""
Module 6: Gemini AI Client — google.genai SDK (new, non-deprecated)
---------------------------------------------------------------------
google.generativeai (deprecated) → google.genai (current)

Compact prompt interface: client.call(prompt_text) → dict
The prompt is built by ai_agent.py — client just sends + parses.

Install:
    pip install google-genai
"""

from __future__ import annotations

import json
import re
from typing import Optional

try:
    from google import genai
    from google.genai import types as genai_types
    GENAI_SDK_OK = True
except ImportError:
    GENAI_SDK_OK = False

from modules.agent_config import get_gemini_api_key

DEFAULT_MODEL = "gemini-2.0-flash"

# Compact system prompt — AI gets context from the user prompt, not here.
# This just sets the role and enforces JSON output format.
_SYSTEM_PROMPT = """You are an autonomous Windows Desktop AI Agent.
You control a real Windows PC by returning JSON action commands.

RESPONSE FORMAT — strict JSON, NO markdown, NO extra text:
{
  "reasoning": "1-line: what you see and why these actions",
  "actions": [ ...1-3 actions max... ],
  "done": false,
  "goal_check": "specific evidence on screen proving task progress",
  "scan_next": "full_screen"
}

ACTION FORMATS:
  Mouse:    {"action":"click","x":int,"y":int}
            {"action":"double_click","x":int,"y":int}
            {"action":"right_click","x":int,"y":int}
            {"action":"drag","from_x":int,"from_y":int,"to_x":int,"to_y":int}
            {"action":"scroll","x":int,"y":int,"amount":int,"direction":"up"|"down"}
  Smart:    {"action":"click_element","element_id":int}
            {"action":"click_text","text":"exact","source":"OCR"|"UIA"}
  Keyboard: {"action":"type","text":"string","clear_first":false}
            {"action":"hotkey","keys":["ctrl","t"]}
            {"action":"press","key":"enter"}
  Wait:     {"action":"wait","seconds":1.0}

RULES:
1. Prefer click_element[id] or click_text over raw x,y coords.
2. 1-3 actions per step — screen rescans after each step automatically.
3. After opening menu/dialog/page: add {"action":"wait","seconds":1.0}.
4. If STUCK (screen not changing): try Win key search, hotkey, or different element.
5. done=true ONLY when task is visually confirmed complete.
6. scan_next: "full_screen"(default) | "active_window"(focused app) | "taskbar"
"""


class GeminiClient:
    """Gemini API wrapper — compact prompt → action JSON."""

    def __init__(self, api_key: Optional[str] = None, model: str = DEFAULT_MODEL):
        if not GENAI_SDK_OK:
            raise RuntimeError(
                "google-genai nahi mila. Install karo:\n"
                "pip install google-genai"
            )

        key = api_key or get_gemini_api_key()
        if not key:
            raise RuntimeError(
                "Gemini API key nahi mili.\n"
                "GUI Settings mein daalo, ya GEMINI_API_KEY env var set karo."
            )

        self._client = genai.Client(api_key=key)
        self.model_name = model

    def call(self, prompt_text: str) -> dict:
        """
        Send a compact prompt (built by ai_agent.py) and get action JSON back.
        Returns dict: {reasoning, actions, done, goal_check, scan_next, error?}
        """
        try:
            response = self._client.models.generate_content(
                model=self.model_name,
                contents=prompt_text,
                config=genai_types.GenerateContentConfig(
                    system_instruction=_SYSTEM_PROMPT,
                    temperature=0.1,
                    response_mime_type="application/json",
                    max_output_tokens=1024,
                ),
            )
            return self._parse(response.text or "")

        except Exception as e:
            err = str(e)
            # Helpful diagnosis for common errors
            if "API_KEY_INVALID" in err or "PERMISSION_DENIED" in err:
                msg = f"Gemini key invalid: {err}"
            elif "QUOTA_EXCEEDED" in err or "Resource has been exhausted" in err:
                msg = f"Gemini quota exhausted: {err}"
            elif "SAFETY" in err:
                msg = f"Gemini safety block: {err}"
            else:
                msg = f"Gemini error: {err}"
            return {"actions": [], "done": True, "error": msg}

    # Keep old interface working (backward compat)
    def decide_next_actions(
        self,
        task: str,
        ui_tree: dict,
        history: Optional[list] = None,
        step: int = 1,
        max_steps: int = 15,
    ) -> dict:
        """Legacy interface — use call() with compact prompt instead."""
        from modules.ai_agent import _build_compact_prompt
        prompt = _build_compact_prompt(task, ui_tree, history or [], step, max_steps, 0)
        return self.call(prompt)

    @staticmethod
    def _parse(text: str) -> dict:
        """Extract JSON from response — handles markdown fences."""
        cleaned = text.strip()
        # Remove ```json ... ``` fences (greedy to capture nested objects)
        fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
        if fence:
            cleaned = fence.group(1)

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as e:
            return {
                "actions": [], "done": True,
                "error": f"Gemini JSON parse failed: {e}",
                "raw": text[:300],
            }

        if not isinstance(data, dict):
            return {"actions": [], "done": True, "error": "Gemini: non-dict response"}

        data.setdefault("actions", [])
        data.setdefault("done", False)
        return data
