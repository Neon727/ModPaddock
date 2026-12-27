// First-run setup wizard. Loaded after the main app script (needs window.MP_TOKEN).
(function () {
  const TOKEN = window.MP_TOKEN;

  async function api(path, opts = {}) {
    const method = opts.method || "GET";
    const headers = { Accept: "application/json", ...(opts.headers || {}) };
    let body = opts.body;
    if (body && typeof body !== "string") {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    if (method !== "GET") headers["X-MP-Token"] = TOKEN;
    const res = await fetch(path, { method, headers, body });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch {}
    if (!res.ok) {
      const detail = (data && (data.detail || data.error)) || text || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  }

  let overlay = null;
  let resolver = null;
  let state = {
    candidates: [],
    picked: null,   // resolved info from /api/setup/resolve
    apiKey: "",
    force: false,
  };

  function ensureOverlay() {
    if (overlay) return overlay;
    overlay = document.createElement("div");
    overlay.id = "welcomeOverlay";
    overlay.className = "welcome-overlay";
    overlay.innerHTML = `
      <div class="welcome-modal">
        <div class="welcome-progress">
          <span data-step="1">Welcome</span>
          <span data-step="2">Find BeamNG</span>
          <span data-step="3">API Key</span>
          <span data-step="4">Done</span>
        </div>
        <div class="welcome-body" id="welcomeBody"></div>
      </div>
    `;
    document.body.appendChild(overlay);
    return overlay;
  }

  function setStep(n) {
    overlay.querySelectorAll(".welcome-progress span").forEach(s => {
      const num = parseInt(s.dataset.step, 10);
      s.classList.toggle("active", num === n);
      s.classList.toggle("done", num < n);
    });
  }

  function close(completed) {
    if (overlay) overlay.remove();
    overlay = null;
    if (resolver) { resolver(completed); resolver = null; }
  }

  // --- Step 1: welcome ---
  function renderWelcome(status) {
    setStep(1);
    const body = overlay.querySelector("#welcomeBody");
    const repairMode = status && status.needs_repair;
    const current = status && status.game_dir;
    body.innerHTML = `
      <h2>${repairMode ? "BeamNG folder missing" : "Welcome to ModPaddock"}</h2>
      <p>${repairMode
        ? `Your previously configured BeamNG folder is no longer available${current ? ` (<code>${esc(current)}</code>)` : ""}. Let's find it again.`
        : "Let's find your BeamNG.drive installation. This takes about a minute."}</p>
      <p class="muted">We'll search common locations (Steam, user data) and drives for any folder named <code>BeamNG.drive</code>. You can also enter a path manually.</p>
      <div class="welcome-actions">
        <button class="btn ghost" id="setupSkipBtn">Skip for now</button>
        <button class="btn primary" id="setupStartBtn">${repairMode ? "Find BeamNG" : "Get Started"}</button>
      </div>
    `;
    body.querySelector("#setupStartBtn").addEventListener("click", () => renderDetect());
    body.querySelector("#setupSkipBtn").addEventListener("click", async () => {
      try {
        await api("/api/setup/complete", { method: "POST", body: { skip: true } });
        close(false);
      } catch (e) {
        alert("Failed to skip: " + e.message);
      }
    });
  }

  // --- Step 2: detect + pick ---
  function renderDetect() {
    setStep(2);
    const body = overlay.querySelector("#welcomeBody");
    body.innerHTML = `
      <h2>Finding BeamNG.drive...</h2>
      <p class="muted" id="detectStatus">Looking in common locations...</p>
      <div class="jobbar-track" style="margin:14px 0">
        <div class="jobbar-fill" id="detectFill" style="width:0%"></div>
      </div>
      <div class="welcome-actions">
        <button class="btn ghost" id="detectCancelBtn">Cancel</button>
      </div>
    `;
    body.querySelector("#detectCancelBtn").addEventListener("click", () => renderWelcome({}));
    pollDetect();
  }

  async function pollDetect() {
    const status = document.getElementById("detectStatus");
    const fill = document.getElementById("detectFill");
    try {
      const { job_id } = await api("/api/setup/detect", { method: "POST" });
      for (;;) {
        await new Promise(r => setTimeout(r, 400));
        if (!overlay) return;
        const job = await api(`/api/jobs/${job_id}`);
        if (status) status.textContent = job.message || "Searching...";
        if (fill) fill.style.width = Math.max(0, Math.min(100, job.progress || 0)) + "%";
        if (job.status === "done") {
          state.candidates = job.result || [];
          renderCandidates();
          return;
        }
        if (job.status === "error") {
          if (status) status.textContent = "Error: " + job.error;
          return;
        }
      }
    } catch (e) {
      if (status) status.textContent = "Error: " + e.message;
    }
  }

  function renderCandidates() {
    setStep(2);
    const body = overlay.querySelector("#welcomeBody");
    const cands = state.candidates || [];
    const listHtml = cands.length
      ? cands.map((c, i) => `
          <div class="candidate" data-idx="${i}">
            <div class="candidate-path">${esc(c.path)}</div>
            <div class="candidate-badges">
              ${c.has_mods ? '<span class="pill on">mods folder</span>' : ''}
              ${c.has_content ? '<span class="pill installed">game content</span>' : ''}
              ${c.source ? `<span class="pill">${esc(c.source)}</span>` : ''}
            </div>
          </div>
        `).join("")
      : `<p class="muted">No BeamNG.drive folders found automatically. Enter the path manually below.</p>`;

    body.innerHTML = `
      <h2>Choose your BeamNG.drive folder</h2>
      <p class="muted">${cands.length} candidate(s) found.</p>
      <div class="candidate-list">${listHtml}</div>
      <div class="field" style="margin-top:14px">
        <label for="manualPath">Or enter the path manually</label>
        <input id="manualPath" placeholder="C:\\Users\\you\\AppData\\Local\\BeamNG.drive\\current">
      </div>
      <div class="welcome-actions">
        <button class="btn" id="setupRedetectBtn">Search again</button>
        <button class="btn primary" id="setupPickBtn">Continue</button>
      </div>
    `;

    body.querySelectorAll(".candidate").forEach(el => {
      el.addEventListener("click", () => {
        body.querySelectorAll(".candidate").forEach(x => x.classList.remove("selected"));
        el.classList.add("selected");
        body.querySelector("#manualPath").value = el.querySelector(".candidate-path").textContent;
      });
    });
    body.querySelector("#setupRedetectBtn").addEventListener("click", renderDetect);
    body.querySelector("#setupPickBtn").addEventListener("click", async () => {
      const p = body.querySelector("#manualPath").value.trim();
      if (!p) return;
      try {
        const info = await api("/api/setup/resolve", { method: "POST", body: { path: p } });
        if (!info.valid) {
          alert(info.error || "Invalid path");
          return;
        }
        state.picked = info;
        renderApiKey();
      } catch (e) {
        alert("Failed to inspect path: " + e.message);
      }
    });
  }

  // --- Step 3: optional API key ---
  function renderApiKey() {
    setStep(3);
    const body = overlay.querySelector("#welcomeBody");
    const p = state.picked || {};
    body.innerHTML = `
      <h2>Almost done</h2>
      <p class="muted">Paths selected:</p>
      <div class="candidate">
        <div class="candidate-path"><b>game_dir:</b> ${esc(p.game_dir || "—")}</div>
        <div class="candidate-path"><b>install_dir:</b> ${esc(p.install_dir || "—")}</div>
        ${p.warning ? `<div class="candidate-badges"><span class="pill warn">${esc(p.warning)}</span></div>` : ""}
      </div>
      <div class="field" style="margin-top:16px">
        <label for="setupApiKey">
          BeamNG API key (optional — free at
          <a href="https://beamng-api.neondoesstuff.com/keys" target="_blank" rel="noopener">/keys</a>)
        </label>
        <input id="setupApiKey" placeholder="X-API-Key value (leave blank for anonymous)">
      </div>
      <div class="welcome-actions">
        <button class="btn ghost" id="setupBackBtn">Back</button>
        <button class="btn primary" id="setupFinishBtn">Finish setup</button>
      </div>
    `;
    body.querySelector("#setupBackBtn").addEventListener("click", renderCandidates);
    body.querySelector("#setupFinishBtn").addEventListener("click", async () => {
      const key = body.querySelector("#setupApiKey").value.trim();
      try {
        await api("/api/setup/complete", {
          method: "POST",
          body: {
            install_dir: p.install_dir || null,
            game_dir: p.game_dir || null,
            mods_dir: p.mods_dir || null,
            disabled_dir: p.disabled_dir || null,
            api_key: key || null,
            skip: false,
          },
        });
        renderDone();
      } catch (e) {
        alert("Failed to save: " + e.message);
      }
    });
  }

  // --- Step 4: done ---
  function renderDone() {
    setStep(4);
    const body = overlay.querySelector("#welcomeBody");
    body.innerHTML = `
      <h2>You're all set!</h2>
      <p>ModPaddock is ready. You can change these paths or add an API key later in <b>Settings</b>.</p>
      <p>Want a quick walkthrough of what each tab does?</p>
      <div class="welcome-actions">
        <button class="btn ghost" id="setupDoneBtn">Skip walkthrough</button>
        <button class="btn primary" id="setupTourBtn">Continue walkthrough</button>
      </div>
    `;
    body.querySelector("#setupDoneBtn").addEventListener("click", () => close(true));
    body.querySelector("#setupTourBtn").addEventListener("click", () => {
      close(true);
      window.MP_TOUR?.start();
    });
  }

  // --- Public API ---
  function showWizard(status, force) {
    return new Promise(resolve => {
      resolver = resolve;
      state = { candidates: [], picked: null, apiKey: "", force: !!force };
      ensureOverlay();
      renderWelcome(status || {});
    });
  }

  async function runIfNeeded() {
    let status;
    try {
      status = await api("/api/setup/status");
    } catch (e) {
      console.error("setup/status failed:", e);
      return;
    }
    if (!status.onboarded || status.needs_repair) {
      await showWizard(status, false);
    }
  }

  window.MP_SETUP = {
    runIfNeeded,
    show: async (opts = {}) => {
      let status = null;
      try { status = await api("/api/setup/status"); } catch {}
      return showWizard(status, !!opts.force);
    },
  };
})();