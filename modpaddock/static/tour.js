// Skippable walkthrough of the main tabs, offered at the end of the setup wizard.
(function () {
  const STEPS = [
    ["installed", "Installed", "Your mods. Enable, disable or delete them, add a local .zip, and click a vehicle mod to see it in 3D."],
    ["browse", "Browse Repo", "Search the mod repository and install straight into your game."],
    ["updates", "Updates", "Check whether mods linked to the repository have newer versions."],
    ["conflicts", "Conflicts", "Find mods that ship the same files and might override each other."],
    ["profiles", "Profiles", "Save sets of mods and switch between them."],
    ["troubleshoot", "Troubleshoot", "When the game breaks, narrow down which mod is causing it."],
    ["trash", "Trash", "Deleted mods land here, so you can restore them."],
    ["settings", "Settings", "Change folders and your API key, or run this walkthrough again."],
  ];
  // Kept here so a cached stylesheet can never leave the walkthrough unstyled.
  const style = document.createElement("style");
  style.textContent = `
.tour-shade { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 400; }
.tour-target { position: relative; z-index: 401; outline: 3px solid var(--accent); outline-offset: 2px; }
.tour-card {
  position: fixed; right: 20px; bottom: 20px; z-index: 402;
  width: min(380px, calc(100vw - 40px));
  background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
  padding: 18px 20px; box-shadow: 0 18px 44px rgba(0, 0, 0, 0.55);
}
.tour-card h3 { margin: 4px 0 6px; color: var(--accent); }
  `;
  document.head.appendChild(style);
  let card = null;
  let shade = null;
  let target = null;

  function end() {
    target?.classList.remove("tour-target");
    card?.remove();
    shade?.remove();
    card = shade = target = null;
    document.removeEventListener("keydown", onKey);
    document.querySelector('.nav-btn[data-view="installed"]')?.click();
  }

  const onKey = e => { if (e.key === "Escape") end(); };

  function show(i) {
    const [view, title, text] = STEPS[i];
    target?.classList.remove("tour-target");
    target = document.querySelector(`.nav-btn[data-view="${view}"]`);
    target?.click();
    target?.classList.add("tour-target");
    target?.scrollIntoView({ block: "nearest" });
    const last = i === STEPS.length - 1;
    card.innerHTML = `
      <div class="muted">${i + 1} of ${STEPS.length}</div>
      <h3>${title}</h3>
      <p>${text}</p>
      <div class="welcome-actions">
        ${last ? "" : '<button class="btn ghost" type="button" data-tour="skip">Skip walkthrough</button>'}
        ${i ? '<button class="btn" type="button" data-tour="back">Back</button>' : ""}
        <button class="btn primary" type="button" data-tour="next">${last ? "Finish" : "Next"}</button>
      </div>`;
    card.querySelector('[data-tour="skip"]')?.addEventListener("click", end);
    card.querySelector('[data-tour="back"]')?.addEventListener("click", () => show(i - 1));
    card.querySelector('[data-tour="next"]').addEventListener("click", () => (last ? end() : show(i + 1)));
    card.querySelector('[data-tour="next"]').focus();
  }

  window.MP_TOUR = {
    start() {
      if (card) return;
      // The shade stops clicks on the page while the walkthrough is open.
      shade = document.createElement("div");
      shade.className = "tour-shade";
      card = document.createElement("div");
      card.className = "tour-card";
      card.setAttribute("role", "dialog");
      document.body.append(shade, card);
      document.addEventListener("keydown", onKey);
      show(0);
    },
  };
})();
