"""Read the part and slot tree from a vehicle mod's .jbeam files."""
import json
import re
import zipfile

MAX_FILE = 5_000_000
# Commas are optional in jbeam, so they are simply skipped along with comments.
_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}\[\]]|[^\s,:{}\[\]"/]+', re.DOTALL)


def loads(text: str):
    """Parse relaxed JSON. Returns None if the text cannot be read."""
    tokens = iter([t for t in _TOKEN.findall(text) if not t.startswith(("//", "/*"))])

    def value(token):
        if token == "{":
            out = {}
            while (key := next(tokens)) != "}":
                out[value(key)] = value(next(tokens))
            return out
        if token == "[":
            out = []
            while (item := next(tokens)) != "]":
                out.append(value(item))
            return out
        if token in ("}", "]"):
            raise ValueError("unexpected bracket")
        if token.startswith('"'):
            return json.loads(token, strict=False)
        try:
            return json.loads(token)
        except ValueError:
            return token

    try:
        return value(next(tokens))
    except (ValueError, StopIteration, TypeError, RecursionError):
        return None


def _rows(table) -> tuple[list, list]:
    """Split a jbeam table into its header and data rows."""
    if not isinstance(table, list) or not table or not isinstance(table[0], list):
        return [], []
    return table[0], [r for r in table[1:] if isinstance(r, list)]


def _part(part_id: str, raw: dict) -> dict:
    info = raw.get("information")
    types = raw.get("slotType")
    slots = []
    for key in ("slots", "slots2"):
        header, rows = _rows(raw.get(key))
        for row in rows:
            cells = dict(zip(header, row))
            slot = cells.get("name") or cells.get("type")
            if not isinstance(slot, str):
                continue
            allow = cells.get("allowTypes")
            slots.append({
                "type": slot,
                "allow": allow if isinstance(allow, list) and allow else [slot],
                "default": str(cells.get("default") or ""),
                "label": str(cells.get("description") or slot),
            })
    meshes = []
    for key in ("flexbodies", "props"):
        header, rows = _rows(raw.get(key))
        column = header.index("mesh") if "mesh" in header else None
        for row in rows:
            if column is not None and column < len(row) and isinstance(row[column], str):
                if row[column] not in ("SPOTLIGHT", "POINTLIGHT"):
                    meshes.append(row[column])
    return {
        "name": str((info.get("name") if isinstance(info, dict) else None) or part_id),
        "types": [t for t in (types if isinstance(types, list) else [types]) if isinstance(t, str)],
        "slots": slots,
        "meshes": meshes,
    }


def read(zf: zipfile.ZipFile) -> dict:
    """Return all parts, plus the slot choices of the vehicle's default config."""
    def load(name):
        try:
            if zf.getinfo(name).file_size > MAX_FILE:
                return None
            return loads(zf.read(name).decode("utf-8-sig", errors="ignore"))
        except (KeyError, zipfile.BadZipFile, OSError):
            return None

    parts, chosen = {}, {}
    names = sorted(n for n in zf.namelist() if n.lower().startswith("vehicles/"))
    for name in names:
        lower = name.lower()
        if lower.endswith(".jbeam"):
            data = load(name)
            for part_id, raw in (data.items() if isinstance(data, dict) else []):
                if isinstance(raw, dict) and "slotType" in raw:
                    parts[part_id] = _part(part_id, raw)
        elif lower.endswith("/info.json"):
            info = load(name)
            default = info.get("default_pc") if isinstance(info, dict) else None
            config = load(f"{name.rsplit('/', 1)[0]}/{default}.pc") if default else None
            if isinstance(config, dict) and isinstance(config.get("parts"), dict):
                chosen.update({k: v for k, v in config["parts"].items() if isinstance(v, str)})
    return {"parts": parts, "chosen": chosen}
