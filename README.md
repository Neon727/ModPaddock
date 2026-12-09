<p align="center">
  <img src="https://raw.githubusercontent.com/Neon727/ModPaddock/main/modpaddock/assets/modpaddock.svg" alt="ModPaddock logo" width="160">
</p>

<h1 align="center">ModPaddock</h1>

<p align="center">
  A desktop GUI for discovering and managing BeamNG mods.<br>
  Powered by the <a href="https://beamng-api.neondoesstuff.com">BeamNG Mod Index API</a> Python SDK.
</p>

---

ModPaddock uses the BeamNG Python SDK for mod search, metadata, downloads, and update checks.

## Features

- Search the BeamNG Mod Index and browse mod details.
- Install mods directly into your BeamNG mods folder.
- Keep a local library of installed mods and their tracked versions.
- Check for updates and update an individual mod or the whole library.
- Choose your BeamNG mods directory in the app.

## Requirements and launch

Python 3.10 or later and Tkinter (included with most Python installations) are required.

```bash
python -m pip install -e .
modpaddock
```

You can optionally set `BEAMNG_API_KEY` before starting the app to use your API key and higher API rate limits. On Windows, for example:

```powershell
$env:BEAMNG_API_KEY = "your-api-key"
modpaddock
```

## First launch

On first launch, ModPaddock suggests the usual BeamNG user mods folder. Use **Browse…** to select the correct folder for your installation before downloading. The app stores its library manifest in that folder as `modpaddock.json`.

## Related projects

- [BeamNG Mod Index API](https://github.com/Neon727/BeamNG-Mod-Index-API) — the open API behind ModPaddock
- [SDK](https://github.com/Neon727/BeamNG-Mod-Index-API/tree/main/sdk/python) — the Python SDK this app is built on

## License

MIT
