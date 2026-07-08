"""
Module 5: Local Agent Config — API Keys & Preferences
-------------------------------------------------------
Yeh .exe user ke apne Windows PC par chalta hai, isliye API keys
Replit secrets mein store karne ka koi matlab nahi — woh sirf is dev
environment tak seemित rehte. Isliye key ko user ki apni machine par,
apni user-profile directory mein, local JSON file mein store karte hain.

Priority (sabse pehle jo mile wahi use hota hai):
  Gemini:
    1. Environment variable GEMINI_API_KEY
    2. Local config file  ~/.windows_control_agent/config.json
  OpenRouter:
    1. Environment variable OPENROUTER_API_KEY
    2. Local config file  ~/.windows_control_agent/config.json

Config file kabhi bhi git mein commit nahi hoti (user directory ke bahar hai),
aur GUI/CLI se hi likhi/padhi jaati hai — source code mein key kabhi hardcode
nahi hoti.
"""

from __future__ import annotations

import json
import os
import stat

_CONFIG_DIR_NAME = ".windows_control_agent"
_CONFIG_FILE_NAME = "config.json"

# OpenRouter ke popular models
OPENROUTER_MODELS = [
    "google/gemini-2.0-flash-exp:free",
    "google/gemini-2.5-flash",
    "google/gemini-2.5-pro",
    "anthropic/claude-3.5-haiku",
    "anthropic/claude-sonnet-4",
    "openai/gpt-4.1-mini",
    "openai/gpt-4o",
    "meta-llama/llama-3.3-70b-instruct",
]
OPENROUTER_DEFAULT_MODEL = OPENROUTER_MODELS[0]


def _config_dir() -> str:
    home = os.path.expanduser("~")
    path = os.path.join(home, _CONFIG_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _config_path() -> str:
    return os.path.join(_config_dir(), _CONFIG_FILE_NAME)


def _read_config() -> dict:
    path = _config_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _write_config(data: dict) -> None:
    path = _config_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    # Best-effort: sirf owner read/write (Windows par no-op, POSIX par kaam karta hai)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass


# ── Gemini ────────────────────────────────────────────────────────────────────

def get_gemini_api_key() -> str | None:
    """Env var pehle check karo, phir local config file."""
    env_key = os.environ.get("GEMINI_API_KEY")
    if env_key:
        return env_key
    return _read_config().get("gemini_api_key")


def save_gemini_api_key(key: str) -> None:
    """Local config file mein Gemini key save karo."""
    if not key or not key.strip():
        raise ValueError("Empty API key")
    data = _read_config()
    data["gemini_api_key"] = key.strip()
    _write_config(data)


def clear_gemini_api_key() -> None:
    data = _read_config()
    data.pop("gemini_api_key", None)
    _write_config(data)


def has_gemini_api_key() -> bool:
    return bool(get_gemini_api_key())


# ── OpenRouter ────────────────────────────────────────────────────────────────

def get_openrouter_api_key() -> str | None:
    """Env var pehle check karo, phir local config file."""
    env_key = os.environ.get("OPENROUTER_API_KEY")
    if env_key:
        return env_key
    return _read_config().get("openrouter_api_key")


def save_openrouter_api_key(key: str) -> None:
    """Local config file mein OpenRouter key save karo."""
    if not key or not key.strip():
        raise ValueError("Empty API key")
    data = _read_config()
    data["openrouter_api_key"] = key.strip()
    _write_config(data)


def clear_openrouter_api_key() -> None:
    data = _read_config()
    data.pop("openrouter_api_key", None)
    _write_config(data)


def has_openrouter_api_key() -> bool:
    return bool(get_openrouter_api_key())


def get_openrouter_model() -> str:
    """Saved OpenRouter model return karo, ya default."""
    return _read_config().get("openrouter_model", OPENROUTER_DEFAULT_MODEL)


def set_openrouter_model(model: str) -> None:
    """OpenRouter model config mein save karo."""
    if not model or not model.strip():
        raise ValueError("Empty model name")
    data = _read_config()
    data["openrouter_model"] = model.strip()
    _write_config(data)


# ── Provider Preference ───────────────────────────────────────────────────────

def get_ai_provider() -> str:
    """
    Active AI provider return karo: "gemini" ya "openrouter".
    Default: "gemini" (backwards compatible).
    """
    return _read_config().get("ai_provider", "gemini")


def set_ai_provider(provider: str) -> None:
    """provider must be "gemini" or "openrouter"."""
    if provider not in ("gemini", "openrouter"):
        raise ValueError(f"Unknown provider: {provider!r}. Use 'gemini' or 'openrouter'.")
    data = _read_config()
    data["ai_provider"] = provider
    _write_config(data)


# ── Generic Preferences ───────────────────────────────────────────────────────

def get_preference(key: str, default=None):
    return _read_config().get(key, default)


def set_preference(key: str, value) -> None:
    data = _read_config()
    data[key] = value
    _write_config(data)
