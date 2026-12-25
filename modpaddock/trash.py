"""Trashing and restoring mods. Each trashed file gets a JSON note beside it."""
import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .state import TRASH_DIR, append_history, load_state, mutate_state

SUBDIRS = ("", "repo", "multiplayer", "multiplayser", "unpacked")
_NAME = re.compile(r"^(\d{14})(?:-\d+)?_(.+\.zip)$", re.IGNORECASE)


def _note_path(item: Path) -> Path:
    return item.with_name(item.name + ".json")


def put(path: Path, *, subdir: str, enabled: bool, meta: dict) -> Path:
    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d%H%M%S")
    dest = TRASH_DIR / f"{stamp}_{path.name}"
    n = 0
    while dest.exists():
        n += 1
        dest = TRASH_DIR / f"{stamp}-{n}_{path.name}"
    # If this fails, let the error surface: never fall back to permanent deletion.
    shutil.move(str(path), str(dest))
    note = {
        "filename": path.name,
        "subdir": subdir,
        "enabled": enabled,
        "removed_at": now.isoformat(),
        "meta": meta,
    }
    try:
        _note_path(dest).write_text(json.dumps(note), encoding="utf-8")
    except OSError:
        logging.warning("Could not write trash note for %s", dest, exc_info=True)
    return dest


def _read(item: Path) -> dict | None:
    """Describe a trashed file, or None if the name is not one of ours."""
    match = _NAME.match(item.name)
    if not match:
        return None
    stamp, filename = match.groups()
    removed = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    info = {
        "id": item.name,
        "filename": filename,
        "removed_at": removed.isoformat(),
        "subdir": "",
        "enabled": True,
        "has_note": False,
        "meta": {},
    }
    try:
        note = json.loads(_note_path(item).read_text(encoding="utf-8"))
        if note["subdir"] in SUBDIRS and isinstance(note["meta"], dict):
            info.update(
                subdir=note["subdir"],
                enabled=bool(note["enabled"]),
                removed_at=str(note["removed_at"]),
                meta=note["meta"],
                has_note=True,
            )
    except (OSError, ValueError, KeyError, TypeError):
        pass
    info["title"] = str(info["meta"].get("title") or Path(filename).stem)
    return info


def list_items() -> list[dict]:
    if not TRASH_DIR.is_dir():
        return []
    items = [i for p in TRASH_DIR.iterdir() if p.is_file() and (i := _read(p))]
    for i in items:
        del i["meta"]
    return sorted(items, key=lambda i: (i["removed_at"], i["id"]), reverse=True)


def restore(item_id: str) -> str:
    from .mods_service import _mods_root_and_disabled

    if any(c in item_id for c in "/\\:\0") or not _NAME.match(item_id):
        raise ValueError("Invalid trash item")
    item = TRASH_DIR / item_id
    if not item.is_file():
        raise FileNotFoundError(item_id)
    info = _read(item)
    mods_root, disabled = _mods_root_and_disabled(load_state())
    if not mods_root:
        raise ValueError("BeamNG mods folder not configured")

    name = info["filename"]
    for root in (mods_root, disabled):
        if any((root / sub / name).exists() for sub in SUBDIRS):
            raise FileExistsError(name)

    target = (mods_root if info["enabled"] else disabled) / info["subdir"]
    target.mkdir(parents=True, exist_ok=True)
    shutil.move(str(item), str(target / name))
    _note_path(item).unlink(missing_ok=True)

    if info["meta"]:
        mutate_state(lambda s: s.setdefault("installed", {}).update({name: info["meta"]}))
    append_history({"action": "restore", "filename": name})
    return name
