"""Guess which mods need another mod. BeamNG mods do not declare this, so it is inferred.

A warning is raised only when something is clearly missing:
- parts for a vehicle that neither the game nor an enabled mod provides
- textures that exist only in a disabled mod
- parts that plug into a slot nothing installed offers
- 3D models that neither the game nor any enabled mod contains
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


def _jbeam_facts(data, facts: dict) -> None:
    """Collect the slots a file offers, the slots its parts fit, and the meshes used."""
    for part in data.values() if isinstance(data, dict) else []:
        if not isinstance(part, dict) or "slotType" not in part:
            continue
        kind = part["slotType"]
        kinds = {k for k in (kind if isinstance(kind, list) else [kind]) if isinstance(k, str)}
        facts["fits"] |= kinds
        for slot in jbeam._part("", part)["slots"]:
            facts["offers"] |= {slot["type"], *(a for a in slot["allow"] if isinstance(a, str))}
        for key, prop in (("flexbodies", False), ("props", True)):
            facts["meshes"] |= {m["mesh"] for m in jbeam._meshes(part.get(key), prop)}


def _models(names: list[str]) -> list[str]:
    return [n for n in names if n.lower().startswith(("vehicles/", "art/")) and n.lower().endswith(".dae")]


def _provided(path: Path, meshes: set) -> set:
    """Which of these mesh names the zip's models contain."""
    found = set()
    with zipfile.ZipFile(path) as zf:
        entries = _models(zf.namelist())
    for entry in entries:
        found |= meshes & gameassets._node_names(str(path), path.stat().st_mtime, entry)
        if found >= meshes:
            break
    return found


@lru_cache(maxsize=64)
def _offers(path: str, mtime: float) -> frozenset:
    facts = {"fits": set(), "offers": set(), "meshes": set()}
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if name.lower().endswith(".jbeam"):
                _jbeam_facts(jbeam.load(zf, name), facts)
    return frozenset(facts["offers"])


@lru_cache(maxsize=512)
def _summary(path: str, mtime: float) -> dict:
    parts, mains, textures, files = set(), set(), set(), set()
    facts = {"fits": set(), "offers": set(), "meshes": set()}
    compiled = False
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                low = name.lower()
                files.add(_stem(low))
                compiled = compiled or low.endswith(".cdae")
                folders = low.split("/")
                if len(folders) < 3 or folders[0] != "vehicles":
                    continue
                vehicle = folders[1]
                if low.endswith(".jbeam"):
                    data = jbeam.load(zf, name)
                    _jbeam_facts(data, facts)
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
    return {"parts": parts, "mains": mains, "textures": textures, "files": files, "compiled": compiled, **facts}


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


def _missing_slot(info: dict, sources: list[Path], enabled: list, disabled: list) -> list[str]:
    wanted = info["fits"] - {"main"}
    offered = set().union(*(s["offers"] for _m, s in enabled),
                          *(_offers(str(p), p.stat().st_mtime) for p in sources))
    # Optional extras for other mods are common, so warn only if no part has a home.
    if not wanted or wanted & offered:
        return []
    for mod, theirs in disabled:
        if wanted & theirs["offers"]:
            return [f"Its parts plug into {mod['title']}, which is disabled"]
    return [f"Nothing installed has a slot for its parts ({', '.join(sorted(wanted)[:3])})"]


def _readable(path: Path) -> bool:
    """False if the zip has no plain models, or compiled ones without a plain copy."""
    with zipfile.ZipFile(path) as zf:
        names = {n.lower() for n in zf.namelist()}
    models = {n[:-4] for n in names if n.endswith(".dae")}
    return bool(models) and all(n[:-5] in models for n in names if n.endswith(".cdae"))


def _missing_models(path: Path, info: dict, sources: list[Path], enabled: list, disabled: list) -> list[str]:
    # Compiled models cannot be read, so absence proves nothing.
    if info["compiled"] or not info["meshes"] or not all(map(_readable, sources)) or not sources:
        return []
    missing = info["meshes"] - _provided(path, info["meshes"])
    others = [svc._find_file(m["filename"])[0] for m, s in enabled if s is not info]
    for source in [*sources, *others]:
        if not missing:
            return []
        missing -= _provided(source, missing)
    # One or two stray names are usually leftovers in the mod itself.
    if len(missing) < 3 and missing != info["meshes"]:
        return []
    for mod, _theirs in disabled:
        if _provided(svc._find_file(mod["filename"])[0], missing):
            return [f"Uses 3D models from {mod['title']}, which is disabled"]
    examples = ", ".join(sorted(missing)[:3])
    return [f"{len(missing)} 3D models are not provided by anything installed ({examples})"]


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
        # The deeper checks only make sense for mods aimed at one or two vehicles.
        if info["fits"] and len(others) <= 2 and not warnings:
            path = svc._find_file(mod["filename"])[0]
            sources = [install / "content" / "vehicles" / f"{v}.zip" for v in ["common", *sorted(others - {"common"})]]
            sources = [p for p in sources if p.is_file()]
            warnings += _missing_slot(info, sources, enabled, disabled)
            warnings += _missing_models(path, info, sources, enabled, disabled)
        if warnings:
            out[mod["filename"]] = warnings
    return out
