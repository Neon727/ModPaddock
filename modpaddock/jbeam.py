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


_parsed: dict = {}


def load(zf, name: str):
    """Parse a jbeam-style file inside a zip or asset view."""
    try:
        info = zf.getinfo(name)
        if info.file_size > MAX_FILE:
            return None
        key = (name, info.CRC, info.file_size)
        if key not in _parsed:
            _parsed[key] = loads(zf.read(name).decode("utf-8-sig", errors="ignore"))
        return _parsed[key]
    except (KeyError, zipfile.BadZipFile, OSError):
        return None


def _rows(table) -> tuple[list, list]:
    """Split a jbeam table into its header and data rows."""
    if not isinstance(table, list) or not table or not isinstance(table[0], list):
        return [], []
    return table[0], [r for r in table[1:] if isinstance(r, list)]


def _label(value, fallback: str) -> str:
    """Readable text from a name that may be a translation key or object."""
    def short(text):
        return text.rsplit(".", 1)[-1] if re.fullmatch(r"\w+(\.\w+){2,}", text) else text

    if isinstance(value, dict):
        context = value.get("ctx")
        words = [short(v) for v in context.values() if isinstance(v, str)] if isinstance(context, dict) else []
        value = " ".join(words) or str(value.get("txt") or "").split(" ")[0]
    return short(value) if isinstance(value, str) and value else fallback


# Settings that move, turn or scale things. Values are worked out in the browser,
# because they depend on which parts are fitted.
_PLACE = re.compile(r"pos|rot|scale|node(Offset|Move|Rotate)\d*")


def _place_options(options: dict) -> dict:
    return {k: v for k, v in options.items() if _PLACE.fullmatch(k)}


def _meshes(table, prop: bool = False) -> list[dict]:
    """Mesh rows of a table. A bare dict row sets options for the rows after it."""
    header = table[0] if isinstance(table, list) and table and isinstance(table[0], list) else []
    if "mesh" not in header:
        return []
    column, shared, out = header.index("mesh"), {}, []
    for row in table[1:]:
        if isinstance(row, dict):
            shared.update(row)
        elif isinstance(row, list) and column < len(row) and isinstance(row[column], str):
            if row[column] in ("SPOTLIGHT", "POINTLIGHT"):
                continue
            if prop:
                # Props are posed from physics nodes, not from these settings.
                out.append({"mesh": row[column], "prop": True})
            else:
                inline = row[-1] if isinstance(row[-1], dict) else {}
                out.append({"mesh": row[column], **_place_options({**shared, **inline})})
    return out


def _variables(raw: dict) -> dict:
    header, rows = _rows(raw.get("variables"))
    out = {}
    for row in rows:
        cells = dict(zip(header, row))
        value = cells.get("default")
        if isinstance(cells.get("name"), str) and isinstance(value, (int, float, str)):
            limits = (cells.get("min"), cells.get("max"))
            # The game clamps to these limits, which may be listed in either order.
            if isinstance(value, (int, float)) and all(isinstance(v, (int, float)) for v in limits):
                value = min(max(value, min(limits)), max(limits))
            out[cells["name"]] = value
    return out


def _bounds(table) -> list | None:
    """The box around a part's physics nodes: [minx, miny, minz, maxx, maxy, maxz]."""
    header, rows = _rows(table)
    if not all(k in header for k in ("posX", "posY", "posZ")):
        return None
    points = []
    for row in rows:
        point = [row[i] if i < len(row) else None for i in map(header.index, ("posX", "posY", "posZ"))]
        if all(isinstance(v, (int, float)) for v in point):
            points.append(point)
    if not points:
        return None
    return [min(a) for a in zip(*points)] + [max(a) for a in zip(*points)]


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
                "label": _label(cells.get("description"), slot),
            })
            # Options here are passed down to whatever is fitted in the slot.
            extra = row[-1] if isinstance(row[-1], dict) else {}
            options = _place_options(extra)
            if isinstance(extra.get("variables"), dict):
                options["variables"] = extra["variables"]
            if options:
                slots[-1]["options"] = options
    place = _meshes(raw.get("flexbodies")) + _meshes(raw.get("props"), prop=True)
    return {
        "name": _label(info.get("name") if isinstance(info, dict) else None, part_id),
        "types": [t for t in (types if isinstance(types, list) else [types]) if isinstance(t, str)],
        "slots": slots,
        "meshes": [p["mesh"] for p in place],
        "place": place,
        "vars": _variables(raw),
        "components": raw["components"] if isinstance(raw.get("components"), dict) else {},
        "bounds": _bounds(raw.get("nodes")),
    }


def read(zf: zipfile.ZipFile) -> dict:
    """Return all parts, plus the slot choices of the vehicle's default config."""
    parts, chosen, tuned = {}, {}, {}
    names = [n for n in zf.namelist() if n.lower().startswith("vehicles/")]
    for name in names:
        lower = name.lower()
        if lower.endswith(".jbeam"):
            data = load(zf, name)
            for part_id, raw in (data.items() if isinstance(data, dict) else []):
                if isinstance(raw, dict) and "slotType" in raw:
                    parts[part_id] = _part(part_id, raw)
                    if getattr(zf, "from_mod", None) and zf.from_mod(name):
                        parts[part_id]["mod"] = True
        elif lower.endswith("/info.json"):
            info = load(zf, name)
            default = info.get("default_pc") if isinstance(info, dict) else None
            config = load(zf, f"{name.rsplit('/', 1)[0]}/{default}.pc") if default else None
            if isinstance(config, dict) and isinstance(config.get("vars"), dict):
                tuned.update({k: v for k, v in config["vars"].items() if isinstance(v, (int, float))})
            if isinstance(config, dict) and isinstance(config.get("parts"), dict):
                chosen.update({k: v for k, v in config["parts"].items() if isinstance(v, str)})
    # A mod that adds parts to a stock vehicle: show its parts rather than the stock ones.
    mine = [(i, p) for i, p in parts.items() if p.get("mod")]
    stock_vehicle = any("main" in p["types"] for p in parts.values())
    if stock_vehicle and not any("main" in p["types"] for _i, p in mine):
        added: dict = {}
        for part_id, part in mine:
            for slot_type in part["types"]:
                added.setdefault(slot_type, part_id)
        chosen.update(added)
    return {"parts": parts, "chosen": chosen, "vars": tuned}
