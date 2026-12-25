// 3D body preview for local vehicle mods. Plain shading: no textures or paint.
import * as THREE from "./three.module.js";
import { ColladaLoader } from "./ColladaLoader.js";
import { OrbitControls } from "./OrbitControls.js";
import { buildTree } from "./parts.js";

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
    const { models } = await api("/api/models?" + new URLSearchParams({ filename }));
    if (!models.length) throw new Error("This mod has no .dae model to preview.");

    // Textures are not shown, so stop the loader requesting them.
    const manager = new THREE.LoadingManager();
    manager.setURLModifier(() => BLANK);
    const loader = new ColladaLoader(manager);
    const material = new THREE.MeshStandardMaterial({ color: 0xb8bcc4, metalness: 0.3, roughness: 0.55, side: THREE.DoubleSide });
    const car = new THREE.Group();
    const meshes = [];
    let failed = 0;

    for (const entry of models) {
      try {
        const res = await fetch("/api/model?" + new URLSearchParams({ filename, entry }));
        if (!res.ok) throw new Error(res.statusText);
        const { scene } = loader.parse(await res.text(), "");
        const unwanted = [];
        scene.traverse(o => {
          if (o.isLight || o.isCamera) unwanted.push(o);
          if (o.isMesh) {
            o.material = material;
            meshes.push(o);
          }
        });
        unwanted.forEach(o => o.removeFromParent());
        car.add(scene);
      } catch {
        failed++;
      }
      if (!open()) return;
    }
    if (!meshes.length) throw new Error("Could not read any meshes from this mod.");

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(stage.clientWidth, stage.clientHeight);
    stage.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.add(car, new THREE.HemisphereLight(0xffffff, 0x404048, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.5);
    sun.position.set(4, 8, 6);
    scene.add(sun);

    const box = new THREE.Box3().setFromObject(car);
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3()).length() || 1;
    const camera = new THREE.PerspectiveCamera(40, stage.clientWidth / stage.clientHeight, size / 100, size * 10);
    camera.position.copy(center).add(new THREE.Vector3(0.8, 0.45, 0.9).multiplyScalar(size));
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(center);
    controls.update();

    status.textContent = "Drag to rotate, scroll to zoom." +
      (failed ? ` ${failed} model file(s) could not be read.` : "");
    const data = await api("/api/parts?" + new URLSearchParams({ filename })).catch(() => ({ parts: {}, chosen: {} }));
    if (!open()) return;
    showParts(document.getElementById("mvParts"), meshes, data);

    renderer.setAnimationLoop(() => {
      if (open()) return renderer.render(scene, camera);
      // Modal closed or replaced: free the GPU resources.
      renderer.setAnimationLoop(null);
      controls.dispose();
      meshes.forEach(m => m.geometry.dispose());
      material.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    });
  } catch (e) {
    if (open()) status.textContent = e.message;
  }
};
