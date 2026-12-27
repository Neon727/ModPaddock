"""Guess which mods need another mod. BeamNG mods do not declare this, so it is inferred.

A warning is raised only when something is clearly missing:
- parts for a vehicle that neither the game nor an enabled mod provides
- textures that exist only in a disabled mod
- saved setups (.pc) that name parts nothing provides

It also quotes the mod's own download page when that asks for another mod.
"""
import json
import posixpath
import re
import zipfile
from functools import lru_cache
from pathlib import Path

from . import gameassets, jbeam, mods_service as svc
from .state import load_state


def _stem(path: str) -> str:
    """Compare textures without extension: a .png reference often ships as .dds."""
    return posixpath.splitext(path.replace("\\", "/").lstrip("/").lower())[0]


_PART = re.compile(rb'"([^"\r\n]+)"\s*:\s*\{')


def _defined(data: bytes) -> set:
    """Names that could be part definitions, without parsing the whole file."""
    return {k.decode("utf-8", "ignore") for k in _PART.findall(data)}


def _chosen(node):
    """Part names in a saved setup, covering both the flat and the tree layout."""
    if isinstance(node, dict):
        flat = node.get("parts")
        if isinstance(flat, dict):
            yield from (v for v in flat.values() if isinstance(v, str))
        if isinstance(node.get("chosenPartName"), str):
            yield node["chosenPartName"]
        for value in node.values():
            if isinstance(value, dict):
                yield from _chosen(value)


@lru_cache(maxsize=512)
def _summary(path: str, mtime: float) -> dict:
    parts, mains, textures, files = set(), set(), set(), set()
    defines, setups = set(), []
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                low = name.lower()
                files.add(_stem(low))
                folders = low.split("/")
                if len(folders) < 3 or folders[0] != "vehicles":
                    continue
                vehicle = folders[1]
                if low.endswith(".pc"):
                    setups.append(set(_chosen(jbeam.load(zf, name))) - {"", "none"})
                elif low.endswith(".jbeam"):
                    defines |= _defined(zf.read(name))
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
    return {"parts": parts, "mains": mains, "textures": textures, "files": files,
            "defines": defines, "setups": setups}


@lru_cache(maxsize=2)
def _game(install: str, mtime: float) -> tuple[frozenset, frozenset, frozenset]:
    vehicles, files, parts = set(), set(), set()
    for path in Path(install, "content", "vehicles").glob("*.zip"):
        vehicles.add(path.stem.lower())
        try:
            with zipfile.ZipFile(path) as zf:
                files.update(_stem(n) for n in zf.namelist())
                for name in zf.namelist():
                    if name.lower().endswith(".jbeam"):
                        parts |= _defined(zf.read(name))
        except (OSError, zipfile.BadZipFile):
            pass
    return frozenset(vehicles), frozenset(files), frozenset(parts)


_ASKS = re.compile(
    r"\b(requires?|required|requirements?|needs?|needed|dependenc\w+|must (have|install|download)|recommended to install)\b"
    r"|требу|необходим|используется|установить", re.IGNORECASE)
_ABOUT_A_MOD = re.compile(r"mods?\b|pack\b|\bcore\b|library|framework|beamng\.com/resources|набор|мод", re.IGNORECASE)
_NOT_ASKING = re.compile(r"\b(not|no|don't|doesn't|optional(ly)?)\b[^.]{0,20}\b(requir|need)|\boptional\b|if you (want|would like)", re.IGNORECASE)
_LINK = re.compile(r"\[URL=['\"]?[^\]'\"]*resources/[^\]'\"]*?\.(\d+)/?[^\]]*\](.*?)\[/URL\]", re.IGNORECASE | re.DOTALL)


@lru_cache(maxsize=512)
def _page(path: str, mtime: float) -> dict:
    """The download page text that repository mods carry in mod_info."""
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if re.fullmatch(r"mod_info/[^/]+/info\.json", name, re.IGNORECASE):
                    data = json.loads(zf.read(name).decode("utf-8", "ignore"), strict=False)
                    return {"id": str(data.get("resource_id") or ""),
                            "text": str(data.get("message") or "")}
    except (OSError, ValueError, zipfile.BadZipFile, AttributeError):
        pass
    return {"id": "", "text": ""}


def _plain(text: str) -> str:
    return " ".join(re.sub(r"\[/?[A-Za-z*][^\]]*\]", "", text).split())


def _page_requests(text: str, others: list) -> list[str]:
    """Warnings from sentences that ask for another mod. `others` are (mod, page) pairs."""
    out = []
    for sentence in re.split(r"\n+|(?<=[.!?])\s+", text):
        plain = _plain(sentence)
        if not (_ASKS.search(plain) and _ABOUT_A_MOD.search(sentence)) or _NOT_ASKING.search(plain):
            continue
        links = _LINK.findall(sentence)
        if links:
            for resource, label in links:
                have = [m for m, page in others if page["id"] == resource]
                if any(m["enabled"] for m in have):
                    continue
                name = have[0]["title"] if have else _plain(label) or "another mod"
                out.append(f"Its page asks for {name}" + (", which is disabled" if have else ""))
        elif not any(len(m["title"]) >= 6 and m["enabled"] and m["title"].lower() in plain.lower()
                     for m, _page_info in others):
            out.append(f'Its page says: "{plain[:140]}"')
    return list(dict.fromkeys(out))[:2]


def _missing_parts(info: dict, game_parts: frozenset, enabled: list, disabled: list) -> list[str]:
    missing = set().union(*info["setups"]) - game_parts
    for _mod, theirs in enabled:
        missing -= theirs["defines"]
    if not missing:
        return []
    broken = sum(bool(setup & missing) for setup in info["setups"])
    count = f"{broken} of {len(info['setups'])} saved setups use parts"
    for mod, theirs in disabled:
        if missing & theirs["defines"]:
            return [f"{count} from {mod['title']}, which is disabled"]
    examples = ", ".join(sorted(missing)[:2])
    return [f"{count} you don't have ({len(missing)} part{'s' if len(missing) > 1 else ''}, e.g. {examples})"]


def check() -> dict[str, list[str]]:
    """Warnings for enabled mods, by filename. File checks need the game install."""
    install = gameassets.find_install(load_state().get("install_dir"))
    vehicles, game_files, game_parts = (
        _game(str(install), (install / "content" / "vehicles").stat().st_mtime) if install else (frozenset(), frozenset(), frozenset()))

    mods, pages = [], []
    for mod in svc.scan_installed():
        path = svc._find_file(mod["filename"])[0]
        if path:
            mtime = path.stat().st_mtime
            mods.append((mod, _summary(str(path), mtime)))
            pages.append((mod, _page(str(path), mtime)))
    enabled = [(m, s) for m, s in mods if m["enabled"]]
    disabled = [(m, s) for m, s in mods if not m["enabled"]]

    out = {}
    for mod, info in enabled:
        warnings = []
        others = info["parts"] - {"common"} if install else set()
        # Mods covering many cars (snow chains, say) do not need all of them.
        if len(others) <= 2:
            for vehicle in sorted(others - info["mains"] - vehicles):
                if any(vehicle in s["mains"] for _m, s in enabled):
                    continue
                source = next((m["title"] for m, s in disabled if vehicle in s["mains"]), None)
                warnings.append(
                    f"Adds parts for '{vehicle}' from {source}, which is disabled" if source
                    else f"Adds parts for '{vehicle}', which is not installed")

        missing = info["textures"] - info["files"] - game_files if install else set()
        for other, theirs in enabled:
            missing = missing - theirs["files"]
        for other, theirs in disabled:
            if missing & theirs["files"]:
                warnings.append(f"Uses textures from {other['title']}, which is disabled")
        if install and info["setups"]:
            warnings += _missing_parts(info, game_parts, enabled, disabled)
        text = next(page["text"] for m, page in pages if m is mod)
        warnings += _page_requests(text, [p for p in pages if p[0] is not mod])
        if warnings:
            out[mod["filename"]] = warnings
    return out
