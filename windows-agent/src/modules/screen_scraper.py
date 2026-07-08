"""
Module 2: Hybrid Screen Scraper — UIA + OCR + Color Vision
-----------------------------------------------------------
Teen problems solve kiye hain:
  1. Chrome/web apps ka text miss hona → EasyOCR/PaddleOCR se fix
  2. Color detect nahi hona         → PIL + numpy pixel sampling
  3. Hardcoded apps mein incomplete → Hybrid merge (UIA + OCR both)

Speed Optimizations:
  • Screenshot SIRF EK BAAR liya jaata hai — color + OCR dono uspe
  • UIA extraction aur screenshot PARALLEL threads mein
  • OCR sirf active window ke CROPPED region par (full screen nahi)
  • Color detection numpy array se (ImageGrab per-element nahi = FAST)
  • OCR model sirf PEHLI BAAR load hota hai (cached singleton)

Modes:
  • fast_mode=True  → UIA + color only (~80-200ms)
  • fast_mode=False → UIA + OCR + color (~1-3s, deep extraction)

Dependencies:
    pip install pywinauto comtypes pillow opencv-python-headless numpy
    pip install easyocr          # EasyOCR (agar GPU nahi hai)
    # YA
    pip install paddlepaddle paddleocr   # PaddleOCR (faster on CPU)
"""

from __future__ import annotations   # Postpone annotations — np ref safe even without numpy

import json
import time
import os
import threading
from datetime import datetime
from typing import Optional, Any

# ── Windows APIs ──────────────────────────────────────────────────────────────
try:
    import ctypes
    import ctypes.wintypes
    CTYPES_OK = True
except ImportError:
    CTYPES_OK = False

# ── pywinauto (UIA backend) ───────────────────────────────────────────────────
try:
    from pywinauto import Desktop
    PYWINAUTO_OK = True
except ImportError:
    PYWINAUTO_OK = False
    print("[!] pywinauto not found — pip install pywinauto comtypes")

# ── PIL + numpy (Screenshot + Color) ─────────────────────────────────────────
try:
    from PIL import Image, ImageGrab, ImageEnhance, ImageFilter
    import numpy as np
    PIL_OK = True
except ImportError:
    PIL_OK = False
    print("[!] Pillow/numpy not found — pip install pillow numpy")

# ── OCR backends (ek bhi mil jaye toh chalega) ───────────────────────────────
EASYOCR_OK = False
PADDLEOCR_OK = False
_ocr_reader = None          # Legacy alias — last-loaded reader (backward compat)
_ocr_readers: dict = {}      # Cache keyed by (backend, tuple(langs), gpu) — settings switch pe reload
_ocr_lock = threading.Lock()

try:
    import easyocr
    EASYOCR_OK = True
except ImportError:
    pass

if not EASYOCR_OK:
    try:
        from paddleocr import PaddleOCR
        PADDLEOCR_OK = True
    except ImportError:
        pass

# Windows native OCR (Windows.Media.Ocr via winrt) — sabse FAST option hai
# kyunki koi neural model load nahi karna padta (OS mein built-in hota hai).
# Windows 10+ only. pip install winocr
WINOCR_OK = False
try:
    import winocr
    WINOCR_OK = True
except ImportError:
    pass

OCR_AVAILABLE = EASYOCR_OK or PADDLEOCR_OK or WINOCR_OK
if not OCR_AVAILABLE:
    print("[!] No OCR backend found.")
    print("    pip install winocr         (FASTEST — Windows native, no model load)")
    print("    pip install easyocr        (GPU/CPU, accurate)")
    print("    pip install paddlepaddle paddleocr  (alternative, CPU fast)")


def _detect_gpu() -> bool:
    """NVIDIA GPU (CUDA) available hai kya — EasyOCR speed ke liye auto-detect."""
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


# BCP-47 language tag mapping for Windows OCR (winocr)
_WINOCR_LANG_MAP = {"en": "en-US", "hi": "hi-IN"}

# Container types — NOT used for OCR deduplication.
# These large bounding boxes cover most of the screen, so including them
# would suppress almost all valid OCR text (false deduplication).
_CONTAINER_TYPES = frozenset({
    "Window", "Pane", "Group", "Document", "Tab",
    "ToolBar", "StatusBar", "MenuBar", "ScrollBar",
})


# ─── Color Table ──────────────────────────────────────────────────────────────
# 40 common colors — nearest RGB match se color name milega
COLOR_TABLE = [
    # (R, G, B, "Human-readable name")
    (0,   0,   0,   "Black"),
    (255, 255, 255, "White"),
    (128, 128, 128, "Gray"),
    (192, 192, 192, "Silver"),
    (64,  64,  64,  "Dark Gray"),
    (32,  32,  32,  "Very Dark (Background)"),

    (255, 0,   0,   "Red"),
    (200, 0,   0,   "Dark Red"),
    (255, 100, 100, "Light Red"),
    (220, 50,  47,  "Crimson (Error/Close)"),

    (0,   255, 0,   "Green"),
    (0,   180, 0,   "Dark Green"),
    (0,   255, 127, "Spring Green"),
    (63,  185, 80,  "GitHub Green (Success)"),

    (0,   0,   255, "Blue"),
    (0,   0,   200, "Dark Blue"),
    (88,  166, 255, "GitHub Blue (Link)"),
    (31,  111, 235, "Accent Blue (Button)"),
    (0,   120, 212, "Windows Blue"),

    (255, 255, 0,   "Yellow"),
    (255, 200, 0,   "Gold"),
    (210, 153, 34,  "Warning Yellow"),
    (255, 140, 0,   "Orange"),
    (255, 165, 0,   "Amber"),

    (128, 0,   128, "Purple"),
    (188, 140, 255, "Light Purple"),
    (121, 192, 255, "Sky Blue"),
    (255, 121, 198, "Pink"),

    (0,   255, 255, "Cyan"),
    (0,   188, 188, "Dark Cyan"),
    (255, 0,   255, "Magenta"),

    (139, 69,  19,  "Brown"),
    (160, 82,  45,  "Sienna"),

    # Dark mode backgrounds
    (13,  17,  23,  "GitHub Dark BG"),
    (22,  27,  34,  "GitHub Dark Panel"),
    (33,  38,  45,  "GitHub Dark Card"),
    (30,  30,  30,  "VS Code Dark BG"),
    (37,  37,  38,  "VS Code Panel"),
    (255, 255, 255, "Editor White"),
]


def _nearest_color_name(r: int, g: int, b: int) -> str:
    """
    RGB tuple ko nearest named color se match karo.
    Euclidean distance in 3D color space use karta hai.
    Per-element call hota hai — numpy ke bina bhi fast hai.
    """
    best_name = "Unknown"
    best_dist = float("inf")
    for cr, cg, cb, name in COLOR_TABLE:
        dist = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name


def _rgb_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02X}{g:02X}{b:02X}"


def sample_color_from_array(img_array: Any, x: int, y: int,
                             w: int, h: int,
                             screen_w: int, screen_h: int) -> dict:
    """
    Numpy array (screenshot) se element ke center pixel ka color lo.
    ImageGrab per element call karne se BAHUT ZYADA fast hai.

    Returns:
        {"hex": "#RRGGBB", "name": "...", "rgb": [R, G, B]}
    """
    # Clamp to screen bounds
    cx = min(max(x + w // 2, 0), screen_w - 1)
    cy = min(max(y + h // 2, 0), screen_h - 1)

    try:
        pixel = img_array[cy, cx]          # numpy [row=y, col=x]
        r, g, b = int(pixel[0]), int(pixel[1]), int(pixel[2])
        return {
            "hex":  _rgb_hex(r, g, b),
            "name": _nearest_color_name(r, g, b),
            "rgb":  [r, g, b],
        }
    except (IndexError, TypeError):
        return {"hex": "#000000", "name": "Unknown", "rgb": [0, 0, 0]}


# ─── Control Type Mapping ─────────────────────────────────────────────────────
CONTROL_TYPE_MAP = {
    "Button": "Button", "CheckBox": "CheckBox", "ComboBox": "ComboBox",
    "Edit": "TextBox", "Hyperlink": "Link", "Image": "Image",
    "ListItem": "ListItem", "List": "List", "Menu": "Menu",
    "MenuBar": "MenuBar", "MenuItem": "MenuItem", "ProgressBar": "ProgressBar",
    "RadioButton": "RadioButton", "ScrollBar": "ScrollBar",
    "Slider": "Slider", "Spinner": "Spinner", "StatusBar": "StatusBar",
    "Tab": "Tab", "TabItem": "TabItem", "Text": "Label",
    "ToolBar": "ToolBar", "ToolTip": "ToolTip", "Tree": "Tree",
    "TreeItem": "TreeItem", "Window": "Window", "Pane": "Pane",
    "Group": "Group", "Document": "Document", "DataGrid": "DataGrid",
    "DataItem": "DataItem", "Custom": "Custom", "Unknown": "Unknown",
}

CLICKABLE_TYPES = {
    "Button", "CheckBox", "ComboBox", "Link", "ListItem",
    "MenuItem", "RadioButton", "TabItem", "TreeItem", "TextBox",
}


# ─── OCR Loader ───────────────────────────────────────────────────────────────
def _get_ocr_reader(languages: list[str] = None, gpu: bool = False, backend: str = "auto"):
    """
    OCR reader singleton — sirf pehli baar load hota hai, baad ke calls instant hain.

    backend:
      "auto"      → winocr (fastest, no model) > easyocr > paddleocr
      "winocr"    → Windows native OCR (instant, no model load, CPU-cheap)
      "easyocr"   → EasyOCR (GPU ya CPU, sabse accurate, ~3-5s pehli load)
      "paddleocr" → PaddleOCR (CPU par easyocr se fast)
    """
    global _ocr_reader
    langs = languages or ["en"]
    cache_key = (backend, tuple(langs), bool(gpu))

    if cache_key in _ocr_readers:
        return _ocr_readers[cache_key]

    with _ocr_lock:
        if cache_key in _ocr_readers:     # Double-check after acquiring lock
            return _ocr_readers[cache_key]

        t0 = time.perf_counter()

        chosen = backend
        if chosen == "auto":
            if WINOCR_OK:
                chosen = "winocr"
            elif EASYOCR_OK:
                chosen = "easyocr"
            elif PADDLEOCR_OK:
                chosen = "paddleocr"
            else:
                chosen = None

        if chosen == "winocr" and WINOCR_OK:
            print("[OCR] Using Windows native OCR (winocr) — no model load, instant")
            result = ("winocr", True)   # koi heavy object load nahi karna padta
        elif chosen == "easyocr" and EASYOCR_OK:
            print(f"[OCR] Loading EasyOCR ({langs})  GPU={gpu}...")
            try:
                result = ("easyocr", easyocr.Reader(langs, gpu=gpu, verbose=False))
            except Exception as e:
                print(f"[!] EasyOCR GPU load failed ({e}), falling back to CPU...")
                result = ("easyocr", easyocr.Reader(langs, gpu=False, verbose=False))
        elif chosen == "paddleocr" and PADDLEOCR_OK:
            print("[OCR] Loading PaddleOCR...")
            result = ("paddleocr", PaddleOCR(use_angle_cls=True, lang="en", show_log=False))
        else:
            result = (None, None)

        elapsed = time.perf_counter() - t0
        print(f"[OCR] Backend '{chosen}' ready in {elapsed:.2f}s (cached for future calls with same settings)")

        _ocr_readers[cache_key] = result
        _ocr_reader = result   # Legacy alias — used only as a "has anything loaded yet" hint

    return result


# ─── Windows Helpers ──────────────────────────────────────────────────────────
def get_screen_resolution() -> list[int]:
    if CTYPES_OK:
        try:
            user32 = ctypes.windll.user32
            return [user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)]
        except Exception:
            pass
    return [1920, 1080]


def get_active_window_rect() -> Optional[tuple[int, int, int, int]]:
    """Active window ka bounding rect return karo (left, top, right, bottom)."""
    if not CTYPES_OK:
        return None
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        rect = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return (rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        return None


def get_active_window_title() -> str:
    if not CTYPES_OK:
        return "Unknown Window"
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        n = ctypes.windll.user32.GetWindowTextLengthW(hwnd) + 1
        buf = ctypes.create_unicode_buffer(n)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, n)
        return buf.value or "Unknown Window"
    except Exception:
        return "Unknown Window"


def take_screenshot(region: Optional[tuple] = None) -> Optional["np.ndarray"]:
    """
    PIL ImageGrab se screenshot lo aur numpy array return karo.
    region = (left, top, right, bottom) — None means full screen.
    """
    if not PIL_OK:
        return None
    try:
        img = ImageGrab.grab(bbox=region, all_screens=True)
        return np.array(img.convert("RGB"))
    except Exception as e:
        print(f"[!] Screenshot error: {e}")
        return None


# ─── Main Scraper Class ───────────────────────────────────────────────────────
class ScreenScraper:
    """
    Hybrid scraper:
      fast_mode=True  → UIA + color only
      fast_mode=False → UIA + OCR + color (deep extraction)

    capture_mode:
      "active_window" → UIA tree of active window + cropped screenshot
      "full_screen"   → no UIA; OCR on entire screen (good for taskbar + overlays)
      "taskbar"       → only bottom ~40px of screen
    """

    def __init__(
        self,
        max_depth: int = 8,
        fast_mode: bool = True,
        capture_mode: str = "active_window",
        ocr_languages: list[str] = None,
        ocr_confidence: float = 0.4,
        ocr_gpu: Optional[bool] = None,
        ocr_backend: str = "auto",
        ocr_max_size: int = 1280,
        dedupe_distance: int = 20,
        ocr_upscale: float = 2.0,
    ):
        """
        Args:
            max_depth        : UIA tree traversal depth
            fast_mode        : True = UIA+color only (fast); False = +OCR (deep)
            capture_mode     : "active_window" | "full_screen" | "taskbar"
            ocr_backend      : "auto" (winocr > easyocr > paddleocr) | "winocr" |
                               "easyocr" | "paddleocr"
            ocr_gpu          : None = auto-detect NVIDIA GPU; True/False = force
            ocr_languages    : EasyOCR language codes e.g. ["en"] or ["en","hi"]
            ocr_confidence   : Minimum OCR confidence to include text (0-1)
            ocr_max_size     : OCR se pehle image ko is max width tak resize karega
            dedupe_distance  : OCR element ko UIA element se merge karne ki
                               pixel distance threshold
            ocr_upscale      : winocr (Windows.Media.Ocr) ke liye image ko is
                               factor se upscale karta hai before recognition.
                               Windows native OCR small/dense monospace UI text
                               (chat logs, JSON panels) par bina upscale ke
                               characters/punctuation drop kar deta hai — 2x
                               upscale + contrast/sharpen se match-rate bahut
                               improve hoti hai. Sirf winocr backend ke liye
                               apply hota hai (easyocr/paddleocr apne max_size
                               downscale path use karte hain).
        """
        self.max_depth = max_depth
        self.fast_mode = fast_mode
        self.capture_mode = capture_mode
        self.ocr_languages = ocr_languages or ["en"]    # Default English only (Hindi add karne ke liye pass karo)
        self.ocr_confidence = ocr_confidence
        self.ocr_backend = ocr_backend
        # None = auto-detect NVIDIA GPU (torch.cuda.is_available()); explicit True/False override karta hai
        self.ocr_gpu = ocr_gpu if ocr_gpu is not None else _detect_gpu()
        self.ocr_max_size = ocr_max_size
        self.dedupe_distance = dedupe_distance
        self.ocr_upscale = ocr_upscale
        self._element_counter = 0
        self._counter_lock = threading.Lock()   # Thread-safe ID allocation
        self._mode_lock = threading.Lock()      # Thread-safe mode changes
        self._capture_lock = threading.RLock()  # Only one capture at a time

        if self.ocr_gpu:
            print("[OCR] NVIDIA GPU detected — EasyOCR CUDA acceleration enabled")

        # OCR model preload karo background mein (fast_mode=False ke liye)
        if not fast_mode and OCR_AVAILABLE:
            threading.Thread(target=_get_ocr_reader,
                             args=(self.ocr_languages, self.ocr_gpu, self.ocr_backend),
                             daemon=True).start()

    def _next_id(self) -> int:
        """Thread-safe unique element ID allocate karo."""
        with self._counter_lock:
            eid = self._element_counter
            self._element_counter += 1
        return eid

    # ─── Public API ───────────────────────────────────────────────────────────

    def capture(self, mode: str = None, fast: bool = None) -> dict:
        """
        Main entry point — supports active_window / full_screen / taskbar.
        Returns full UI tree with color info (+ OCR text if fast_mode=False).

        Agar mode ya fast pass kiye hain, shared state mutate nahi hoti —
        sirf is capture ke liye temporarily use hote hain.
        """
        with self._capture_lock:
            effective_mode = mode if mode is not None else self.capture_mode
            effective_fast = fast if fast is not None else self.fast_mode

            if effective_mode == "active_window":
                return self._capture_active_window(effective_fast)
            elif effective_mode == "full_screen":
                return self._capture_full_screen(effective_fast)
            elif effective_mode == "taskbar":
                return self._capture_taskbar(effective_fast)
            else:
                raise ValueError(f"Unknown capture mode: {effective_mode}")

    def capture_active_window(self) -> dict:
        """Backward compatible alias."""
        return self.capture("active_window")

    def _capture_active_window(self, fast: bool) -> dict:
        self._element_counter = 0
        t_start = time.perf_counter()

        title = get_active_window_title()
        resolution = get_screen_resolution()
        win_rect = get_active_window_rect()
        timestamp = datetime.now().isoformat()

        print(f"\n[→] Scanning active window: '{title}'  "
              f"[mode: {'fast' if fast else 'deep+OCR'}]")

        # ── Step 1: UIA extraction + Screenshot in PARALLEL ─────────────────
        uia_elements: list[dict] = []
        screenshot_arr: Optional[np.ndarray] = None

        uia_done   = threading.Event()
        shot_done  = threading.Event()

        def _do_uia():
            try:
                if PYWINAUTO_OK:
                    uia_elements.extend(self._extract_via_uia())
                else:
                    uia_elements.extend(self._demo_elements(title))
            except Exception as e:
                print(f"[!] UIA error: {e}")
                uia_elements.extend(self._demo_elements(title))
            finally:
                uia_done.set()

        def _do_screenshot():
            nonlocal screenshot_arr
            region = win_rect
            screenshot_arr = take_screenshot(region)
            shot_done.set()

        t1 = threading.Thread(target=_do_uia, daemon=True)
        t2 = threading.Thread(target=_do_screenshot, daemon=True)
        t1.start(); t2.start()
        uia_done.wait(); shot_done.wait()   # Dono ka wait karo

        t_uia = time.perf_counter()
        print(f"    UIA: {len(uia_elements)} elements | screenshot ready"
              f"  ({(t_uia - t_start)*1000:.0f}ms)")

        # ── Step 2: Color detection (numpy array se — fast) ──────────────────
        scr_w, scr_h = resolution
        offset_x, offset_y = 0, 0
        if win_rect and screenshot_arr is not None:
            # Screenshot was cropped to window — adjust coords
            offset_x = win_rect[0]
            offset_y = win_rect[1]
            scr_w    = win_rect[2] - win_rect[0]
            scr_h    = win_rect[3] - win_rect[1]

        if screenshot_arr is not None and PIL_OK:
            for el in uia_elements:
                bb = el["bbox"]
                ax = bb["x"] - offset_x   # Adjust for window offset
                ay = bb["y"] - offset_y
                el["color"] = sample_color_from_array(
                    screenshot_arr, ax, ay, bb["width"], bb["height"], scr_w, scr_h
                )
        else:
            for el in uia_elements:
                el["color"] = {"hex": "N/A", "name": "Unknown", "rgb": [0, 0, 0]}

        t_color = time.perf_counter()
        print(f"    Color detection: done  ({(t_color - t_uia)*1000:.0f}ms)")

        # ── Step 3: OCR (only in deep mode) ──────────────────────────────────
        ocr_elements: list[dict] = []
        if not fast and screenshot_arr is not None and OCR_AVAILABLE:
            ocr_elements = self._run_ocr(
                screenshot_arr, offset_x, offset_y,
                existing=uia_elements
            )
            t_ocr = time.perf_counter()
            print(f"    OCR: {len(ocr_elements)} new elements  ({(t_ocr - t_color)*1000:.0f}ms)")
        elif not fast and not OCR_AVAILABLE:
            print("    OCR: skipped (no backend installed)")

        # ── Step 4: Merge + filter ────────────────────────────────────────────
        all_elements = uia_elements + ocr_elements
        all_elements = self._filter_visible(all_elements, resolution)

        t_total = time.perf_counter()
        total_ms = (t_total - t_start) * 1000

        result = {
            "active_window_title": title,
            "screen_resolution": resolution,
            "window_rect": list(win_rect) if win_rect else None,
            "captured_at": timestamp,
            "mode": "fast" if fast else "deep+OCR",
            "capture_time_ms": round(total_ms, 1),
            "element_count": len(all_elements),
            "uia_count": len(uia_elements),
            "ocr_count": len(ocr_elements),
            "elements": all_elements,
        }

        print(f"[✓] Done: {len(all_elements)} total elements  ({total_ms:.0f}ms)")
        return result

    def _capture_full_screen(self, fast: bool) -> dict:
        """Pure OCR-based full screen capture (no UIA). Taskbar + overlays milenge."""
        self._element_counter = 0
        t_start = time.perf_counter()

        resolution = get_screen_resolution()
        timestamp = datetime.now().isoformat()
        full_rect = (0, 0, resolution[0], resolution[1])

        print(f"\n[→] Scanning FULL SCREEN  [mode: {'fast' if fast else 'deep+OCR'}]")

        screenshot_arr = take_screenshot(full_rect)
        uia_elements: list[dict] = []

        # Full screen mode mein color detect karo kuch key elements pe
        if screenshot_arr is not None and PIL_OK:
            # Top bar area (browser/app title, tabs)
            # Bottom taskbar area
            regions = [
                (0, 0, resolution[0], 80, "TopBar"),
                (0, resolution[1] - 80, resolution[0], 80, "TaskbarArea"),
            ]
            for rx, ry, rw, rh, rtype in regions:
                color = sample_color_from_array(
                    screenshot_arr, rx, ry, rw, rh, resolution[0], resolution[1]
                )
                uia_elements.append({
                    "element_id": self._next_id(), "source": "UIA", "type": rtype,
                    "name": "", "clickable": False, "enabled": True, "visible": True,
                    "depth": 0, "bbox": {"x": rx, "y": ry, "width": rw, "height": rh},
                    "color": color,
                })

        ocr_elements: list[dict] = []
        if not fast and screenshot_arr is not None and OCR_AVAILABLE:
            ocr_elements = self._run_ocr(
                screenshot_arr, 0, 0, existing=uia_elements
            )
            t_ocr = time.perf_counter()
            print(f"    OCR: {len(ocr_elements)} elements  ({(t_ocr - t_start)*1000:.0f}ms)")
        elif not fast and not OCR_AVAILABLE:
            print("    OCR: skipped (no backend installed)")

        all_elements = uia_elements + ocr_elements
        all_elements = self._filter_visible(all_elements, resolution)

        t_total = time.perf_counter()
        total_ms = (t_total - t_start) * 1000

        return {
            "active_window_title": "FULL_SCREEN",
            "screen_resolution": resolution,
            "window_rect": list(full_rect),
            "captured_at": timestamp,
            "mode": "full_screen_ocr" if not fast else "full_screen_fast",
            "capture_time_ms": round(total_ms, 1),
            "element_count": len(all_elements),
            "uia_count": len(uia_elements),
            "ocr_count": len(ocr_elements),
            "elements": all_elements,
        }

    def _capture_taskbar(self, fast: bool) -> dict:
        """Sirf taskbar capture karo — OCR + color."""
        self._element_counter = 0
        t_start = time.perf_counter()

        resolution = get_screen_resolution()
        timestamp = datetime.now().isoformat()
        # Taskbar height ~ 40-60px hoti hai; 80px le lo safe side
        task_h = 80
        task_rect = (0, resolution[1] - task_h, resolution[0], resolution[1])

        print(f"\n[→] Scanning TASKBAR  [mode: {'fast' if fast else 'deep+OCR'}]")

        screenshot_arr = take_screenshot(task_rect)
        uia_elements: list[dict] = []

        if screenshot_arr is not None and PIL_OK:
            color = sample_color_from_array(
                screenshot_arr, 0, 0, resolution[0], task_h, resolution[0], task_h
            )
            uia_elements.append({
                "element_id": self._next_id(), "source": "UIA", "type": "Taskbar",
                "name": "Taskbar", "clickable": False, "enabled": True, "visible": True,
                "depth": 0, "bbox": {"x": 0, "y": resolution[1]-task_h,
                                      "width": resolution[0], "height": task_h},
                "color": color,
            })

        ocr_elements: list[dict] = []
        if not fast and screenshot_arr is not None and OCR_AVAILABLE:
            ocr_elements = self._run_ocr(
                screenshot_arr, 0, resolution[1]-task_h, existing=uia_elements
            )
            t_ocr = time.perf_counter()
            print(f"    OCR: {len(ocr_elements)} elements  ({(t_ocr - t_start)*1000:.0f}ms)")
        elif not fast and not OCR_AVAILABLE:
            print("    OCR: skipped (no backend installed)")

        all_elements = uia_elements + ocr_elements
        all_elements = self._filter_visible(all_elements, resolution)

        t_total = time.perf_counter()
        total_ms = (t_total - t_start) * 1000

        return {
            "active_window_title": "TASKBAR",
            "screen_resolution": resolution,
            "window_rect": list(task_rect),
            "captured_at": timestamp,
            "mode": "taskbar_ocr" if not fast else "taskbar_fast",
            "capture_time_ms": round(total_ms, 1),
            "element_count": len(all_elements),
            "uia_count": len(uia_elements),
            "ocr_count": len(ocr_elements),
            "elements": all_elements,
        }

    def set_mode(self, fast: bool):
        """Runtime par mode switch karo."""
        with self._mode_lock:
            self.fast_mode = fast
        cache_key = (self.ocr_backend, tuple(self.ocr_languages), bool(self.ocr_gpu))
        if not fast and OCR_AVAILABLE and cache_key not in _ocr_readers:
            threading.Thread(target=_get_ocr_reader,
                             args=(self.ocr_languages, self.ocr_gpu, self.ocr_backend),
                             daemon=True).start()

    def set_capture_mode(self, mode: str):
        """active_window | full_screen | taskbar"""
        if mode not in {"active_window", "full_screen", "taskbar"}:
            raise ValueError(f"Unknown capture mode: {mode}")
        with self._mode_lock:
            self.capture_mode = mode

    def save_json(self, tree: dict, filepath: str = "ui_tree.json") -> str:
        abs_path = os.path.abspath(filepath)
        with open(abs_path, "w", encoding="utf-8") as f:
            json.dump(tree, f, indent=2, ensure_ascii=False)
        print(f"[✓] JSON saved: {abs_path}")
        return abs_path

    # ─── UIA Extraction ───────────────────────────────────────────────────────

    def _extract_via_uia(self) -> list[dict]:
        desktop = Desktop(backend="uia")
        try:
            win = desktop.window(active_only=True)
        except Exception:
            if CTYPES_OK:
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                win = desktop.window(handle=hwnd)
            else:
                raise

        elements = []
        self._traverse(win, elements, depth=0)
        return elements

    def _traverse(self, element, elements: list, depth: int) -> None:
        if depth > self.max_depth:
            return
        try:
            info = self._element_to_dict(element, depth)
            if info:
                elements.append(info)
        except Exception:
            pass
        try:
            for child in element.children():
                self._traverse(child, elements, depth + 1)
        except Exception:
            pass

    def _element_to_dict(self, element, depth: int = 0) -> Optional[dict]:
        try:
            ctrl_raw  = element.element_info.control_type or "Unknown"
            ctrl_type = CONTROL_TYPE_MAP.get(ctrl_raw, ctrl_raw)
            name      = element.element_info.name or ""
            rect      = element.element_info.rectangle
            if rect is None:
                return None

            bbox = {
                "x": rect.left,
                "y": rect.top,
                "width":  max(0, rect.right  - rect.left),
                "height": max(0, rect.bottom - rect.top),
            }
            if bbox["width"] == 0 and bbox["height"] == 0:
                return None

            enabled = visible = True
            try:
                enabled = element.element_info.enabled
                visible = element.element_info.visible
            except Exception:
                pass

            eid = self._next_id()

            return {
                "element_id": eid,
                "source":     "UIA",
                "type":       ctrl_type,
                "name":       name,
                "clickable":  ctrl_type in CLICKABLE_TYPES and enabled,
                "enabled":    enabled,
                "visible":    visible,
                "depth":      depth,
                "bbox":       bbox,
                "color":      None,    # Filled in Step 2
            }
        except Exception:
            return None

    # ─── OCR Engine ───────────────────────────────────────────────────────────

    def _run_ocr(
        self,
        img_array: "np.ndarray",
        offset_x: int,
        offset_y: int,
        existing: list[dict],
    ) -> list[dict]:
        """
        OCR results ko UIA elements se merge karo.
        UIA se already covered text duplicates nahi add hote.
        """
        backend, reader = _get_ocr_reader(self.ocr_languages, self.ocr_gpu, self.ocr_backend)
        if reader is None:
            return []

        try:
            img_pil = Image.fromarray(img_array)
        except Exception:
            return []

        # ── Accuracy/Speed preprocessing before OCR ─────────────────────────────
        # winocr (Windows.Media.Ocr) is fast at full-res, but its accuracy on
        # SMALL/DENSE monospace UI text (chat logs, JSON panels, ~9-11px glyphs)
        # is poor without upscaling — it silently drops characters, punctuation,
        # and whole tokens (e.g. ".add_scan()" / "'prev_element_count'" missing).
        # Upscaling + contrast/sharpen boosts effective glyph height, which is
        # the dominant accuracy factor for Windows' native OCR engine.
        # EasyOCR/PaddleOCR go the other way (downscale for speed on 4K/1080p).
        orig_w, orig_h = img_pil.size
        scale = 1.0
        if backend == "winocr":
            if self.ocr_upscale and self.ocr_upscale != 1.0:
                scale = self.ocr_upscale
                new_w = int(orig_w * scale)
                new_h = int(orig_h * scale)
                img_pil = img_pil.resize((new_w, new_h), Image.Resampling.LANCZOS)
                print(f"    OCR upscale (winocr): {orig_w}x{orig_h} → {new_w}x{new_h}  (scale={scale:.2f})")
            img_pil = self._preprocess_for_winocr(img_pil)
        elif orig_w > self.ocr_max_size:
            scale = self.ocr_max_size / orig_w
            new_h = max(32, int(orig_h * scale))
            img_pil = img_pil.resize((self.ocr_max_size, new_h), Image.Resampling.LANCZOS)
            print(f"    OCR resize: {orig_w}x{orig_h} → {self.ocr_max_size}x{new_h}  (scale={scale:.2f})")

        # OCR run karo
        raw_results = []
        try:
            if backend == "winocr":
                raw_results = self._run_winocr(img_pil)
                # Format: [([[x1,y1],[x2,y2],[x3,y3],[x4,y4]], text, conf), ...]
            elif backend == "easyocr":
                raw_results = reader.readtext(np.array(img_pil))
                # Format: [([[x1,y1],[x2,y2],[x3,y3],[x4,y4]], text, conf), ...]
            elif backend == "paddleocr":
                ocr_out = reader.ocr(np.array(img_pil), cls=True)
                # Format: [[[x1,y1],[x2,y2],[x3,y3],[x4,y4]], (text, conf)]
                if ocr_out and ocr_out[0]:
                    raw_results = [(r[0], r[1][0], r[1][1]) for r in ocr_out[0]]
        except Exception as e:
            print(f"[!] OCR run error: {e}")
            return []

        # OCR dedupe ke liye sirf LEAF UIA elements use karo.
        # Container types (Window, Pane, Document, Group etc.) baad mein hain —
        # unka bbox almost full screen cover karta hai, jisse saare OCR tokens
        # falsely "covered" dikh'te hain aur suppress ho jaate hain.
        uia_bboxes = [
            (el["bbox"]["x"], el["bbox"]["y"],
             el["bbox"]["width"], el["bbox"]["height"])
            for el in existing
            if el.get("type", "Unknown") not in _CONTAINER_TYPES
            and el["bbox"]["width"] < 800       # Heuristic: very wide = container
            and el["bbox"]["height"] < 200      # Heuristic: very tall = container
        ]

        ocr_elements = []
        scr_h, scr_w = img_array.shape[:2]

        for (bbox_pts, text, conf) in raw_results:
            if conf < self.ocr_confidence:
                continue
            text = text.strip()
            if not text:
                continue

            # EasyOCR bbox: [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
            xs = [int(p[0]) / scale for p in bbox_pts]
            ys = [int(p[1]) / scale for p in bbox_pts]
            x = int(min(xs))
            y = int(min(ys))
            w = int(max(xs) - min(xs))
            h = int(max(ys) - min(ys))

            # Actual screen coords (add back window offset)
            abs_x = x + offset_x
            abs_y = y + offset_y

            # Dedupe: kya yeh bbox already UIA element se cover ho raha hai?
            if self._is_covered(abs_x, abs_y, w, h, uia_bboxes):
                continue

            # Color
            color = sample_color_from_array(img_array, x, y, w, h, scr_w, scr_h)

            eid = self._next_id()

            ocr_elements.append({
                "element_id": eid,
                "source":     "OCR",
                "type":       "OCR_Text",
                "name":       text,
                "confidence": round(float(conf), 3),
                "clickable":  True,
                "enabled":    True,
                "visible":    True,
                "depth":      99,       # OCR elements depth unknown
                "bbox":       {"x": abs_x, "y": abs_y, "width": w, "height": h},
                "color":      color,
            })

        return ocr_elements

    def _preprocess_for_winocr(self, img_pil: "Image.Image") -> "Image.Image":
        """
        Windows.Media.Ocr accuracy boost for small/dense monospace UI text
        (dark-theme chat logs, JSON panels, debug logs) — this is where the
        text-mismatch bug reported by users comes from (dropped punctuation,
        missing tokens like ".add_scan()").

        Steps (cheap, ~10-30ms even at 2x-upscaled 1080p):
          1. Grayscale — removes hue noise (colored log tags), keeps luminance
             contrast which is what the OCR engine actually reads.
          2. Contrast boost — dark-theme apps have low text/background contrast
             (e.g. dim gray #8b949e on #0d1117), which is a major accuracy killer.
          3. Sharpen — restores edge crispness lost during LANCZOS upscaling.
          4. Back to RGB — winocr's recognize_pil expects a standard PIL image.
        """
        try:
            gray = img_pil.convert("L")
            gray = ImageEnhance.Contrast(gray).enhance(1.6)
            gray = gray.filter(ImageFilter.SHARPEN)
            return gray.convert("RGB")
        except Exception:
            return img_pil

    def _run_winocr(self, img_pil: "Image.Image") -> list:
        """
        Windows native OCR (winocr / Windows.Media.Ocr) se text nikaalo.
        Model load nahi karna padta — OS mein already available hai, isliye
        yeh sabse FAST backend hai (~50-200ms vs EasyOCR ka 1-3s).

        Returns EasyOCR-jaisa format: [([[x1,y1],[x2,y2],[x3,y3],[x4,y4]], text, conf), ...]
        """
        import asyncio

        lang_code = self.ocr_languages[0] if self.ocr_languages else "en"
        win_lang = _WINOCR_LANG_MAP.get(lang_code, lang_code)

        async def _run():
            try:
                return await winocr.recognize_pil(img_pil, win_lang)
            except Exception:
                # Lang tag na milne par default (system) language se try karo
                return await winocr.recognize_pil(img_pil)

        try:
            result = asyncio.run(_run())
        except Exception as e:
            print(f"[!] winocr error: {e}")
            return []

        results = []
        for line in getattr(result, "lines", []) or []:
            words = getattr(line, "words", []) or []
            if not words:
                continue
            xs1, ys1, xs2, ys2 = [], [], [], []
            for w in words:
                rect = w.bounding_rect
                xs1.append(rect.x)
                ys1.append(rect.y)
                xs2.append(rect.x + rect.width)
                ys2.append(rect.y + rect.height)
            x1, y1, x2, y2 = min(xs1), min(ys1), max(xs2), max(ys2)
            text = getattr(line, "text", "") or ""
            if not text.strip():
                continue
            # Windows OCR per-word confidence provide nahi karta — fixed high value
            results.append((
                [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                text,
                0.9,
            ))
        return results

    def _is_covered(
        self,
        x: int, y: int, w: int, h: int,
        uia_bboxes: list[tuple],
    ) -> bool:
        """
        Check karo ki OCR element pehle se kisi UIA element se substantially
        overlap hota hai. Duplicate entries avoid karne ke liye.
        """
        cx = x + w // 2
        cy = y + h // 2
        d  = self.dedupe_distance

        for (ux, uy, uw, uh) in uia_bboxes:
            # Center point inside UIA bbox (with tolerance)?
            if (ux - d <= cx <= ux + uw + d and
                    uy - d <= cy <= uy + uh + d):
                return True
        return False

    # ─── Visible Filter ───────────────────────────────────────────────────────

    def _filter_visible(self, elements: list[dict], resolution: list[int]) -> list[dict]:
        w, h = resolution
        visible = []
        for el in elements:
            if not el.get("visible", True):
                continue
            b = el.get("bbox", {})
            if (b.get("x", 0) >= w or b.get("y", 0) >= h or
                    b.get("x", 0) + b.get("width", 0) <= 0 or
                    b.get("y", 0) + b.get("height", 0) <= 0):
                continue
            visible.append(el)
        return visible

    # ─── Demo Mode ────────────────────────────────────────────────────────────

    def _demo_elements(self, window_title: str) -> list[dict]:
        """pywinauto nahi hone par realistic demo data."""
        demo = [
            {"element_id": 0,  "source": "UIA", "type": "Window",
             "name": window_title, "clickable": False, "enabled": True, "visible": True,
             "depth": 0, "bbox": {"x": 0, "y": 0, "width": 1920, "height": 1080}, "color": None},
            {"element_id": 1,  "source": "UIA", "type": "MenuBar",
             "name": "Menu Bar", "clickable": False, "enabled": True, "visible": True,
             "depth": 1, "bbox": {"x": 0, "y": 0, "width": 1920, "height": 25}, "color": None},
            {"element_id": 2,  "source": "UIA", "type": "MenuItem",
             "name": "File", "clickable": True, "enabled": True, "visible": True,
             "depth": 2, "bbox": {"x": 5, "y": 0, "width": 35, "height": 25}, "color": None},
            {"element_id": 3,  "source": "UIA", "type": "MenuItem",
             "name": "Edit", "clickable": True, "enabled": True, "visible": True,
             "depth": 2, "bbox": {"x": 45, "y": 0, "width": 35, "height": 25}, "color": None},
            {"element_id": 4,  "source": "UIA", "type": "MenuItem",
             "name": "View", "clickable": True, "enabled": True, "visible": True,
             "depth": 2, "bbox": {"x": 85, "y": 0, "width": 40, "height": 25}, "color": None},
            {"element_id": 5,  "source": "UIA", "type": "TextBox",
             "name": "Text Editor", "clickable": True, "enabled": True, "visible": True,
             "depth": 1, "bbox": {"x": 0, "y": 25, "width": 1920, "height": 1030}, "color": None},
            {"element_id": 6,  "source": "UIA", "type": "Button",
             "name": "Close", "clickable": True, "enabled": True, "visible": True,
             "depth": 1, "bbox": {"x": 1880, "y": 0, "width": 40, "height": 30}, "color": None},
            {"element_id": 7,  "source": "UIA", "type": "Button",
             "name": "Maximize", "clickable": True, "enabled": True, "visible": True,
             "depth": 1, "bbox": {"x": 1840, "y": 0, "width": 40, "height": 30}, "color": None},
            {"element_id": 8,  "source": "UIA", "type": "Button",
             "name": "Minimize", "clickable": True, "enabled": True, "visible": True,
             "depth": 1, "bbox": {"x": 1800, "y": 0, "width": 40, "height": 30}, "color": None},
        ]
        self._element_counter = len(demo)
        return demo


# ─── CLI Test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--deep", action="store_true", help="Deep OCR mode")
    p.add_argument("--delay", type=int, default=5, help="Scan delay (seconds)")
    p.add_argument("--mode", type=str, default="active_window",
                   choices=["active_window", "full_screen", "taskbar"],
                   help="Capture mode")
    p.add_argument("--gpu", action="store_true", help="EasyOCR GPU use karo")
    p.add_argument("--max-size", type=int, default=1280, help="OCR max width (px)")
    args = p.parse_args()

    scraper = ScreenScraper(
        fast_mode=not args.deep,
        capture_mode=args.mode,
        ocr_gpu=args.gpu,
        ocr_max_size=args.max_size,
    )

    print(f"\n{'Deep OCR' if args.deep else 'Fast'} mode — {args.delay}s mein scan hogi...")
    print(f"Capture mode : {args.mode}")
    print("Jis window ko scan karna hai usse active karo!\n")
    time.sleep(args.delay)

    tree = scraper.capture()
    path = scraper.save_json(tree, "ui_tree.json")

    print(f"\n--- Summary ---")
    print(f"  Window       : {tree['active_window_title']}")
    print(f"  Mode         : {tree['mode']}")
    print(f"  Total time   : {tree['capture_time_ms']}ms")
    print(f"  UIA elements : {tree['uia_count']}")
    print(f"  OCR elements : {tree['ocr_count']}")
    print(f"  Total        : {tree['element_count']}")
    print(f"\n  First 5 elements:")
    for el in tree["elements"][:5]:
        color_name = el.get("color", {})
        if isinstance(color_name, dict):
            color_name = color_name.get("name", "?")
        print(f"    [{el['source']}] {el['type']:12s} '{el['name'][:30]:30s}'"
              f"  Color: {color_name}")
    print(f"\n  Full output: {path}")
