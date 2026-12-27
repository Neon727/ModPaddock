"""Guess which mods need another mod. BeamNG mods do not declare this, so it is inferred.

A warning is raised only when something is clearly missing:
- parts for a vehicle that neither the game nor an enabled mod provides
- textures that exist only in a disabled mod
"""
import posixpath
import zipfile
from functools import lru_cache
from pathlib import Path

from . import gameassets, jbeam, mods_service as svc
from .state import load_state


def _stem(path: str) -> str:
    """Compare textures without extension: a .png reference often ships as .dds."""
    return posixpath.splitext(path.replace("\\", "/").lstrip("/").lower())[0]


@lru_cache(maxsize=512)
def _summary(path: str, mtime: float) -> dict:
    parts, mains, textures, files = set(), set(), set(), set()
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                low = name.lower()
                files.add(_stem(low))
                folders = low.split("/")
                if len(folders) < 3 or folders[0] != "vehicles":
                    continue
                vehicle = folders[1]
                if low.endswith(".jbeam"):
                    data = jbeam.load(zf, name)
                    for part in data.values() if isinstance(data, dict) else []:
                        if isinstance(part, dict) and "slotType" in part:
                            parts.add(vehicle)
                            kind = part["slotType"]
                            if "main" in (kind if isinstance(kind, list) else [kind]):
                                mains.add(vehicle)
                elif low.endswith("materials.json"):
                    data = jbeam.load(zf, name)
                    for material in data.values() if isinstance(data, dict) else []:
                        stages = material.get("Stages") if isinstance(material, dict) else None
                        for stage in stages if isinstance(stages, list) else []:
                            for key, value in (stage.items() if isinstance(stage, dict) else []):
                                if key.endswith("Map") and isinstance(value, str) and "/" in value:
                                    textures.add(_stem(value))
    except (OSError, zipfile.BadZipFile):
        pass
    return {"parts": parts, "mains": mains, "textures": textures, "files": files}


@lru_cache(maxsize=2)
def _game(install: str, mtime: float) -> tuple[frozenset, frozenset]:
    vehicles, files = set(), set()
    for path in Path(install, "content", "vehicles").glob("*.zip"):
        vehicles.add(path.stem.lower())
        try:
            with zipfile.ZipFile(path) as zf:
                files.update(_stem(n) for n in zf.namelist())
        except (OSError, zipfile.BadZipFile):
            pass
    return frozenset(vehicles), frozenset(files)


def check() -> dict[str, list[str]]:
    """Warnings for enabled mods, by filename. Empty if the game install is unknown."""
    install = gameassets.find_install(load_state().get("install_dir"))
    if not install:
        return {}
    vehicles, game_files = _game(str(install), (install / "content" / "vehicles").stat().st_mtime)

    mods = []
    for mod in svc.scan_installed():
        path = svc._find_file(mod["filename"])[0]
        if path:
            mods.append((mod, _summary(str(path), path.stat().st_mtime)))
    enabled = [(m, s) for m, s in mods if m["enabled"]]
    disabled = [(m, s) for m, s in mods if not m["enabled"]]

    out = {}
    for mod, info in enabled:
        warnings = []
        others = info["parts"] - {"common"}
        # Mods covering many cars (snow chains, say) do not need all of them.
        if len(others) <= 2:
            for vehicle in sorted(others - info["mains"] - vehicles):
                if any(vehicle in s["mains"] for _m, s in enabled):
                    continue
                source = next((m["title"] for m, s in disabled if vehicle in s["mains"]), None)
                warnings.append(
                    f"Adds parts for '{vehicle}' from {source}, which is disabled" if source
                    else f"Adds parts for '{vehicle}', which is not installed")

        missing = info["textures"] - info["files"] - game_files
        for other, theirs in enabled:
            missing = missing - theirs["files"]
        for other, theirs in disabled:
            if missing & theirs["files"]:
                warnings.append(f"Uses textures from {other['title']}, which is disabled")
        if warnings:
            out[mod["filename"]] = warnings
    return out
