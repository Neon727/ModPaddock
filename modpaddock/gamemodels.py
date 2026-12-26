"""List and read base game vehicles from a configured BeamNG.drive install."""
import json
from pathlib import Path
from typing import Optional

from . import modinfo

MAX_FILE = 200_000_000


def game_content_dir(game_dir: str | Path) -> Path:
    base = Path(game_dir)
    if base.name.lower() == "content":
        return base

    candidates = [base / "content", base / "current" / "content"]
    if base.is_dir():
        try:
            children = sorted(base.iterdir(), reverse=True)
        except OSError:
            children = []
        for child in children:
            if child.is_dir() and (child / "content" / "vehicles").is_dir():
                candidates.append(child / "content")
                break

    for cand in candidates:
        if (cand / "vehicles").is_dir():
            return cand
    return base / "content"


def list_game_vehicles(game_dir: str | Path) -> list[dict]:
    content = game_content_dir(game_dir)
    vehicles_dir = content / "vehicles"
    if not vehicles_dir.is_dir():
        return []

    out = []
    for make_dir in sorted(vehicles_dir.iterdir()):
        if not make_dir.is_dir():
            continue
        for model_dir in sorted(make_dir.iterdir()):
            if not model_dir.is_dir() or not (model_dir / "info.json").is_file():
                continue
            name = model_dir.name
            try:
                info = json.loads(
                    (model_dir / "info.json").read_text(encoding="utf-8-sig", errors="ignore"),
                    strict=False,
                )
                if isinstance(info, dict):
                    name = info.get("Name") or info.get("name") or name
            except Exception:
                pass
            out.append({
                "id": f"{make_dir.name}/{model_dir.name}",
                "make": make_dir.name,
                "model": model_dir.name,
                "name": name,
                "path": f"vehicles/{make_dir.name}/{model_dir.name}",
            })
    return out


def _safe(content: Path, rel_path: str) -> Optional[Path]:
    try:
        target = (content / rel_path).resolve()
        target.relative_to(content.resolve())
        return target if target.is_file() else None
    except Exception:
        return None


def list_game_models(game_dir: str | Path, vehicle_id: str) -> list[str]:
    content = game_content_dir(game_dir)
    root = content / "vehicles" / vehicle_id
    if not root.is_dir():
        return []
    return sorted(str(p.relative_to(content)) for p in root.rglob("*.dae"))


def read_game_file(game_dir: str | Path, rel_path: str) -> bytes:
    content = game_content_dir(game_dir)
    p = _safe(content, rel_path)
    if not p:
        raise FileNotFoundError(rel_path)
    if p.stat().st_size > MAX_FILE:
        raise ValueError(f"File too large: {rel_path}")
    return p.read_bytes()


def _load_jsonc(path: Path) -> Optional[dict]:
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="ignore")
        for _ in range(2):
            raw = modinfo._JSONC.sub(lambda m: m.group(1) or "", raw)
        data = json.loads(raw, strict=False)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def read_game_materials(game_dir: str | Path, vehicle_id: str) -> dict:
    content = game_content_dir(game_dir)
    root = content / "vehicles" / vehicle_id
    out: dict = {}
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*.materials.json")):
        data = _load_jsonc(path)
        if isinstance(data, dict):
            out.update({k: v for k, v in data.items() if isinstance(v, dict)})
    return out