// Walk the jbeam slot tree. `picks` maps a slot type to the chosen part id ("" = empty).
export function buildTree(parts, picks) {
  const optionsFor = allow => Object.keys(parts)
    .filter(id => parts[id].types.some(t => allow.includes(t)))
    .sort((a, b) => parts[a].name.localeCompare(parts[b].name));
  const used = new Set();

  function node(slot, seen) {
    const options = optionsFor(slot.allow);
    let id = picks[slot.type] ?? slot.default;
    if (id && !parts[id]) id = picks[slot.type] === undefined ? "" : id;
    const part = parts[id] && !seen.has(id) ? parts[id] : null;
    if (part) used.add(id);
    const next = part ? new Set(seen).add(id) : seen;
    return {
      type: slot.type,
      label: slot.label,
      options,
      selected: part ? id : "",
      // The default lives in the game files, so it cannot be drawn.
      external: !part && slot.default && !parts[slot.default] ? slot.default : "",
      children: part ? sorted(part.slots, next) : [],
    };
  }
  const sorted = (slots, seen) => slots.map(s => node(s, seen)).sort((a, b) => a.label.localeCompare(b.label));

  // A full vehicle starts at "main". Add-on mods start at slots no part here provides.
  let roots = Object.keys(parts).filter(id => parts[id].types.includes("main"));
  let top;
  if (roots.length) {
    top = sorted([{ type: "main", allow: ["main"], default: roots[0], label: "Vehicle" }], new Set());
  } else {
    const provided = new Set(Object.values(parts).flatMap(p => p.slots.flatMap(s => s.allow)));
    const orphans = [...new Set(Object.values(parts).flatMap(p => p.types))].filter(t => !provided.has(t));
    top = sorted(orphans.map(t => ({ type: t, allow: [t], default: optionsFor([t])[0], label: t })), new Set());
  }

  const meshes = new Set([...used].flatMap(id => parts[id].meshes));
  return { top, meshes };
}
