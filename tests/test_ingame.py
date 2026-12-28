import zipfile

import pytest

from modpaddock import ingame, state

GAME = {"repository.html": "<div>GAME SCREEN</div>", "filter.html": "<div>GAME FILTER</div>",
        "repository.js": "angular.module('beamng.stuff')\n.value('x', 1)"}

MODS = {"local.html": "<div>GAME MODS</div>", "filter.html": "<div>GAME MODS FILTER</div>",
        "modmanager.js": "angular.module('beamng.stuff')\n.controller('ModManagerController', function () {})"}


@pytest.fixture
def game(env):
    client, tmp, mods, _ = env
    folder = tmp / "game" / "ui" / "modules" / "repository"
    folder.mkdir(parents=True)
    (tmp / "game/content/vehicles").mkdir(parents=True)
    for name, text in GAME.items():
        (folder / name).write_text(text)
    manager = folder.parent / "modmanager"
    manager.mkdir()
    for name, text in MODS.items():
        (manager / name).write_text(text)
    state.mutate_state(lambda s: s.update(install_dir=str(tmp / "game")))
    return client, folder, mods / ingame.NAME


def test_setting_builds_and_removes_the_mod(game):
    client, _folder, mod = game
    assert client.post("/api/settings", json={"replace_repo": True}).status_code == 200
    with zipfile.ZipFile(mod) as zf:
        screen = zf.read("ui/modules/repository/repository.html").decode()
        assert "GAME SCREEN" in screen and "ModPaddockRepoController" in screen
        assert zf.read("ui/modules/repository/repository.js").decode().startswith("angular.module")
        # Every screen must really contain the original it falls back to.
        for name in ("repository/repository.html", "repository/filter.html", "modmanager/local.html"):
            assert "ORIGINAL" not in zf.read("ui/modules/" + name).decode()
        assert "GAME FILTER" in zf.read("ui/modules/repository/filter.html").decode()
        assert "GAME MODS" in zf.read("ui/modules/modmanager/local.html").decode()
        assert "GAME MODS FILTER" in zf.read("ui/modules/modmanager/filter.html").decode()
        assert "STYLE" not in zf.read("ui/modules/modmanager/local.html").decode()
        assert "local PORT = 8765" in zf.read("lua/ge/extensions/modpaddock/repo.lua").decode()
    assert client.get("/api/settings").json()["replace_repo"] is True
    client.post("/api/settings", json={"replace_repo": False})
    assert not mod.exists()


def test_game_update_rebuilds_or_removes(game):
    client, folder, mod = game
    client.post("/api/settings", json={"replace_repo": True})
    (folder / "repository.html").write_text("<div>NEW SCREEN</div>")
    ingame.refresh()
    with zipfile.ZipFile(mod) as zf:
        assert "NEW SCREEN" in zf.read("ui/modules/repository/repository.html").decode()
    (folder / "repository.js").write_text("something else entirely")
    with pytest.raises(ValueError):
        ingame.refresh()
    assert not mod.exists()


def test_unknown_game_is_refused(env):
    state.mutate_state(lambda s: s.update(install_dir=str(env[1] / "nowhere")))
    assert env[0].post("/api/settings", json={"replace_repo": True}).status_code == 400
    assert env[0].get("/api/settings").json()["replace_repo"] is False


def test_screen_templates_are_well_formed():
    for name in ("screen.html", "filter.html", "local.html", "mods-filter.html", "styles.html"):
        text = (ingame.HERE / name).read_text(encoding="utf-8")
        for tag in ("div", "style"):
            assert text.count(f"<{tag}") == text.count(f"</{tag}>"), f"{name}: <{tag}>"
