import zipfile

import pytest
from fastapi.testclient import TestClient

from modpaddock import main, mods_service as svc, state


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(state, "HISTORY_PATH", tmp_path / "history.jsonl")
    monkeypatch.setattr(svc, "TRASH_DIR", tmp_path / "trash")
    mods, off = tmp_path / "mods", tmp_path / "off"
    mods.mkdir()
    for name in ("a.zip", "b.zip"):
        zipfile.ZipFile(mods / name, "w").close()
    state.mutate_state(lambda s: s.update(mods_dir=str(mods), disabled_dir=str(off)))
    client = TestClient(main.app, base_url="http://127.0.0.1", headers={"x-mp-token": main.TOKEN})
    return client, tmp_path, mods, off


@pytest.mark.parametrize("auto, b_stays", [(True, False), (False, True)])
def test_profile_keeps_chosen_mods(env, auto, b_stays):
    client, _, mods, _ = env
    client.post("/api/profiles", json={"name": "p", "mods": ["a.zip"]})
    assert client.get("/api/profiles").json()["profiles"][0]["mods"] == ["a.zip"]
    r = client.post("/api/profiles/apply", json={"name": "p", "auto_toggle": auto})
    assert r.status_code == 200
    assert (mods / "a.zip").exists()
    assert (mods / "b.zip").exists() is b_stays


def test_foreign_host_rejected(env):
    client = env[0]
    assert client.get("/api/settings", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/api/settings", headers={"host": "localhost:8765"}).status_code == 200


@pytest.mark.parametrize("bad", ["../victim.zip", "..\\victim.zip", "C:victim.zip", "..", ""])
def test_paths_rejected(env, bad):
    client, tmp, _, _ = env
    (tmp / "victim.zip").write_text("x")
    assert client.post("/api/delete", json={"filename": bad}).status_code == 400
    assert (tmp / "victim.zip").exists()


def test_corrupt_state_is_preserved(env):
    tmp = env[1]
    state.STATE_PATH.write_text("{bad")
    state.load_state()
    assert [p.read_text() for p in tmp.glob("state.corrupt-*.json")] == ["{bad"]


def test_failed_trash_move_keeps_file(env, monkeypatch):
    mods = env[2]

    def fail(*args):
        raise PermissionError("locked")

    monkeypatch.setattr(svc.shutil, "move", fail)
    with pytest.raises(PermissionError):
        svc.delete_mod("a.zip")
    assert (mods / "a.zip").exists()
