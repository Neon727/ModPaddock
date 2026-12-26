"""Gather the files needed to debug the 3D preview into beamng-debug.zip."""
import zipfile

from modpaddock import gameassets, mods_service as svc, state

install = gameassets.find_install(state.load_state().get("install_dir"))
if not install:
    raise SystemExit("Game folder not found. Set it in ModPaddock's Settings.")

with zipfile.ZipFile("beamng-debug.zip", "w", zipfile.ZIP_DEFLATED) as out:
    # The game's own code for reading part files.
    for path in install.glob("lua/**/*.lua"):
        if "jbeam" in path.as_posix().lower():
            out.write(path, path.relative_to(install).as_posix())

    for name in ("common", "pigeon"):
        with zipfile.ZipFile(install / "content" / "vehicles" / f"{name}.zip") as zf:
            for entry in zf.namelist():
                if entry.lower().endswith((".jbeam", ".pc")):
                    out.writestr(f"game/{name}/{entry}", zf.read(entry))

    # Part files and file lists from your mods (no models or textures).
    for mod in svc.scan_installed():
        if any(word in mod["filename"].lower() for word in ("pigeon", "starlander", "tire", "tyre", "snow")):
            path = svc._find_file(mod["filename"])[0]
            with zipfile.ZipFile(path) as zf:
                out.writestr(f"mods/{path.stem}/files.txt", "\n".join(zf.namelist()))
                for entry in zf.namelist():
                    if entry.lower().endswith((".jbeam", ".pc")):
                        out.writestr(f"mods/{path.stem}/{entry}", zf.read(entry))
            print("Included", mod["filename"])

print("Wrote beamng-debug.zip")