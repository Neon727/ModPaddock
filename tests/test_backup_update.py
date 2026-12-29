import json
import time

import pytest

from modpaddock import moddb, mods_service as svc

from test_moddb import write_db


def test_db_is_backed_up_once_per_burst_and_restored(env):
    mods = env[2]
    write_db(mods, a=True, b=True)
    original = (mods / "db.json").read_text()
    svc.disable_mod("a.zip")
    svc.disable_mod("b.zip")
    [backup] = moddb.list_backups()
    assert env[0].get("/api/db-backups").json()["items"] == [backup]
    assert env[0].post("/api/db-backups/restore", json={"name": backup}).status_code == 200
    assert (mods / "db.json").read_text() == original
    # The state being replaced is kept too, so a restore can be undone.
    assert len(moddb.list_backups()) == 2


def test_backups_are_limited_and_names_checked(env, monkeypatch):
    mods = env[2]
    for i in range(moddb.KEEP + 5):
        write_db(mods, **{f"m{i}": True})
        moddb.backup(mods, force=True)
    assert len(moddb.list_backups()) == moddb.KEEP
    with pytest.raises(ValueError):
        moddb.restore(mods, "../state.json")


def test_update_all_continues_past_a_failure(env, monkeypatch):
    items = [{"filename": n, "title": n, "outdated": n != "c.zip"} for n in ("a.zip", "b.zip", "c.zip")]
    monkeypatch.setattr(svc, "check_updates", lambda: items)
    seen = []

    def update(name, job):
        seen.append(name)
        if name == "a.zip":
            raise PermissionError("in use")

    monkeypatch.setattr(svc, "update_mod", update)
    client = env[0]
    job_id = client.post("/api/update-all").json()["job_id"]
    for _ in range(50):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        time.sleep(0.05)
    assert seen == ["a.zip", "b.zip"]
    assert job["message"] == "Updated 1 of 2. Failed: a.zip"
