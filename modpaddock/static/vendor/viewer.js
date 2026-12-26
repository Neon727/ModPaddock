// 3D preview for mods and base game vehicles, with textures, paint, glass, chrome, lights.
import * as THREE from "./three.module.js";
import { ColladaLoader } from "./ColladaLoader.js";
import { OrbitControls } from "./OrbitControls.js";
import { DDSLoader } from "./DDSLoader.js";
import { TGALoader } from "./TGALoader.js";
import { RoomEnvironment } from "./RoomEnvironment.js";
import { buildTree } from "./parts.js";

const BLANK = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==";
const TEXTURE_EXTS = [".dds", ".png", ".jpg", ".jpeg", ".tga", ".bmp", ".webp"];
const ROOT_PREFIXES = ["vehicles/", "common/", "art/", "levels/", "content/"];

// Let TextureLoader transparently decode DDS and TGA (ColladaLoader uses TextureLoader for every image).
(function patchTextureLoader() {
  const orig = THREE.TextureLoader.prototype.load;
  THREE.TextureLoader.prototype.load = function (url, onLoad, onProgress, onError) {
    const clean = String(url).split("?")[0].toLowerCase();
    if (clean.endsWith(".dds")) return new DDSLoader(this.manager).load(url, onLoad, onProgress, onError);
    if (clean.endsWith(".tga")) return new TGALoader(this.manager).load(url, onLoad, onProgress, onError);
    return orig.call(this, url, onLoad, onProgress, onError);
  };
})();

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

function normalizeEntry(p) {
  const parts = String(p).replace(/\\/g, "/").split("/");
  const out = [];
  for (const part of parts) {
    if (!part || part === ".") continue;
    if (part === "..") out.pop();
    else out.push(part);
  }
  return out.join("/");
}

// Slot tree with a part picker per slot, plus any meshes no part refers to.
function showParts(root, meshes, { parts, chosen }) {
  const picks = { ...chosen };
  const collapsed = new Set();
  const extra = new Set();
  const referenced = new Set(Object.values(parts).flatMap(p => p.meshes));
  const named = meshes.map((mesh, i) => ({ mesh, name: meshName(mesh, i) }));
  const hasTree = Object.keys(parts).length > 0;
  if (!hasTree) named.forEach(m => extra.add(m.mesh));

  function render() {
    const tree = buildTree(parts, picks);
    named.forEach(({ mesh, name }) => {
      mesh.visible = tree.meshes.has(name) || extra.has(mesh);
    });
    const scroll = root.scrollTop;
    root.replaceChildren(...tree.top.map(slotElement));
    const others = named.filter(m => !referenced.has(m.name));
    if (others.length) {
      const box = group("other", hasTree ? `Other meshes (${others.length})` : "Meshes");
      box.open = !hasTree || box.open;
      others.forEach(({ mesh, name }) => box.append(checkbox(name, extra.has(mesh), on => {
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

function showGameMeshes(root, meshes) {
  root.replaceChildren();
  const box = document.createElement("details");
  box.open = true;
  box.style.marginLeft = "8px";
  const summary = document.createElement("summary");
  summary.textContent = `Meshes (${meshes.length})`;
  box.append(summary);
  meshes.forEach((mesh, i) => {
    const name = meshName(mesh, i);
    mesh.visible = true;
    box.append(checkbox(name, true, on => { mesh.visible = on; }));
  });
  root.append(box);
}

function parseColor(val, fallback = "#ffffff") {
  if (Array.isArray(val) && val.length >= 3) {
    const [r, g, b] = val.map(Number);
    if ([r, g, b].every(Number.isFinite)) {
      const c = new THREE.Color();
      if (r > 1 || g > 1 || b > 1) c.setRGB(r / 255, g / 255, b / 255);
      else c.setRGB(r, g, b);
      return c;
    }
  }
  if (typeof val === "string" && val.trim()) {
    try { return new THREE.Color(val.trim()); } catch {}
  }
  return new THREE.Color(fallback);
}

function findMaterialDef(materialsJson, name) {
  if (!materialsJson || !name) return null;
  if (materialsJson[name]) return materialsJson[name];
  const lower = name.toLowerCase();
  const norm = lower.replace(/[^a-z0-9]/g, "");
  for (const [k, v] of Object.entries(materialsJson)) {
    if (!v || typeof v !== "object") continue;
    if (k.toLowerCase() === lower) return v;
    if (v.name && String(v.name).toLowerCase() === lower) return v;
    if (k.toLowerCase().replace(/[^a-z0-9]/g, "") === norm) return v;
  }
  return null;
}

function guessMapTo(name) {
  const n = (name || "").toLowerCase();
  if (/paint|body|bdy|exterior|ext_/.test(n)) return "paint";
  if (/glass|window|windscreen|windshield/.test(n)) return "glass";
  if (/chrome|mirror/.test(n)) return "chrome";
  if (/light|lamp|head|tail|brake|signal|emiss|glow/.test(n)) return "light";
  return "";
}

function applyMaterials(root, materialsJson) {
  const removed = new Set();

  root.traverse((obj) => {
    if (!obj.isMesh) return;
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];

    const newMats = mats.map((m) => {
      const name = m.name || "";
      const def = findMaterialDef(materialsJson, name);
      const mapTo = (def?.mapTo || "").toLowerCase() || guessMapTo(name);
      let next = m;

      if (mapTo === "paint") {
        const paint = new THREE.MeshPhysicalMaterial({
          color: parseColor(def?.color ?? def?.baseColor ?? def?.paintColor, "#F0C040"),
          metalness: Number.isFinite(Number(def?.metalness)) ? Number(def.metalness) : 0.55,
          roughness: Number.isFinite(Number(def?.roughness)) ? Number(def.roughness) : 0.2,
          clearcoat: Number.isFinite(Number(def?.clearcoat)) ? Number(def.clearcoat) : 1.0,
          clearcoatRoughness: 0.06,
          envMapIntensity: 1.4,
          side: m.side,
        });
        paint.name = name;
        next = paint;
      } else if (mapTo === "glass") {
        const opacity = Number.isFinite(Number(def?.opacity)) ? Number(def.opacity) : 0.38;
        const glass = new THREE.MeshPhysicalMaterial({
          color: parseColor(def?.color ?? def?.baseColor, "#aac4dd"),
          map: m.map || null,
          transparent: true,
          opacity: Math.max(0.15, Math.min(0.9, opacity)),
          roughness: 0.05,
          metalness: 0.0,
          transmission: 0.75,
          thickness: 0.2,
          ior: 1.5,
          envMapIntensity: 1.4,
          side: THREE.DoubleSide,
          depthWrite: false,
        });
        glass.name = name;
        next = glass;
      } else if (mapTo === "chrome") {
        const chrome = new THREE.MeshStandardMaterial({
          color: 0xffffff,
          metalness: 1.0,
          roughness: 0.05,
          envMapIntensity: 1.6,
          side: m.side,
        });
        chrome.name = name;
        next = chrome;
      } else if (mapTo === "light" || mapTo === "emissive" || mapTo === "glow") {
        const lightColor = parseColor(def?.color ?? def?.baseColor, "#ffffff");
        const intensity = Number.isFinite(Number(def?.emissiveIntensity))
          ? Number(def.emissiveIntensity)
          : 1.8;
        const lamp = new THREE.MeshStandardMaterial({
          color: lightColor.clone().multiplyScalar(0.2),
          emissive: lightColor,
          emissiveIntensity: intensity,
          emissiveMap: m.map || null,
          map: m.map || null,
          roughness: 0.35,
          metalness: 0.0,
          side: m.side,
        });
        lamp.name = name;
        next = lamp;
      } else if (m.isMeshStandardMaterial) {
        m.envMapIntensity = 0.8;
        next = m;
      } else if (m.isMeshPhongMaterial || m.isMeshLambertMaterial) {
        const std = new THREE.MeshStandardMaterial({
          color: m.color ? m.color.clone() : new THREE.Color(0xcccccc),
          map: m.map || null,
          normalMap: m.normalMap || null,
          roughness: m.shininess ? Math.max(0.1, 1 - m.shininess / 100) : 0.6,
          metalness: 0.0,
          envMapIntensity: 0.8,
          side: m.side,
          transparent: !!m.transparent,
          opacity: m.opacity ?? 1,
        });
        std.name = name;
        next = std;
      }

      if (next !== m) removed.add(m);
      return next;
    });

    obj.material = Array.isArray(obj.material) ? newMats : newMats[0];
  });

  return removed;
}

window.openModelViewer = async function (filenameOrOpts, titleArg) {
  const opts = typeof filenameOrOpts === "string"
    ? { mode: "mod", filename: filenameOrOpts, title: titleArg }
    : filenameOrOpts;

  const modal = document.getElementById("modal");
  showModal(`
    <h2 style="margin:0 0 4px;color:var(--accent)">${esc(opts.title || "3D Preview")}</h2>
    <p class="muted" id="mvStatus">Loading model...</p>
    <div id="mvStage" style="height:50vh;touch-action:none;position:relative;background:#0f1115;border-radius:10px"></div>
    <div id="mvParts" style="max-height:35vh;overflow:auto;font-size:.82rem;margin-top:8px"></div>
    <div class="toolbar" style="margin-bottom:0"><button class="btn" type="button" onclick="closeModal()">Close</button></div>
  `);

  const stage = document.getElementById("mvStage");
  const status = document.getElementById("mvStatus");
  const open = () => stage.isConnected && modal.classList.contains("open");

  let models = [];
  let daeUrlFor;
  let textureUrlFor;
  let materialsPromise;
  let textureIndex = null;

  try {
    if (opts.mode === "mod") {
      const { models: list } = await api("/api/models?" + new URLSearchParams({ filename: opts.filename }));
      if (!list.length) throw new Error("This mod has no .dae model to preview.");
      models = list;
      daeUrlFor = (entry) => "/api/model?" + new URLSearchParams({ filename: opts.filename, entry });
      textureUrlFor = (entry) => "/api/texture?" + new URLSearchParams({ filename: opts.filename, entry });
      materialsPromise = api("/api/materials?" + new URLSearchParams({ filename: opts.filename }))
        .then(d => d.materials || {}).catch(() => ({}));
      const texData = await api("/api/textures?" + new URLSearchParams({ filename: opts.filename }))
        .catch(() => null);
      if (texData && Array.isArray(texData.textures)) {
        textureIndex = { exact: new Map(), byBase: new Map() };
        for (const e of texData.textures) {
          const low = e.toLowerCase();
          textureIndex.exact.set(low, e);
          const base = low.split("/").pop();
          if (!textureIndex.byBase.has(base)) textureIndex.byBase.set(base, e);
        }
      }
    } else {
      const { models: list } = await api("/api/game/models?" + new URLSearchParams({ vehicle: opts.vehicleId }));
      if (!list.length) throw new Error("No .dae files found for this base game vehicle.");
      models = list;
      daeUrlFor = (entry) => "/api/game/file?" + new URLSearchParams({ path: entry });
      textureUrlFor = (entry) => "/api/game/file?" + new URLSearchParams({ path: entry });
      materialsPromise = api("/api/game/materials?" + new URLSearchParams({ vehicle: opts.vehicleId }))
        .then(d => d.materials || {}).catch(() => ({}));
    }
  } catch (e) {
    if (open()) status.textContent = e.message;
    return;
  }

  let currentDaeDir = "";
  const manager = new THREE.LoadingManager();
  manager.setURLModifier((url) => {
    if (!url || url.startsWith("data:") || url.includes("/api/")) return url;

    let clean = String(url).split("?")[0].replace(/\\/g, "/").replace(/^\/+/, "");
    if (clean.toLowerCase().startsWith("content/")) clean = clean.slice(8);

    const dot = clean.lastIndexOf(".");
    if (dot < 0) return BLANK;
    const ext = clean.slice(dot).toLowerCase();
    if (!TEXTURE_EXTS.includes(ext)) return BLANK;

    let entry = clean;
    const lowEntry = entry.toLowerCase();
    if (currentDaeDir && !ROOT_PREFIXES.some(p => lowEntry.startsWith(p))) {
      entry = currentDaeDir + entry;
    }
    const norm = normalizeEntry(entry);

    if (opts.mode === "mod") {
      if (textureIndex) {
        const actual = textureIndex.exact.get(norm.toLowerCase())
          || textureIndex.byBase.get(norm.split("/").pop().toLowerCase());
        if (actual) return textureUrlFor(actual);
      }
      // /api/texture checks the mod zip first, then falls back to base game content
      return textureUrlFor(norm);
    }
    return textureUrlFor(norm);
  });

  const loader = new ColladaLoader(manager);
  const car = new THREE.Group();
  const meshes = [];
  let failed = 0;

  for (const entry of models) {
    const dir = entry.includes("/") ? entry.slice(0, entry.lastIndexOf("/") + 1) : "";
    try {
      const res = await fetch(daeUrlFor(entry));
      if (!res.ok) throw new Error(res.statusText);
      const text = await res.text();
      currentDaeDir = dir;
      const { scene } = loader.parse(text, "");
      currentDaeDir = "";
      const unwanted = [];
      scene.traverse(o => {
        if (o.isLight || o.isCamera) unwanted.push(o);
        if (o.isMesh) meshes.push(o);
      });
      unwanted.forEach(o => o.removeFromParent());
      car.add(scene);
    } catch {
      currentDaeDir = "";
      failed++;
    }
    if (!open()) return;
  }

  if (!meshes.length) {
    if (open()) status.textContent = "Could not read any meshes from this mod.";
    return;
  }

  const materialsJson = await materialsPromise;
  if (!open()) return;
  const removedMats = applyMaterials(car, materialsJson);

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(stage.clientWidth || 800, stage.clientHeight || 400);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;
  stage.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0f1115);

  let pmrem = null;
  let envTex = null;
  try {
    pmrem = new THREE.PMREMGenerator(renderer);
    envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = envTex;
  } catch {
    // Fallback to plain lights if IBL is unavailable.
  }

  scene.add(car);
  scene.add(new THREE.HemisphereLight(0xbfd4ff, 0x2a2a2a, 0.5));
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(5, 10, 8);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xa8c8ff, 0.8);
  fill.position.set(-8, 4, 4);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0xffe0b0, 1.0);
  rim.position.set(0, 5, -10);
  scene.add(rim);

  const box = new THREE.Box3().setFromObject(car);
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3()).length() || 1;
  const camera = new THREE.PerspectiveCamera(
    40,
    (stage.clientWidth || 800) / (stage.clientHeight || 400),
    size / 100,
    size * 10
  );
  camera.position.copy(center).add(new THREE.Vector3(0.8, 0.45, 0.9).multiplyScalar(size));

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(center);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.minDistance = size * 0.15;
  controls.maxDistance = size * 8;
  controls.update();

  status.textContent = "Drag to rotate, scroll to zoom." +
    (failed ? ` ${failed} model file(s) could not be read.` : "");

  if (opts.mode === "mod") {
    const data = await api("/api/parts?" + new URLSearchParams({ filename: opts.filename }))
      .catch(() => ({ parts: {}, chosen: {} }));
    if (!open()) return;
    showParts(document.getElementById("mvParts"), meshes, data);
  } else {
    showGameMeshes(document.getElementById("mvParts"), meshes);
  }

  let ro = null;
  if (typeof ResizeObserver !== "undefined") {
    ro = new ResizeObserver(() => {
      if (!open()) return;
      const w = stage.clientWidth;
      const h = stage.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    });
    ro.observe(stage);
  }

  renderer.setAnimationLoop(() => {
    if (open()) {
      controls.update();
      return renderer.render(scene, camera);
    }
    renderer.setAnimationLoop(null);
    ro?.disconnect();
    controls.dispose();
    car.traverse(o => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) {
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        for (const m of mats) {
          for (const k of ["map", "normalMap", "emissiveMap", "specularMap", "alphaMap", "envMap"]) {
            if (m[k] && typeof m[k].dispose === "function") m[k].dispose();
          }
          if (typeof m.dispose === "function") m.dispose();
        }
      }
    });
    removedMats.forEach(m => {
      if (typeof m.dispose === "function") m.dispose();
    });
    envTex?.dispose?.();
    pmrem?.dispose?.();
    renderer.dispose();
    renderer.forceContextLoss();
  });
};