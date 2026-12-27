import zipfile

import pytest

from modpaddock import mods_service as svc, state


def make(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def part(kind):
    return '{"p": {"slotType": "%s"}}' % kind


@pytest.fixture
def setup(env):
    client, tmp, mods, _ = env
    game = tmp / "game"
    make(game / "content/vehicles/pigeon.zip", {"vehicles/pigeon/stock.dds": "x"})
    state.mutate_state(lambda s: s.update(install_dir=str(game)))
    warnings = lambda: client.get("/api/dependencies").json()["warnings"]
    return mods, warnings


def test_parts_for_a_missing_or_disabled_vehicle(setup):
    mods, warnings = setup
    make(mods / "addon.zip", {"vehicles/truck/a.jbeam": part("bed")})
    make(mods / "stock_addon.zip", {"vehicles/pigeon/a.jbeam": part("bed")})
    make(mods / "chains.zip", {f"vehicles/{v}/a.jbeam": part("tire") for v in "xyz"})
    assert warnings() == {"addon.zip": ["Adds parts for 'truck', which is not installed"]}
    make(mods / "truck.zip", {"vehicles/truck/main.jbeam": part("main")})
    assert warnings() == {}
    svc.disable_mod("truck.zip")
    assert "which is disabled" in warnings()["addon.zip"][0]


def test_textures_only_in_a_disabled_mod(setup):
    mods, warnings = setup
    material = '{"m": {"Stages": [{"baseColorMap": "/vehicles/pigeon/%s.png"}]}}'
    make(mods / "skin.zip", {"vehicles/pigeon/skin/main.materials.json": material % "shared"})
    make(mods / "stock.zip", {"vehicles/pigeon/s/main.materials.json": material % "stock"})
    assert warnings() == {}
    make(mods / "pack.zip", {"vehicles/pigeon/shared.dds": "x"})
    assert warnings() == {}
    svc.disable_mod("pack.zip")
    assert list(warnings()) == ["skin.zip"]


def test_silent_without_the_game(env):
    make(env[2] / "addon.zip", {"vehicles/truck/a.jbeam": part("bed")})
    state.mutate_state(lambda s: s.update(install_dir=str(env[1] / "nowhere")))
    assert env[0].get("/api/dependencies").json() == {"warnings": {}}
