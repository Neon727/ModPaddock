"""BeamNG's own record of which mods are active: <mods folder>/db.json.

The game loads it at startup and rewrites it from memory while it runs.
"""
import json
import logging
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import state

KEEP = 10
_NAME = re.compile(r"db-\d{8}-\d{6}-\d{6}\.json")


def _backup_dir() -> Path:
    return state.STATE_PATH.parent / "db-backups"


def list_backups() -> list[str]:
    """Newest first."""
    folder = _backup_dir()
    if not folder.is_dir():
        return []
    return sorted((p.name for p in folder.iterdir() if _NAME.fullmatch(p.name)), reverse=True)


def backup(mods_root: Path, force: bool = False) -> None:
    source = mods_root / "db.json"
    if not _load(mods_root):
        return
    folder = _backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    newest = next(iter(list_backups()), None)
    # One copy per burst: disabling forty mods must not push out every older backup.
    if not force and newest and time.time() - (folder / newest).stat().st_mtime < 60:
        return
    shutil.copyfile(source, folder / f"db-{datetime.now():%Y%m%d-%H%M%S-%f}.json")
    for name in list_backups()[KEEP:]:
        (folder / name).unlink()


def restore(mods_root: Path, name: str) -> None:
    if not _NAME.fullmatch(name):
        raise ValueError("Invalid backup name")
    data = (_backup_dir() / name).read_bytes()
    backup(mods_root, force=True)
    temp = mods_root / "db.json.modpaddock"
    temp.write_bytes(data)
    os.replace(temp, mods_root / "db.json")


def _load(mods_root: Path) -> dict | None:
    try:
        data = json.loads((mods_root / "db.json").read_text(encoding="utf-8-sig"), strict=False)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("mods"), dict) else None


def _key(value: str) -> str:
    return value.replace("\\", "/").lstrip("/").lower()


def _entries(data: dict, relative: str):
    wanted = _key(f"mods/{relative}")
    return [e for e in data["mods"].values()
            if isinstance(e, dict) and _key(str(e.get("fullpath", ""))) == wanted]


def read(mods_root: Path) -> dict[str, bool]:
    """Active flags keyed by lower-case path inside the mods folder."""
    data = _load(mods_root)
    out = {}
    for entry in (data["mods"].values() if data else []):
        if isinstance(entry, dict) and entry.get("fullpath"):
            out[_key(str(entry["fullpath"])).removeprefix("mods/")] = entry.get("active") is not False
    return out


def set_active(mods_root: Path, relative: str, active: bool) -> bool:
    """Returns False if the game has no entry for this file, so nothing was written."""
    data = _load(mods_root)
    entries = _entries(data, relative) if data else []
    if not entries:
        return False
    backup(mods_root)
    for entry in entries:
        entry["active"] = active
    temp = mods_root / "db.json.modpaddock"
    try:
        temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, mods_root / "db.json")
    except OSError:
        logging.warning("Could not write db.json", exc_info=True)
        temp.unlink(missing_ok=True)
        raise
    return True
