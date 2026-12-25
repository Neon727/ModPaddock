import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = "ModPaddock"
WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WIN_VALUE_NAME = "ModPaddock"


def _build_command() -> list[str]:
    """Return the command used to launch ModPaddock at login."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--startup"]

    if sys.platform == "win32":
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            return [str(pythonw), "-m", "modpaddock.main", "--startup"]

    script = shutil.which("modpaddock")
    if script:
        return [script, "--startup"]

    return [sys.executable, "-m", "modpaddock.main", "--startup"]


# ---------- Windows ----------
def _win_is_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY) as key:
            winreg.QueryValueEx(key, WIN_VALUE_NAME)
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def _win_set(enabled: bool) -> None:
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_ALL_ACCESS
    ) as key:
        if enabled:
            cmd = subprocess.list2cmdline(_build_command())
            winreg.SetValueEx(key, WIN_VALUE_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, WIN_VALUE_NAME)
            except FileNotFoundError:
                pass


# ---------- Linux ----------
def _linux_desktop_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "autostart" / "modpaddock.desktop"


def _linux_is_enabled() -> bool:
    return _linux_desktop_path().exists()


def _linux_set(enabled: bool) -> None:
    path = _linux_desktop_path()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        exec_line = shlex.join(_build_command())
        path.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=ModPaddock\n"
            f"Exec={exec_line}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


# ---------- macOS ----------
def _mac_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.modpaddock.app.plist"


def _mac_is_enabled() -> bool:
    return _mac_plist_path().exists()


def _mac_set(enabled: bool) -> None:
    path = _mac_plist_path()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        args_xml = "\n".join(
            f"        <string>{arg}</string>" for arg in _build_command()
        )
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.modpaddock.app</string>
    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
"""
        path.write_text(plist, encoding="utf-8")
        try:
            subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
            subprocess.run(["launchctl", "load", str(path)], capture_output=True)
        except OSError:
            pass
    else:
        try:
            subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
        except OSError:
            pass
        try:
            path.unlink()
        except FileNotFoundError:
            pass


# ---------- Public API ----------
def is_auto_start_enabled() -> bool:
    try:
        if sys.platform == "win32":
            return _win_is_enabled()
        if sys.platform == "darwin":
            return _mac_is_enabled()
        return _linux_is_enabled()
    except Exception:
        return False


def set_auto_start(enabled: bool) -> dict:
    try:
        if sys.platform == "win32":
            _win_set(enabled)
        elif sys.platform == "darwin":
            _mac_set(enabled)
        else:
            _linux_set(enabled)
    except Exception as e:
        return {"ok": False, "enabled": is_auto_start_enabled(), "error": str(e)}

    return {"ok": True, "enabled": is_auto_start_enabled()}
