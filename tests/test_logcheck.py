import zipfile

from modpaddock import logcheck

LOG = """  1.0|E|DLSS| NGX init failed
  2.0|E|engine::BNGCefClient::OnResourceResponse| 404
  3.0|E|GELua.core_modmanager.initDB(chkDupli)| Duplicate mod id=abc
 Delete this old file [/mods/a.zip]
  4.0|D|x| fine
  5.0|E|GELua.extensions| failed in /lua/ge/extensions/bad.lua:3: oops
  6.0|E|GELua.other| something unrelated
"""


def test_errors_are_matched_to_mods(env):
    mods = env[2]
    with zipfile.ZipFile(mods / "b.zip", "w") as zf:
        zf.writestr("lua/ge/extensions/bad.lua", "x")
    (mods.parent / "beamng.log").write_text(LOG)
    data = env[0].get("/api/log-check").json()
    assert [m["filename"] for m in data["mods"]] == ["a.zip", "b.zip"]
    assert "Delete this one" in data["mods"][0]["errors"][0]
    assert data["other"] == ["GELua.other: something unrelated"]


def test_missing_log_is_explained(env):
    assert env[0].get("/api/log-check").status_code == 400


def test_continuation_lines_stay_with_their_error():
    assert "a.zip" in logcheck.parse(LOG)[0][1]
