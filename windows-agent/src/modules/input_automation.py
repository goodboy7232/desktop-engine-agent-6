"""
Module 3: Input Automation Engine (The Hands)
----------------------------------------------
UI tree se milne wale coordinates par mouse aur keyboard actions
perfectly execute karo. Human-like movement ke saath taaki OS block na kare.

Dependencies:
    pip install pyautogui pynput

Usage:
    from modules.input_automation import InputAutomation
    bot = InputAutomation()
    bot.click(x=100, y=200)
    bot.type_text("Hello World")
    bot.hotkey("ctrl", "t")
"""

import time
import threading
from typing import Optional, Callable

# pyautogui sirf Windows/Mac/Linux par available hai
try:
    import pyautogui
    pyautogui.FAILSAFE = True      # Mouse corner par le jao → emergency stop
    pyautogui.PAUSE = 0.05         # Har action ke baad 50ms pause (human-like)
    PYAUTOGUI_AVAILABLE = True
except ImportError:
    PYAUTOGUI_AVAILABLE = False

try:
    from pynput import mouse as pynput_mouse
    from pynput import keyboard as pynput_keyboard
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False


# ─── Action Types ─────────────────────────────────────────────────────────────
ACTION_CLICK = "click"
ACTION_RIGHT_CLICK = "right_click"
ACTION_DOUBLE_CLICK = "double_click"
ACTION_TYPE = "type"
ACTION_HOTKEY = "hotkey"
ACTION_SCROLL = "scroll"
ACTION_MOVE = "move"
ACTION_KEY_PRESS = "key_press"
ACTION_DRAG = "drag"


class ActionLog:
    """Executed actions ka history track karta hai."""
    def __init__(self):
        self._history: list[dict] = []
        self._lock = threading.Lock()

    def add(self, action: str, **kwargs):
        entry = {"action": action, "time": time.time(), **kwargs}
        with self._lock:
            self._history.append(entry)
        return entry

    def get_all(self) -> list[dict]:
        with self._lock:
            return list(self._history)

    def clear(self):
        with self._lock:
            self._history.clear()

    def last(self) -> Optional[dict]:
        with self._lock:
            return self._history[-1] if self._history else None


class InputAutomation:
    """
    Mouse aur keyboard automation engine.

    Features:
    - Human-like smooth mouse movement
    - Fail-safe emergency stop (mouse corner)
    - Action logging
    - Batch action execution
    - Emergency stop hotkey listener
    """

    def __init__(
        self,
        move_duration: float = 0.3,
        type_interval: float = 0.02,
        on_emergency_stop: Optional[Callable] = None
    ):
        """
        Args:
            move_duration     : Mouse movement speed (seconds). 0 = instant
            type_interval     : Keyboard type karne ke beech delay
            on_emergency_stop : Callback jab emergency stop triggered ho
        """
        self.move_duration = move_duration
        self.type_interval = type_interval
        self.log = ActionLog()
        self._emergency_stop = False
        self._on_emergency_stop = on_emergency_stop
        self._listener_thread: Optional[threading.Thread] = None

        if not PYAUTOGUI_AVAILABLE:
            print("[!] WARNING: pyautogui not installed.")
            print("    Run: pip install pyautogui")
            print("    Demo mode (no actual actions will execute)\n")

        if PYAUTOGUI_AVAILABLE:
            try:
                pyautogui.FAILSAFE = True
                print("[✓] Fail-safe ENABLED — Mouse top-left corner = Emergency Stop")
            except Exception:
                pass

    # ─── Core Actions ─────────────────────────────────────────────────────────

    def click(self, x: int, y: int, button: str = "left") -> dict:
        """
        Element ke center par click karo with smooth human-like movement.

        Args:
            x, y   : Target coordinates
            button : "left" | "right" | "middle"
        """
        entry = self.log.add(ACTION_CLICK, x=x, y=y, button=button)
        print(f"[→] Click({x}, {y}) [{button}]")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.moveTo(
                    x, y,
                    duration=self.move_duration,
                    tween=pyautogui.easeOutQuad
                )
                pyautogui.click(button=button)
                entry["status"] = "success"
            except pyautogui.FailSafeException:
                self._trigger_emergency_stop()
                entry["status"] = "emergency_stop"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
                print(f"[✗] Click failed: {e}")
        else:
            entry["status"] = "demo_mode"
            print(f"    [demo] Would click at ({x}, {y})")

        return entry

    def right_click(self, x: int, y: int) -> dict:
        """Right-click at coordinates."""
        entry = self.log.add(ACTION_RIGHT_CLICK, x=x, y=y)
        print(f"[→] RightClick({x}, {y})")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.moveTo(x, y, duration=self.move_duration, tween=pyautogui.easeOutQuad)
                pyautogui.rightClick()
                entry["status"] = "success"
            except pyautogui.FailSafeException:
                self._trigger_emergency_stop()
                entry["status"] = "emergency_stop"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
        else:
            entry["status"] = "demo_mode"
            print(f"    [demo] Would right-click at ({x}, {y})")

        return entry

    def double_click(self, x: int, y: int) -> dict:
        """Double-click at coordinates."""
        entry = self.log.add(ACTION_DOUBLE_CLICK, x=x, y=y)
        print(f"[→] DoubleClick({x}, {y})")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.moveTo(x, y, duration=self.move_duration, tween=pyautogui.easeOutQuad)
                pyautogui.doubleClick()
                entry["status"] = "success"
            except pyautogui.FailSafeException:
                self._trigger_emergency_stop()
                entry["status"] = "emergency_stop"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
        else:
            entry["status"] = "demo_mode"

        return entry

    def type_text(self, text: str, clear_first: bool = False) -> dict:
        """
        Text type karo character by character.

        Args:
            text        : Type karna wala text
            clear_first : Pehle Ctrl+A + Delete se field clear karo
        """
        entry = self.log.add(ACTION_TYPE, text=text, clear_first=clear_first)
        print(f"[→] Type: '{text[:50]}{'...' if len(text) > 50 else ''}'")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                if clear_first:
                    pyautogui.hotkey("ctrl", "a")
                    time.sleep(0.1)
                    pyautogui.press("delete")
                    time.sleep(0.1)

                # Unicode characters ke liye pyperclip use karo
                # Simple ASCII ke liye direct write
                try:
                    pyautogui.write(text, interval=self.type_interval)
                except Exception:
                    # Fallback for unicode: clipboard paste
                    try:
                        import pyperclip
                        pyperclip.copy(text)
                        pyautogui.hotkey("ctrl", "v")
                    except ImportError:
                        pyautogui.write(text, interval=self.type_interval)

                entry["status"] = "success"
            except pyautogui.FailSafeException:
                self._trigger_emergency_stop()
                entry["status"] = "emergency_stop"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
                print(f"[✗] Type failed: {e}")
        else:
            entry["status"] = "demo_mode"
            print(f"    [demo] Would type: '{text}'")

        return entry

    def hotkey(self, *keys: str) -> dict:
        """
        Keyboard shortcut execute karo.

        Example:
            bot.hotkey("ctrl", "t")   # Naya tab
            bot.hotkey("alt", "f4")   # Window close
            bot.hotkey("win", "d")    # Desktop show
        """
        key_combo = "+".join(keys)
        entry = self.log.add(ACTION_HOTKEY, keys=list(keys))
        print(f"[→] Hotkey: {key_combo}")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.hotkey(*keys)
                entry["status"] = "success"
            except pyautogui.FailSafeException:
                self._trigger_emergency_stop()
                entry["status"] = "emergency_stop"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
                print(f"[✗] Hotkey failed: {e}")
        else:
            entry["status"] = "demo_mode"
            print(f"    [demo] Would press: {key_combo}")

        return entry

    def press_key(self, key: str) -> dict:
        """Single key press karo."""
        entry = self.log.add(ACTION_KEY_PRESS, key=key)
        print(f"[→] KeyPress: {key}")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.press(key)
                entry["status"] = "success"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
        else:
            entry["status"] = "demo_mode"

        return entry

    def scroll(self, x: int, y: int, amount: int = 3, direction: str = "up") -> dict:
        """
        Scroll karo at coordinates.

        Args:
            amount    : Scroll units (zyada = faster)
            direction : "up" | "down"
        """
        clicks = amount if direction == "up" else -amount
        entry = self.log.add(ACTION_SCROLL, x=x, y=y, amount=amount, direction=direction)
        print(f"[→] Scroll({x}, {y}) {direction} x{amount}")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.moveTo(x, y, duration=self.move_duration * 0.5)
                pyautogui.scroll(clicks)
                entry["status"] = "success"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
        else:
            entry["status"] = "demo_mode"

        return entry

    def drag(self, from_x: int, from_y: int, to_x: int, to_y: int) -> dict:
        """Drag from one point to another."""
        entry = self.log.add(ACTION_DRAG, from_x=from_x, from_y=from_y, to_x=to_x, to_y=to_y)
        print(f"[→] Drag ({from_x},{from_y}) → ({to_x},{to_y})")

        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.moveTo(from_x, from_y, duration=self.move_duration)
                pyautogui.dragTo(to_x, to_y, duration=self.move_duration * 2, button="left")
                entry["status"] = "success"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
        else:
            entry["status"] = "demo_mode"

        return entry

    def move(self, x: int, y: int) -> dict:
        """Mouse cursor move karo (click nahi)."""
        entry = self.log.add(ACTION_MOVE, x=x, y=y)
        if PYAUTOGUI_AVAILABLE and not self._emergency_stop:
            try:
                pyautogui.moveTo(x, y, duration=self.move_duration, tween=pyautogui.easeOutQuad)
                entry["status"] = "success"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
        else:
            entry["status"] = "demo_mode"
        return entry

    # ─── Batch Execution ──────────────────────────────────────────────────────

    def execute_action_sequence(self, actions: list[dict]) -> list[dict]:
        """
        Actions ka sequence execute karo.

        Format:
            [
                {"type": "click", "x": 100, "y": 200},
                {"type": "type", "text": "Hello"},
                {"type": "hotkey", "keys": ["ctrl", "s"]},
                {"type": "wait", "seconds": 1.0},
            ]
        """
        results = []
        print(f"\n[→] Executing {len(actions)} actions...")

        for i, action in enumerate(actions):
            if self._emergency_stop:
                print("[✗] Emergency stop — sequence aborted")
                break

            action_type = action.get("type", "")
            print(f"  [{i+1}/{len(actions)}]", end=" ")

            try:
                if action_type == "click":
                    result = self.click(action["x"], action["y"], action.get("button", "left"))
                elif action_type == "right_click":
                    result = self.right_click(action["x"], action["y"])
                elif action_type == "double_click":
                    result = self.double_click(action["x"], action["y"])
                elif action_type == "type":
                    result = self.type_text(action["text"], action.get("clear_first", False))
                elif action_type == "hotkey":
                    result = self.hotkey(*action["keys"])
                elif action_type == "key":
                    result = self.press_key(action["key"])
                elif action_type == "scroll":
                    result = self.scroll(
                        action["x"], action["y"],
                        action.get("amount", 3), action.get("direction", "down")
                    )
                elif action_type == "drag":
                    result = self.drag(
                        action["from_x"], action["from_y"],
                        action["to_x"], action["to_y"]
                    )
                elif action_type == "wait":
                    secs = action.get("seconds", 1.0)
                    print(f"Wait {secs}s")
                    time.sleep(secs)
                    result = {"action": "wait", "status": "done", "seconds": secs}
                else:
                    print(f"Unknown action: {action_type}")
                    result = {"action": action_type, "status": "unknown"}

                results.append(result)

                # Delay between actions
                delay = action.get("delay_after", 0.2)
                if delay > 0:
                    time.sleep(delay)

            except Exception as e:
                print(f"[✗] Action {i+1} error: {e}")
                results.append({"action": action_type, "status": "error", "error": str(e)})

        print(f"[✓] Sequence complete: {len(results)} actions executed")
        return results

    def execute_from_element(self, element: dict, action: str = "click") -> dict:
        """
        UI tree ke element dict se directly action execute karo.

        Args:
            element: Screen scraper se aaya hua element dict
            action : "click" | "right_click" | "double_click" | "type"
        """
        bbox = element.get("bbox", {})
        # Element ke center par target karo
        cx = bbox.get("x", 0) + bbox.get("width", 0) // 2
        cy = bbox.get("y", 0) + bbox.get("height", 0) // 2

        if action == "click":
            return self.click(cx, cy)
        elif action == "right_click":
            return self.right_click(cx, cy)
        elif action == "double_click":
            return self.double_click(cx, cy)
        else:
            return self.click(cx, cy)

    # ─── Safety Controls ──────────────────────────────────────────────────────

    def _trigger_emergency_stop(self):
        """Emergency stop trigger karo."""
        self._emergency_stop = True
        print("\n🚨 EMERGENCY STOP TRIGGERED!")
        print("   Mouse corner par le jane se automation ruk gayi.")
        if self._on_emergency_stop:
            self._on_emergency_stop()

    def reset_emergency_stop(self):
        """Emergency stop reset karo (manually reactivate karne ke liye)."""
        self._emergency_stop = False
        print("[✓] Emergency stop reset — automation re-enabled")

    @property
    def is_stopped(self) -> bool:
        return self._emergency_stop

    # ─── Cursor Info ──────────────────────────────────────────────────────────

    @staticmethod
    def get_cursor_position() -> tuple[int, int]:
        """Current mouse cursor position return karo."""
        if PYAUTOGUI_AVAILABLE:
            pos = pyautogui.position()
            return (pos.x, pos.y)
        return (0, 0)

    @staticmethod
    def get_screen_size() -> tuple[int, int]:
        """Screen size return karo."""
        if PYAUTOGUI_AVAILABLE:
            return pyautogui.size()
        return (1920, 1080)


if __name__ == "__main__":
    print("=== Input Automation Test ===")
    print("WARNING: Yeh script actual mouse/keyboard control karega!")
    print("Emergency stop: Mouse ko top-left corner par le jao\n")

    bot = InputAutomation(move_duration=0.5)

    print("Current cursor position:", bot.get_cursor_position())
    print("Screen size:", bot.get_screen_size())

    print("\n3 seconds baad test shuru hoga...")
    time.sleep(3)

    # Test: Mouse move
    print("\n[Test 1] Mouse ko screen center par move kar raha hai...")
    w, h = bot.get_screen_size()
    bot.move(w // 2, h // 2)
    time.sleep(1)

    # Test: Hotkey (Windows key + D = show desktop)
    print("\n[Test 2] Log test karna...")
    bot.hotkey("ctrl", "alt")  # Harmless combo

    print("\nAction log:")
    for entry in bot.log.get_all():
        print(f"  {entry}")

    print("\n[✓] Test complete!")
