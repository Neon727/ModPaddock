"""Build the mod that puts ModPaddock in the game's Repository and Mods screens.

It is generated on this computer from the installed game's own files, so the
original screens travel with it as the fallback and no game files are shipped.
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
MODS = "ui/modules/modmanager/"
MARKER = "angular.module('beamng.stuff')"
MODS_MARKER = "ModManagerController"


def _sources() -> dict[str, str]:
    install = gameassets.find_install(load_state().get("install_dir"))
    if not install:
        raise ValueError("Game install folder not found. Set it first")
    try:
        sources = {
            "repository.html": (install / SCREEN / "repository.html").read_text(encoding="utf-8-sig"),
            "filter.html": (install / SCREEN / "filter.html").read_text(encoding="utf-8-sig"),
            "repository.js": (install / SCREEN / "repository.js").read_text(encoding="utf-8-sig"),
            "modmanager.js": (install / MODS / "modmanager.js").read_text(encoding="utf-8-sig"),
            "local.html": (install / MODS / "local.html").read_text(encoding="utf-8-sig"),
            "mods-filter.html": (install / MODS / "filter.html").read_text(encoding="utf-8-sig"),
        }
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"The game's mod screen files could not be read: {e}") from e
    if MARKER not in sources["repository.js"]:
        raise ValueError("The game's Repository screen has changed, so it cannot be replaced safely")
    if MODS_MARKER not in sources["modmanager.js"]:
        raise ValueError("The game's Mod Manager screen has changed, so it cannot be replaced safely")
    return sources


def _logo_data_uri() -> str:
    import base64
    logo = Path(__file__).resolve().parent.parent / "assets" / "modpaddock.png"
    if logo.is_file():
        return "data:image/png;base64," + base64.b64encode(logo.read_bytes()).decode("ascii")
    return ""


def _files(port: int) -> dict[str, str]:
    game = _sources()
    style = (HERE / "styles.html").read_text(encoding="utf-8")
    ours = lambda name: (HERE / name).read_text(encoding="utf-8").replace("<!--STYLE-->", style)
    port_str = str(int(port))

    screen_html = ours("screen.html").replace("<!--ORIGINAL-->", game["repository.html"])
    screen_html = screen_html.replace("__LOGO__", _logo_data_uri())

    filter_html = ours("filter.html").replace("<!--ORIGINAL-->", game["filter.html"])
    local_html = ours("local.html").replace("<!--ORIGINAL-->", game["local.html"])

    mods_filter = ours("mods-filter.html").replace("<!--ORIGINAL-->", game["mods-filter.html"])

    # `screen.js` defines controllers for both screens; the IIFE guard prevents double registration
    # when both repository.js and modmanager.js are loaded on the same page.
    screen_js = ours("screen.js").replace("__MPPORT__", port_str)

    return {
        SCREEN + "repository.html": screen_html,
        SCREEN + "filter.html": filter_html,
        SCREEN + "repository.js": game["repository.js"] + "\n" + screen_js,
        MODS + "local.html": local_html,
        MODS + "filter.html": mods_filter,
        MODS + "modmanager.js": game["modmanager.js"] + "\n" + screen_js,
        "lua/ge/extensions/modpaddock/repo.lua": ours("repo.lua").replace("__PORT__", port_str),
        "scripts/modScript.lua": (
            'local ok, err = pcall(function()\n'
            '  extensions.load("modpaddock_repo")\n'
            '  if setExtensionUnloadMode then setExtensionUnloadMode("modpaddock_repo", "manual") end\n'
            'end)\n'
            'if not ok then print("[ModPaddock] modScript: " .. tostring(err)) end\n'
        ),
    }


def _existing() -> list[Path]:
    state = load_state()
    roots = svc._mods_root_and_disabled(state)
    return [root / NAME for root in roots if root and (root / NAME).is_file()]


def remove() -> None:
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
    if _existing() and _existing()[0].parent != svc._mods_root_and_disabled(load_state())[0]:
        return
    try:
        build(port)
    except ValueError:
        remove()
        raise