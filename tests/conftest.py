import zipfile

import pytest
from fastapi.testclient import TestClient

from modpaddock import main, mods_service as svc, state, trash


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(state, "HISTORY_PATH", tmp_path / "history.jsonl")
    monkeypatch.setattr(trash, "TRASH_DIR", tmp_path / "trash")
    mods, off = tmp_path / "mods", tmp_path / "off"
    mods.mkdir()
    for name in ("a.zip", "b.zip"):
        zipfile.ZipFile(mods / name, "w").close()
    state.mutate_state(lambda s: s.update(mods_dir=str(mods), disabled_dir=str(off)))
    client = TestClient(main.app, base_url="http://127.0.0.1", headers={"x-mp-token": main.TOKEN})
    return client, tmp_path, mods, off
