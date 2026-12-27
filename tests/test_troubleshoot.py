import zipfile

import pytest

from modpaddock import mods_service as svc, troubleshoot


def enabled():
    return {m["filename"] for m in svc.scan_installed() if m["enabled"]}


def setup_mods(mods, count=7):
    for i in range(count):
        zipfile.ZipFile(mods / f"m{i}.zip", "w").close()
    svc.disable_mod("m0.zip")


@pytest.mark.parametrize("bad", ["a.zip", "m3.zip", "m6.zip"])
def test_finds_the_bad_mod_and_restores(env, bad):
    setup_mods(env[2])
    before = enabled()
    session = troubleshoot.start()
    assert not enabled()
    while session["stage"] != "done":
        session = troubleshoot.answer(bad in enabled(), session["round"])
    assert session["culprit"] == bad
    troubleshoot.finish(disable_culprit=True)
    assert enabled() == before - {bad}
    assert troubleshoot.status() is None


def test_not_a_mod_problem_and_cancel(env):
    before = enabled()
    session = troubleshoot.start()
    session = troubleshoot.answer(True, session["round"])
    assert (session["stage"], session["culprit"]) == ("done", None)
    troubleshoot.finish()
    assert enabled() == before


def test_double_answer_is_ignored(env):
    setup_mods(env[2])
    first = troubleshoot.start()["round"]
    troubleshoot.answer(False, first)
    with pytest.raises(ValueError):
        troubleshoot.answer(False, first)


def test_locked_file_can_be_retried_and_cancelled(env, monkeypatch):
    before = enabled()
    real = svc.shutil.move

    def locked(src, dest):
        if src.endswith("b.zip"):
            raise PermissionError("in use")
        return real(src, dest)

    monkeypatch.setattr(svc.shutil, "move", locked)
    with pytest.raises(PermissionError):
        troubleshoot.start()
    with pytest.raises(ValueError):
        troubleshoot.answer(False, 1)
    monkeypatch.setattr(svc.shutil, "move", real)
    troubleshoot.apply()
    assert not enabled()
    troubleshoot.finish()
    assert enabled() == before


def test_api(env):
    client = env[0]
    assert client.get("/api/troubleshoot").json() == {"session": None}
    session = client.post("/api/troubleshoot/start").json()["session"]
    assert client.post("/api/troubleshoot/start").status_code == 400
    r = client.post("/api/troubleshoot/answer", json={"broken": False, "round": session["round"]})
    assert r.json()["session"]["stage"] == "search"
    assert client.post("/api/troubleshoot/finish", json={}).json() == {"session": None}
    assert client.post("/api/troubleshoot/start", headers={"x-mp-token": "no"}).status_code == 403
