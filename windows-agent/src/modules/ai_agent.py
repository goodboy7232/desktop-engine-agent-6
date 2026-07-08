"""
Module 7: AI Agent Loop v2 — Planner + World State + Verification
---------------------------------------------------------------
Architecture (one-time plan, stateful execution):
  1. Planner → generates subgoals once at task start
  2. Loop:
     a. Scan → build WorldState
     b. Verify previous action result (screen changed?)
     c. Build prompt (goal + plan + state + screen + HARD RULES)
     d. Ask AI → decision
     e. Execute
     f. Update state, track retries per strategy
     g. Check terminal conditions (done, stuck, failed)

Key improvements over v1:
  • One-time planner (not per-step replanning)
  • WorldState remembers accomplishments (Chrome already open)
  • Hard rules IN PROMPT: max 2 retries, no OCR inference, verify before success
  • Action verification: expected change vs actual screen change
  • No fixed step limit (agent decides done/stuck); safety caps prevent infinite loops
  • Per-strategy retry tracking
"""

from __future__ import annotations

import time
import traceback
from typing import Callable, Optional

from modules.screen_scraper import ScreenScraper
from modules.command_executor import CommandExecutor
from modules.chat_session import ChatSession


# ── COM init (WinRT / pywinauto thread safety) ────────────────────────────────
def _com_init() -> bool:
    try:
        import pythoncom
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        return True
    except Exception:
        return False


def _com_uninit(was_init: bool):
    if not was_init:
        return
    try:
        import pythoncom
        pythoncom.CoUninitialize()
    except Exception:
        pass


# ── World State ────────────────────────────────────────────────────────────────
class WorldState:
    """
    Persistent state across the entire task.
    Remembers: completed subgoals, failed strategies, current app/window,
    screen-change history, whether browser was ever seen.
    """

    def __init__(self):
        self.active_window: str | None = None
        self.active_app: str | None = None
        self.completed_subgoals: list[str] = []
        self.pending_subgoals: list[str] = []
        self.failed_strategies: dict[str, int] = {}   # strategy_name -> fail_count
        self.last_strategy: str = ""
        self.last_actions: list[dict] = []
        self.last_action_result: str = ""
        self.same_screen_count: int = 0
        self.consecutive_fails: int = 0
        self.total_steps: int = 0
        self.element_count_history: list[int] = []
        self.ever_saw_chrome: bool = False
        self.ever_saw_browser: bool = False

    def record_screen(self, window_title: str, element_count: int):
        self.active_window = window_title
        self.element_count_history.append(element_count)
        if len(self.element_count_history) > 5:
            self.element_count_history.pop(0)

    def record_action(self, actions: list[dict], strategy: str, result: str,
                       had_failure: bool = False):
        self.last_actions = list(actions)
        self.last_strategy = strategy
        self.last_action_result = result
        self.total_steps += 1
        if had_failure:
            self.consecutive_fails += 1
            self.failed_strategies[strategy] = self.failed_strategies.get(strategy, 0) + 1
        else:
            self.consecutive_fails = 0

    def record_same_screen(self, is_same: bool):
        if is_same:
            self.same_screen_count += 1
        else:
            self.same_screen_count = 0

    def mark_subgoal_done(self, subgoal: str):
        if subgoal in self.pending_subgoals:
            self.pending_subgoals.remove(subgoal)
        if subgoal not in self.completed_subgoals:
            self.completed_subgoals.append(subgoal)

    def is_strategy_exhausted(self, strategy: str, max_retries: int = 2) -> bool:
        return self.failed_strategies.get(strategy, 0) >= max_retries

    def get_state_summary(self) -> str:
        lines = [
            f"Window: {self.active_window or '?'}",
            f"Done: {', '.join(self.completed_subgoals) or '(none)'}",
            f"Pending: {', '.join(self.pending_subgoals) or '(none)'}",
            f"Strategy: {self.last_strategy or '(none)'}",
            f"Last result: {self.last_action_result}",
            f"Same screen ×{self.same_screen_count} | Fails ×{self.consecutive_fails}",
        ]
        return "\n".join(lines)


# ── Planner ────────────────────────────────────────────────────────────────────
class Planner:
    """
    One-time high-level planner.
    Asks the AI once at task start to create a list of subgoals.
    After that, the agent only asks "what's the next action?" per step.
    """

    def __init__(self, ai_client, task: str, on_log=None):
        self.task = task
        self.subgoals: list[str] = []
        self._generate(ai_client, on_log)

    def _generate(self, ai_client, on_log):
        prompt = (
            f"You are a desktop automation planner. Break this task into 3-6 simple subgoals.\n"
            f"Each subgoal should be one concrete action the computer can perform.\n"
            f"Task: {self.task}\n"
            f"Return JSON only:\n"
            f'{{"subgoals":["subgoal 1","subgoal 2",...]}}'
        )
        if on_log:
            on_log("Planner", f"Generating plan for: {self.task}")
        try:
            result = ai_client.call(prompt)
            goals = result.get("subgoals", [])
            if isinstance(goals, list) and goals:
                self.subgoals = [str(g) for g in goals]
            else:
                self.subgoals = [self.task]
        except Exception as e:
            if on_log:
                on_log("Planner", f"Plan generation failed: {e}")
            self.subgoals = [self.task]

    @property
    def pending(self) -> list[str]:
        return list(self.subgoals)

    def format_for_prompt(self, completed: list[str]) -> str:
        lines = []
        for i, g in enumerate(self.subgoals, 1):
            status = "✓" if g in completed else "○"
            lines.append(f"  {status} {i}. {g}")
        return "\n".join(lines)


# ── Action fingerprint (for stuck detection) ─────────────────────────────────
def _action_fingerprint(actions: list[dict]) -> str:
    parts = []
    for a in actions[:3]:
        act = a.get("action", "")
        target = (
            str(a.get("text") or "") +
            str(a.get("element_id") or "") +
            str(a.get("keys") or "") +
            str(a.get("key") or "") +
            str(a.get("x") or "") +
            str(a.get("y") or "")
        )
        parts.append(f"{act}:{target[:30]}")
    return "|".join(parts)


# ── Compact Prompt Builder ─────────────────────────────────────────────────────
def _build_agent_prompt(
    task: str,
    planner: Planner,
    world: WorldState,
    tree: dict,
) -> str:
    """
    Build a structured prompt with hard rules, plan, world state, and screen.
    The hard rules are injected directly so the LLM cannot ignore them.
    """
    elements = tree.get("elements", [])
    active_win = (tree.get("active_window_title") or "?")[:60]
    curr_count = tree.get("element_count", 0)

    # Screen change indicator
    prev_count = world.element_count_history[-1] if world.element_count_history else curr_count
    diff = curr_count - prev_count
    if abs(diff) > 3:
        change_str = f"CHANGED ({prev_count}→{curr_count})"
    else:
        change_str = f"SAME ({curr_count} elements)"

    # Elements — clickable first, strict limit to keep prompt compact
    clickable = [e for e in elements if e.get("clickable")]
    text_only = [e for e in elements if not e.get("clickable")]
    show_els = clickable[:18] + text_only[:6]

    el_lines = []
    for el in show_els:
        name = (el.get("name") or "").strip()
        if not name or len(name) < 2:
            continue
        eid = el.get("element_id", "?")
        bbox = el.get("bbox") or {}
        x = int(bbox.get("x", 0) + bbox.get("width", 0) / 2)
        y = int(bbox.get("y", 0) + bbox.get("height", 0) / 2)
        src = "U" if el.get("source") == "UIA" else "O"
        flag = "★" if el.get("clickable") else "·"
        el_lines.append(f"  {flag}[{eid}/{src}] {name[:40]}  @{x},{y}")

    elements_text = "\n".join(el_lines) if el_lines else "  (no elements found)"

    # Last action summary
    last_str = ""
    if world.last_actions:
        acts = world.last_actions[:3]
        act_summary = ", ".join(
            f"{a.get('action', '?')}({str(a.get('text') or a.get('element_id') or a.get('keys') or a.get('key') or '')[:18]})"
            for a in acts
        ) or "(none)"
        last_str = f"\nLAST: {act_summary}  →  {world.last_action_result}"

    # Mandatory stuck / exhausted warnings injected into prompt
    stuck_str = ""
    if world.same_screen_count >= 2:
        stuck_str = (
            f"\n⚠ SCREEN UNCHANGED for {world.same_screen_count} consecutive steps. "
            f"MANDATORY: You MUST use a completely different strategy. "
            f"NEVER repeat the previous action. Try: Win key, address bar, right-click, keyboard shortcut."
        )
    if world.last_strategy and world.is_strategy_exhausted(world.last_strategy):
        stuck_str += (
            f"\n⚠ STRATEGY '{world.last_strategy}' failed {world.failed_strategies[world.last_strategy]} times. "
            f"MANDATORY: Switch to a NEW strategy immediately."
        )
    if world.ever_saw_browser:
        stuck_str += (
            "\nℹ Browser was already opened earlier in this task. "
            "Do NOT try to open the browser again — use the existing window."
        )

    return (
        f"You are a precise desktop automation agent. Follow EVERY hard rule below.\n"
        f"\n"
        f"HARD RULES (violating any = wrong action):\n"
        f"1. NEVER infer application names from OCR text. Trust only: UIA types, Window title, Taskbar.\n"
        f"2. NEVER repeat the same action more than 2 times. After 2 failures, use a different approach.\n"
        f"3. NEVER declare success from OCR text alone. Verify: Window title, URL bar, visible UI structure.\n"
        f"4. If screen unchanged for 2+ steps: MUST change strategy (Win key, address bar, right-click, etc).\n"
        f"5. If browser/app already opened (seen in window title or taskbar): do NOT open again.\n"
        f"6. After EVERY action, verify the expected change happened. If not, try an alternative.\n"
        f"7. Only 1-3 actions per step. Keep reasoning to 1 sentence.\n"
        f"\n"
        f"GOAL: {task}\n"
        f"\n"
        f"PLAN (complete ✓ items, work on ○ next):\n"
        f"{planner.format_for_prompt(world.completed_subgoals)}\n"
        f"\n"
        f"WORLD STATE:\n"
        f"{world.get_state_summary()}\n"
        f"\n"
        f"SCREEN ({change_str}):\n"
        f"{elements_text}\n"
        f"{last_str}{stuck_str}\n"
        f"\n"
        f"RETURN JSON ONLY — no markdown, no explanation outside JSON:\n"
        f'{{"reasoning":"1 sentence","actions":[...1-3 actions...],"done":false,'
        f'"subgoal_done":"name if a subgoal just completed","verify_expected":"describe expected screen change",'
        f'"strategy":"name of current approach","goal_check":"evidence you see"}}'
    )


# ── Main Agent Class ───────────────────────────────────────────────────────────
class AIAgent:
    """
    Autonomous desktop control loop v2.
    Provider agnostic: GeminiClient or OpenRouterClient (both have .call(prompt)).
    """

    def __init__(
        self,
        scraper: ScreenScraper,
        executor: CommandExecutor,
        ai_client: object,
        chat: Optional[ChatSession] = None,
        on_log: Optional[Callable[[str, str], None]] = None,
    ):
        self.scraper = scraper
        self.executor = executor
        self.ai_client = ai_client
        self._chat = chat
        self._on_log = on_log
        self._stop_requested = False
        self.planner: Optional[Planner] = None
        self.world: Optional[WorldState] = None

    @property
    def _provider_name(self) -> str:
        cls = type(self.ai_client).__name__
        if "OpenRouter" in cls:
            return "OpenRouter"
        if "Gemini" in cls:
            return "Gemini"
        return "AI"

    def _log(self, cat: str, msg: str):
        if self._on_log:
            self._on_log(cat, msg)

    def stop(self):
        self._stop_requested = True

    # ── Main Loop ──────────────────────────────────────────────────────────────

    def run_task(
        self,
        task: str,
        max_steps: Optional[int] = None,
        scan_mode: str = "full_screen",
        step_delay: float = 0.5,
        deep_scan: bool = True,
    ) -> dict:
        """
        Full agent loop: scan → verify → prompt → AI → execute → update state → repeat.

        max_steps=None means the agent runs until it decides done or gets stuck.
        Safety caps (ABSOLUTE_MAX, MAX_SAME_SCREEN, MAX_CONSECUTIVE_FAILS)
        prevent infinite loops.

        Returns {"status": str, "steps": int, "history": list}
        """
        self._stop_requested = False
        history: list[dict] = []
        t_start = time.perf_counter()

        com_ok = _com_init()

        self._log("AI", f"Task: '{task}' | provider={self._provider_name}")

        # ── 1. One-time planner ────────────────────────────────────────────────
        self.planner = Planner(self.ai_client, task, on_log=self._on_log)
        self.world = WorldState()
        self.world.pending_subgoals = list(self.planner.subgoals)

        if self._chat:
            self._chat.set_task(task)
            plan_str = " → ".join(self.planner.subgoals)
            self._chat.add_info(f"Plan: {plan_str}")
            self._chat.add_info(f"Provider: {self._provider_name}")

        # Safety caps (hard limits to prevent infinite loops)
        ABSOLUTE_MAX = 100
        MAX_SAME_SCREEN = 5
        MAX_CONSECUTIVE_FAILS = 6

        step = 0
        try:
            while True:
                step += 1

                # ── Stop / emergency checks ──────────────────────────────────
                if self._stop_requested:
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "stopped")
                    return {"status": "stopped", "steps": step - 1, "history": history}

                if getattr(self.executor.bot, "is_stopped", False):
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "emergency_stopped")
                    return {"status": "emergency_stopped", "steps": step - 1, "history": history}

                # ── Safety caps ──────────────────────────────────────────────
                if max_steps and step > max_steps:
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "max_steps_reached")
                    return {"status": "max_steps_reached", "steps": step - 1, "history": history}

                if step > ABSOLUTE_MAX:
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "max_steps_reached")
                    return {"status": "max_steps_reached", "steps": step - 1, "history": history}

                if self.world.same_screen_count >= MAX_SAME_SCREEN:
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "stuck")
                    return {"status": "stuck", "steps": step - 1, "history": history}

                if self.world.consecutive_fails >= MAX_CONSECUTIVE_FAILS:
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "error")
                    return {"status": "error", "error": "Too many consecutive failures",
                            "steps": step - 1, "history": history}

                # ── Step A: Scan ─────────────────────────────────────────────
                tree = self._do_scan(scan_mode, deep_scan, step)
                if not tree:
                    self.world.record_action([], "scan", "scan failed", had_failure=True)
                    if self._chat:
                        self._chat.add_error(f"Scan failed (step {step})")
                    time.sleep(1.0)
                    continue

                curr_count = tree.get("element_count", 0)
                active_win = tree.get("active_window_title", "?")

                # Update world state with screen info
                prev_count = (self.world.element_count_history[-1]
                              if self.world.element_count_history else curr_count)
                screen_changed = abs(curr_count - prev_count) > 3
                self.world.record_screen(active_win, curr_count)
                self.world.record_same_screen(not screen_changed)

                # Detect browser / Chrome from window title
                win_lower = active_win.lower()
                if "chrome" in win_lower or "google" in win_lower:
                    self.world.ever_saw_chrome = True
                    self.world.ever_saw_browser = True
                if any(b in win_lower for b in ("edge", "firefox", "browser", "brave")):
                    self.world.ever_saw_browser = True

                if self._chat:
                    self._chat.add_scan(step, scan_mode, curr_count,
                                        screen_changed, prev_elements=prev_count)

                # ── Step B: Build structured prompt ─────────────────────────
                prompt = _build_agent_prompt(
                    task=task,
                    planner=self.planner,
                    world=self.world,
                    tree=tree,
                )
                self._log("AI", f"Step {step} | prompt={len(prompt)}c | {self._provider_name}")

                # ── Step C: Ask AI ───────────────────────────────────────────
                decision = self._ask_ai(prompt, step)
                if decision is None:
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_done(step - 1, elapsed, "error")
                    return {"status": "error", "error": "AI unreachable",
                            "steps": step - 1, "history": history}

                reasoning = decision.get("reasoning", "")
                actions = decision.get("actions", [])
                done = decision.get("done", False)
                goal_check = decision.get("goal_check", "")
                ai_error = decision.get("error")
                subgoal_done = decision.get("subgoal_done", "")
                verify_expected = decision.get("verify_expected", "")
                strategy = decision.get("strategy", "")

                # Mark subgoal completed
                if subgoal_done and subgoal_done not in self.world.completed_subgoals:
                    self.world.mark_subgoal_done(subgoal_done)
                    if self._chat:
                        self._chat.add_info(f"Subgoal complete: {subgoal_done}")

                # UI step card
                if self._chat:
                    display_max = max_steps if max_steps else 0
                    self._chat.add_step(step, display_max, reasoning, goal_check, scan_mode)

                # ── Step D: Execute ──────────────────────────────────────────
                ok, failed = 0, 0
                if actions:
                    ok, failed = self._execute_actions(actions, step)
                    result_str = f"{ok} OK, {failed} failed"
                    had_failure = ok == 0 and failed > 0
                else:
                    result_str = "no actions"
                    had_failure = True
                    self._log("AI", f"  Step {step}: no actions")

                self.world.record_action(actions, strategy or "unknown", result_str,
                                          had_failure=had_failure)

                if self._chat:
                    self._chat.add_actions(step, actions, ok, failed)

                # Save history
                history.append({
                    "step": step,
                    "reasoning": reasoning,
                    "actions": actions,
                    "element_count_before": curr_count,
                    "scan_mode": scan_mode,
                    "result": result_str,
                    "verify_expected": verify_expected,
                    "strategy": strategy,
                })

                # Learn from goal_check for memory
                if goal_check and self._chat and len(goal_check) > 5:
                    self._chat.learn(goal_check[:80])

                # AI refused / safety error
                if ai_error:
                    self._log("AI", f"AI refused: {ai_error}")
                    elapsed = time.perf_counter() - t_start
                    if self._chat:
                        self._chat.add_error(ai_error)
                        self._chat.add_done(step, elapsed, "ai_refused")
                    return {"status": "ai_refused", "error": ai_error,
                            "steps": step, "history": history}

                # Agent declared done
                if done:
                    elapsed = time.perf_counter() - t_start
                    self._log("AI", f"Task done in {step} steps ({elapsed:.1f}s)")
                    if self._chat:
                        self._chat.add_done(step, elapsed, "done")
                    return {"status": "done", "steps": step, "history": history}

                # Launching an app (Win key / type / enter) needs more time to
                # actually appear on screen than a simple click does — a fixed
                # short delay causes the next scan to see the OLD window still,
                # which makes the AI think Chrome never opened and retry it.
                is_launch = any(
                    a.get("action") in ("hotkey", "press", "key")
                    and "win" in str(a.get("keys") or a.get("key") or "").lower()
                    for a in actions
                )
                delay = 1.2 if is_launch else step_delay
                time.sleep(delay)

        except Exception as e:
            tb = traceback.format_exc()
            self._log("AI", f"Crash: {e}\n{tb}")
            elapsed = time.perf_counter() - t_start
            _s = step if 'step' in dir() else len(history)
            if self._chat:
                self._chat.add_error(f"Crash: {e}")
                self._chat.add_done(_s, elapsed, "error")
            return {"status": "crash", "error": str(e), "steps": _s, "history": history}

        finally:
            _com_uninit(com_ok)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _do_scan(self, mode: str, deep: bool, step: int) -> Optional[dict]:
        labels = {"full_screen": "FULL", "active_window": "WINDOW", "taskbar": "TASKBAR"}
        label = labels.get(mode, mode.upper())
        try:
            t0 = time.perf_counter()
            tree = self.scraper.capture(mode=mode, fast=not deep)
            self.executor.set_last_tree(tree)
            ms = (time.perf_counter() - t0) * 1000
            self._log("AI", f"  Scan [{label}] {tree.get('element_count', 0)}el in {ms:.0f}ms")
            return tree
        except Exception as e:
            self._log("AI", f"  Scan error: {e}")
            return None

    def _ask_ai(self, prompt: str, step: int) -> Optional[dict]:
        try:
            return self.ai_client.call(prompt)
        except Exception as e:
            self._log("AI", f"  {self._provider_name} error (step {step}): {e}")
            return None

    def _execute_actions(self, actions: list[dict], step: int) -> tuple[int, int]:
        try:
            summary = self.executor.execute_data({"actions": actions})
            ok = summary.get("executed", 0)
            failed = summary.get("failed", 0)
            self._log("AI", f"  Execute: {ok} OK, {failed} failed")
            return ok, failed
        except Exception as e:
            self._log("AI", f"  Execute error (step {step}): {e}")
            return 0, 1
