<p align="center">
  <img src="https://raw.githubusercontent.com/Neon727/ModPaddock/main/modpaddock/assets/modpaddock.svg" alt="ModPaddock logo" width="160">
</p>

<h1 align="center">ModPaddock</h1>

<p align="center">
  A local web/desktop mod manager for discovering and managing BeamNG.drive mods.<br>
  Powered by the <a href="https://beamng-api.neondoesstuff.com">BeamNG Mod Index API</a> Python SDK.
</p>

---

ModPaddock runs a local FastAPI server and browser UI backed by the BeamNG Python SDK (`beamng_api`) for mod search, metadata, downloads, and update checks, with local state and history stored on disk.

## Features

- **Browse & Search Repo:** Search mods, filter by category, sort by newest or most downloaded, hide Automation mods by default, inspect screenshots and tags, and install or reinstall `.zip` mods with live job progress.
- **Installed Library Management:** Scan active mod buckets (`mods/`, `repo/`, `multiplayer/`) and disabled mod folders, enable/disable individual mods or all mods at once, flag potentially risky archive extensions (`.exe`, `.dll`, `.py`, `.js`, etc.), and move deleted mods to ModPaddock's trash folder.
- **Archive Metadata & Update Checks:** Read `info.json` inside mod archives alongside tracked state metadata, and check installed repository mods for newer versions.
- **Conflict Detection:** Compare file paths across enabled mod `.zip` archives while ignoring common non-asset files (`info.json`, `.ds_store`, `README`, `CHANGELOG`, `LICENSE`, and `__macosx/`).
- **Profiles:** Save enabled mod sets as named profiles, apply profiles with optional automatic enable/disable syncing, and manage or download mods into a profile.
- **Theme, WebGL Shader & Backup/Restore:** Switch between Dark and Light themes, toggle Standard or animated WebGL background rendering with customizable primary/secondary wave colors, auto-detect BeamNG folders, configure an optional `BEAMNG_API_KEY` (120 req/min vs 15/min anonymous), and export/import JSON backups.

## Preview

### Installed
![Installed mods view](https://github.com/Neon727/ModPaddock/blob/main/preview/demo-installed.png)

### Profiles
![Profiles view](https://github.com/Neon727/ModPaddock/blob/main/preview/demo-profiles.png)

### Browse Repo
![Repository browser view](https://github.com/Neon727/ModPaddock/blob/main/preview/demo-repo.png)

### Settings
![Settings view](https://github.com/Neon727/ModPaddock/blob/main/preview/demo-settings.png)

### WebGL Shader
![WebGL Demo](https://github.com/Neon727/ModPaddock/blob/main/preview/demo-webgl.gif)

## Requirements and launch

Python 3.11 or later is required.

```bash
python -m pip install -e .
modpaddock
```

```bash
pip install modpaddock
modpaddock
```

Optional CLI flags and environment variables:

```bash
modpaddock --port 8765 --no-browser
```

```powershell
$env:BEAMNG_API_KEY = "your-api-key"
modpaddock
```

## First launch & data storage

On startup, ModPaddock bootstraps and attempts to auto-detect your BeamNG.drive game and `mods/` folders. You can adjust the game folder, active mods folder, disabled mods folder, and API key anytime in **Settings**.

Persistent app data is stored under your user config directory (`ModPaddock/`):
- `state.json` — configured paths, API key, profiles, installed mod metadata, and WebGL settings
- `history.jsonl` — action history log
- `trash/` — removed `.zip` archives

## Related projects

- [BeamNG Mod Index API](https://github.com/Neon727/BeamNG-Mod-Index-API) — the open API behind ModPaddock
- [SDK](https://github.com/Neon727/BeamNG-Mod-Index-API/tree/main/sdk/python) — the Python SDK this app is built on

## License

MIT
