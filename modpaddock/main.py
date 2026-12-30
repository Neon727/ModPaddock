import argparse
import json
import mimetypes
import os
import secrets
import sys
import threading
import uuid
import webbrowser
from pathlib import Path
from typing import Optional
import re
import socket
import time 

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles

from beamng_api import BeamNGError, BeamNGNotFoundError, BeamNGRateLimitError

from . import mods_service as svc
from .api_client import get_client, reset_client
from .mods_service import Categories
from .state import load_state, mutate_state, read_history
from . import dependencies, desktop_entry, ingame, logcheck, moddb, startup, trash, troubleshoot
TOKEN = secrets.token_urlsafe(24)
JOBS: dict[str, dict] = {}

app = FastAPI(title="ModPaddock", docs_url=None, redoc_url=None)
# Reject foreign Host headers so DNS rebinding cannot read the token or settings.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


def _assets_dir() -> Path:
    here = Path(__file__).resolve().parent / "assets"
    if here.exists():
        return here
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for cand in (base / "assets", base / "modpaddock" / "assets"):
        if cand.exists():
            return cand
    return here

_assets = _assets_dir()
if _assets.exists():
    app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

def _static_dir() -> Path:
    here = Path(__file__).resolve().parent / "static"
    if here.exists():
        return here
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for cand in (base / "static", base / "modpaddock" / "static"):
        if cand.exists():
            return cand
    return here



# Some Windows registries map .js to text/plain, which blocks module scripts.
mimetypes.add_type("text/javascript", ".js")
app.mount("/vendor", StaticFiles(directory=str(_static_dir() / "vendor")), name="vendor")
app.mount("/static", StaticFiles(directory=str(_static_dir())), name="static")

@app.middleware("http")
async def revalidate_app_files(request: Request, call_next):
    """Make the browser check for newer scripts and styles after an update."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith(("/static/", "/vendor/")):
        response.headers["Cache-Control"] = "no-cache"
    return response


def require_token(request: Request) -> None:
    if request.headers.get("x-mp-token") != TOKEN:
        raise HTTPException(status_code=403, detail="Invalid or missing session token")


def _api_error(exc: Exception) -> HTTPException:
    if isinstance(exc, FileExistsError):
        return HTTPException(status_code=409, detail="A mod with this filename already exists")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail="File not found")
    if isinstance(exc, BeamNGRateLimitError):
        return HTTPException(status_code=429, detail="Rate limit exceeded by BeamNG API")
    if isinstance(exc, BeamNGNotFoundError):
        return HTTPException(status_code=404, detail="Mod not found")
    if isinstance(exc, BeamNGError):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


class InstallBody(BaseModel):
    mod_id: int


class FilenameBody(BaseModel):
    filename: str

class ImportBody(BaseModel):
    data: dict
    merge: bool = True
    apply_paths: bool = False

class SettingsBody(BaseModel):
    game_dir: Optional[str] = None
    install_dir: Optional[str] = None
    replace_repo: Optional[bool] = None
    mods_dir: Optional[str] = None
    disabled_dir: Optional[str] = None
    api_key: Optional[str] = None
    webgl: Optional[dict] = None
    auto_start: Optional[bool] = None
    in_apps: Optional[bool] = None

class ResolvePathBody(BaseModel):
    path: str

class ProfileBody(BaseModel):
    name: str
    mods: Optional[list[str]] = None


class ProfileApplyBody(BaseModel):
    name: str
    auto_toggle: bool = True

class SetupCompleteBody(BaseModel):
    install_dir: Optional[str] = None
    game_dir: Optional[str] = None
    mods_dir: Optional[str] = None
    disabled_dir: Optional[str] = None
    api_key: Optional[str] = None
    skip: bool = False

def start_job(fn) -> str:
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {
        "id": job_id,
        "status": "running",
        "progress": 0.0,
        "message": "Starting...",
        "result": None,
        "error": None,
    }

    def runner():
        try:
            res = fn(JOBS[job_id])
            JOBS[job_id]["result"] = res
            JOBS[job_id]["status"] = "done"
            JOBS[job_id]["progress"] = 100.0
        except Exception as e:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = f"{type(e).__name__}: {e}"

    threading.Thread(target=runner, daemon=True).start()
    return job_id


@app.get("/", response_class=HTMLResponse)
def index():
    path = _static_dir() / "index.html"
    if not path.exists():
        return HTMLResponse("<h1>ModPaddock</h1><p>static/index.html missing</p>", status_code=500)
    html = path.read_text(encoding="utf-8")
    return HTMLResponse(html.replace("__MP_TOKEN__", TOKEN))


@app.get("/api/status")
def api_status():
    state = load_state()
    installed = svc.scan_installed()
    return {
        "game_dir": state.get("game_dir"),
        "mods_dir": state.get("mods_dir"),
        "disabled_dir": state.get("disabled_dir"),
        "api_key_set": bool((state.get("api_key") or "").strip()),
        "installed_count": len(installed),
        "enabled_count": sum(1 for e in installed if e["enabled"]),
        "onboarded": bool(state.get("onboarded")),
    }


@app.get("/api/installed")
def api_installed():
    return {"items": svc.scan_installed()}


@app.post("/api/install")
def api_install(body: InstallBody, _=Depends(require_token)):
    job_id = start_job(lambda job: svc.install_mod(body.mod_id, job))
    return {"job_id": job_id}


@app.post("/api/update")
def api_update(body: FilenameBody, _=Depends(require_token)):
    job_id = start_job(lambda job: svc.update_mod(body.filename, job))
    return {"job_id": job_id}


_update_all_job: Optional[str] = None


@app.post("/api/update-all")
def api_update_all(_=Depends(require_token)):
    global _update_all_job
    # A second click follows the run already in progress.
    if JOBS.get(_update_all_job, {}).get("status") != "running":
        def run(job):
            svc.update_all(job)
        _update_all_job = start_job(run)
    return {"job_id": _update_all_job}


class BackupBody(BaseModel):
    name: str


@app.get("/api/db-backups")
def api_db_backups():
    return {"items": moddb.list_backups()}


@app.post("/api/db-backups/restore")
def api_db_restore(body: BackupBody, _=Depends(require_token)):
    mods_root, _disabled = svc._mods_root_and_disabled(load_state())
    if not mods_root:
        raise HTTPException(400, "BeamNG mods folder not configured")
    try:
        moddb.restore(mods_root, body.name)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True}


@app.get("/api/log-check")
def api_log_check():
    try:
        return logcheck.check()
    except Exception as e:
        raise _api_error(e)


@app.get("/api/thumb-data")
def api_thumb_data(filename: str):
    # BeamNG blocks images from local addresses, so the in-game screen asks for text.
    try:
        return {"data": svc.thumbnail_data_uri(filename)}
    except Exception as e:
        raise _api_error(e)


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return job


@app.post("/api/enable")
def api_enable(body: FilenameBody, _=Depends(require_token)):
    try:
        svc.enable_mod(body.filename)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True}


@app.post("/api/disable")
def api_disable(body: FilenameBody, _=Depends(require_token)):
    try:
        svc.disable_mod(body.filename)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True}

@app.post("/api/enable-all")
def api_enable_all(_=Depends(require_token)):
    try:
        res = svc.enable_all_mods()
    except Exception as e:
        raise _api_error(e)
    return {"ok": True, **res}


@app.post("/api/disable-all")
def api_disable_all(_=Depends(require_token)):
    try:
        res = svc.disable_all_mods()
    except Exception as e:
        raise _api_error(e)
    return {"ok": True, **res}

@app.post("/api/delete")
def api_delete(body: FilenameBody, _=Depends(require_token)):
    try:
        svc.delete_mod(body.filename)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True}


TAKEN = "Cannot add file: filename already taken"


@app.get("/api/thumb")
def api_thumb(filename: str):
    try:
        data, media_type = svc.read_thumbnail(filename)
    except Exception as e:
        raise _api_error(e)
    return Response(data, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/api/add/check")
def api_add_check(filename: str):
    try:
        return {"taken": svc.is_taken(filename)}
    except Exception as e:
        raise _api_error(e)


@app.post("/api/add")
async def api_add(request: Request, filename: str, overwrite: bool = False, _=Depends(require_token)):
    upload = None
    try:
        if svc.is_taken(filename) and not overwrite:
            raise HTTPException(409, TAKEN)
        mods_root, _disabled = svc._ensure_dirs(load_state())
        if not mods_root:
            raise ValueError("BeamNG mods folder not configured")
        upload = mods_root / f".upload-{uuid.uuid4().hex}.part"
        with upload.open("wb") as out:
            async for chunk in request.stream():
                out.write(chunk)
        svc.add_mod(upload, filename, overwrite)
    except HTTPException:
        raise
    except FileExistsError:
        raise HTTPException(409, TAKEN)
    except Exception as e:
        raise _api_error(e)
    finally:
        if upload:
            upload.unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/models")
def api_models(filename: str):
    try:
        return svc.list_models(filename)
    except Exception as e:
        raise _api_error(e)


class FindBody(BaseModel):
    filename: str
    meshes: list[str]


@app.post("/api/models/find")
def api_models_find(body: FindBody, _=Depends(require_token)):
    try:
        return {"models": svc.find_models(body.filename, body.meshes)}
    except Exception as e:
        raise _api_error(e)


@app.get("/api/model")
def api_model(filename: str, entry: str):
    try:
        data = svc.read_model(filename, entry)
    except Exception as e:
        raise _api_error(e)
    return Response(data, media_type="model/vnd.collada+xml", headers={"X-Content-Type-Options": "nosniff"})


@app.get("/api/parts")
def api_parts(filename: str):
    try:
        return svc.read_parts(filename)
    except Exception as e:
        raise _api_error(e)


@app.get("/api/materials")
def api_materials(filename: str):
    try:
        return svc.read_materials(filename)
    except Exception as e:
        raise _api_error(e)


@app.get("/api/texture")
def api_texture(filename: str, entry: str):
    try:
        data = svc.read_texture(filename, entry)
    except Exception as e:
        raise _api_error(e)
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=300"})


class AnswerBody(BaseModel):
    broken: bool
    round: int


class FinishBody(BaseModel):
    disable_culprit: bool = False


def _troubleshoot(step) -> dict:
    try:
        step()
    except PermissionError:
        raise HTTPException(409, "A mod file is in use")
    except Exception as e:
        raise _api_error(e)
    return {"session": troubleshoot.status()}


@app.get("/api/troubleshoot")
def api_troubleshoot():
    return {"session": troubleshoot.status()}


@app.post("/api/troubleshoot/start")
def api_troubleshoot_start(_=Depends(require_token)):
    return _troubleshoot(troubleshoot.start)


@app.post("/api/troubleshoot/apply")
def api_troubleshoot_apply(_=Depends(require_token)):
    return _troubleshoot(troubleshoot.apply)


@app.post("/api/troubleshoot/answer")
def api_troubleshoot_answer(body: AnswerBody, _=Depends(require_token)):
    return _troubleshoot(lambda: troubleshoot.answer(body.broken, body.round))


@app.post("/api/troubleshoot/finish")
def api_troubleshoot_finish(body: FinishBody, _=Depends(require_token)):
    return _troubleshoot(lambda: troubleshoot.finish(body.disable_culprit))


@app.get("/api/dependencies")
def api_dependencies():
    try:
        return {"warnings": dependencies.check()}
    except Exception as e:
        raise _api_error(e)


@app.get("/api/trash")
def api_trash():
    return {"items": trash.list_items()}


class RestoreBody(BaseModel):
    id: str


@app.post("/api/trash/restore")
def api_trash_restore(body: RestoreBody, _=Depends(require_token)):
    try:
        filename = trash.restore(body.id)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True, "filename": filename}


@app.get("/api/categories")
def api_categories():
    try:
        resp = get_client().get_categories()
        return {
            "categories": [
                {"category": c.category, "count": c.count}
                for c in resp.categories
            ]
        }
    except Exception:
        return {
            "categories": [{"category": c, "count": 0} for c in getattr(Categories, "ALL", [])],
            "stale": True,
        }


def _norm_text(s: str) -> str:
    s = (s or "").lower()
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


@app.get("/api/browse")
def api_browse(
    query: str = "",
    category: str = "",
    author: str = "",
    sort: str = "newest",
    page: int = 1,
    limit: int = 24,
    hide_automation: bool = True,
):
    page = max(1, page)
    limit = max(1, min(50, limit))
    query = query.strip()
    category = category.strip() or None
    author = author.strip()
    client = get_client()

    try:
        if query:
            mods = []
            try:
                mods = client.search(query)
            except Exception:
                mods = []

            # Fallback for apostrophes / multi-word / curly quotes
            if not mods:
                words = [w for w in _norm_text(query).split() if len(w) >= 2]
                tokens = sorted(words, key=len, reverse=True)
                for token in tokens[:3]:
                    try:
                        candidates = client.search(token)
                    except Exception:
                        continue
                    if candidates:
                        mods = candidates
                        break

            # Client-side normalized match if we got candidates
            q_words = _norm_text(query).split()
            if q_words and mods:
                filtered = []
                for m in mods:
                    hay = _norm_text(f"{getattr(m, 'title', '')} {getattr(m, 'author', '')} {getattr(m, 'category', '')}")
                    if all(w in hay for w in q_words):
                        filtered.append(m)
                if filtered:
                    mods = filtered

            if category:
                cat_l = category.lower()
                mods = [m for m in mods if (getattr(m, "category", "") or "").lower() == cat_l]

            if author:
                auth_l = author.lower()
                mods = [m for m in mods if auth_l in (getattr(m, "author", "") or "").lower()]

            if hide_automation and (category or "").lower() != "automation":
                mods = [m for m in mods if (getattr(m, "category", "") or "").lower() != "automation"]

            if sort == "downloads":
                mods.sort(key=lambda m: getattr(m, "downloads", 0) or 0, reverse=True)
            else:
                mods.sort(
                    key=lambda m: (
                        getattr(m, "indexed_at", None) or "",
                        getattr(m, "id", 0) or 0,
                    ),
                    reverse=True,
                )

            total = len(mods)
            start = (page - 1) * limit
            page_mods = mods[start:start + limit]
        else:
            exclude = None
            if hide_automation and (category or "").lower() != "automation":
                exclude = Categories.AUTOMATION
            resp = client.get_mods(
                page=page,
                limit=limit,
                category=category,
                exclude_category=exclude,
                author=author or None,
                sort=sort,
            )
            total = resp.total
            page_mods = resp.data
    except Exception as e:
        raise _api_error(e)

    items = [
        {
            "id": m.id,
            "title": m.title,
            "author": m.author,
            "category": getattr(m, "category", "") or "",
            "downloads": getattr(m, "downloads", 0) or 0,
            "image_url": getattr(m, "image_url", "") or "",
            "mod_url": getattr(m, "mod_url", "") or "",
        }
        for m in page_mods
    ]
    return {"items": items, "total": total, "page": page, "limit": limit}

@app.get("/api/mod/{mod_id}")
def api_mod(mod_id: int):
    try:
        mod = get_client().get_mod(mod_id)
    except Exception as e:
        raise _api_error(e)
    data = mod.model_dump() if hasattr(mod, "model_dump") else mod.dict()
    return data


@app.get("/api/updates")
def api_updates():
    try:
        items = svc.check_updates()
    except Exception as e:
        raise _api_error(e)
    return {"items": items}


@app.get("/api/conflicts")
def api_conflicts():
    return {"groups": svc.find_conflicts()}


@app.get("/api/profiles")
def api_profiles():
    state = load_state()
    profiles = state.get("profiles", {}) or {}
    return {
        "profiles": [
            {"name": name, "mods": filenames or [], "count": len(filenames or [])}
            for name, filenames in sorted(profiles.items())
        ]
    }


@app.post("/api/profiles")
def api_profile_save(body: ProfileBody, _=Depends(require_token)):
    try:
        svc.save_profile(body.name, body.mods)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True}


@app.post("/api/profiles/apply")
def api_profile_apply(body: ProfileApplyBody, _=Depends(require_token)):
    try:
        svc.apply_profile(body.name, disable_others=body.auto_toggle)
    except Exception as e:
        raise _api_error(e)
    return {"ok": True}


@app.delete("/api/profiles/{name}")
def api_profile_delete(name: str, _=Depends(require_token)):
    svc.delete_profile(name)
    return {"ok": True}


@app.get("/api/settings")
def api_settings_get():
    state = load_state()
    return {
        "game_dir": state.get("game_dir") or "",
        "install_dir": state.get("install_dir") or "",
        "replace_repo": bool(state.get("replace_repo")),
        "mods_dir": state.get("mods_dir") or "",
        "disabled_dir": state.get("disabled_dir") or "",
        "api_key": state.get("api_key") or "",
        "webgl": svc._sanitize_webgl(state.get("webgl")),
        "auto_start": startup.is_auto_start_enabled(),
        "in_apps": desktop_entry.is_in_apps(),
    }


@app.post("/api/settings")
def api_settings_set(body: SettingsBody, request: Request, _=Depends(require_token)):
    def upd(s):
        if body.install_dir is not None:
            s["install_dir"] = body.install_dir.strip().strip('"') or None
        if body.game_dir is not None:
            s["game_dir"] = body.game_dir.strip() or None
        if body.mods_dir is not None:
            s["mods_dir"] = body.mods_dir.strip() or None
        if body.disabled_dir is not None:
            s["disabled_dir"] = body.disabled_dir.strip() or None
        if body.api_key is not None:
            s["api_key"] = body.api_key.strip()
        if body.webgl is not None:
            cleaned = svc._sanitize_webgl(body.webgl)
            s["webgl"] = {**(s.get("webgl") or {}), **cleaned}

    mutate_state(upd)
    reset_client()

    if body.replace_repo is not None:
        try:
            if body.replace_repo:
                ingame.build(request.url.port or 8765)
            else:
                ingame.remove()
        except PermissionError:
            raise HTTPException(409, "Close BeamNG first: the in-game mod file is in use")
        except ValueError as e:
            raise HTTPException(400, str(e))
        mutate_state(lambda s: s.update(replace_repo=body.replace_repo))

    result: dict = {"ok": True}
    if body.auto_start is not None:
        result["auto_start"] = startup.set_auto_start(body.auto_start)
    if body.in_apps is not None:
        result["in_apps"] = desktop_entry.set_in_apps(body.in_apps)

    return result

@app.post("/api/shutdown")
def api_shutdown(_=Depends(require_token)):
    global _uvicorn_server
    if _uvicorn_server is None:
        return {"ok": False, "detail": "Server handle unavailable"}

    def _shutdown():
        # Let the JSON response flush to the browser before the server starts closing sockets.
        time.sleep(0.3)
        _uvicorn_server.should_exit = True
        time.sleep(0.6)
        _uvicorn_server.force_exit = True
        time.sleep(2.5)
        os._exit(0)

    threading.Thread(target=_shutdown, daemon=True).start()
    return {"ok": True}

@app.post("/api/detect")
def api_detect(_=Depends(require_token)):
    return svc.detect_and_configure()


@app.get("/api/history")
def api_history(limit: int = 50):
    return {"items": read_history(max(1, min(200, limit)))}


@app.get("/api/export")
def api_export():
    data = svc.export_data()
    return JSONResponse(
        data,
        headers={"Content-Disposition": 'attachment; filename="modpaddock-export.json"'},
    )

@app.post("/api/import")
def api_import(body: ImportBody, _=Depends(require_token)):
    try:
        res = svc.import_data(body.data, merge=body.merge, apply_paths=body.apply_paths)
        if body.apply_paths:
            reset_client()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise _api_error(e)
    return res

# ---------- First-run setup wizard ----------

@app.get("/api/setup/status")
def api_setup_status():
    state = load_state()
    onboarded = bool(state.get("onboarded"))
    game_dir = state.get("game_dir") or ""
    mods_dir = state.get("mods_dir") or ""

    needs_repair = False
    if onboarded and (not game_dir or not Path(game_dir).exists()):
        needs_repair = True
    elif onboarded and mods_dir and not Path(mods_dir).exists():
        # mods_dir might legitimately not exist yet (created on first install) — only flag if parent is gone too
        parent = Path(mods_dir).parent
        needs_repair = not parent.exists()

    return {
        "onboarded": onboarded,
        "needs_repair": needs_repair,
        "game_dir": game_dir,
        "install_dir": state.get("install_dir") or "",
        "mods_dir": mods_dir,
        "disabled_dir": state.get("disabled_dir") or "",
        "api_key_set": bool((state.get("api_key") or "").strip()),
    }


@app.post("/api/setup/detect")
def api_setup_detect(_=Depends(require_token)):
    job_id = start_job(lambda job: svc.find_beamng_candidates(job))
    return {"job_id": job_id}


@app.post("/api/setup/complete")
def api_setup_complete(body: SetupCompleteBody, _=Depends(require_token)):
    def upd(s):
        s["onboarded"] = True
        if body.skip:
            return
        if body.install_dir is not None:
            s["install_dir"] = body.install_dir.strip().strip('"') or None
        if body.game_dir is not None:
            s["game_dir"] = body.game_dir.strip().strip('"') or None
        if body.mods_dir is not None:
            s["mods_dir"] = body.mods_dir.strip().strip('"') or None
        if body.disabled_dir is not None:
            s["disabled_dir"] = body.disabled_dir.strip().strip('"') or None
        if body.api_key is not None:
            s["api_key"] = body.api_key.strip()

    mutate_state(upd)
    reset_client()
    return {"ok": True}

@app.post("/api/setup/resolve")
def api_setup_resolve(body: ResolvePathBody, _=Depends(require_token)):
    return svc.resolve_beamng_path(body.path)

def _is_already_running(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def launch(port: int = 8765, open_browser: bool = True) -> None:
    global _uvicorn_server
    svc.bootstrap()

    if _is_already_running(port):
        url = f"http://127.0.0.1:{port}/"
        print(f"ModPaddock is already running at {url}")
        if open_browser:
            webbrowser.open(url)
        return

    if open_browser:
        threading.Timer(
            0.9, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")
        ).start()

    try:
        ingame.refresh(port)
    except (OSError, ValueError) as e:
        print(f"In-game Repository replacement not updated: {e}")

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    _uvicorn_server = uvicorn.Server(config)
    _uvicorn_server.run()


def cli() -> None:
    parser = argparse.ArgumentParser(description="ModPaddock local manager")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MODPADDOCK_PORT", "8765")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--startup", action="store_true", help="Launched from system startup")
    args = parser.parse_args()
    launch(port=args.port, open_browser=not args.no_browser)

if __name__ == "__main__":
    cli()
