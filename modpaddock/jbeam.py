"""Read the part and slot tree from a vehicle mod's .jbeam files."""
import ast
import json
import operator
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


def _xyz(value, fallback: int) -> list:
    if not isinstance(value, dict):
        return [fallback] * 3
    # Variables such as "$trackwidth" are not evaluated.
    # "$..." expressions are kept and worked out once all variables are known.
    return [v if isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("$")) else fallback
            for v in (value.get(k, fallback) for k in "xyz")]


def _placements(table) -> list[dict]:
    """Mesh rows of a flexbody table. A bare dict row sets options for later rows."""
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
            options = {**shared, **(row[-1] if isinstance(row[-1], dict) else {})}
            place = {"mesh": row[column]}
            if any(isinstance(options.get(k), dict) for k in ("pos", "rot", "scale")):
                place.update(pos=_xyz(options.get("pos"), 0), rot=_xyz(options.get("rot"), 0),
                             scale=_xyz(options.get("scale"), 1))
            out.append(place)
    return out


def _label(value, fallback: str) -> str:
    """Readable text from a name that may be a translation key or object."""
    def short(text):
        return text.rsplit(".", 1)[-1] if re.fullmatch(r"\w+(\.\w+){2,}", text) else text

    if isinstance(value, dict):
        context = value.get("ctx")
        words = [short(v) for v in context.values() if isinstance(v, str)] if isinstance(context, dict) else []
        value = " ".join(words) or str(value.get("txt") or "").split(" ")[0]
    return short(value) if isinstance(value, str) and value else fallback


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _evaluate(text: str, variables: dict) -> float:
    """Plain arithmetic on jbeam variables. Anything else is rejected."""
    def walk(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name):
            return variables["$" + node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.left), walk(node.right))
        raise ValueError("unsupported expression")

    return walk(ast.parse(text.removeprefix("$=").replace("$", "").strip(), mode="eval").body)


def _resolve(values: list, variables: dict, fallback: int) -> list:
    out = []
    for value in values:
        if isinstance(value, str):
            try:
                value = round(_evaluate(value, variables), 5)
            except (ValueError, KeyError, SyntaxError, ZeroDivisionError, RecursionError):
                value = fallback
        out.append(value)
    return out


def _variables(raw: dict) -> dict:
    header, rows = _rows(raw.get("variables"))
    out = {}
    for row in rows:
        cells = dict(zip(header, row))
        if isinstance(cells.get("name"), str) and isinstance(cells.get("default"), (int, float)):
            out[cells["name"]] = cells["default"]
    return out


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
            # Shifts everything fitted in this slot, such as wheels out to the axle ends.
            if isinstance(row[-1], dict) and isinstance(row[-1].get("nodeOffset"), dict):
                slots[-1]["offset"] = _xyz(row[-1]["nodeOffset"], 0)
    # Prop positions are set relative to nodes, so only flexbodies are placed.
    place = _placements(raw.get("flexbodies"))
    place += [{"mesh": p["mesh"]} for p in _placements(raw.get("props"))]
    return {
        "name": _label(info.get("name") if isinstance(info, dict) else None, part_id),
        "types": [t for t in (types if isinstance(types, list) else [types]) if isinstance(t, str)],
        "slots": slots,
        "meshes": [p["mesh"] for p in place],
        "place": place,
    }


def read(zf: zipfile.ZipFile) -> dict:
    """Return all parts, plus the slot choices of the vehicle's default config."""
    parts, chosen, own, tuned = {}, {}, {}, {}
    names = [n for n in zf.namelist() if n.lower().startswith("vehicles/")]
    for name in names:
        lower = name.lower()
        if lower.endswith(".jbeam"):
            data = load(zf, name)
            for part_id, raw in (data.items() if isinstance(data, dict) else []):
                if isinstance(raw, dict) and "slotType" in raw:
                    parts[part_id] = _part(part_id, raw)
                    own[part_id] = _variables(raw)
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
    shared = {k: v for values in own.values() for k, v in values.items()}
    for part_id, part in parts.items():
        variables = {**shared, **own[part_id], **tuned}
        for slot in part["slots"]:
            if "offset" in slot:
                slot["offset"] = _resolve(slot["offset"], variables, 0)
        for place in part["place"]:
            for key, fallback in (("pos", 0), ("rot", 0), ("scale", 1)):
                if key in place:
                    place[key] = _resolve(place[key], variables, fallback)

    # A mod that adds parts to a stock vehicle: show its parts rather than the stock ones.
    mine = [(i, p) for i, p in parts.items() if p.get("mod")]
    if mine and not any("main" in p["types"] for _i, p in mine):
        added: dict = {}
        for part_id, part in mine:
            for slot_type in part["types"]:
                added.setdefault(slot_type, part_id)
        chosen.update(added)
    return {"parts": parts, "chosen": chosen}
