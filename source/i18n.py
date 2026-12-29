"""Language for this process. Settings take effect on the next launch."""
import json
import os
from pathlib import Path

PREFERENCE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config") / "nexus-mouse" / "language"

def preference():
    try:
        lang = PREFERENCE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "auto"
    return lang if lang in ("en", "ru") else "auto"

def resolve(language):
    if language in ("ru", "en"):
        return language
    locale = next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG") if os.environ.get(k)), "en")
    return "ru" if locale.lower().split(":")[0].split(".")[0].replace("-", "_").split("_")[0] == "ru" else "en"

LANG = resolve(os.getenv("MICAFORM_LANG") or preference())
ENGLISH = json.loads(Path(__file__).with_name("en.json").read_text(encoding="utf-8"))

def tr(message):
    return ENGLISH.get(message, message) if LANG == "en" else message
