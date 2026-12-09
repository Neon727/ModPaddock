from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
import webbrowser
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from typing import Callable, TypeVar, Any

from beamng_api import BeamNGClient, BeamNGError, Mod

MANIFEST_NAME = "modpaddock.jsonl"
SETTINGS_DIR = Path.home() / ".modpaddock"
SETTINGS_FILE = SETTINGS_DIR / "config.json"
T = TypeVar("T")

def resource_path(relative_path: str) -> str:
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"api_key": ""}

def save_settings(settings: dict):
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")

def suggested_mods_directory() -> Path | None:
    home = Path.home()
    bases: list[Path] = []
    if os.name == "nt":
        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            bases.append(Path(local_app_data) / "BeamNG.drive")
        user_profile = Path(os.getenv("USERPROFILE", str(home)))
        bases.append(user_profile / "Documents" / "BeamNG.drive")
    else:
        bases.extend([home / ".local" / "share" / "BeamNG.drive", home / "Documents" / "BeamNG.drive"])
    version_pattern = re.compile(r"^\d+(?:\.\d+)+$")
    detected: list[tuple[tuple[int, ...], Path]] = []
    for base in bases:
        try:
            version_dirs = [child for child in base.iterdir() if child.is_dir() and version_pattern.fullmatch(child.name)]
        except OSError:
            continue
        for version_dir in version_dirs:
            version = tuple(int(part) for part in version_dir.name.split("."))
            detected.append((version, version_dir / "mods"))
    if not detected:
        return None
    return max(detected, key=lambda item: item[0])[1]

def read_manifest(directory: Path) -> dict[str, dict]:
    path = directory / MANIFEST_NAME
    mods = {}
    if path.exists():
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    data = json.loads(line)
                    mods[str(data["id"])] = data
        except Exception:
            pass
    return mods

def write_manifest(directory: Path, mods: dict[str, dict]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / MANIFEST_NAME
    temporary = target.with_suffix(".jsonl.tmp")
    with open(temporary, "w", encoding="utf-8") as f:
        for mod_id, data in mods.items():
            f.write(json.dumps(data) + "\n")
    temporary.replace(target)

def remove_previous_archive(directory: Path, old_file: str, new_filename: str) -> None:
    if not isinstance(old_file, str) or not old_file.strip():
        return
    previous_path = Path(old_file)
    if previous_path.name == new_filename or not previous_path.name.endswith(".zip"):
        return
    if not previous_path.is_absolute():
        previous_path = directory / previous_path
    if previous_path.is_symlink():
        return
    try:
        previous_path.resolve().relative_to(directory.resolve())
        if previous_path.is_file():
            previous_path.unlink()
    except ValueError:
        pass

# Helper to extract ID from zip filename or info.json inside the zip
def extract_mod_id(zip_path: Path) -> int | None:
    # Try filename first
    match = re.search(r"[_-](\d{4,7})\.zip$", zip_path.name)
    if match:
        return int(match.group(1))
    
    # Fallback to info.json inside the zip
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                if member.lower().endswith("info.json"):
                    data = json.loads(zf.read(member).decode("utf-8", errors="ignore"))
                    raw_id = data.get("mod_id") or data.get("resource_id") or data.get("id")
                    if raw_id and str(raw_id).isdigit():
                        return int(raw_id)
    except Exception:
        pass
    return None

class ModPaddockApp:
    def __init__(self, root: ttk.Window):
        self.root = root
        self.root.title("ModPaddock | BeamNG Mod Manager")
        self.root.geometry("1100x750")
        self.root.minsize(900, 600)

        try:
            icon = tk.PhotoImage(file=resource_path(os.path.join("assets", "modpaddock.png")))
            self.root.iconphoto(True, icon)
        except Exception:
            pass

        self.settings = load_settings()
        suggested_directory = suggested_mods_directory()
        
        self.mods_dir = tk.StringVar(value=str(suggested_directory) if suggested_directory else "")
        self.status = tk.StringVar(value="Ready — search the Mod Index to get started.")
        self.query = tk.StringVar(value="Search for a mod...")
        self.api_key_var = tk.StringVar(value=self.settings.get("api_key", ""))
        
        self._search_results: dict[str, Mod] = {}
        self._updates: dict[str, Mod | str] = {}
        self._busy = False
        self._queue: queue.Queue[tuple[Callable, tuple]] = queue.Queue()

        self._build_ui()
        self.root.after(100, self._drain_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=(22, 18))
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 15))
        ttk.Label(header, text="ModPaddock", font=("Segoe UI", 24, "bold"), bootstyle="inverse-dark").pack(anchor="w")
        ttk.Label(header, text="Your BeamNG mods, in one place.", font=("Segoe UI", 10), bootstyle="secondary").pack(anchor="w", pady=(2, 0))

        folder = ttk.Frame(outer, bootstyle="dark")
        folder.pack(fill="x", pady=(0, 13), ipady=5, ipadx=5)
        ttk.Label(folder, text="BEAMNG MODS FOLDER", font=("Segoe UI", 8, "bold"), bootstyle="secondary").pack(side="left", padx=(10, 10))
        ttk.Entry(folder, textvariable=self.mods_dir).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(folder, text="Browse…", bootstyle="secondary", command=self._browse).pack(side="left", padx=(0, 5))

        self.tabs = ttk.Notebook(outer, bootstyle="dark")
        self.tabs.pack(fill="both", expand=True)
        self.search_tab = ttk.Frame(self.tabs, padding=14)
        self.library_tab = ttk.Frame(self.tabs, padding=14)
        self.settings_tab = ttk.Frame(self.tabs, padding=14)
        
        self.tabs.add(self.search_tab, text="Discover")
        self.tabs.add(self.library_tab, text="My Library")
        self.tabs.add(self.settings_tab, text="Settings")
        
        self._build_search_tab()
        self._build_library_tab()
        self._build_settings_tab()

        ttk.Label(outer, textvariable=self.status, bootstyle="secondary", anchor="w").pack(fill="x", pady=(10, 0))

    def _build_search_tab(self) -> None:
        bar = ttk.Frame(self.search_tab)
        bar.pack(fill="x", pady=(0, 12))
        
        search_entry = ttk.Entry(bar, textvariable=self.query)
        search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=5)
        
        def on_focus_in(event):
            if self.query.get() == "Search for a mod...":
                self.query.set("")
                search_entry.configure(foreground="#e8edf5")
        def on_focus_out(event):
            if not self.query.get():
                self.query.set("Search for a mod...")
                search_entry.configure(foreground="#9ba8b9")
        
        search_entry.bind("<FocusIn>", on_focus_in)
        search_entry.bind("<FocusOut>", on_focus_out)
        search_entry.configure(foreground="#9ba8b9")
        search_entry.bind("<Return>", lambda _event: self._search())
        
        ttk.Button(bar, text="Search mods", bootstyle="warning", command=self._search).pack(side="left")

        body = ttk.Panedwindow(self.search_tab, orient="horizontal")
        body.pack(fill="both", expand=True)
        results_frame = ttk.Frame(body)
        details_frame = ttk.Frame(body, padding=(16, 4))
        body.add(results_frame, weight=3)
        body.add(details_frame, weight=2)

        self.results = ttk.Treeview(results_frame, columns=("author", "downloads"), show="tree headings", selectmode="browse", bootstyle="dark")
        self.results.heading("#0", text="Mod", command=lambda: self._sort_column("#0", False))
        self.results.heading("author", text="Author", command=lambda: self._sort_column("author", False))
        self.results.heading("downloads", text="Downloads", command=lambda: self._sort_column("downloads", True))
        self.results.column("#0", width=230)
        self.results.column("author", width=125)
        self.results.column("downloads", width=100, anchor="e")
        self.results.pack(fill="both", expand=True, side="left")
        
        scroll = ttk.Scrollbar(results_frame, orient="vertical", command=self.results.yview, bootstyle="round")
        scroll.pack(side="right", fill="y")
        self.results.configure(yscrollcommand=scroll.set)
        self.results.bind("<<TreeviewSelect>>", self._select_result)

        ttk.Label(details_frame, text="MOD DETAILS", font=("Segoe UI", 8, "bold"), bootstyle="secondary").pack(anchor="w", pady=(0, 9))
        self.detail_title = ttk.Label(details_frame, text="Choose a mod", font=("Segoe UI", 18, "bold"), wraplength=350)
        self.detail_title.pack(anchor="w", pady=(0, 10))
        self.detail_text = ttk.Label(details_frame, text="Search the index, then select a result to see its details.", wraplength=350, justify="left", bootstyle="secondary")
        self.detail_text.pack(anchor="w", fill="x")
        
        btn_frame = ttk.Frame(details_frame)
        btn_frame.pack(anchor="w", pady=(18, 0))
        self.install_button = ttk.Button(btn_frame, text="Install mod", bootstyle="warning", command=self._install_selected, state="disabled")
        self.install_button.pack(side="left", padx=(0, 8))
        self.preview_button = ttk.Button(btn_frame, text="View Thumbnail", bootstyle="secondary", command=self._open_preview, state="disabled")
        self.preview_button.pack(side="left")

    def _build_library_tab(self) -> None:
        actions = ttk.Frame(self.library_tab)
        actions.pack(fill="x", pady=(0, 12))
        ttk.Button(actions, text="Check for updates", bootstyle="secondary", command=self._check_updates).pack(side="left")
        ttk.Button(actions, text="Update all", bootstyle="warning", command=self._update_all).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Import Local Mods", bootstyle="success", command=self._import_local_mods).pack(side="left", padx=(8, 0))
        
        ttk.Button(actions, text="Enable / Disable", bootstyle="secondary", command=self._toggle_selected).pack(side="right")
        ttk.Button(actions, text="Set Group", bootstyle="secondary", command=self._set_group).pack(side="right", padx=(0, 8))
        
        self.library = ttk.Treeview(self.library_tab, columns=("group", "author", "version", "status"), show="tree headings", selectmode="browse", bootstyle="dark")
        self.library.heading("#0", text="Installed mod")
        self.library.heading("group", text="Group")
        self.library.heading("author", text="Author")
        self.library.heading("version", text="Version")
        self.library.heading("status", text="Status")
        self.library.column("#0", width=250)
        self.library.column("group", width=100)
        self.library.column("author", width=150)
        self.library.column("version", width=100)
        self.library.column("status", width=150)
        
        lib_scroll = ttk.Scrollbar(self.library_tab, orient="vertical", command=self.library.yview, bootstyle="round")
        lib_scroll.pack(side="right", fill="y")
        self.library.configure(yscrollcommand=lib_scroll.set)
        
        self.library.pack(fill="both", expand=True)
        self.library.bind("<Double-1>", lambda _event: self._update_selected())
        
        ttk.Label(self.library_tab, text="Double-click an outdated mod to update it. Use 'Enable / Disable' to toggle mods on disk.", bootstyle="secondary").pack(anchor="w", pady=(9, 0))
        self._refresh_library()

    def _build_settings_tab(self) -> None:
        frame = ttk.Frame(self.settings_tab, bootstyle="dark")
        frame.pack(fill="x", padx=20, pady=20, ipadx=15, ipady=15)
        ttk.Label(frame, text="API KEY", font=("Segoe UI", 8, "bold"), bootstyle="secondary").pack(anchor="w", pady=(0, 5))
        ttk.Label(frame, text="Get a free key from beamng-api.neondoesstuff.com/keys to unlock 120 requests/minute.", bootstyle="secondary").pack(anchor="w", pady=(0, 10))
        ttk.Entry(frame, textvariable=self.api_key_var, width=60).pack(anchor="w", pady=(0, 15), ipady=4)
        ttk.Button(frame, text="Save Settings", bootstyle="success", command=self._save_settings).pack(anchor="w")

    def _sort_column(self, col, reverse):
        l = [(self.results.set(k, col), k) for k in self.results.get_children('')]
        # Handle numeric sorting for downloads
        if col == "downloads":
            l.sort(key=lambda t: int(t[0].replace(",", "")), reverse=reverse)
        else:
            l.sort(reverse=reverse)
        for index, (val, k) in enumerate(l):
            self.results.move(k, '', index)
        self.results.heading(col, command=lambda: self._sort_column(col, not reverse))

    def _open_preview(self):
        selection = self.results.selection()
        if selection:
            mod = self._search_results.get(selection[0])
            if mod and mod.image_url:
                webbrowser.open(mod.image_url)

    def _save_settings(self):
        self.settings["api_key"] = self.api_key_var.get().strip()
        save_settings(self.settings)
        messagebox.showinfo("Settings", "API Key saved successfully.", parent=self.root)
        self.status.set("Settings saved.")

    def _browse(self) -> None:
        selected = filedialog.askdirectory(title="Choose your BeamNG mods folder", initialdir=self.mods_dir.get() or str(Path.home()))
        if selected:
            self.mods_dir.set(selected)
            self._updates.clear()
            self._refresh_library()
            self.status.set("Mods folder changed.")

    def _directory(self) -> Path:
        value = self.mods_dir.get().strip()
        if not value:
            raise ValueError("Choose a BeamNG mods folder first.")
        return Path(value).expanduser()

    def _get_client(self) -> BeamNGClient:
        return BeamNGClient(api_key=self.settings.get("api_key") or None)

    def _run(self, task: Callable[[], T], on_success: Callable[[T], None], label: str) -> None:
        if self._busy: return
        self._busy = True
        self.status.set(label)
        self.install_button.configure(state="disabled")

        def worker() -> None:
            try:
                value = task()
                self._queue.put((self._finish, (on_success, value, None)))
            except Exception as exc:
                self._queue.put((self._finish, (on_success, None, exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, callback: Callable, value, error: Exception | None) -> None:
        self._busy = False
        selected = bool(self.results.selection())
        self.install_button.configure(state="normal" if selected else "disabled")
        if error is not None:
            self.status.set("Action failed.")
            messagebox.showerror("Error", str(error), parent=self.root)
            return
        try:
            callback(value)
        except Exception as exc:
            messagebox.showerror("Error", str(exc), parent=self.root)

    def _drain_queue(self) -> None:
        try:
            while True:
                callback, args = self._queue.get_nowait()
                callback(*args)
        except queue.Empty:
            pass
        self.root.after(100, self._drain_queue)

    def _search(self) -> None:
        query = self.query.get().strip()
        if not query or query == "Search for a mod...":
            return

        def task() -> list[Mod]:
            with self._get_client() as client:
                return client.search(query)

        self._run(task, self._show_search_results, f"Searching for “{query}”…")

    def _show_search_results(self, mods: list[Mod]) -> None:
        self._search_results.clear()
        for item in self.results.get_children():
            self.results.delete(item)
        for mod in mods:
            key = str(mod.id)
            self._search_results[key] = mod
            self.results.insert("", "end", iid=key, text=mod.title, values=(mod.author, f"{mod.downloads:,}"))
        self.detail_title.configure(text="Choose a mod")
        self.detail_text.configure(text=f"Found {len(mods)} result(s). Select one to view details.")
        self.status.set(f"Found {len(mods)} mod(s).")
        self.install_button.configure(state="disabled")
        self.preview_button.configure(state="disabled")

    def _select_result(self, _event=None) -> None:
        selection = self.results.selection()
        if not selection:
            self.install_button.configure(state="disabled")
            self.preview_button.configure(state="disabled")
            return
        mod = self._search_results.get(selection[0])
        if not mod: return
            
        self.detail_title.configure(text=mod.title)
        self.preview_button.configure(state="normal")
        
        if mod.details:
            self._display_details(mod)
            return
            
        self.detail_text.configure(text="⏳ Fetching details...")
        self.install_button.configure(state="disabled")
        
        def task():
            with self._get_client() as client:
                return client.get_mod(mod.id)
                
        def done(full_mod: Mod):
            self._search_results[selection[0]] = full_mod
            self._display_details(full_mod)
            
        self._run(task, done, f"Fetching details...")

    def _display_details(self, mod: Mod):
        details = mod.details
        version = details.current_version_name if details and details.current_version_name else "Unknown"
        rating = f"{details.rating_average} ({details.rating_count} votes)" if details and details.rating_average is not None else "Not rated"
        self.detail_text.configure(text=(
            f"Author: {mod.author}\nCategory: {mod.category}\nVersion: {version}\n"
            f"Downloads: {mod.downloads:,}\nRating: {rating}\n\n{mod.mod_url}"
        ))
        self.install_button.configure(state="normal" if not self._busy else "disabled")

    def _import_local_mods(self) -> None:
        try:
            directory = self._directory()
            if not directory.exists(): return
        except ValueError:
            return

        zip_files = list(directory.glob("*.zip"))
        if not zip_files:
            messagebox.showinfo("Import", "No .zip files found in the folder.", parent=self.root)
            return

        self.status.set(f"Scanning {len(zip_files)} local mods...")

        def task():
            current_manifest = read_manifest(directory)
            added = 0
            with self._get_client() as client:
                for zip_path in zip_files:
                    mod_id = extract_mod_id(zip_path)
                    if not mod_id or str(mod_id) in current_manifest:
                        continue
                    try:
                        # Fetch metadata from API
                        mod = client.get_mod(mod_id)
                        current_manifest[str(mod_id)] = {
                            "id": mod.id,
                            "title": mod.title,
                            "author": mod.author,
                            "category": mod.category,
                            "version": mod.details.current_version_name if mod.details else None,
                            "file": zip_path.name,
                            "group": "Imported",
                            "enabled": True
                        }
                        added += 1
                    except Exception:
                        pass # Skip unknown mods
            write_manifest(directory, current_manifest)
            return added

        def done(added_count):
            self._refresh_library()
            self.status.set(f"Import complete. Added {added_count} new mods.")
            messagebox.showinfo("Import Complete", f"Successfully imported {added_count} mods from your folder.", parent=self.root)

        self._run(task, done, "Scanning local mods...")

    def _install_selected(self) -> None:
        selection = self.results.selection()
        if not selection: return
        mod = self._search_results[selection[0]]
        try:
            directory = self._directory()
        except ValueError:
            return

        def task():
            directory.mkdir(parents=True, exist_ok=True)
            with self._get_client() as client:
                path = client.download_mod(mod.id, save_directory=str(directory))
            return Path(path)

        def done(path: Path) -> None:
            mods = read_manifest(directory)
            current = self._search_results[str(mod.id)]
            details = current.details
            mods[str(current.id)] = {
                "id": current.id,
                "title": current.title,
                "author": current.author,
                "category": current.category,
                "version": details.current_version_name if details else None,
                "file": path.name,
                "group": "Default",
                "enabled": True
            }
            write_manifest(directory, mods)
            self._refresh_library()
            self.status.set(f"Installed {current.title}.")

        self._run(task, done, f"Installing {mod.title}…")

    def _refresh_library(self) -> None:
        for item in self.library.get_children():
            self.library.delete(item)
        try:
            mods = read_manifest(self._directory())
        except ValueError:
            mods = {}
        
        for mod_id, entry in mods.items():
            enabled = entry.get("enabled", True)
            status = "Enabled" if enabled else "Disabled"
            update_status = self._updates.get(mod_id, "Not checked")
            if isinstance(update_status, Mod):
                update_status = "Update available"
                status = f"{status} ⚠️"
            
            self.library.insert("", "end", iid=mod_id, text=entry.get("title", f"Mod {mod_id}"), values=(
                entry.get("group", "Default"),
                entry.get("author", "—"), 
                entry.get("version") or "Unknown", 
                f"{status} | {update_status}"
            ))

    def _toggle_selected(self) -> None:
        selection = self.library.selection()
        if not selection: return
        mod_id = selection[0]
        
        try:
            directory = self._directory()
            mods = read_manifest(directory)
            entry = mods.get(mod_id)
            if not entry: return
            
            enabled = entry.get("enabled", True)
            file_name = entry.get("file")
            if not file_name: return
            
            original_path = directory / file_name
            disabled_path = directory / f"{file_name}.disabled"
            
            if enabled:
                if original_path.exists():
                    original_path.rename(disabled_path)
                entry["enabled"] = False
            else:
                if disabled_path.exists():
                    disabled_path.rename(original_path)
                entry["enabled"] = True
                
            mods[mod_id] = entry
            write_manifest(directory, mods)
            self._refresh_library()
            self.status.set(f"Toggled {entry['title']}.")
            
        except Exception as e:
            messagebox.showerror("Error", f"Could not toggle mod: {e}", parent=self.root)

    def _set_group(self) -> None:
        selection = self.library.selection()
        if not selection: return
        mod_id = selection[0]
        
        try:
            directory = self._directory()
            mods = read_manifest(directory)
            entry = mods.get(mod_id)
            if not entry: return
            
            group = simpledialog.askstring("Set Group", "Enter group name:", initialvalue=entry.get("group", "Default"), parent=self.root)
            if group:
                entry["group"] = group.strip()
                mods[mod_id] = entry
                write_manifest(directory, mods)
                self._refresh_library()
                
        except Exception as e:
            pass

    def _check_updates(self) -> None:
        try:
            directory = self._directory()
        except ValueError:
            return
        mods = read_manifest(directory)
        if not mods:
            self.status.set("Your library is empty.")
            return
        local = {int(mod_id): entry.get("version") or "0.0.0" for mod_id, entry in mods.items()}

        def task():
            with self._get_client() as client:
                return client.sync_mods(local)

        def done(outdated: list[Mod]) -> None:
            self._updates = {str(mod.id): mod for mod in outdated}
            outdated_ids = set(self._updates)
            for mod_id in mods:
                if mod_id not in self._updates:
                    self._updates[mod_id] = "Up to date" if mods[mod_id].get("version") else "Version unknown"
            self._refresh_library()
            self.status.set(f"Update check complete — {len(outdated_ids)} update(s) available.")

        self._run(task, done, "Checking for updates…")

    def _update_selected(self) -> None:
        selection = self.library.selection()
        if selection and selection[0] in self._updates and isinstance(self._updates[selection[0]], Mod):
            self._download_updates([self._updates[selection[0]]])

    def _update_all(self) -> None:
        available = [value for value in self._updates.values() if isinstance(value, Mod)]
        if not available:
            return
        self._download_updates(available)

    def _download_updates(self, updates: list[Mod]) -> None:
        try:
            directory = self._directory()
        except ValueError:
            return

        def task():
            directory.mkdir(parents=True, exist_ok=True)
            downloaded = []
            with self._get_client() as client:
                for mod in updates:
                    filepath = Path(client.download_mod(mod.id, save_directory=str(directory)))
                    downloaded.append((mod, filepath))
            return downloaded

        def done(downloaded) -> None:
            mods = read_manifest(directory)
            for mod, filepath in downloaded:
                mod_id = str(mod.id)
                entry = mods.get(mod_id, {})
                remove_previous_archive(directory, entry.get("file", ""), filepath.name)
                entry.update({
                    "id": mod.id,
                    "title": mod.title,
                    "author": mod.author,
                    "category": mod.category,
                    "version": mod.details.current_version_name if mod.details else None,
                    "file": filepath.name,
                    "group": entry.get("group", "Default"),
                    "enabled": True
                })
                mods[mod_id] = entry
                self._updates.pop(mod_id, None)
            write_manifest(directory, mods)
            self._refresh_library()
            self.status.set(f"Updated {len(downloaded)} mod(s).")

        self._run(task, done, f"Downloading updates…")

    def _close(self) -> None:
        self.root.destroy()

def main() -> None:
    root = ttk.Window(themename="darkly")
    ModPaddockApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
