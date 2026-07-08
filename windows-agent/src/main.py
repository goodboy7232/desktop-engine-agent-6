"""
Windows Control Agent — Phase 1 Entry Point
============================================
Yeh script:
1. Admin privileges check karta hai (aur zaroorat par relaunch karta hai)
2. Tkinter GUI dashboard launch karta hai
3. Teeno core modules ko integrate karta hai:
   - admin_check  : UAC bypass / elevation
   - screen_scraper : UIA tree → JSON
   - input_automation : Mouse/keyboard control

Run karne ka tarika:
    python main.py                 # Normal mode (auto-elevation hogi)
    python main.py --no-admin      # Admin check skip karo (testing ke liye)
    python main.py --cli           # GUI nahi — sirf CLI scan test
"""

import sys
import os
import argparse
from typing import Optional

# ── Path setup ─────────────────────────────────────────────────────────────────
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SRC_DIR)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Windows Control Agent — Phase 1 Local Engine"
    )
    parser.add_argument(
        "--no-admin", action="store_true",
        help="Admin check skip karo (testing / development ke liye)"
    )
    parser.add_argument(
        "--cli", action="store_true",
        help="GUI ki jagah CLI test mode mein run karo"
    )
    parser.add_argument(
        "--scan-only", action="store_true",
        help="Sirf ek scan karo, JSON save karo, aur exit karo"
    )
    parser.add_argument(
        "--exec-json", type=str, metavar="FILE",
        help="JSON command file execute karo (mouse/keyboard actions)"
    )
    parser.add_argument(
        "--scan-mode", type=str, default="active_window",
        choices=["active_window", "full_screen", "taskbar"],
        help="Scan mode: active_window | full_screen | taskbar"
    )
    parser.add_argument(
        "--deep", action="store_true",
        help="Deep OCR mode (fast mode off)"
    )
    parser.add_argument(
        "--gpu", action="store_true",
        help="(legacy) EasyOCR GPU force karo — --ocr-gpu on jaisa hi hai"
    )
    parser.add_argument(
        "--ocr-gpu", type=str, default="auto", choices=["auto", "on", "off"],
        help="NVIDIA GPU OCR ke liye: auto (detect) | on (force) | off"
    )
    parser.add_argument(
        "--ocr-backend", type=str, default="auto",
        choices=["auto", "winocr", "easyocr", "paddleocr"],
        help="OCR backend: auto (winocr>easyocr>paddleocr) | winocr (fastest, Windows native) | easyocr | paddleocr"
    )
    parser.add_argument(
        "--ai-task", type=str, metavar="TASK",
        help="Gemini AI ko diya jaane wala task — poora agent loop headless chalega"
    )
    parser.add_argument(
        "--ai-max-steps", type=int, default=15,
        help="AI agent loop ke liye max steps (default 15)"
    )
    parser.add_argument(
        "--set-gemini-key", type=str, metavar="KEY",
        help="Gemini API key ko local config mein save karo aur exit"
    )
    return parser.parse_args()


def _resolve_ocr_gpu(args) -> Optional[bool]:
    """--gpu (legacy) aur --ocr-gpu dono se effective GPU setting nikaalo."""
    if args.gpu:
        return True
    if args.ocr_gpu == "on":
        return True
    if args.ocr_gpu == "off":
        return False
    return None  # auto-detect


def run_cli_test(args):
    """Headless CLI mode — GUI ke bina modules test karo."""
    print("\n" + "="*50)
    print("  Windows Control Agent — CLI Test Mode")
    print("="*50)

    from modules.admin_check import check_and_report
    from modules.screen_scraper import ScreenScraper
    from modules.input_automation import InputAutomation
    from modules.command_executor import CommandExecutor, validate_command_json
    import json
    import time

    # Admin check
    print("\n[1/3] Admin Status:")
    report = check_and_report()
    for k, v in report.items():
        print(f"     {k:20s}: {v}")

    # Scan
    print(f"\n[2/3] Screen Scan (mode={args.scan_mode}, deep={args.deep}, 5s delay):")
    print("      Abhi kisi bhi window ko active karo...")
    time.sleep(5)

    scraper = ScreenScraper(
        fast_mode=not args.deep,
        capture_mode=args.scan_mode,
        ocr_gpu=_resolve_ocr_gpu(args),
        ocr_backend=args.ocr_backend,
    )
    tree = scraper.capture()
    path = scraper.save_json(tree, "ui_tree.json")

    print(f"\n      Captured {tree['element_count']} elements")
    print(f"      JSON saved: {path}")
    print("\n      Preview (first 3 elements):")
    for el in tree["elements"][:3]:
        print(f"        [{el['element_id']}] {el['type']:12s} '{el['name']}' @ {el['bbox']}")

    # Input test (harmless)
    print("\n[3/3] Input Automation (harmless test):")
    bot = InputAutomation(move_duration=0.5)
    w, h = bot.get_screen_size()
    print(f"      Screen size: {w}x{h}")
    print(f"      Current cursor: {bot.get_cursor_position()}")

    # JSON command execution if provided
    if args.exec_json:
        print(f"\n[4/3] Executing JSON command file: {args.exec_json}")
        try:
            with open(args.exec_json, "r", encoding="utf-8") as f:
                data = json.load(f)
            ok, errors = validate_command_json(data)
            if not ok:
                print("      Invalid JSON:", errors)
            else:
                executor = CommandExecutor(bot, scraper)
                summary = executor.execute_data(data)
                print(f"      Done: {summary['executed']} OK, {summary['failed']} fail")
        except Exception as e:
            print(f"      Error: {e}")
    else:
        print("      Action log (no actual actions in CLI test):")
        for entry in bot.log.get_all():
            print(f"        {entry}")

    print("\n" + "="*50)
    print("  Phase 1 CLI Test Complete!")
    print("  GUI mode ke liye: python main.py")
    print("="*50 + "\n")


def run_scan_only(args):
    """Sirf scan karo aur JSON export karo."""
    from modules.screen_scraper import ScreenScraper
    import time

    print(f"Scan Only Mode — mode={args.scan_mode}, deep={args.deep}, 5s delay...")
    time.sleep(5)

    scraper = ScreenScraper(
        fast_mode=not args.deep,
        capture_mode=args.scan_mode,
        ocr_gpu=_resolve_ocr_gpu(args),
        ocr_backend=args.ocr_backend,
    )
    tree = scraper.capture()
    path = scraper.save_json(tree, "ui_tree.json")
    print(f"Done! {tree['element_count']} elements → {path}")


def run_gui():
    """Full Tkinter GUI launch karo."""
    try:
        from gui.app import ControlAgentApp
        app = ControlAgentApp()
        app.mainloop()
    except ImportError as e:
        print(f"[✗] GUI import error: {e}")
        print("    tkinter installed hai? Python default mein include karta hai.")
        sys.exit(1)
    except Exception as e:
        print(f"[✗] GUI error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def run_exec_json(args):
    """Headless JSON command execution."""
    from modules.screen_scraper import ScreenScraper
    from modules.input_automation import InputAutomation
    from modules.command_executor import CommandExecutor, validate_command_json
    import json
    import time

    if not os.path.exists(args.exec_json):
        print(f"[✗] File not found: {args.exec_json}")
        sys.exit(1)

    with open(args.exec_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    ok, errors = validate_command_json(data)
    if not ok:
        print("[✗] Invalid JSON command:")
        for err in errors:
            print(f"    - {err}")
        sys.exit(1)

    print(f"[→] Executing JSON command file: {args.exec_json}")
    bot = InputAutomation(move_duration=0.3)
    scraper = ScreenScraper(
        fast_mode=not args.deep,
        capture_mode=args.scan_mode,
        ocr_gpu=_resolve_ocr_gpu(args),
        ocr_backend=args.ocr_backend,
    )
    executor = CommandExecutor(bot, scraper)
    summary = executor.execute_data(data)
    print(f"[✓] Done: {summary['executed']} OK, {summary['failed']} fail, {summary['skipped']} skipped")
    if summary.get("emergency_stopped"):
        print("[!] Emergency stop was triggered")


def run_ai_task(args):
    """Headless Phase 2 — Gemini AI ko poora desktop control loop chalane do."""
    from modules.screen_scraper import ScreenScraper
    from modules.input_automation import InputAutomation
    from modules.command_executor import CommandExecutor
    from modules.gemini_client import GeminiClient
    from modules.ai_agent import AIAgent
    from modules.agent_config import has_gemini_api_key

    if not has_gemini_api_key():
        print("[✗] Gemini API key nahi mili.")
        print("    python main.py --set-gemini-key YOUR_KEY   (ek baar save karo)")
        print("    YA environment variable GEMINI_API_KEY set karo")
        sys.exit(1)

    bot = InputAutomation(move_duration=0.3)
    scraper = ScreenScraper(
        fast_mode=True,
        capture_mode=args.scan_mode,
        ocr_gpu=_resolve_ocr_gpu(args),
        ocr_backend=args.ocr_backend,
    )
    executor = CommandExecutor(bot, scraper)

    try:
        gemini = GeminiClient()
    except Exception as e:
        print(f"[✗] Gemini init failed: {e}")
        sys.exit(1)

    agent = AIAgent(scraper, executor, gemini)
    result = agent.run_task(args.ai_task, max_steps=args.ai_max_steps, scan_mode=args.scan_mode)
    print(f"\n[✓] AI task result: {result['status']}  ({result['steps']} steps)")


def main():
    args = parse_args()

    # --set-gemini-key admin check aur GUI dono se pehle handle hota hai (bas local file likhta hai)
    if args.set_gemini_key:
        from modules.agent_config import save_gemini_api_key
        try:
            save_gemini_api_key(args.set_gemini_key)
            print("[✓] Gemini API key local config mein save ho gayi.")
        except Exception as e:
            print(f"[✗] Save failed: {e}")
            sys.exit(1)
        return

    headless = args.cli or args.exec_json or args.scan_only or args.ai_task

    # ── Admin Check ────────────────────────────────────────────────────────────
    if not args.no_admin:
        try:
            from modules.admin_check import ensure_admin
            ensure_admin(silent=headless)
        except SystemExit:
            # ensure_admin ne relaunch trigger kiya — exit normal hai
            sys.exit(0)
        except Exception as e:
            # Non-Windows system par gracefully fail karo
            if headless:
                print(f"[!] Admin check skipped (non-Windows): {e}")
    else:
        print("[!] Admin check skipped (--no-admin flag)")

    # ── Run Mode ──────────────────────────────────────────────────────────────
    if args.ai_task:
        run_ai_task(args)
    elif args.exec_json:
        run_exec_json(args)
    elif args.scan_only:
        run_scan_only(args)
    elif args.cli:
        run_cli_test(args)
    else:
        run_gui()


if __name__ == "__main__":
    main()
