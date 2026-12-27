import json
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


def page(resource, message=""):
    return {"mod_info/X/info.json": json.dumps({"resource_id": resource, "message": message})}


@pytest.mark.parametrize("message, expected", [
    ("Requires [URL='https://www.beamng.com/resources/core-pack.55/']Core Pack[/URL] to work.", "Core Pack"),
    ("Most configs use the BrdRacing Wheelpack. It is recommended to install that pack.", "Its page says"),
    ("\u041d\u0430\u0431\u043e\u0440 Wheelpack \u0438\u0441\u043f\u043e\u043b\u044c\u0437\u0443\u0435\u0442\u0441\u044f.", "Its page says"),
    ("No other mods are required.", None),
    ("Optional: you need the sound pack for horns.", None),
    ("You need to clear the cache.", None),
])
def test_download_page_requests(env, message, expected):
    make(env[2] / "car.zip", page(1, message))
    warnings = env[0].get("/api/dependencies").json()["warnings"]
    if expected:
        assert expected in warnings["car.zip"][0]
    else:
        assert warnings == {}


def test_linked_requirement_that_is_installed(env):
    make(env[2] / "car.zip", page(1, "Requires [URL=https://www.beamng.com/resources/core.55/]Core[/URL] mod."))
    make(env[2] / "core.zip", page(55))
    assert env[0].get("/api/dependencies").json()["warnings"] == {}
    svc.disable_mod("core.zip")
    assert "which is disabled" in env[0].get("/api/dependencies").json()["warnings"]["car.zip"][0]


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
