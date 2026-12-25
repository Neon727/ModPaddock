import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


def _launch_target() -> tuple[str, str]:
    """Return (target_path, arguments) for a windowless launcher."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""

    if sys.platform == "win32":
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        target = str(pythonw if pythonw.exists() else exe)
        return target, "-m modpaddock.main"

    script = shutil.which("modpaddock")
    if script:
        return script, ""
    return sys.executable, "-m modpaddock.main"


def _icon_path() -> str:
    """Prefer bundled .ico on Windows (or .png on Linux)."""
    assets = Path(__file__).resolve().parent / "assets"
    if sys.platform == "win32":
        for name in ("modpaddock.ico", "icon.ico"):
            p = assets / name
            if p.exists():
                return str(p)
        return sys.executable
    for name in ("modpaddock.png", "icon.png"):
        p = assets / name
        if p.exists():
            return str(p)
    return ""


# ---------- Windows Start Menu shortcut ----------
def _win_lnk_path() -> Path:
    appdata = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "ModPaddock.lnk"


def _win_is_in_apps() -> bool:
    return _win_lnk_path().exists()


def _win_set_in_apps(enabled: bool) -> None:
    lnk = _win_lnk_path()
    if not enabled:
        try:
            lnk.unlink()
        except FileNotFoundError:
            pass
        return

    lnk.parent.mkdir(parents=True, exist_ok=True)
    target, args = _launch_target()
    workdir = str(Path.cwd())
    icon = _icon_path()

    ps_script = r"""
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($env:MP_LNK)
$Shortcut.TargetPath = $env:MP_TARGET
if ($env:MP_ARGS) { $Shortcut.Arguments = $env:MP_ARGS }
$Shortcut.WorkingDirectory = $env:MP_WORKDIR
$Shortcut.Description = "ModPaddock - BeamNG.drive mod manager"
if ($env:MP_ICON) { $Shortcut.IconLocation = $env:MP_ICON }
$Shortcut.Save()
""".strip()

    env = os.environ.copy()
    env.update({
        "MP_LNK": str(lnk),
        "MP_TARGET": target,
        "MP_ARGS": args,
        "MP_WORKDIR": workdir,
        "MP_ICON": icon,
    })

    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            ps_script,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"PowerShell exited {res.returncode}")


# ---------- Linux app menu (.desktop) ----------
def _linux_desktop_file() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "applications" / "modpaddock.desktop"


def _linux_is_in_apps() -> bool:
    return _linux_desktop_file().exists()


def _linux_set_in_apps(enabled: bool) -> None:
    path = _linux_desktop_file()
    if not enabled:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    target, args = _launch_target()
    cmd = shlex.join([target] + (args.split() if args else []))
    icon = _icon_path()

    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=ModPaddock",
        "Comment=BeamNG.drive mod manager",
        f"Exec={cmd}",
        "Terminal=false",
        "Categories=Game;Utility;",
    ]
    if icon:
        lines.append(f"Icon={icon}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        subprocess.run(
            ["update-desktop-database", str(path.parent)],
            capture_output=True,
            timeout=5,
        )
    except Exception:
        pass


# ---------- Public API ----------
def is_in_apps() -> bool:
    try:
        if sys.platform == "win32":
            return _win_is_in_apps()
        if sys.platform == "darwin":
            return False  # macOS handled separately if needed
        return _linux_is_in_apps()
    except Exception:
        return False


def set_in_apps(enabled: bool) -> dict:
    try:
        if sys.platform == "win32":
            _win_set_in_apps(enabled)
        elif sys.platform == "darwin":
            return {"ok": False, "enabled": False, "error": "Not implemented on macOS yet"}
        else:
            _linux_set_in_apps(enabled)
    except Exception as e:
        return {"ok": False, "enabled": is_in_apps(), "error": str(e)}

    return {"ok": True, "enabled": is_in_apps()}
