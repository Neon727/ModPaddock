// Walk the jbeam slot tree. `picks` maps a slot type to the chosen part id ("" = empty).
// Seat occupants are posed by the game's physics, so they would clip through the car.
const PEOPLE = /occupant|dummy|passenger_model|driver_model/i;
const isPerson = slot => PEOPLE.test(`${slot.type} ${slot.label}`);

// Follow "$=$components.a.b" to the value that fitted parts published under that name.
function resolve(value, vars) {
  const match = typeof value === "string" && /^(?:\$=)?\s*\$components\.([\w.]+)\s*$/.exec(value);
  return match ? match[1].split(".").reduce((node, key) => node?.[key], vars.$components) : value;
}

function merge(target, source) {
  for (const [key, value] of Object.entries(source || {})) {
    const nested = value && typeof value === "object" && !Array.isArray(value);
    target[key] = nested ? merge({ ...target[key] }, value) : value;
  }
  return target;
}

// Plain arithmetic on jbeam variables, e.g. "$=$trackoffset_F+0.32".
export function evaluate(value, vars, fallback, depth = 0) {
  value = resolve(value, vars);
  if (typeof value === "number") return value;
  if (typeof value !== "string" || !value.startsWith("$") || depth > 5) return fallback;
  const tokens = value.replace(/^\$=/, "").match(/\$[\w.]+|\d*\.?\d+(?:e-?\d+)?|\S/g) || [];
  let i = 0;
  const atom = () => {
    const t = tokens[i++];
    if (t === "-") return -atom();
    if (t === "+") return atom();
    if (t === "(") {
      const v = sum();
      return tokens[i++] === ")" ? v : NaN;
    }
    if (t?.startsWith("$")) {
      const raw = t.startsWith("$components.") ? resolve(t, vars) : vars[t];
      return evaluate(raw, vars, NaN, depth + 1);
    }
    return t === undefined ? NaN : Number(t);
  };
  const product = () => {
    let v = atom();
    while (tokens[i] === "*" || tokens[i] === "/") v = tokens[i++] === "*" ? v * atom() : v / atom();
    return v;
  };
  const sum = () => {
    let v = product();
    while (tokens[i] === "+" || tokens[i] === "-") v = tokens[i++] === "+" ? v + product() : v - product();
    return v;
  };
  const result = sum();
  return i === tokens.length && Number.isFinite(result) ? result : fallback;
}

const IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1];
const apply = (m, [x, y, z]) => [0, 3, 6].map(r => m[r] * x + m[r + 1] * y + m[r + 2] * z);
const multiply = (a, b) => [0, 1, 2, 3, 4, 5, 6, 7, 8].map(i =>
  [0, 1, 2].reduce((sum, k) => sum + a[Math.floor(i / 3) * 3 + k] * b[k * 3 + (i % 3)], 0));

// Rotation about Z, then X, then Y (intrinsic), in degrees.
function rotation([x, y, z]) {
  const [a, b, c] = [x, y, z].map(v => v * Math.PI / 180);
  const Rx = [1, 0, 0, 0, Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a)];
  const Ry = [Math.cos(b), 0, Math.sin(b), 0, 1, 0, -Math.sin(b), 0, Math.cos(b)];
  const Rz = [Math.cos(c), -Math.sin(c), 0, Math.sin(c), Math.cos(c), 0, 0, 0, 1];
  return multiply(Rz, multiply(Rx, Ry));
}

// The game's nodeRotate, nodeOffset and nodeMove rules (jbeam/utils.lua).
function nodeTransform(options, vars, posX) {
  const ops = {};
  for (const [key, raw] of Object.entries(options)) {
    const value = resolve(raw, vars);
    const match = /^node(Offset|Move|Rotate)(\d*)$/.exec(key);
    if (!match || !value || typeof value !== "object") continue;
    const read = names => names.map(n => evaluate(value[n], vars, 0));
    (ops[Number(match[2] || 0)] ||= {})[match[1]] = { v: read(["x", "y", "z"]), pivot: read(["px", "py", "pz"]) };
  }
  if (!Object.keys(ops).length) return null;

  let turn = IDENTITY;
  let shift = [0, 0, 0];
  const add = v => { shift = shift.map((s, i) => s + v[i]); };
  for (const index of Object.keys(ops).map(Number).sort((a, b) => a - b)) {
    const { Rotate, Offset, Move } = ops[index];
    if (Rotate) {
      const r = rotation(Rotate.v);
      const turned = apply(r, Rotate.pivot);
      add(apply(turn, Rotate.pivot.map((p, i) => p - turned[i])));
      turn = multiply(r, turn);
    }
    // nodeOffset is mirrored by which side the thing is on. nodeMove is not.
    if (Offset) add(apply(turn, [Math.sign(posX) * Offset.v[0], Offset.v[1], Offset.v[2]]));
    if (Move) add(apply(turn, Move.v));
  }
  return { turn, move: point => apply(turn, point).map((p, i) => p + shift[i]) };
}

// Where one mesh row ends up, given the options inherited from its slots.
export function placement(row, inherited, vars) {
  if (row.prop) return { mesh: row.mesh, prop: true };
  const options = { ...inherited, ...row };
  for (const key of ["pos", "rot", "scale"]) options[key] = resolve(options[key], vars);
  const xyz = (value, fallback) => ["x", "y", "z"].map(k => evaluate(value?.[k], vars, fallback));
  const own = ["pos", "rot", "scale"].some(k => options[k] && typeof options[k] === "object");
  const pos = xyz(options.pos, 0);
  const nodes = nodeTransform(options, vars, pos[0]);
  if (!own && !nodes) return { mesh: row.mesh };
  return {
    mesh: row.mesh,
    pos: nodes ? nodes.move(pos) : pos,
    rot: xyz(options.rot, 0),
    scale: xyz(options.scale, 1),
    turn: nodes?.turn ?? IDENTITY,
  };
}

export function buildTree(parts, picks, configVars = {}) {
  const optionsFor = allow => Object.keys(parts)
    .filter(id => parts[id].types.some(t => allow.includes(t)))
    .sort((a, b) => parts[a].name.localeCompare(parts[b].name));
  const used = [];

  function node(slot, seen, inherited) {
    const options = optionsFor(slot.allow);
    let id = picks[slot.type] ?? slot.default;
    if (id && !parts[id]) id = picks[slot.type] === undefined ? "" : id;
    const part = parts[id] && !seen.has(id) ? parts[id] : null;
    // An inner slot's option replaces the inherited one of the same name.
    const settings = { ...inherited, ...slot.options };
    if (part) used.push({ id, options: settings });
    const next = part ? new Set(seen).add(id) : seen;
    return {
      type: slot.type,
      label: slot.label,
      options,
      selected: part ? id : "",
      // The default lives in the game files, so it cannot be drawn.
      external: !part && slot.default && !parts[slot.default] ? slot.default : "",
      children: part ? sorted(part.slots, next, settings) : [],
    };
  }
  const sorted = (slots, seen, inherited = {}) => slots.filter(s => !isPerson(s)).map(s => node(s, seen, inherited)).sort((a, b) => a.label.localeCompare(b.label));

  // A full vehicle starts at "main". Add-on mods start at slots no part here provides.
  let roots = Object.keys(parts).filter(id => parts[id].types.includes("main"))
    .sort((a, b) => Number(!!parts[b].mod) - Number(!!parts[a].mod));
  let top;
  if (roots.length) {
    top = sorted([{ type: "main", allow: ["main"], default: roots[0], label: "Vehicle" }], new Set());
  } else {
    const mine = Object.values(parts).filter(p => p.mod);
    const shown = mine.length ? mine : Object.values(parts);
    const provided = new Set(shown.flatMap(p => p.slots.flatMap(s => s.allow)));
    const orphans = [...new Set(shown.flatMap(p => p.types))].filter(t => !provided.has(t));
    const first = [/_F(?![a-z])/, /_R(?![a-z])/].map(axle => orphans.find(t => axle.test(t))).filter(Boolean);
    if (!first.length) first.push(orphans[0]);
    top = sorted(orphans.map(t => ({
      type: t,
      allow: [t],
      default: first.includes(t) ? optionsFor([t]).find(id => parts[id].mod) ?? optionsFor([t])[0] : "",
      label: t,
    })), new Set());
  }

  // Variables count only for fitted parts.
  const vars = Object.assign({}, ...used.map(u => parts[u.id].vars), ...used.map(u => u.options.variables), configVars);
  vars.$components = used.reduce((all, u) => merge(all, parts[u.id].components), {});
  const meshes = new Set(used.flatMap(u => parts[u.id].meshes).filter(name => !PEOPLE.test(name)));
  const place = [];
  let bounds = null;
  for (const { id, options } of used) {
    const part = parts[id];
    for (const row of part.place || part.meshes.map(mesh => ({ mesh }))) {
      if (!PEOPLE.test(row.mesh)) place.push(placement(row, options, vars));
    }
    if (!part.bounds) continue;
    const corners = [part.bounds.slice(0, 3), part.bounds.slice(3)].map(c =>
      nodeTransform(options, vars, c[0])?.move(c) ?? c);
    bounds ??= [...corners[0], ...corners[0]];
    for (const c of corners) {
      for (let i = 0; i < 3; i++) {
        bounds[i] = Math.min(bounds[i], c[i]);
        bounds[i + 3] = Math.max(bounds[i + 3], c[i]);
      }
    }
  }
  return { top, meshes, place, bounds };
}
