"""Read a mod together with the files it borrows from the BeamNG install.

The game keeps vehicles in content/vehicles/*.zip, with shared parts in common.zip.
"""
import os
import re
import zipfile
from functools import lru_cache
from pathlib import Path


def find_install(configured: str | None = None) -> Path | None:
    """The game's install folder (not the user folder that holds mods)."""
    def valid(path: Path) -> bool:
        return (path / "content" / "vehicles").is_dir()

    if configured:
        return Path(configured) if valid(Path(configured)) else None
    steam = [Path(os.environ[v]) / "Steam" for v in ("ProgramFiles(x86)", "ProgramFiles") if os.environ.get(v)]
    steam += [Path.home() / ".steam" / "steam", Path.home() / ".local" / "share" / "Steam"]
    for root in list(steam):
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        steam += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    for root in steam:
        candidate = root / "steamapps" / "common" / "BeamNG.drive"
        if valid(candidate):
            return candidate
    return None


class Assets:
    """A read-only, zipfile-like view of game zips with the mod laid on top."""

    def __init__(self, mod: Path, install: Path | None):
        self._open: list[zipfile.ZipFile] = []
        self._entries: dict[str, tuple[zipfile.ZipFile, str]] = {}
        mod_zip = self._zip(mod)
        if install:
            folders = {p[1].lower() for n in mod_zip.namelist()
                       if len(p := n.split("/")) > 2 and p[0].lower() == "vehicles"}
            available = {p.stem.lower(): p for p in (install / "content" / "vehicles").glob("*.zip")}
            vehicles = sorted(folders - {"common"})
            # Mods such as snow chains add parts to dozens of cars. Loading all of
            # them would stack unrelated vehicles, so preview the parts on their own.
            if len(vehicles) > 2:
                vehicles = []
            for name in ["common", *vehicles]:
                if name in available:
                    self._add(self._zip(available[name]))
        self._add(mod_zip)

    def _zip(self, path: Path) -> zipfile.ZipFile:
        zf = zipfile.ZipFile(path)
        self._open.append(zf)
        return zf

    def _add(self, zf: zipfile.ZipFile) -> None:
        for name in zf.namelist():
            key = name.lower()
            # Re-insert so that overrides are also read last.
            self._entries.pop(key, None)
            self._entries[key] = (zf, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for zf in self._open:
            zf.close()

    def namelist(self) -> list[str]:
        return [name for _zf, name in self._entries.values()]

    def source(self, name: str) -> Path:
        return Path(self._entries[name.lower()][0].filename)

    def from_mod(self, name: str) -> bool:
        return self._entries[name.lower()][0] is self._open[0]

    def getinfo(self, name: str) -> zipfile.ZipInfo:
        zf, real = self._entries[name.lower()]
        return zf.getinfo(real)

    def read(self, name: str) -> bytes:
        zf, real = self._entries[name.lower()]
        return zf.read(real)


_NODE = re.compile(rb'<node\b[^>]*?\bname="([^"]*)"')


@lru_cache(maxsize=2048)
def _node_names(path: str, mtime: float, entry: str) -> frozenset:
    with zipfile.ZipFile(path) as zf:
        return frozenset(m.decode("utf-8", "ignore") for m in _NODE.findall(zf.read(entry)))


def models_containing(assets: Assets, entries: list[str], meshes: set[str]) -> list[str]:
    found = []
    for entry in entries:
        source = assets.source(entry)
        if meshes & _node_names(str(source), source.stat().st_mtime, entry):
            found.append(entry)
    return found
