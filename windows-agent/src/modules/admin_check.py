"""
Module 1: Super Admin Access & UAC Bypass
-----------------------------------------
Windows ke security rules ke kaaran normal scripts admin apps ko control
nahi kar sakti. Yeh module script ko automatically elevated (admin) mode
mein restart karta hai.

Usage:
    from modules.admin_check import ensure_admin
    ensure_admin()   # Script ke shuru mein call karo
"""

import ctypes
import sys
import os
import subprocess


def is_admin() -> bool:
    """Check karo ki current process admin rights ke saath chal raha hai ya nahi."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_integrity_level() -> str:
    """
    Process ka Windows Integrity Level return karo.
    Low / Medium / High (Admin) / System
    """
    try:
        import ctypes.wintypes
        TOKEN_QUERY = 0x0008
        TokenIntegrityLevel = 25

        hToken = ctypes.wintypes.HANDLE()
        ctypes.windll.advapi32.OpenProcessToken(
            ctypes.windll.kernel32.GetCurrentProcess(),
            TOKEN_QUERY,
            ctypes.byref(hToken)
        )

        cbSize = ctypes.wintypes.DWORD()
        ctypes.windll.advapi32.GetTokenInformation(
            hToken, TokenIntegrityLevel, None, 0, ctypes.byref(cbSize)
        )

        # Simplified — just return based on IsUserAnAdmin
        ctypes.windll.kernel32.CloseHandle(hToken)
    except Exception:
        pass

    if is_admin():
        return "High (Administrator)"
    return "Medium (Standard User)"


def ensure_admin(silent: bool = False) -> bool:
    """
    Agar admin nahi hai toh script ko 'Run as Administrator' ke saath
    automatically relaunch karo aur current process exit karo.

    Args:
        silent: True hone par console messages print nahi karega.

    Returns:
        True  — agar already admin hai
        False — agar re-launch trigger hua (yeh return kabhi nahi aata actually,
                kyunki sys.exit() call ho jata hai)
    """
    if is_admin():
        if not silent:
            print("[✓] Super Admin Access Confirmed!")
            print(f"    Integrity Level: {get_integrity_level()}")
        return True

    if not silent:
        print("[!] Admin rights nahi hain.")
        print("[→] Re-launching with Administrator privileges...")
        print("    (UAC prompt aayega — 'Yes' click karo)")

    try:
        # PyInstaller frozen .exe aur normal Python script dono handle karo
        is_frozen = getattr(sys, "frozen", False)

        if is_frozen:
            # .exe mode: sys.executable hi apna binary hai — sirf args pass karo
            executable = sys.executable
            # sys.argv[0] already executable ka path hai, duplicate nahi karo
            args = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        else:
            # Normal Python script mode
            executable = sys.executable
            script = os.path.abspath(sys.argv[0])
            extra = " ".join(f'"{arg}"' for arg in sys.argv[1:])
            args = f'"{script}"'
            if extra:
                args += f" {extra}"

        ret = ctypes.windll.shell32.ShellExecuteW(
            None,       # Parent window handle
            "runas",    # Verb: run as administrator
            executable, # What to launch
            args,       # Arguments
            None,       # Working directory (None = current)
            1           # SW_SHOWNORMAL — window show karo
        )

        # ShellExecuteW 32 se zyada return kare toh success hai
        if ret <= 32:
            raise RuntimeError(f"ShellExecuteW failed with code {ret}")

    except Exception as e:
        # GUI mode mein input() call nahi — deadlock se bachao
        is_frozen = getattr(sys, "frozen", False)
        has_console = not is_frozen or getattr(sys, "_MEIPASS", None) is None

        if not silent:
            print(f"[✗] Re-launch failed: {e}")
            print("    Please manually 'Run as Administrator' karo.")

        if has_console:
            try:
                input("Press Enter to exit...")
            except EOFError:
                pass  # No console — silently skip

    sys.exit(0)


def check_and_report() -> dict:
    """
    Admin status ka full report dictionary mein return karo.
    GUI ko show karne ke liye useful hai.
    """
    admin = is_admin()
    return {
        "is_admin": admin,
        "integrity_level": get_integrity_level(),
        "executable": sys.executable,
        "pid": os.getpid(),
        "status": "✓ Elevated" if admin else "✗ Not Elevated"
    }


if __name__ == "__main__":
    # Direct test
    report = check_and_report()
    print("\n=== Admin Status Report ===")
    for key, val in report.items():
        print(f"  {key:20s}: {val}")
    print("===========================\n")

    ensure_admin()
    print("[+] All systems go — Admin confirmed!")
