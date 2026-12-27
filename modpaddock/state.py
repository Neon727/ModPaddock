import json
import logging
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "ModPaddock"


def app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


STATE_PATH = app_data_dir() / "state.json"
HISTORY_PATH = app_data_dir() / "history.jsonl"
TRASH_DIR = app_data_dir() / "trash"

DEFAULT_STATE = {
    "game_dir": None,
    "install_dir": None,
    "replace_repo": False,
    "mods_dir": None,
    "disabled_dir": None,
    "onboarded": False,
    "api_key": "",
    "profiles": {},
    "installed": {},
}

_state_lock = threading.RLock()


def _read_state() -> dict:
    data = {}
    if STATE_PATH.exists():
        try:
            data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("state is not a JSON object")
        except ValueError:
            # Keep the damaged file for recovery instead of overwriting it.
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
            backup = STATE_PATH.with_name(f"state.corrupt-{stamp}.json")
            os.replace(STATE_PATH, backup)
            logging.warning("Unreadable state file moved to %s", backup)
            data = {}
    state = json.loads(json.dumps(DEFAULT_STATE))
    if isinstance(data, dict):
        state.update(data)
        if "onboarded" not in data and data.get("game_dir"):
            state["onboarded"] = True
    state.setdefault("installed", {})
    state.setdefault("profiles", {})
    return state


def _write_state(state: dict) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def load_state() -> dict:
    with _state_lock:
        return _read_state()


def save_state(state: dict) -> None:
    with _state_lock:
        _write_state(state)


def mutate_state(fn):
    with _state_lock:
        state = _read_state()
        result = fn(state)
        _write_state(state)
        return result


def append_history(event: dict) -> None:
    event = {"ts": datetime.now(timezone.utc).isoformat(), **event}
    with _state_lock:
        with HISTORY_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_history(limit: int = 50) -> list[dict]:
    if not HISTORY_PATH.exists():
        return []
    lines = HISTORY_PATH.read_text(encoding="utf-8").splitlines()
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return list(reversed(out))
