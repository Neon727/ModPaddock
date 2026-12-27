"""Build the mod that puts ModPaddock in the game's Repository screen.

It is generated on this computer from the installed game's own files, so the
original screen travels with it as the fallback and no game files are shipped.
"""
import hashlib
import os
import zipfile
from pathlib import Path

from .. import gameassets, mods_service as svc
from ..state import load_state

NAME = "modpaddock_ingame.zip"
HERE = Path(__file__).parent
SCREEN = "ui/modules/repository/"
MARKER = "angular.module('beamng.stuff')"


def _sources() -> dict[str, str]:
    install = gameassets.find_install(load_state().get("install_dir"))
    if not install:
        raise ValueError("Game install folder not found. Set it first")
    try:
        sources = {n: (install / SCREEN / n).read_text(encoding="utf-8-sig")
                   for n in ("repository.html", "filter.html", "repository.js")}
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"The game's Repository files could not be read: {e}") from e
    if MARKER not in sources["repository.js"]:
        raise ValueError("The game's Repository screen has changed, so it cannot be replaced safely")
    return sources


def _files(port: int) -> dict[str, str]:
    game = _sources()
    ours = lambda name: (HERE / name).read_text(encoding="utf-8")
    return {
        SCREEN + "repository.html": ours("screen.html").replace("<!--ORIGINAL-->", game["repository.html"]),
        SCREEN + "filter.html": f'<div ng-if="$root.mpRepoFailed" style="display:contents">\n{game["filter.html"]}\n</div>\n',
        SCREEN + "repository.js": game["repository.js"] + ours("screen.js"),
        "lua/ge/extensions/modpaddock/repo.lua": ours("repo.lua").replace("__PORT__", str(int(port))),
    }


def _existing() -> list[Path]:
    state = load_state()
    roots = svc._mods_root_and_disabled(state)
    return [root / NAME for root in roots if root and (root / NAME).is_file()]


def remove() -> None:
    # Only ever our own generated file.
    for path in _existing():
        path.unlink()


def build(port: int = 8765) -> Path:
    files = _files(port)
    mods_root, _disabled = svc._ensure_dirs(load_state())
    if not mods_root:
        raise ValueError("BeamNG mods folder not configured")
    digest = hashlib.sha256("".join(files.values()).encode()).hexdigest().encode()
    target = mods_root / NAME
    if target.is_file():
        with zipfile.ZipFile(target) as zf:
            if zf.comment == digest:
                return target
    temp = mods_root / (NAME + ".part")
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, text in files.items():
                zf.writestr(name, text)
            zf.comment = digest
        remove()
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def refresh(port: int = 8765) -> None:
    """After a game update, rebuild from the new files, or remove the mod if unsafe."""
    if not load_state().get("replace_repo"):
        return
    # Leave it alone if the user has disabled it.
    if _existing() and _existing()[0].parent != svc._mods_root_and_disabled(load_state())[0]:
        return
    try:
        build(port)
    except ValueError:
        remove()
        raise
