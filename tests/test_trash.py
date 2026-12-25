import json
import zipfile

import pytest

from modpaddock import mods_service as svc, state, trash


def test_delete_writes_note(env):
    state.mutate_state(lambda s: s.update(installed={"a.zip": {"repo_id": 7}}))
    svc.delete_mod("a.zip")
    [note] = trash.TRASH_DIR.glob("*.json")
    data = json.loads(note.read_text())
    assert (data["filename"], data["subdir"], data["enabled"]) == ("a.zip", "", True)
    assert data["meta"]["repo_id"] == 7


def test_same_name_twice_keeps_both(env):
    mods = env[2]
    for _ in range(2):
        (mods / "c.zip").write_bytes(b"x")
        svc.delete_mod("c.zip")
    assert len(list(trash.TRASH_DIR.glob("*c.zip"))) == 2


def test_note_failure_still_trashes(env, monkeypatch):
    def fail(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(trash.Path, "write_text", fail)
    path = env[2] / "a.zip"
    dest = trash.put(path, subdir="", enabled=True, meta={})
    assert dest.exists() and not path.exists()


def _make(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    zipfile.ZipFile(path, "w").close()


@pytest.mark.parametrize("root, sub", [("mods", ""), ("mods", "repo"), ("off", "")])
def test_round_trip(env, root, sub):
    path = env[1] / root / sub / "c.zip"
    _make(path)
    state.mutate_state(lambda s: s.update(installed={"c.zip": {"repo_id": 7}}))
    svc.delete_mod("c.zip")
    [item] = trash.list_items()
    assert item["has_note"]
    assert trash.restore(item["id"]) == "c.zip"
    assert path.exists()
    assert state.load_state()["installed"]["c.zip"]["repo_id"] == 7
    assert not list(trash.TRASH_DIR.iterdir())


@pytest.mark.parametrize("where", ["mods", "off", "off/unpacked"])
def test_clash_refuses(env, where):
    svc.delete_mod("a.zip")
    other = env[1] / where / "a.zip"
    _make(other)
    [item] = trash.list_items()
    with pytest.raises(FileExistsError):
        trash.restore(item["id"])
    assert other.exists() and (trash.TRASH_DIR / item["id"]).exists()


@pytest.mark.parametrize("note", [None, "{bad", '{"subdir": "../x", "enabled": false}'])
def test_legacy_or_bad_note(env, note):
    name = "20260101000000_old.zip"
    _make(trash.TRASH_DIR / name)
    if note:
        (trash.TRASH_DIR / (name + ".json")).write_text(note)
    [item] = trash.list_items()
    assert (item["has_note"], item["subdir"], item["enabled"]) == (False, "", True)
    trash.restore(name)
    assert (env[2] / "old.zip").exists()
    assert "old.zip" not in state.load_state()["installed"]


@pytest.mark.parametrize("bad", ["../state.json", "x.zip", ""])
def test_bad_id(env, bad):
    with pytest.raises(ValueError):
        trash.restore(bad)


def test_failed_move_keeps_note(env, monkeypatch):
    svc.delete_mod("a.zip")
    [item] = trash.list_items()

    def fail(*a):
        raise PermissionError("locked")

    monkeypatch.setattr(trash.shutil, "move", fail)
    with pytest.raises(PermissionError):
        trash.restore(item["id"])
    assert len(list(trash.TRASH_DIR.iterdir())) == 2


def test_unconfigured(env):
    svc.delete_mod("a.zip")
    [item] = trash.list_items()
    state.mutate_state(lambda s: s.update(mods_dir=None, game_dir=None))
    with pytest.raises(ValueError):
        trash.restore(item["id"])
    assert (trash.TRASH_DIR / item["id"]).exists()


def test_newest_first(env):
    for stamp in ("20260101000000", "20260301000000", "20260201000000"):
        _make(trash.TRASH_DIR / f"{stamp}_m.zip")
    assert [i["id"][:6] for i in trash.list_items()] == ["202603", "202602", "202601"]


def test_api(env):
    client = env[0]
    svc.delete_mod("a.zip")
    [item] = client.get("/api/trash").json()["items"]
    post = lambda i, **k: client.post("/api/trash/restore", json={"id": i}, **k).status_code
    assert post(item["id"], headers={"x-mp-token": "no"}) == 403
    assert post("../x") == 400
    assert post("20200101000000_none.zip") == 404
    _make(env[2] / "a.zip")
    assert post(item["id"]) == 409
    (env[2] / "a.zip").unlink()
    assert post(item["id"]) == 200
