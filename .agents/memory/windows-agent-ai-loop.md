---
name: Windows Agent AI Task Loop
description: Architecture decisions for the Windows Control Agent's autonomous AI desktop-control loop (compact prompts, stuck detection, provider abstraction)
---

## Compact Prompt Budget

**Rule:** The per-step prompt sent to the LLM (Gemini or OpenRouter) must stay small (~1500 chars), not a full UIA/OCR element dump.

**Why:** Full-screen element dumps were 12-17k chars/step, which is what caused OpenRouter 402 credit-exhaustion errors (the model tried to request `max_tokens` far beyond what remaining credits could afford). Truncating the prompt and capping `max_output_tokens`/`max_tokens` at ~1024 both keep cost bounded per step.

**How to apply:** When editing the agent loop's prompt builder, keep summarizing screen state (counts, top elements, screen-change indicator) rather than serializing the full element tree.

## Stuck-Loop Detection

**Rule:** Fingerprint each proposed action (e.g., hash of action type + target) and compare against the previous step's fingerprint; if the same action repeats without the element count / screen changing, treat it as stuck and force a different strategy (e.g., broader scan) rather than repeating.

**Why:** The original loop would repeat `click_text` on the same target indefinitely when the click didn't produce a visible effect, burning steps and API credits with no progress.

## Provider Abstraction

**Rule:** `GeminiClient` (google.genai SDK, not the deprecated `google.generativeai`) and `OpenRouterClient` both expose a uniform `model_name` attribute and a single-purpose call method returning a parsed decision dict; `AIAgent` and the GUI (`app.py`) depend only on that shared shape, not on either SDK directly.

**Why:** Lets the Settings dialog and `AIAgent` swap providers at runtime without branching agent logic — provider-specific quirks (deprecated SDK, OpenRouter's OpenAI-compatible schema) stay isolated in the two client modules.

## Verification Constraint

**Note:** `windows-agent/` is Windows-only (pywinauto, winocr, Tkinter) and cannot run in this Linux Replit workspace. Changes here can only be verified via static review + `python -m py_compile` for syntax, never by actually executing the GUI/agent loop.

## ChatSession Keyword Contracts

**Rule:** `ChatSession` methods (e.g. `add_scan`) are the source of truth for keyword argument names; callers in `ai_agent.py` must match exactly (`prev_elements`, not `prev_element_count`).

**Why:** A mismatched kwarg name between the agent loop and `ChatSession` caused a runtime crash on every AI task run — only caught by the user testing on real Windows, since static `py_compile` here doesn't catch kwarg-name mismatches (no call-site type checking without running).

**How to apply:** After editing either `ai_agent.py`'s call sites or `chat_session.py`'s method signatures, grep both files for the method name and diff the parameter names by hand — `py_compile` will not catch this class of bug.

## Mini/Floating Chat Widget

**Rule:** The floating "mini chatbot" (`MiniChatWindow` in `app.py`) is a `tk.Toplevel` created WITHOUT `self.transient(master)`, so it keeps its own independent top-level window state and does not get iconified when the main `ControlAgentApp` window is minimized.

**Why:** The feature requirement is that the mini widget must stay visible and functional on the desktop even after the main window is minimized to the taskbar — calling `transient()` would tie its window-manager state to the parent on some platforms.

## winocr Accuracy on Small/Dense UI Text

**Rule:** When the OCR backend is forced to `winocr` (Windows.Media.Ocr), always upscale the capture ~2x and apply grayscale+contrast+sharpen before recognition — never feed it the raw full-res screenshot for small monospace UI text (chat logs, JSON panels, debug logs).

**Why:** winocr silently drops characters/tokens (e.g. punctuation, `.method()` calls, whole words) on small dense text like 9-11px Consolas on a dark theme — this produced garbled OCR JSON that didn't match the actual screenshot text. Windows' native OCR engine's accuracy scales strongly with rendered glyph height and text/background contrast, unlike EasyOCR/PaddleOCR which tolerate small dense text better but are slower. Since the user requires winocr specifically (no fallback to other engines), preprocessing is the only lever available.

**How to apply:** `ScreenScraper._preprocess_for_winocr` + `ocr_upscale` (default 2.0) in `screen_scraper.py` handle this; keep them in the winocr code path only — EasyOCR/PaddleOCR already downscale for speed on 4K/1080p and don't need this.

## "Task error" Always at Exactly N Steps = Fail-Counter String-Matching Bug

**Rule:** Never detect success/failure by substring-matching a human-readable summary string (e.g. `"fail" in f"{ok} OK, {failed} failed"`). A summary string that always contains the literal word "failed" (even when the count is 0) will match every time, silently miscounting 100% of steps as failures.

**Why:** `WorldState.record_action` in `ai_agent.py` matched `"fail" in result.lower()` against a result string built as `f"{ok} OK, {failed} failed"` — since the template always contains the word "failed" regardless of the actual count, `consecutive_fails` incremented on literally every step, tripping `MAX_CONSECUTIVE_FAILS=6` after exactly 6 steps every single task, no matter how well the task was actually going. This was the true cause of the "Task error — 6 steps" pattern seen across many unrelated task logs; it had nothing to do with the AI/model reasoning quality.

**How to apply:** Pass an explicit boolean (`had_failure`) computed from real counts (e.g. `ok == 0 and failed > 0`, or "no actions returned" treated as a stall) into any fail-counter — never re-derive it from a formatted display string.
