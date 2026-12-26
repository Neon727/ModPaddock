// 3D preview for local vehicle mods, using the textures and paints shipped in the mod.
import * as THREE from "./three.module.js";
import { ColladaLoader } from "./ColladaLoader.js";
import { OrbitControls } from "./OrbitControls.js";
import { buildTree } from "./parts.js";
import { RoomEnvironment } from "./RoomEnvironment.js";

const DEG = Math.PI / 180;
const BLANK = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==";

const meshName = (mesh, i) => mesh.name || mesh.parent?.name || `Mesh ${i + 1}`;

function checkbox(text, checked, onChange) {
  const label = document.createElement("label");
  label.className = "check-pill muted";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = checked;
  box.addEventListener("change", () => onChange(box.checked));
  label.append(box, " " + text);
  return label;
}

// jbeam coordinates are the model's own (Z up), so apply them inside the loaded scene.
function placed(mesh, { pos, rot, scale, turn }) {
  let root = mesh;
  while (root.parent && !root.userData.modelRoot) root = root.parent;
  root.updateMatrixWorld(true);
  const local = new THREE.Matrix4().copy(root.matrixWorld).invert().multiply(mesh.matrixWorld);
  const spin = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().set(
    turn[0], turn[1], turn[2], 0, turn[3], turn[4], turn[5], 0, turn[6], turn[7], turn[8], 0, 0, 0, 0, 1));
  spin.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(rot[0] * DEG, rot[1] * DEG, rot[2] * DEG, "ZXY")));
  const offset = new THREE.Matrix4().compose(new THREE.Vector3(...pos), spin, new THREE.Vector3(...scale));
  const copy = new THREE.Mesh(mesh.geometry, mesh.material);
  copy.matrixAutoUpdate = false;
  copy.matrix.multiplyMatrices(offset, local);
  root.add(copy);
  return copy;
}

// Build a three.js material for each material name used by the model.
function materialFactory(filename, info, loadTexture) {
  const cache = new Map();
  const painted = [];
  const paint = info.paints[0];

  function get(name) {
    const key = (name || "").toLowerCase().replace(/-material$/, "");
    if (cache.has(key)) return cache.get(key);
    const spec = info.materials[key];
    // Glass often uses a material from the game files, so also go by name.
    const glass = /glass|window|windshield|windscreen/.test(key);
    const m = new THREE.MeshStandardMaterial({ color: 0xb8bcc4, metalness: 0.3, roughness: 0.55, side: THREE.DoubleSide });
    if (spec) {
      m.color.setRGB(spec.color[0], spec.color[1], spec.color[2], THREE.SRGBColorSpace);
      m.metalness = spec.metalness;
      m.roughness = spec.roughness;
      if (spec.map) {
        m.map = loadTexture("/api/texture?" + new URLSearchParams({ filename, entry: spec.map }));
      }
      if (spec.cutout) m.alphaTest = 0.5;
      if (spec.paintable) {
        painted.push(m);
        if (paint) m.color.setRGB(paint.color[0], paint.color[1], paint.color[2], THREE.SRGBColorSpace);
      }
    }
    if (glass || spec?.translucent) {
      m.transparent = true;
      m.depthWrite = false;
      m.opacity = spec && spec.opacity < 1 ? Math.max(spec.opacity, 0.15) : glass ? 0.3 : 1;
      if (!spec) m.color.set(0x9fc4d8);
    }
    cache.set(key, m);
    return m;
  }

  return {
    get,
    setPaint: c => painted.forEach(m => m.color.setRGB(c[0], c[1], c[2], THREE.SRGBColorSpace)),
    hasPaint: () => painted.length > 0 && info.paints.length > 0,
    dispose: () => cache.forEach(m => { m.map?.dispose(); m.dispose(); }),
  };
}

// Slot tree with a part picker per slot, plus any meshes no part refers to.
// Meshes the preview cannot pose end up well away from the car's physics nodes.
function isStray(mesh, bounds) {
  if (!bounds) return false;
  let root = mesh;
  while (root.parent && !root.userData.modelRoot) root = root.parent;
  root.updateMatrixWorld(true);
  const centre = root.worldToLocal(new THREE.Box3().setFromObject(mesh).getCenter(new THREE.Vector3())).toArray();
  return centre.some((c, i) => c < bounds[i] - 0.6 || c > bounds[i + 3] + 0.6);
}

function showParts(root, meshes, { parts, chosen, vars }, loadMissing) {
  // Copies of meshes that a part places somewhere else, such as four wheels from one model.
  const copies = [];
  const picks = { ...chosen };
  const collapsed = new Set();
  const extra = new Set();
  const referenced = new Set(Object.values(parts).flatMap(p => p.meshes));
  let named = [];
  const requested = new Set();
  const hasTree = Object.keys(parts).length > 0;
  if (!hasTree) meshes.forEach(m => extra.add(m));
  // A few unlisted meshes in a mod are usually real parts, so show them. Many are more likely spares.
  const loose = meshes.filter((m, i) => !referenced.has(meshName(m, i)) && !m.userData?.shared && !/occupant|dummy/i.test(meshName(m, i)));
  if (loose.length <= 12) loose.forEach(m => extra.add(m));

  function render() {
    const tree = buildTree(parts, picks, vars);
    named = meshes.map((mesh, i) => ({ mesh, name: meshName(mesh, i) }));
    const loaded = new Set(named.map(m => m.name));
    const missing = [...new Set(tree.place.map(p => p.mesh))].filter(n => !loaded.has(n) && !requested.has(n));
    if (missing.length && loadMissing) {
      missing.forEach(n => requested.add(n));
      loadMissing(missing).then(added => added && render());
    }
    copies.splice(0).forEach(c => c.removeFromParent());
    named.forEach(({ mesh, name }) => {
      const places = tree.place.filter(p => p.mesh === name);
      mesh.visible = extra.has(mesh) || places.some(p => !p.pos);
      places.filter(p => p.pos).forEach(p => copies.push(placed(mesh, p)));
    });
    const strays = [];
    named.forEach(({ mesh, name }) => {
      if (mesh.visible && !extra.has(mesh) && isStray(mesh, tree.bounds)) {
        mesh.visible = false;
        strays.push({ mesh, name });
      }
    });
    for (let i = copies.length - 1; i >= 0; i--) {
      if (isStray(copies[i], tree.bounds)) copies.splice(i, 1)[0].removeFromParent();
    }
    const scroll = root.scrollTop;
    root.replaceChildren(...tree.top.map(slotElement));
    const others = named.filter(m => !referenced.has(m.name) && !m.mesh?.userData?.shared && !/occupant|dummy/i.test(m.name));
    if (others.length) {
      const box = group("other", hasTree ? `Other meshes (${others.length})` : "Meshes");
      box.open = !hasTree || box.open;
      others.forEach(({ mesh, name }) => box.append(checkbox(name, extra.has(mesh), on => {
        on ? extra.add(mesh) : extra.delete(mesh);
        mesh.visible = on;
      })));
      root.append(box);
    }
    if (strays.length) {
      const box = group("strays", `Hidden stray meshes (${strays.length})`);
      box.open = expanded.has("strays");
      strays.forEach(({ mesh, name }) => box.append(checkbox(name, false, on => {
        on ? extra.add(mesh) : extra.delete(mesh);
        mesh.visible = on;
      })));
      root.append(box);
    }
    root.scrollTop = scroll;
  }

  const expanded = new Set();
  function group(key, title) {
    const box = document.createElement("details");
    box.style.marginLeft = "12px";
    box.open = key === "other" ? expanded.has(key) : !collapsed.has(key);
    box.addEventListener("toggle", () => {
      box.open ? (expanded.add(key), collapsed.delete(key)) : (collapsed.add(key), expanded.delete(key));
    });
    const summary = document.createElement("summary");
    summary.textContent = title;
    box.append(summary);
    return box;
  }

  function slotElement(slot) {
    const select = document.createElement("select");
    select.style.margin = "2px 0 2px 8px";
    select.add(new Option(slot.external ? `Game part: ${slot.external}` : "Empty", ""));
    slot.options.forEach(id => select.add(new Option(parts[id].name, id)));
    select.value = slot.selected;
    select.disabled = !slot.options.length;
    select.addEventListener("change", () => {
      picks[slot.type] = select.value;
      render();
    });
    const row = document.createElement(slot.children.length ? "summary" : "div");
    row.append(slot.label, select);
    if (!slot.children.length) {
      row.style.marginLeft = "24px";
      return row;
    }
    const box = group(slot.type, "");
    box.firstChild.replaceWith(row);
    box.append(...slot.children.map(slotElement));
    return box;
  }

  render();
}

window.openModelViewer = async function (filename, title) {
  const modal = document.getElementById("modal");
  showModal(`
    <h2 style="margin:0 0 4px;color:var(--accent)">${esc(title)}</h2>
    <p class="muted" id="mvStatus">Loading model...</p>
    <div id="mvStage" style="height:50vh;touch-action:none"></div>
    <div id="mvParts" style="max-height:35vh;overflow:auto;font-size:.82rem"></div>
    <div class="toolbar" style="margin-bottom:0"><button class="btn" type="button" onclick="closeModal()">Close</button></div>
  `);
  const stage = document.getElementById("mvStage");
  const status = document.getElementById("mvStatus");
  const open = () => stage.isConnected && modal.classList.contains("open");

  try {
    const { models, own, game } = await api("/api/models?" + new URLSearchParams({ filename }));

    // Textures are not shown, so stop the loader requesting them.
    const manager = new THREE.LoadingManager();
    manager.setURLModifier(() => BLANK);
    const loader = new ColladaLoader(manager);
    const info = await api("/api/materials?" + new URLSearchParams({ filename })).catch(() => ({ materials: {}, paints: [] }));
    const textures = new THREE.TextureLoader();
    const materials = materialFactory(filename, info, url => {
      const texture = textures.load(url);
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
      return texture;
    });
    const car = new THREE.Group();
    let frame = () => {};
    const meshes = [];
    const failed = [];

    async function loadModel(entry) {
      try {
        const res = await fetch("/api/model?" + new URLSearchParams({ filename, entry }));
        if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail || res.statusText);
        const { scene } = loader.parse(await res.text(), "");
        const unwanted = [];
        scene.traverse(o => {
          if (o.isLight || o.isCamera || o.isLine || o.isPoints) unwanted.push(o);
          if (o.isMesh) {
            o.material = Array.isArray(o.material)
              ? o.material.map(m => materials.get(m.name))
              : materials.get(o.material.name);
            if (own && !own.includes(entry)) o.userData.shared = true;
            meshes.push(o);
          }
        });
        unwanted.forEach(o => o.removeFromParent());
        scene.userData.modelRoot = true;
        car.add(scene);
      } catch (e) {
        console.error("Could not load", entry, e);
        failed.push(`${entry.split("/").pop()} (${e.message.slice(0, 120)})`);
      }
    }
    for (const entry of models) {
      await loadModel(entry);
      if (!open()) return;
    }

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(stage.clientWidth, stage.clientHeight);
    stage.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.add(car, new THREE.HemisphereLight(0xffffff, 0x404048, 0.8));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    const pmrem = new THREE.PMREMGenerator(renderer);
    // Gives paint, chrome and glass something to reflect.
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    pmrem.dispose();
    const sun = new THREE.DirectionalLight(0xffffff, 1.5);
    sun.position.set(4, 8, 6);
    scene.add(sun);

    const data = await api("/api/parts?" + new URLSearchParams({ filename })).catch(() => ({ parts: {}, chosen: {} }));
    if (!open()) return;
    showParts(document.getElementById("mvParts"), meshes, data, async names => {
      const found = await api("/api/models/find", { method: "POST", body: { filename, meshes: names } }).catch(() => null);
      const extra = (found?.models || []).filter(e => !models.includes(e));
      for (const entry of extra) {
        if (!open()) return false;
        models.push(entry);
        await loadModel(entry);
      }
      setTimeout(() => open() && frame(), 100);
      return extra.length > 0 && open();
    });
    car.updateMatrixWorld(true);
    const camera = new THREE.PerspectiveCamera(40, stage.clientWidth / stage.clientHeight, 0.05, 2000);
    const controls = new OrbitControls(camera, renderer.domElement);
    frame = () => {
      car.updateMatrixWorld(true);
      // Frame only what is visible.
      const box = new THREE.Box3();
      car.traverseVisible(o => { if (o.isMesh) box.expandByObject(o); });
      if (box.isEmpty()) return;
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3()).length() || 1;
      camera.position.copy(center).add(new THREE.Vector3(0.8, 0.45, 0.9).multiplyScalar(size));
      controls.target.copy(center);
      controls.update();
    };
    frame();

    status.textContent = "Drag to rotate, scroll to zoom." +
      (failed.length ? ` Could not read: ${failed.join(", ")}.` : "") +
      (game === false ? " Game folder not found, so stock parts and textures are missing: set it in Settings." : "");
    if (materials.hasPaint()) {
      const select = document.createElement("select");
      info.paints.forEach((p, i) => select.add(new Option(p.name, i)));
      select.addEventListener("change", () => materials.setPaint(info.paints[select.value].color));
      status.append(" Paint: ", select);
    }

    renderer.setAnimationLoop(() => {
      if (open()) return renderer.render(scene, camera);
      // Modal closed or replaced: free the GPU resources.
      renderer.setAnimationLoop(null);
      controls.dispose();
      meshes.forEach(m => m.geometry.dispose());
      materials.dispose();
      scene.environment?.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    });
  } catch (e) {
    if (open()) status.textContent = e.message;
  }
};
