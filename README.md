# ModPaddock

**ModPaddock** is a desktop GUI for discovering and managing BeamNG mods. It uses the BeamNG Python SDK for mod search, metadata, downloads, and update checks.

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

On first launch, ModPaddock suggests the usual BeamNG user mods folder. Use **Browse…** to select the correct folder for your installation before downloading. The app stores its library manifest in that folder as `modpaddock.json`.
