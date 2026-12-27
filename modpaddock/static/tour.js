// Skippable walkthrough of the main tabs, offered at the end of the setup wizard.
(function () {
  const STEPS = [
    ["installed", "Installed", "Your mods. Enable, disable or delete them, add a local .zip, and click a vehicle mod to see it in 3D."],
    ["browse", "Browse Repo", "Search the mod repository and install straight into your game."],
    ["updates", "Updates", "Check whether mods linked to the repository have newer versions."],
    ["conflicts", "Conflicts", "Find mods that ship the same files and might override each other."],
    ["profiles", "Profiles", "Save sets of mods and switch between them."],
    ["trash", "Trash", "Deleted mods land here, so you can restore them."],
    ["settings", "Settings", "Change folders and your API key, or run this walkthrough again."],
  ];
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
