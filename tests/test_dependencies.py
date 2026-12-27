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
    stock = '{"s": {"slotType": "main", "slots": [["type","default"],["bed",""]]}}'
    make(game / "content/vehicles/pigeon.zip", {
        "vehicles/pigeon/stock.dds": "x", "vehicles/pigeon/s.jbeam": stock, "vehicles/pigeon/s.dae": "x"})
    state.mutate_state(lambda s: s.update(install_dir=str(game)))
    warnings = lambda: client.get("/api/dependencies").json()["warnings"]
    return mods, warnings


def test_parts_for_a_missing_or_disabled_vehicle(setup):
    mods, warnings = setup
    make(mods / "addon.zip", {"vehicles/truck/a.jbeam": part("bed")})
    make(mods / "stock_addon.zip", {"vehicles/pigeon/a.jbeam": part("bed")})
    make(mods / "chains.zip", {f"vehicles/{v}/a.jbeam": part("tire") for v in "xyz"})
    assert warnings() == {"addon.zip": ["Adds parts for 'truck', which is not installed"]}
    truck = '{"t": {"slotType": "main", "slots": [["type","default"],["bed",""]]}}'
    make(mods / "truck.zip", {"vehicles/truck/main.jbeam": truck})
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


def test_file_checks_are_silent_without_the_game(env):
    make(env[2] / "addon.zip", {"vehicles/truck/a.jbeam": part("bed")})
    state.mutate_state(lambda s: s.update(install_dir=str(env[1] / "nowhere")))
    assert env[0].get("/api/dependencies").json() == {"warnings": {}}


def test_setups_naming_parts_nobody_has(setup):
    mods, warnings = setup
    make(mods / "car.zip", {
        "vehicles/pigeon/a.jbeam": '{"mine": {"slotType": "bed"}}',
        "vehicles/pigeon/one.pc": '{"parts": {"main": "s", "bed": "mine", "e": "none", "f": ""}}',
        "vehicles/pigeon/two.pc": '{"partsTree": {"chosenPartName": "s", "children": {"e": {"chosenPartName": "core_v8"}}}}',
    })
    assert warnings()["car.zip"] == ["1 of 2 saved setups use parts you don't have (1 part, e.g. core_v8)"]
    make(mods / "core.zip", {"vehicles/common/c.jbeam": '{"core_v8": {"slotType": "e"}}'})
    assert "car.zip" not in warnings()
    svc.disable_mod("core.zip")
    assert "from core, which is disabled" in warnings()["car.zip"][0]
