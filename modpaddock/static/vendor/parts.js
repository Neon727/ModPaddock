// Walk the jbeam slot tree. `picks` maps a slot type to the chosen part id ("" = empty).
// Seat occupants are posed by the game's physics, so they would clip through the car.
const PEOPLE = /occupant|dummy|passenger_model|driver_model/i;
const isPerson = slot => PEOPLE.test(`${slot.type} ${slot.label}`);

export function buildTree(parts, picks) {
  const optionsFor = allow => Object.keys(parts)
    .filter(id => parts[id].types.some(t => allow.includes(t)))
    .sort((a, b) => parts[a].name.localeCompare(parts[b].name));
  const used = new Map();

  function node(slot, seen, offset) {
    const options = optionsFor(slot.allow);
    let id = picks[slot.type] ?? slot.default;
    if (id && !parts[id]) id = picks[slot.type] === undefined ? "" : id;
    const part = parts[id] && !seen.has(id) ? parts[id] : null;
    // An inner slot's offset replaces the inherited one, it does not stack.
    const total = slot.offset ?? offset;
    if (part) used.set(id, total);
    const next = part ? new Set(seen).add(id) : seen;
    return {
      type: slot.type,
      label: slot.label,
      options,
      selected: part ? id : "",
      // The default lives in the game files, so it cannot be drawn.
      external: !part && slot.default && !parts[slot.default] ? slot.default : "",
      children: part ? sorted(part.slots, next, total) : [],
    };
  }
  const sorted = (slots, seen, offset = [0, 0, 0]) => slots.filter(s => !isPerson(s)).map(s => node(s, seen, offset)).sort((a, b) => a.label.localeCompare(b.label));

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
    top = sorted(orphans.map(t => ({ type: t, allow: [t], default: optionsFor([t]).find(id => parts[id].mod) ?? optionsFor([t])[0], label: t })), new Set());
  }

  const meshes = new Set([...used.keys()].flatMap(id => parts[id].meshes).filter(name => !PEOPLE.test(name)));
  const place = [...used].flatMap(([id, [x, y, z]]) =>
    (parts[id].place || parts[id].meshes.map(mesh => ({ mesh }))).filter(p => !PEOPLE.test(p.mesh)).map(p =>
      // The sideways offset is mirrored for parts on the other side.
      p.pos ? { ...p, pos: [p.pos[0] + Math.sign(p.pos[0]) * x, p.pos[1] + y, p.pos[2] + z] } : p));
  return { top, meshes, place };
}
