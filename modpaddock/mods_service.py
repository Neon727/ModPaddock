import json
import os
import shutil
import sys
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import jbeam, modinfo, trash
from .api_client import get_client
from .state import (
    app_data_dir,
    append_history,
    load_state,
    mutate_state,
)

IGNORED_CONFLICT_NAMES = {
    "info.json",
    ".ds_store",
    "readme.txt",
    "readme.md",
    "readme",
    "changelog.txt",
    "changelog.md",
    "license.txt",
    "license.md",
}

try:
    from beamng_api import Categories
except Exception:
    try:
        from beamng_api.models import Categories
    except Exception:
        class Categories:
            AUTOMATION = "automation"
            ALL = (
                "automation", "mods_of_mods", "skins", "vehicles", "maps",
                "ui_apps", "license_plates", "scenarios", "sounds", "track_builder",
            )

DANGEROUS_EXT = {
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".so", ".dylib",
    ".scr", ".msi", ".vbs", ".js", ".py",
}

_zip_cache_lock = threading.Lock()
_zip_cache: dict[tuple[str, float, int], tuple[dict, list[str]]] = {}


def _zip_contents(path: Path) -> tuple[dict, list[str]]:
    try:
        st = path.stat()
        key = (str(path), st.st_mtime, st.st_size)
    except OSError:
        return {}, []
    with _zip_cache_lock:
        hit = _zip_cache.get(key)
        if hit:
            return hit

    info: dict = {}
    names: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            info = modinfo.read(zf, names)
    except Exception:
        pass

    result = (info, names)
    with _zip_cache_lock:
        if len(_zip_cache) > 512:
            _zip_cache.clear()
        _zip_cache[key] = result
    return result


def _author_str(value) -> str | None:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if v)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _zip_meta(path: Path) -> dict:
    info, _names = _zip_contents(path)
    title = info.get("title") or info.get("name") or path.stem
    author = _author_str(info.get("authors") or info.get("author"))
    version = info.get("version")
    unique_id = info.get("unique_id") or info.get("tagid")
    return {
        "title": str(title),
        "author": author,
        "version": str(version) if version is not None else None,
        "unique_id": str(unique_id) if unique_id else None,
        "thumb": info.get("thumb"),
    }


def _dangerous_files(path: Path) -> list[str]:
    _info, names = _zip_contents(path)
    out = []
    for n in names:
        if n.endswith("/"):
            continue
        ext = Path(n).suffix.lower()
        if ext in DANGEROUS_EXT:
            out.append(n)
            if len(out) >= 50:
                break
    return out


def _candidate_bases() -> list[Path]:
    home = Path.home()
    bases: list[Path] = []
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        bases.append(local / "BeamNG.drive")
        bases.append(home / "Documents" / "BeamNG.drive")
    elif sys.platform == "darwin":
        bases.append(home / "Library" / "Application Support" / "BeamNG.drive")
    else:
        bases.append(home / ".local" / "share" / "BeamNG.drive")
        bases.append(home / ".config" / "BeamNG.drive")
        bases.append(
            home / ".steam" / "steam" / "steamapps" / "compatdata" / "284160"
            / "pfx" / "drive_c" / "users" / "steamuser" / "AppData" / "Local" / "BeamNG.drive"
        )
        bases.append(
            home / ".local" / "share" / "Steam" / "steamapps" / "compatdata" / "284160"
            / "pfx" / "drive_c" / "users" / "steamuser" / "AppData" / "Local" / "BeamNG.drive"
        )
    return bases

DEFAULT_WEBGL_PRIMARY = "#f0c040"
DEFAULT_WEBGL_SECONDARY = "#b45309"


def _sanitize_webgl(raw) -> dict:
    if not isinstance(raw, dict):
        raw = {}

    def _hex(value, fallback):
        if isinstance(value, str) and len(value) == 7 and value.startswith("#"):
            try:
                int(value[1:], 16)
                return value.lower()
            except ValueError:
                pass
        return fallback

    theme = raw.get("theme")
    if theme not in ("dark", "light"):
        theme = "dark"

    render_mode = raw.get("render_mode") or raw.get("renderMode")
    if render_mode not in ("standard", "webgl"):
        render_mode = "standard"

    return {
        "primary": _hex(raw.get("primary"), DEFAULT_WEBGL_PRIMARY),
        "secondary": _hex(raw.get("secondary"), DEFAULT_WEBGL_SECONDARY),
        "theme": theme,
        "render_mode": render_mode,
    }

def detect_and_configure() -> dict:
    detected_game: Path | None = None
    detected_mods_root: Path | None = None

    for base in _candidate_bases():
        if not base.exists():
            continue
        try:
            version_dirs = [
                p for p in base.iterdir()
                if p.is_dir() and (p / "mods").is_dir()
            ]
        except OSError:
            version_dirs = []
        if version_dirs:
            version_dirs.sort(key=lambda p: p.name, reverse=True)
            detected_game = version_dirs[0]
            detected_mods_root = detected_game / "mods"
            break
        if (base / "mods").is_dir():
            detected_game = base
            detected_mods_root = base / "mods"
            break

    if not detected_game or not detected_mods_root:
        return {"detected": False}

    disabled = detected_game / "mods_disabled"

    def upd(s):
        s["game_dir"] = str(detected_game)
        s["mods_dir"] = str(detected_mods_root)
        s["disabled_dir"] = str(disabled)

    mutate_state(upd)
    return {
        "detected": True,
        "game_dir": str(detected_game),
        "mods_dir": str(detected_mods_root),
        "disabled_dir": str(disabled),
    }


def bootstrap() -> None:
    state = load_state()
    if not state.get("game_dir") or not state.get("mods_dir"):
        detect_and_configure()


def _mods_root_and_disabled(state: dict) -> tuple[Path | None, Path]:
    raw_mods = state.get("mods_dir")
    if raw_mods:
        p = Path(raw_mods)
        # If user/old config pointed to multiplayer/multiplayser, step up to mods/
        if p.name.lower() in ("multiplayer", "multiplayser", "repo"):
            p = p.parent
        mods_root = p
    elif state.get("game_dir"):
        mods_root = Path(state["game_dir"]) / "mods"
    else:
        mods_root = None

    if state.get("disabled_dir"):
        disabled = Path(state["disabled_dir"])
    elif state.get("game_dir"):
        disabled = Path(state["game_dir"]) / "mods_disabled"
    else:
        disabled = app_data_dir() / "disabled_mods"
    return mods_root, disabled


def _active_buckets(mods_root: Path | None) -> list[tuple[str, Path]]:
    """Return [(subdir_label, path)] for BeamNG's mod buckets."""
    if not mods_root:
        return []
    buckets: list[tuple[str, Path]] = [("", mods_root)]
    for name in ("repo", "multiplayer", "multiplayser"):
        d = mods_root / name
        if d.is_dir():
            buckets.append((name, d))
    return buckets

def _ensure_dirs(state: dict) -> tuple[Path | None, Path]:
    """Resolve and ensure active and disabled mod directories exist."""
    mods_root, disabled = _mods_root_and_disabled(state)
    if mods_root:
        mods_root.mkdir(parents=True, exist_ok=True)
    disabled.mkdir(parents=True, exist_ok=True)
    return mods_root, disabled

def _clean_str(val) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


MAX_MODEL = 100_000_000


def _model_entries(names: list[str]) -> list[str]:
    return sorted(n for n in names if n.lower().startswith("vehicles/") and n.lower().endswith(".dae"))


def list_models(filename: str) -> list[str]:
    path, _subdir, _enabled = _find_file(filename)
    if not path:
        raise FileNotFoundError(filename)
    return _model_entries(_zip_contents(path)[1])


def read_model(filename: str, entry: str) -> bytes:
    if entry not in list_models(filename):
        raise FileNotFoundError(entry)
    with zipfile.ZipFile(_find_file(filename)[0]) as zf:
        if zf.getinfo(entry).file_size > MAX_MODEL:
            raise ValueError("Model is too large to preview")
        return zf.read(entry)


def read_parts(filename: str) -> dict:
    path, _subdir, _enabled = _find_file(filename)
    if not path:
        raise FileNotFoundError(filename)
    with zipfile.ZipFile(path) as zf:
        return jbeam.read(zf)

TEXTURE_EXTS = (".dds", ".png", ".jpg", ".jpeg", ".tga", ".bmp", ".webp")
MAX_TEXTURE = 50_000_000


def list_textures(filename: str) -> list[str]:
    path, _subdir, _enabled = _find_file(filename)
    if not path:
        raise FileNotFoundError(filename)
    return sorted(
        e for e in _zip_contents(path)[1]
        if e.lower().endswith(TEXTURE_EXTS)
    )


def read_texture(filename: str, entry: str) -> tuple[bytes, str]:
    path, _subdir, _enabled = _find_file(filename)
    if not path:
        raise FileNotFoundError(filename)
    names = _zip_contents(path)[1]
    if entry not in names:
        raise FileNotFoundError(entry)
    ext = Path(entry).suffix.lower()
    ctype = {
        ".dds": "image/vnd-ms.dds",
        ".tga": "image/x-tga",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }.get(ext, "application/octet-stream")
    with zipfile.ZipFile(path) as zf:
        if zf.getinfo(entry).file_size > MAX_TEXTURE:
            raise ValueError("Texture is too large to preview")
        return zf.read(entry), ctype


def read_materials(filename: str) -> dict:
    path, _subdir, _enabled = _find_file(filename)
    if not path:
        raise FileNotFoundError(filename)
    out: dict = {}
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if not name.lower().endswith(".materials.json"):
                continue
            try:
                raw = zf.read(name).decode("utf-8-sig", errors="ignore")
                for _ in range(2):
                    raw = modinfo._JSONC.sub(lambda m: m.group(1) or "", raw)
                data = json.loads(raw, strict=False)
            except Exception:
                continue
            if isinstance(data, dict):
                out.update({k: v for k, v in data.items() if isinstance(v, dict)})
    return out

def scan_installed() -> list[dict]:
    state = load_state()
    mods_root, disabled = _mods_root_and_disabled(state)
    installed_state = state.get("installed", {}) or {}
    entries: list[dict] = []
    refreshed: dict[str, dict] = {}

    def add_dir(subdir: str, base_dir: Path, enabled: bool):
        if not base_dir.exists():
            return
        try:
            zips = sorted(base_dir.glob("*.zip"))
        except OSError:
            zips = []
        for path in zips:
            filename = path.name
            meta = dict(installed_state.get(filename, {}) or {})
            zip_meta = _zip_meta(path)

            # Repository details win for linked mods; otherwise trust the archive.
            first, second = (meta, zip_meta) if meta.get("repo_id") else (zip_meta, meta)

            def pick(key):
                return _clean_str(first.get(key)) or _clean_str(second.get(key))

            title = pick("title") or path.stem
            author = pick("author") or "Unknown"
            version = pick("version")
            unique_id = pick("unique_id")
            image_url = meta.get("image_url")
            if not image_url and zip_meta["thumb"]:
                image_url = f"/api/thumb?filename={quote(filename)}&v={int(path.stat().st_mtime)}"

            if meta:
                changed = False
                for k, v in (("title", title), ("author", author if author != "Unknown" else None), ("version", version), ("unique_id", unique_id)):
                    if v and _clean_str(meta.get(k)) != v:
                        meta[k] = v
                        changed = True
                if changed:
                    refreshed[filename] = meta

            try:
                size_bytes = path.stat().st_size
            except OSError:
                size_bytes = 0

            entries.append({
                "filename": filename,
                "subdir": subdir,
                "enabled": enabled,
                "path": str(path),
                "size_bytes": size_bytes,
                "title": title,
                "author": author,
                "version": version,
                "category": meta.get("category"),
                "image_url": image_url,
                "repo_id": meta.get("repo_id"),
                "unique_id": unique_id,
                "installed_at": meta.get("installed_at"),
                "safety": _dangerous_files(path),
                "has_model": bool(_model_entries(_zip_contents(path)[1])),
            })

    for subdir, bucket in _active_buckets(mods_root):
        add_dir(subdir, bucket, True)

    if disabled.exists():
        add_dir("", disabled, False)
        for name in ("repo", "multiplayer", "unpacked"):
            d = disabled / name
            if d.is_dir():
                add_dir(name, d, False)

    if refreshed:
        def upd(s):
            inst = s.setdefault("installed", {})
            for fn, new_meta in refreshed.items():
                inst[fn] = new_meta
        mutate_state(upd)

    seen = set()
    unique_entries = []
    for e in entries:
        key = (e["subdir"], e["filename"])
        if key not in seen:
            seen.add(key)
            unique_entries.append(e)
    return unique_entries

def _record_installed(filename: str, meta: dict) -> None:
    def upd(s):
        s.setdefault("installed", {})[filename] = meta
    mutate_state(upd)


def _remove_installed(filename: str) -> None:
    def upd(s):
        s.setdefault("installed", {}).pop(filename, None)
    mutate_state(upd)


def _safe_name(filename: str) -> str:
    """Accept only a bare .zip filename, never a path."""
    if (
        any(c in filename for c in ("/", "\\", ":", "\0"))
        or not filename.lower().endswith(".zip")
    ):
        raise ValueError(f"Invalid mod filename: {filename!r}")
    return filename


def _find_file(filename: str) -> tuple[Path | None, str | None, bool]:
    """Return (path, subdir, enabled)."""
    _safe_name(filename)
    state = load_state()
    mods_root, disabled = _mods_root_and_disabled(state)

    for subdir, bucket in _active_buckets(mods_root):
        cand = bucket / filename
        if cand.exists():
            return cand, subdir, True

    for subdir, base in [("", disabled)] + [(n, disabled / n) for n in ("repo", "multiplayer", "multiplayser")]:
        cand = base / filename
        if cand.exists():
            return cand, subdir, False

    return None, None, False


def _trash_file(path: Path) -> None:
    if not path.exists():
        return
    state = load_state()
    mods_root, disabled = _mods_root_and_disabled(state)
    subdir, enabled = "", True
    # Disabled is checked first in case it sits inside the mods folder.
    for root, is_enabled in ((disabled, False), (mods_root, True)):
        if root and root in (path.parent, path.parent.parent):
            subdir, enabled = ("" if path.parent == root else path.parent.name), is_enabled
            break
    meta = (state.get("installed", {}) or {}).get(path.name, {}) or {}
    trash.put(path, subdir=subdir, enabled=enabled, meta=meta)


def enable_mod(filename: str) -> None:
    state = load_state()
    mods_root, disabled = _mods_root_and_disabled(state)
    if not mods_root:
        raise RuntimeError("BeamNG mods folder not configured")
    mods_root.mkdir(parents=True, exist_ok=True)
    disabled.mkdir(parents=True, exist_ok=True)

    src, subdir, enabled = _find_file(filename)
    if not src:
        raise FileNotFoundError(filename)
    if enabled:
        return

    # Put back into original subdir if known (from installed.json or disabled path)
    meta = (state.get("installed", {}) or {}).get(filename, {}) or {}
    target_sub = subdir or meta.get("subdir") or ""
    target_dir = (mods_root / target_sub) if target_sub else mods_root
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / filename
    if dest.exists():
        _trash_file(dest)
    shutil.move(str(src), str(dest))
    append_history({"action": "enable", "filename": filename, "subdir": target_sub})


def disable_mod(filename: str) -> None:
    state = load_state()
    mods_root, disabled = _mods_root_and_disabled(state)
    if not mods_root:
        raise RuntimeError("BeamNG mods folder not configured")
    disabled.mkdir(parents=True, exist_ok=True)

    src, subdir, enabled = _find_file(filename)
    if not src:
        raise FileNotFoundError(filename)
    if not enabled:
        return

    target_dir = (disabled / subdir) if subdir else disabled
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / filename
    if dest.exists():
        _trash_file(dest)
    shutil.move(str(src), str(dest))

    def upd(s):
        inst = s.setdefault("installed", {})
        ent = inst.setdefault(filename, {})
        ent["subdir"] = subdir or ""

    mutate_state(upd)
    append_history({"action": "disable", "filename": filename, "subdir": subdir or ""})


def delete_mod(filename: str) -> None:
    path, _subdir, _enabled = _find_file(filename)
    if not path:
        raise FileNotFoundError(filename)
    _trash_file(path)
    _remove_installed(filename)
    append_history({"action": "delete", "filename": filename})


def read_thumbnail(filename: str) -> tuple[bytes, str]:
    path, _subdir, _enabled = _find_file(filename)
    name = _zip_meta(path)["thumb"] if path else None
    if not name:
        raise FileNotFoundError(filename)
    with zipfile.ZipFile(path) as zf:
        if zf.getinfo(name).file_size > modinfo.MAX_IMAGE:
            raise FileNotFoundError(filename)
        return zf.read(name), modinfo.IMAGE_TYPES[Path(name).suffix.lower()]


def is_taken(filename: str) -> bool:
    return _find_file(filename)[0] is not None


def add_mod(upload: Path, filename: str, overwrite: bool = False) -> None:
    """Move an uploaded zip into place. A replaced copy goes to the trash."""
    if not zipfile.is_zipfile(upload):
        raise ValueError("Cannot add file: not a valid .zip")
    old, subdir, enabled = _find_file(filename)
    if old and not overwrite:
        raise FileExistsError(filename)
    mods_root, disabled = _ensure_dirs(load_state())
    target = mods_root if enabled or not old else disabled
    target = target / subdir if old and subdir else target
    while old:
        _trash_file(old)
        old = _find_file(filename)[0]
    _remove_installed(filename)
    shutil.move(str(upload), str(target / filename))
    append_history({"action": "add", "filename": filename})


def install_mod(mod_id: int, job: dict) -> dict:
    client = get_client()
    job.update({"status": "running", "progress": 0.0, "message": "Fetching mod details..."})
    mod = client.get_mod(mod_id)
    if not mod.details or not mod.details.download_url:
        raise RuntimeError("Mod has no direct download URL")

    state = load_state()
    active, disabled = _ensure_dirs(state)
    if not active:
        raise RuntimeError("BeamNG mods folder not configured")

    job["message"] = f"Downloading {mod.title}..."

    def cb(downloaded, total, percent):
        job["progress"] = round(percent or 0.0, 1)
        mb = downloaded / 1048576
        if total:
            job["message"] = f"Downloading {mod.title}: {mb:.1f}/{total / 1048576:.1f} MiB"
        else:
            job["message"] = f"Downloading {mod.title}: {mb:.1f} MiB"

    filepath = client.download_mod(mod_id, save_directory=str(active), progress_callback=cb)
    filename = Path(filepath).name

    # If the same filename exists in disabled/, avoid duplicate copies.
    old_disabled = disabled / filename
    if old_disabled.exists():
        _trash_file(old_disabled)

    meta = {
        "repo_id": mod.id,
        "title": mod.title,
        "author": mod.author,
        "category": mod.category,
        "image_url": mod.image_url,
        "mod_url": mod.mod_url,
        "version": mod.details.current_version_name,
        "unique_id": mod.details.unique_id,
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    _record_installed(filename, meta)
    append_history({"action": "install", "filename": filename, "mod_id": mod.id, "title": mod.title})
    job.update({"progress": 100.0, "message": "Installed"})
    return {"filename": filename, "title": mod.title}


def update_mod(filename: str, job: dict) -> dict:
    _safe_name(filename)
    state = load_state()
    active, disabled = _ensure_dirs(state)
    entry_meta = (state.get("installed", {}) or {}).get(filename, {}) or {}
    repo_id = entry_meta.get("repo_id")
    if not repo_id:
        raise RuntimeError("This mod is not linked to a repository mod ID")

    active_file = active / filename if active else None
    disabled_file = disabled / filename
    is_enabled = bool(active_file and active_file.exists())
    old_path = active_file if is_enabled else (disabled_file if disabled_file.exists() else None)
    if not old_path:
        raise RuntimeError("Installed file not found on disk")
    target_dir = active if is_enabled else disabled
    if not target_dir:
        raise RuntimeError("BeamNG mods folder not configured")

    client = get_client()
    job["message"] = "Fetching latest mod info..."
    mod = client.get_mod(int(repo_id))
    if not mod.details or not mod.details.download_url:
        raise RuntimeError("Mod has no direct download URL")

    job["message"] = f"Downloading update for {mod.title}..."

    def cb(downloaded, total, percent):
        job["progress"] = round(percent or 0.0, 1)
        mb = downloaded / 1048576
        if total:
            job["message"] = f"Updating {mod.title}: {mb:.1f}/{total / 1048576:.1f} MiB"
        else:
            job["message"] = f"Updating {mod.title}: {mb:.1f} MiB"

    new_path = client.download_mod(int(repo_id), save_directory=str(target_dir), progress_callback=cb)
    new_filename = Path(new_path).name
    now = datetime.now(timezone.utc).isoformat()

    base_meta = {
        **entry_meta,
        "repo_id": mod.id,
        "title": mod.title,
        "author": mod.author,
        "category": mod.category,
        "image_url": mod.image_url,
        "mod_url": mod.mod_url,
        "version": mod.details.current_version_name,
        "unique_id": mod.details.unique_id,
        "updated_at": now,
    }

    if new_filename != filename:
        _trash_file(old_path)

        def upd(s):
            inst = s.setdefault("installed", {})
            inst.pop(filename, None)
            inst[new_filename] = base_meta

        mutate_state(upd)
    else:
        def upd(s):
            inst = s.setdefault("installed", {})
            inst[filename] = base_meta

        mutate_state(upd)

    append_history({
        "action": "update",
        "filename": new_filename,
        "mod_id": mod.id,
        "title": mod.title,
        "version": mod.details.current_version_name,
    })
    job.update({"progress": 100.0, "message": "Updated"})
    return {"filename": new_filename, "title": mod.title, "version": mod.details.current_version_name}


def check_updates() -> list[dict]:
    installed = scan_installed()
    linked = [e for e in installed if e.get("repo_id")]
    if not linked:
        return [{**e, "latest_version": None, "outdated": False} for e in installed]

    client = get_client()
    ids = sorted({int(e["repo_id"]) for e in linked})
    mods = client.get_multiple_mods(ids)
    by_id = {m.id: m for m in mods}

    results: list[dict] = []
    for e in installed:
        rid = e.get("repo_id")
        if not rid:
            results.append({**e, "latest_version": None, "outdated": False})
            continue
        m = by_id.get(int(rid))
        latest = m.details.current_version_name if (m and m.details) else None
        local_v = e.get("version")
        outdated = bool(latest and local_v and str(latest) != str(local_v))
        results.append({**e, "latest_version": latest, "outdated": outdated})

        if m:
            def upd(s, fn=e["filename"], mod=m):
                inst = s.setdefault("installed", {})
                ent = inst.setdefault(fn, {})
                ent.update({
                    "title": mod.title,
                    "author": mod.author,
                    "category": mod.category,
                    "image_url": mod.image_url,
                    "mod_url": mod.mod_url,
                    "repo_id": mod.id,
                })
                if mod.details and mod.details.unique_id:
                    ent["unique_id"] = mod.details.unique_id

            mutate_state(upd)

    return results


def find_conflicts() -> list[dict]:
    installed = scan_installed()
    enabled = [e for e in installed if e["enabled"]]
    path_map: dict[str, list[dict]] = {}

    for e in enabled:
        _info, names = _zip_contents(Path(e["path"]))
        for name in names:
            p = name.replace("\\", "/")
            if p.endswith("/"):
                continue
            low = p.lower()
            base_name = Path(low).name
            if (
                low in IGNORED_CONFLICT_NAMES
                or base_name in IGNORED_CONFLICT_NAMES
                or low.startswith("__macosx/")
            ):
                continue
            path_map.setdefault(low, []).append({
                "filename": e["filename"],
                "title": e["title"],
                "path": p,
            })

    groups = []
    for low, mods in path_map.items():
        uniq = {m["filename"]: m for m in mods}
        if len(uniq) > 1:
            groups.append({
                "path": mods[0]["path"],
                "mods": list(uniq.values()),
            })

    groups.sort(key=lambda g: (-len(g["mods"]), g["path"].lower()))
    return groups


def save_profile(name: str, mods: list[str] | None = None) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Profile name required")
    if mods is None:
        mods = [e["filename"] for e in scan_installed() if e["enabled"]]
    selected = list(dict.fromkeys(_safe_name(m) for m in mods))

    def upd(s):
        s.setdefault("profiles", {})[name] = selected

    mutate_state(upd)


def apply_profile(name: str, disable_others: bool = True) -> None:
    state = load_state()
    profiles = state.get("profiles", {}) or {}
    if name not in profiles:
        raise ValueError("Unknown profile")
    desired = set(profiles[name] or [])
    for e in scan_installed():
        should_enable = e["filename"] in desired
        if should_enable and not e["enabled"]:
            enable_mod(e["filename"])
        elif disable_others and not should_enable and e["enabled"]:
            disable_mod(e["filename"])


def delete_profile(name: str) -> None:
    def upd(s):
        s.setdefault("profiles", {}).pop(name, None)

    mutate_state(upd)


def export_data() -> dict:
    state = load_state()
    return {
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "game_dir": state.get("game_dir"),
        "mods_dir": state.get("mods_dir"),
        "disabled_dir": state.get("disabled_dir"),
        "profiles": state.get("profiles", {}),
        "installed": state.get("installed", {}),
        "installed_on_disk": scan_installed(),
    }

def enable_all_mods() -> dict:
    entries = scan_installed()
    changed = 0
    for e in entries:
        if not e["enabled"]:
            try:
                enable_mod(e["filename"])
                changed += 1
            except Exception:
                pass
    return {"changed": changed, "total": len(entries)}


def disable_all_mods() -> dict:
    entries = scan_installed()
    changed = 0
    for e in entries:
        if e["enabled"]:
            try:
                disable_mod(e["filename"])
                changed += 1
            except Exception:
                pass
    return {"changed": changed, "total": len(entries)}

def import_data(payload: dict, *, merge: bool = True, apply_paths: bool = False) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Backup JSON must be an object")

    raw_profiles = payload.get("profiles")
    raw_installed = payload.get("installed")

    clean_profiles: dict[str, list[str]] = {}
    if isinstance(raw_profiles, dict):
        for name, mods in raw_profiles.items():
            k = str(name).strip()
            if not k:
                continue
            if isinstance(mods, list):
                clean_profiles[k] = [str(m) for m in mods if isinstance(m, (str, int, float))]

    clean_installed: dict[str, dict] = {}
    if isinstance(raw_installed, dict):
        for fn, meta in raw_installed.items():
            k = str(fn).strip()
            if k and isinstance(meta, dict):
                clean_installed[k] = dict(meta)

    def upd(s):
        if merge:
            cur_profiles = dict(s.get("profiles") or {})
            cur_profiles.update(clean_profiles)
            s["profiles"] = cur_profiles

            cur_installed = dict(s.get("installed") or {})
            cur_installed.update(clean_installed)
            s["installed"] = cur_installed
        else:
            s["profiles"] = clean_profiles
            s["installed"] = clean_installed

        if apply_paths:
            for key in ("game_dir", "mods_dir", "disabled_dir"):
                val = payload.get(key)
                if isinstance(val, str) and val.strip():
                    s[key] = val.strip()

    mutate_state(upd)
    append_history({
        "action": "import",
        "profiles_count": len(clean_profiles),
        "installed_meta_count": len(clean_installed),
        "merge": merge,
        "apply_paths": apply_paths,
    })
    return {
        "ok": True,
        "profiles_count": len(clean_profiles),
        "installed_meta_count": len(clean_installed),
    }
