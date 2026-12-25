"""Read a mod's display name, author, version and thumbnail from its zip."""
import json
import posixpath
import re
import zipfile

IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MAX_JSON = 1_000_000
MAX_IMAGE = 10_000_000
# Strings are matched first so comment markers and commas inside them survive.
_JSONC = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/|,(?=\s*[}\]])', re.DOTALL)
# In order of preference: repository metadata, vehicle, map, archive root.
_SOURCES = (
    r"mod_info/[^/]+/info\.json",
    r"vehicles/[^/]+/info\.json",
    r"levels/[^/]+/info\.json",
    r"info\.json",
)


def _load(zf: zipfile.ZipFile, name: str) -> dict:
    try:
        if zf.getinfo(name).file_size > MAX_JSON:
            return {}
        text = zf.read(name).decode("utf-8-sig", errors="ignore")
        # Two passes: removing comments can expose a trailing comma.
        for _ in range(2):
            text = _JSONC.sub(lambda m: m.group(1) or "", text)
        data = json.loads(text, strict=False)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    # Skip translation keys such as "levels.y.info.title".
    if not value or re.fullmatch(r"\w+(\.\w+){2,}", value):
        return None
    return value


def read(zf: zipfile.ZipFile, names: list[str]) -> dict:
    images = {n.lower(): n for n in names if posixpath.splitext(n)[1].lower() in IMAGE_TYPES}
    out: dict = {}
    thumbs: list[str] = []

    for pattern in _SOURCES:
        for name in sorted(n for n in names if re.fullmatch(pattern, n, re.IGNORECASE)):
            data = _load(zf, name)
            folder = posixpath.dirname(name)
            title = _text(data.get("title")) or _text(data.get("Name")) or _text(data.get("name"))
            brand = _text(data.get("Brand"))
            if title and brand and brand.lower() not in title.lower():
                title = f"{brand} {title}"
            found = {
                "title": title,
                "authors": data.get("authors") or data.get("Author") or data.get("author") or data.get("username"),
                "version": data.get("version_string") or data.get("version"),
                "unique_id": data.get("unique_id") or data.get("tagid") or data.get("tagline_id"),
            }
            for key, value in found.items():
                if value and not out.get(key):
                    out[key] = value
            previews = data.get("previews")
            wanted = ["icon.jpg", "icon.png", "default.jpg", "default.png"]
            if isinstance(previews, list):
                wanted += [p for p in previews if isinstance(p, str)]
            wanted += ["preview.jpg", "preview.png"]
            thumbs += [posixpath.join(folder, w.lstrip("/")) for w in wanted]

    # Config-only vehicle mods have a preview image named after the .pc file.
    for name in sorted(names):
        if name.lower().startswith("vehicles/") and name.lower().endswith(".pc"):
            thumbs += [name[:-3] + ext for ext in (".jpg", ".png")]

    out["thumb"] = next((images[t.lower()] for t in thumbs if t.lower() in images), None)
    return out
