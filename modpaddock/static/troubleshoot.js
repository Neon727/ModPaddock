// Troubleshooting view: answer "still broken?" until one mod is left.
(function () {
  const root = () => document.getElementById("troubleBody");
  const name = filename => esc(state.installed.find(m => m.filename === filename)?.title || filename);
  const button = (action, label, style = "") => `<button class="btn ${style}" type="button" data-trouble="${action}">${label}</button>`;
  const actions = (...buttons) => `<div class="toolbar">${buttons.join("")}</div>`;
  let session = null;
  let busy = false;

  function render(error) {
    const problem = error ? `<p class="pill warn" style="white-space:normal">${esc(error)}. Close BeamNG, then try again.</p>` : "";
    if (!session) {
      root().innerHTML = `${problem}
        <p>Find the mod that is breaking your game. ModPaddock turns mods off in halves while you test, then puts your setup back.</p>
        <p class="muted">Close BeamNG before each step. This works best when a single mod is at fault.</p>
        ${actions(button("start", "Start troubleshooting", "primary"))}`;
    } else if (!session.applied) {
      root().innerHTML = `${problem}<p>This step did not finish moving your mods.</p>
        ${actions(button("apply", "Try again", "primary"), button("cancel", "Cancel and restore"))}`;
    } else if (session.stage === "done") {
      root().innerHTML = session.culprit
        ? `${problem}<p>The likely cause is <b>${name(session.culprit)}</b>.</p>
           ${actions(button("disable", "Restore, leaving it off", "primary"), button("cancel", "Restore everything"))}`
        : `${problem}<p>The game still broke with all your tested mods off, so one of them is unlikely to be the cause.</p>
           ${actions(button("cancel", "Restore everything", "primary"))}`;
    } else {
      const baseline = session.stage === "baseline";
      root().innerHTML = `${problem}
        <h3>Step ${session.round}</h3>
        <p>${baseline ? "All your mods are off." : `Testing ${session.testing.length} of ${session.suspects.length} suspects.`}
           Start BeamNG, check for the problem, close the game, then answer.</p>
        ${baseline ? "" : `<p class="muted">On now: ${session.testing.map(name).join(", ")}</p>`}
        ${actions(button("broken", "Still broken", "danger"), button("works", "Works now", "primary"), button("cancel", "Cancel and restore"))}`;
    }
  }

  async function load() {
    try {
      session = (await api("/api/troubleshoot")).session;
      render();
    } catch (e) {
      root().innerHTML = `<div class="empty">Failed to load: ${esc(e.message)}</div>`;
    }
  }

  async function act(action) {
    const calls = {
      start: ["start"],
      apply: ["apply"],
      broken: ["answer", { broken: true, round: session?.round }],
      works: ["answer", { broken: false, round: session?.round }],
      disable: ["finish", { disable_culprit: true }],
      cancel: ["finish", { disable_culprit: false }],
    };
    const [path, body = {}] = calls[action];
    let error = null;
    busy = true;
    root().querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      await api(`/api/troubleshoot/${path}`, { method: "POST", body });
    } catch (e) {
      error = e.message;
    }
    // Reload either way: a failed step is saved and can be retried.
    await loadInstalled();
    await load();
    if (error) render(error);
    busy = false;
  }

  document.addEventListener("click", e => {
    const action = e.target.closest("#troubleBody [data-trouble]")?.dataset.trouble;
    if (action && !busy) act(action);
  });

  window.MP_TROUBLE = { load };
})();
