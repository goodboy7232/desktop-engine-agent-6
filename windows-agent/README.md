# Windows Control Agent — Phase 1 + Phase 2 (Full AI Desktop Control)

AI-powered Windows automation agent — Hybrid Multi-Modal Scraper Engine + AI Action Protocol
(Phase 1), aur Gemini-powered autonomous agent loop (Phase 2).

## Problems Solved

| Problem | Fix |
|---------|-----|
| Chrome/web apps ka text miss hota tha | OCR deep mode — screen pe jo bhi likha hai woh capture |
| Color detect nahi hota tha | PIL + numpy pixel sampling — har element ka hex + color name |
| Hardcoded apps mein incomplete elements | OCR + UIA merge — dono sources combine |
| Taskbar / overlays miss ho rahe hain | Full screen + Taskbar capture modes |
| OCR bahut slow tha (60+ seconds) | Resize + NVIDIA GPU + Windows native OCR (winocr) — ~200ms-1s target |
| AI se commands execute karna hai | JSON Command Executor — mouse/keyboard/scan actions |
| Poora task khud AI se karwana hai | Gemini AI Agent loop — scan → decide → act → repeat (Phase 2) |

## Architecture

```
[Screen / Active Window / Taskbar]
       │
       ├──────────────────────────────────────┐
       ▼                                      ▼
[Thread 1: UIA Extraction]         [Thread 2: Screenshot]
  pywinauto → elements list          PIL.ImageGrab → numpy array
       │                                      │
       └──────────────┬───────────────────────┘
                      ▼
           [Color Detection — Fast]
             numpy array se batch sampling
             40-color nearest-RGB table
             → "GitHub Blue", "Dark Gray", etc.
                      │
              (Deep mode only)
                      ▼
           [OCR Engine — Local]
             EasyOCR / PaddleOCR
             Image resize to 1280px max before OCR
             UIA se miss hua text detect
             Duplicates dedupe
                      │
                      ▼
           [Final JSON Output]
             UIA + OCR merged
             Color info har element mein
                      │
                      ▼
           [AI Action Protocol]
             JSON commands → mouse/keyboard/scan
             click(x,y) | type(text) | hotkey(...) | scan(...)
```

## Capture Modes

| Mode | What it captures | Use case |
|------|-----------------|----------|
| **Active Window** (default) | UIA + OCR of the focused window | Normal app interaction |
| **Full Screen** | OCR of entire screen | Taskbar, overlays, browser tabs, system tray |
| **Taskbar** | OCR of bottom 80px | Taskbar icons, start menu, clock, system tray |

## Scan Modes (within each capture mode)

| Mode | Time | What it captures |
|------|------|-----------------|
| ⚡ **Fast** (default) | ~100-300ms | UIA elements + color |
| 🔬 **Deep** | 1-3 seconds | UIA + OCR text + color |

GUI mein **Mode button** se toggle karo. OCR model pehli baar 3-5s mein load hota hai, baad mein fast hota hai.

## OCR Speed Optimization

Old code: 1920x1080 screenshot → EasyOCR → **60+ seconds**  
New code: auto-resize to 1280px max → EasyOCR → **1-3 seconds**

```python
scraper = ScreenScraper(
    fast_mode=False,
    ocr_max_size=1280,   # 4K screens ke liye bhi fast
    ocr_gpu=False,       # True karo agar NVIDIA GPU + CUDA hai
)
```

## JSON Output Format

```json
{
  "active_window_title": "Chrome",
  "mode": "deep+OCR",
  "capture_time_ms": 1250,
  "uia_count": 15,
  "ocr_count": 42,
  "element_count": 57,
  "elements": [
    {
      "element_id": 0,
      "source": "UIA",
      "type": "Button",
      "name": "Close",
      "clickable": true,
      "enabled": true,
      "visible": true,
      "depth": 1,
      "bbox": {"x": 1856, "y": 0, "width": 65, "height": 57},
      "color": {
        "hex": "#DC3633",
        "name": "Crimson (Error/Close)",
        "rgb": [220, 54, 51]
      }
    },
    {
      "element_id": 16,
      "source": "OCR",
      "type": "OCR_Text",
      "name": "तरीका 3: लोकल OCR का बैकअप",
      "confidence": 0.923,
      "clickable": true,
      "bbox": {"x": 497, "y": 446, "width": 1001, "height": 35},
      "color": {
        "hex": "#E6EDF3",
        "name": "White",
        "rgb": [230, 237, 243]
      }
    }
  ]
}
```

## AI Action Protocol — JSON Commands

Tum AI ko screen JSON bhejoge, AI response mein yeh JSON format bhejega:

```json
{
  "actions": [
    {"action": "click", "x": 100, "y": 200},
    {"action": "click_element", "element_id": 5},
    {"action": "click_text", "text": "Publish", "source": "OCR"},
    {"action": "type", "text": "hello world", "clear_first": false},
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
```

### Supported Actions

| Action | Description | Required fields |
|--------|-------------|-----------------|
| `click` | Mouse click at (x, y) | `x`, `y` |
| `right_click` | Right-click at (x, y) | `x`, `y` |
| `double_click` | Double-click at (x, y) | `x`, `y` |
| `move` | Move cursor to (x, y) | `x`, `y` |
| `drag` | Drag from → to | `from_x`, `from_y`, `to_x`, `to_y` |
| `scroll` | Scroll at (x, y) | `x`, `y`, `amount`, `direction` |
| `type` | Type text | `text` |
| `hotkey` | Press key combo | `keys` (list) |
| `press` | Press single key | `key` |
| `click_element` | Click by element_id | `element_id` |
| `click_text` | Click by text match | `text` |
| `scan` | Rescan active window | `mode` (fast/deep) |
| `scan_fullscreen` | Rescan full screen | `mode` (fast/deep) |
| `scan_taskbar` | Rescan taskbar | `mode` (fast/deep) |
| `wait` | Pause | `seconds` |

### Execute JSON from File

```bash
python src/main.py --exec-json command.json
```

### Execute JSON from GUI

GUI mein **"🤖 Run JSON"** button dabao → JSON file select karo → automatic execute.

## Phase 2 — Full AI Desktop Control (Gemini)

Ab tumhe har action manually JSON mein likhne ki zaroorat nahi. Ek task type karo
(e.g. "Notepad khol ke 'Hello World' likho aur save karo"), aur Gemini khud
scan → decide → execute loop chalata hai jab tak task complete na ho jaaye
(ya max steps khatam ho jaayen — safety cap).

```
[Screen scan (fast, ~1s target)] → [Gemini: agla step decide karo] → [Actions execute] → repeat
```

### Setup

1. **Gemini API key lo**: [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (free tier available)
2. **Key ko local machine par save karo** (yeh .exe har user ke apne PC par chalta hai,
   isliye key bhi wahi locally store hoti hai — kabhi source code ya cloud mein nahi):
   ```bash
   python src/main.py --set-gemini-key YOUR_KEY_HERE
   ```
   ya GUI mein **⚙ Settings** button se paste karo, ya environment variable set karo:
   `GEMINI_API_KEY`
3. **SDK install karo**:
   ```bash
   pip install google-generativeai
   ```

### Run — CLI

```bash
python src/main.py --ai-task "Notepad khol ke Hello World likho"
python src/main.py --ai-task "Chrome mein youtube.com khol do" --ai-max-steps 10
```

### Run — GUI

GUI mein neeche-right **"🧠 AI Task"** box mein task likho aur **▶ Run** dabao.
**■ Stop** se kabhi bhi rok sakte ho; emergency stop (mouse top-left corner) bhi kaam karta hai.

### Safety

- `--ai-max-steps` (default 15) — infinite loop se bachne ke liye hard cap
- Emergency stop (mouse ko screen ke top-left corner mein le jaao) turant loop rok deta hai
- Gemini sirf allowed actions hi bhej sakta hai (click/type/scroll/etc — koi shell/file access nahi)
- API key kabhi log/print nahi hoti

## OCR Speed & GPU Acceleration

Teen OCR backends support karte hain, priority order mein (auto-detect):

| Backend | Speed | Setup | Notes |
|---------|-------|-------|-------|
| **`winocr`** (Windows native) | ⚡ Fastest (~50-200ms) | `pip install winocr` | Koi model load nahi — OS ka built-in `Windows.Media.Ocr` engine. Windows 10/11 only. |
| **`easyocr` + NVIDIA GPU** | Fast (~200-500ms) | `pip install easyocr torch` (CUDA build) | Auto-detects GPU via `torch.cuda.is_available()` |
| **`easyocr` CPU** | Slow (~1-3s) | `pip install easyocr` | Fallback jab GPU na ho |
| **`paddleocr`** | Medium (CPU) | `pip install paddlepaddle paddleocr` | easyocr CPU se 2-3x fast |

```bash
# Backend explicitly choose karo
python src/main.py --cli --deep --ocr-backend winocr
python src/main.py --cli --deep --ocr-backend easyocr --ocr-gpu on
python src/main.py --cli --deep --ocr-backend auto      # default — best available

# GPU control
python src/main.py --cli --deep --ocr-gpu auto   # NVIDIA GPU detect karo (default)
python src/main.py --cli --deep --ocr-gpu on      # force GPU
python src/main.py --cli --deep --ocr-gpu off     # force CPU
```

NVIDIA GPU ke liye CUDA-enabled torch chahiye:
```bash
pip install torch --index-url https://download.pytorch.org/whl/cu121
```

## Quick Start

### Step 1: Dependencies Install Karo

```bash
# Fast mode ke liye (UIA + Color):
pip install pywinauto comtypes pyautogui pynput pillow numpy opencv-python-headless pyperclip pyinstaller

# Deep mode ke liye (+ OCR) — ek choose karo:
pip install easyocr          # EasyOCR (Hindi + English, GPU/CPU)
# YA
pip install paddlepaddle paddleocr   # PaddleOCR (CPU par faster)
```

### Step 2: Run Karo

```bash
# Full GUI
python src/main.py

# CLI fast scan test
python src/main.py --cli

# CLI deep OCR scan
python src/main.py --cli --deep

# Full screen deep scan
python src/main.py --cli --deep --scan-mode full_screen

# Taskbar deep scan
python src/main.py --cli --deep --scan-mode taskbar

# GPU OCR
python src/main.py --cli --deep --gpu

# Execute JSON commands
python src/main.py --exec-json command.json

# Phase 2: AI agent — full autonomous task
python src/main.py --ai-task "Notepad khol ke Hello likho"

# Phase 2: Gemini key save karo (ek baar)
python src/main.py --set-gemini-key YOUR_KEY

# OCR backend/GPU choose karo
python src/main.py --cli --deep --ocr-backend winocr
python src/main.py --cli --deep --ocr-backend easyocr --ocr-gpu on

# Admin check skip (development)
python src/main.py --no-admin
```

### Step 3: .exe Build Karo

```bash
build.bat          # Windows par
```

Output: `dist/WindowsControlAgent.exe`

## GUI Features

| Feature | Description |
|---------|-------------|
| **🔍 Scan Active Window** | UIA + OCR of focused window |
| **🖥 Scan Full Screen** | Full screen OCR (taskbar + overlays) |
| **⬛ Scan Taskbar** | Only taskbar OCR |
| **⚡ FAST / 🔬 DEEP toggle** | Mode switch — fast ya OCR mode |
| **🤖 Run JSON** | Load + execute JSON command file |
| **🧠 AI Task** | Task type karo, Gemini autonomous loop chalao (Phase 2) |
| **⚙ Settings** | Gemini API key entry (local machine par save) |
| **Color swatch** | Har element card mein color square + name + hex |
| **UIA / OCR badge** | Blue = UIA, Orange = OCR source |
| **Source filter** | Filter dropdown mein "UIA" ya "OCR" select karo |
| **Color search** | Filter box mein "blue" ya "dark" type karo |
| **Capture time** | Status bar mein milliseconds dikhta hai |
| **5s countdown** | Scan se pehle window switch karne ka time |
| **Emergency stop** | Mouse top-left corner = instant stop |

## Speed Tips

1. **Fast mode default rakho** — Chrome ke liye UIA bhi bahut elements deta hai
2. **Deep mode sirf tab** — jab Chrome/Electron apps ka screen text chahiye
3. **OCR model preload** — app launch karte hi Deep mode toggle karo, model background mein load hoga
4. **Active window crop** — OCR full screen nahi, sirf active window pe chalti hai
5. **Taskbar chahiye toh** — "Scan Taskbar" ya "Scan Full Screen" use karo

## Color Detection — 40 Named Colors

Nearest-RGB algorithm se 40 predefined colors mein se closest match milti hai:

- `Black`, `White`, `Gray`, `Dark Gray`, `Very Dark (Background)`
- `Red`, `Dark Red`, `Crimson (Error/Close)`, `Light Red`
- `GitHub Blue (Link)`, `Accent Blue (Button)`, `Windows Blue`
- `GitHub Green (Success)`, `Warning Yellow`, `Orange`
- `GitHub Dark BG`, `VS Code Dark BG`, `GitHub Dark Panel` …aur aur

## File Structure

```
windows-agent/
├── src/
│   ├── main.py                    # Entry point (argparse + admin check + GUI + AI task)
│   ├── modules/
│   │   ├── admin_check.py         # Module 1: UAC bypass (frozen .exe safe)
│   │   ├── screen_scraper.py      # Module 2: Hybrid UIA + OCR + Color (winocr/easyocr/paddleocr)
│   │   ├── input_automation.py    # Module 3: Mouse/keyboard automation
│   │   ├── command_executor.py    # Module 4: AI JSON command protocol
│   │   ├── agent_config.py        # Module 5: Local Gemini key + preference storage
│   │   ├── gemini_client.py       # Module 6: Gemini API wrapper (screen JSON → action JSON)
│   │   └── ai_agent.py            # Module 7: Autonomous scan→decide→execute loop
│   └── gui/
│       ├── app.py                 # Tkinter dashboard (+ AI Task panel, Settings dialog)
│       └── __init__.py
├── requirements.txt               # All dependencies (OCR + Gemini SDK)
├── build.spec                     # PyInstaller config
├── build.bat                      # One-click .exe builder
├── version_info.txt               # .exe version metadata
└── README.md
```

## Architecture (Phase 2 — Implemented)

```
[Task: "Notepad khol ke Hello likho"]
           │
           ▼
   ┌───────────────────┐
   │   AI Agent Loop    │◄────────────────────┐
   └───────┬───────────┘                     │
           ▼                                  │
   [screen_scraper: fast scan ~1s]            │
           ▼                                  │
   [gemini_client: decide next actions]       │
           ▼                                  │
   [command_executor: click/type/scroll]      │
           │                                  │
           └── done? ──── no ─────────────────┘
                │
               yes
                ▼
         [Task Complete]
```
