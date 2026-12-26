"""Read materials, paints and textures from a vehicle mod."""
import io
import posixpath
import zipfile

from PIL import Image

from . import jbeam

TEXTURE_TYPES = (".dds", ".png", ".jpg", ".jpeg")
MAX_TEXTURE = 100_000_000
MAX_SIDE = 1024


def _load(zf: zipfile.ZipFile, name: str) -> dict:
    data = jbeam.load(zf, name)
    return data if isinstance(data, dict) else {}


def _number(value, fallback):
    return value if isinstance(value, (int, float)) else fallback


def _colour(value) -> list | None:
    if isinstance(value, str):
        try:
            value = [float(v) for v in value.split()]
        except ValueError:
            return None
    if isinstance(value, list) and len(value) >= 3 and all(isinstance(v, (int, float)) for v in value):
        return value[:4] if len(value) >= 4 else [*value, 1]
    return None


def _flag(value) -> bool:
    return value in (True, 1, "1", "true")


def read(zf: zipfile.ZipFile) -> dict:
    names = zf.namelist()
    lookup = {n.lower(): n for n in names}

    def find(path):
        """Match a texture path to a file, allowing for a different image type."""
        if not isinstance(path, str) or not path:
            return None
        low = path.replace("\\", "/").lstrip("/").lower()
        stem = posixpath.splitext(low)[0]
        return next((lookup[c] for c in (low, *(stem + e for e in TEXTURE_TYPES))
                     if c in lookup and c.endswith(TEXTURE_TYPES)), None)

    materials, paints, default = {}, [], None
    for name in names:
        low = name.lower()
        if low.endswith("materials.json"):
            for key, raw in _load(zf, name).items():
                if not isinstance(raw, dict):
                    continue
                stages = [s for s in raw.get("Stages") or [] if isinstance(s, dict)]

                def first(*keys):
                    return next((s[k] for s in stages for k in keys if s.get(k) not in (None, "")), None)

                texture = first("baseColorMap", "diffuseMap", "colorMap")
                # Relative texture paths are relative to the materials file.
                if isinstance(texture, str) and "/" not in texture:
                    texture = posixpath.join(posixpath.dirname(name), texture)
                if isinstance(texture, str) and "nullcolormask" in texture.lower():
                    texture = None
                colour = _colour(first("baseColorFactor", "diffuseColor")) or [1, 1, 1, 1]
                materials[str(raw.get("mapTo") or key).lower()] = {
                    "map": find(texture),
                    "color": colour,
                    "opacity": _number(first("opacityFactor"), colour[3]),
                    "metalness": _number(first("metallicFactor"), 0.2),
                    "roughness": _number(first("roughnessFactor"), 0.6),
                    "translucent": _flag(raw.get("translucent")),
                    "cutout": _flag(raw.get("alphaTest")),
                    "paintable": any(_flag(s.get("instanceDiffuse")) for s in stages)
                    or _flag(raw.get("instanceDiffuse")),
                }
        elif low.startswith("vehicles/") and low.endswith("/info.json"):
            info = _load(zf, name)
            default = info.get("defaultPaintName1") or default
            for label, paint in (info.get("paints") or {}).items():
                colour = _colour(paint.get("baseColor")) if isinstance(paint, dict) else None
                if colour:
                    paints.append({"name": label, "color": colour})
    paints.sort(key=lambda p: (p["name"] != default, p["name"]))
    return {"materials": materials, "paints": paints}


def texture_png(zf: zipfile.ZipFile, entry: str) -> bytes:
    """Convert a texture to a PNG the browser can show, shrunk to keep it light."""
    if not entry.lower().endswith(TEXTURE_TYPES) or entry not in zf.namelist():
        raise FileNotFoundError(entry)
    if zf.getinfo(entry).file_size > MAX_TEXTURE:
        raise ValueError("Texture is too large")
    try:
        image = Image.open(io.BytesIO(zf.read(entry)))
        image.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO()
        image.convert("RGBA").save(out, "PNG")
    except (OSError, NotImplementedError, Image.DecompressionBombError) as e:
        raise ValueError(f"Unsupported texture: {e}") from e
    return out.getvalue()
