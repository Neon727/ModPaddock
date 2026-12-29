import json

from modpaddock import mods_service as svc


def write_db(mods, **active):
    entries = {name: {"fullpath": f"/mods/{name}.zip", "active": value, "keep": "me"}
               for name, value in active.items()}
    (mods / "db.json").write_text(json.dumps({"header": {"version": 1.1}, "mods": entries}))


def enabled():
    return {m["filename"]: m["enabled"] for m in svc.scan_installed()}


def read_db(mods):
    return json.loads((mods / "db.json").read_text())


def test_game_flag_is_read(env):
    write_db(env[2], a=False, b=True)
    assert enabled() == {"a.zip": False, "b.zip": True}


def test_toggling_sets_the_flag_without_moving(env):
    mods = env[2]
    write_db(mods, a=True, b=True)
    svc.disable_mod("a.zip")
    assert (mods / "a.zip").exists()
    data = read_db(mods)
    assert data["mods"]["a"] == {"fullpath": "/mods/a.zip", "active": False, "keep": "me"}
    assert data["header"] == {"version": 1.1}
    svc.enable_mod("a.zip")
    assert enabled()["a.zip"] and read_db(mods)["mods"]["a"]["active"] is True


def test_older_moved_mods_and_unknown_mods(env):
    mods, off = env[2], env[3]
    # Not in db.json yet, so the file is moved as before.
    svc.disable_mod("a.zip")
    assert (off / "a.zip").exists()
    write_db(mods, a=False, b=True)
    svc.enable_mod("a.zip")
    assert (mods / "a.zip").exists() and enabled()["a.zip"]


def test_damaged_db_is_left_alone(env):
    mods = env[2]
    (mods / "db.json").write_text("{broken")
    assert enabled()["a.zip"]
    svc.disable_mod("a.zip")
    assert (mods / "db.json").read_text() == "{broken"
