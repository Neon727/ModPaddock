"""Find the mods behind errors in BeamNG's log (beamng.log in the user folder)."""
import re
import zipfile
from pathlib import Path

from . import mods_service as svc
from .state import load_state

_LINE = re.compile(r"^\s*(\d+\.\d+)\|([DIWEA])\|([^|]*)\|\s?(.*)$")
_MOD_ZIP = re.compile(r"/mods/[^\[\]|\"'\n]+?\.zip", re.IGNORECASE)
_GAME_PATH = re.compile(r"/(?:lua|vehicles|scripts|ui|art|levels)/[\w\-./]+\.\w+", re.IGNORECASE)
# Errors the game logs on healthy installs.
_NOISE = ("bngcefclient", "bngwebtools", "dlss", "ngx ")


def parse(text: str) -> list[tuple[str, str]]:
    """(source, message) for each error. Unprefixed lines continue the message above."""
    errors, current = [], None
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            current = None
            if match[2] == "E":
                current = [match[3], match[4]]
                errors.append(current)
        elif current:
            current[1] += "\n" + line
    return [(source, message) for source, message in errors
            if not any(n in f"{source} {message}".lower() for n in _NOISE)]


def check() -> dict:
    mods_root, _disabled = svc._mods_root_and_disabled(load_state())
    log = mods_root.parent / "beamng.log" if mods_root else None
    if not log or not log.is_file():
        raise ValueError("beamng.log was not found next to your mods folder. Start BeamNG once first")
    errors = parse(log.read_text(encoding="utf-8", errors="replace"))

    by_path, owners = {}, {}
    for mod in svc.scan_installed():
        path = svc._find_file(mod["filename"])[0]
        if not path:
            continue
        by_path[f"/mods/{mod['filename'].lower()}"] = mod
        try:
            with zipfile.ZipFile(path) as zf:
                for name in zf.namelist():
                    owners.setdefault("/" + name.lower(), []).append(mod)
        except (OSError, zipfile.BadZipFile):
            continue

    found, other = {}, []
    for source, message in errors:
        duplicate = "duplicate mod id" in message.lower()
        hits = []
        for zip_path in _MOD_ZIP.findall(message):
            name = zip_path.lower().rsplit("/", 1)[-1]
            hits += [m for m in [by_path.get(f"/mods/{name}")] if m]
        if not hits:
            for game_path in _GAME_PATH.findall(message):
                having = owners.get(game_path.lower(), [])
                # A path shipped by many mods says nothing about which one failed.
                if len(having) <= 2:
                    hits += having
        text = " ".join(message.split())[:220]
        if duplicate:
            text = "An older copy of a mod you also have. Delete this one."
        if not hits:
            other.append(f"{source}: {text}")
        for mod in hits:
            entry = found.setdefault(mod["filename"], {
                "filename": mod["filename"], "title": mod["title"], "errors": []})
            if text not in entry["errors"]:
                entry["errors"].append(text)
    return {
        "mods": sorted(found.values(), key=lambda e: -len(e["errors"])),
        "other": list(dict.fromkeys(other))[:20],
    }
