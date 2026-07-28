"""
Central configuration for Minute — AI Meeting Assistant.

Reads settings from environment variables (via python-dotenv) so real API
keys never live in source code. Copy .env.example to .env and fill it in,
or set the equivalent variables in Streamlit secrets when deploying.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _get_setting(key: str, default: str = "") -> str:
    """
    Resolve a setting from, in order: Streamlit secrets (used on Streamlit
    Community Cloud, where a .env file isn't deployed), then environment
    variables / .env (used for local runs). Safe to call even outside a
    Streamlit context or before secrets.toml exists.
    """
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)

# --- Paths -------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "minute.db"
TEMP_DIR = DATA_DIR / "tmp"
TEMP_DIR.mkdir(exist_ok=True)

# --- App metadata --------------------------------------------------------
APP_NAME = "Minute"
APP_TAGLINE = "AI Meeting Assistant"
APP_ICON = "🎙️"

# --- Transcription backend ----------------------------------------------
# "Local Whisper" runs the open-source model on-device (free, but needs
# real RAM/CPU — best for running on your own machine).
# "OpenAI Whisper API" sends audio to OpenAI's hosted endpoint instead —
# much lighter, no torch/model download, well-suited to Streamlit
# Community Cloud's limited free-tier resources.
TRANSCRIPTION_BACKENDS = ["Local Whisper", "OpenAI Whisper API"]
DEFAULT_TRANSCRIPTION_BACKEND = _get_setting("TRANSCRIPTION_BACKEND", "Local Whisper")

WHISPER_MODEL_SIZES = ["tiny", "base", "small", "medium", "large-v3"]
DEFAULT_WHISPER_MODEL = _get_setting("WHISPER_MODEL_SIZE", "base")

# --- LLM providers (summarization / extraction) -------------------------
LLM_PROVIDERS = ["OpenAI", "Gemini"]
DEFAULT_LLM_PROVIDER = _get_setting("LLM_PROVIDER", "OpenAI")

OPENAI_API_KEY = _get_setting("OPENAI_API_KEY", "")
OPENAI_MODEL = _get_setting("OPENAI_MODEL", "gpt-4o-mini")

GEMINI_API_KEY = _get_setting("GEMINI_API_KEY", "")
GEMINI_MODEL = _get_setting("GEMINI_MODEL", "gemini-1.5-flash")

# --- Priority levels used across the app --------------------------------
PRIORITIES = ["High", "Medium", "Low"]
STATUSES = ["Open", "In Progress", "Done"]

# --- Theme tokens (kept here so Python + CSS agree on the palette) ------
THEME = {
    "bg": "#14161a",
    "panel": "#1b1e25",
    "panel_border": "#2a2e37",
    "paper": "#f6f1e7",
    "ink": "#2b2620",
    "brass": "#c98a3a",
    "brass_bright": "#e0a75e",
    "teal": "#3ea8a4",
    "text": "#eae6df",
    "muted": "#8a8f98",
    "danger": "#d9534f",
}
