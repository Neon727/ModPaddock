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


def test_silent_without_the_game(env):
    make(env[2] / "addon.zip", {"vehicles/truck/a.jbeam": part("bed")})
    state.mutate_state(lambda s: s.update(install_dir=str(env[1] / "nowhere")))
    assert env[0].get("/api/dependencies").json() == {"warnings": {}}


def addon(*meshes, slot="core_slot"):
    rows = "".join(f'["{m}", []],' for m in meshes)
    return '{"a": {"slotType": "%s", "flexbodies": [["mesh","g"], %s]}}' % (slot, rows)


def dae(*names):
    return "".join(f'<node id="n" name="{n}">' for n in names)


def test_core_mod_not_installed(setup):
    mods, warnings = setup
    make(mods / "addon.zip", {"vehicles/pigeon/a.jbeam": addon("x", "y", "z")})
    found = warnings()["addon.zip"]
    assert "slot for its parts (core_slot)" in found[0]
    assert "3 3D models" in found[1]
    core = '{"c": {"slotType": "main", "slots": [["type","default"],["core_slot","a"]]}}'
    make(mods / "core.zip", {"vehicles/pigeon/c.jbeam": core, "vehicles/pigeon/c.dae": dae("x", "y", "z")})
    assert warnings() == {}
    svc.disable_mod("core.zip")
    assert all("which is disabled" in w for w in warnings()["addon.zip"])


def test_stray_or_compiled_models_stay_quiet(setup):
    mods, warnings = setup
    game_slot = '{"s": {"slotType": "main", "slots": [["type","default"],["core_slot",""]]}}'
    make(mods / "base.zip", {"vehicles/pigeon/s.jbeam": game_slot})
    make(mods / "one.zip", {"vehicles/pigeon/a.jbeam": addon("x", "typo"), "vehicles/pigeon/a.dae": dae("x")})
    make(mods / "packed.zip", {"vehicles/pigeon/b.jbeam": addon("p", "q", "r"), "vehicles/pigeon/b.cdae": "x"})
    assert warnings() == {}


def test_unreadable_game_models_stay_quiet(setup, tmp_path):
    mods, warnings = setup
    make(tmp_path / "game/content/vehicles/common.zip", {"vehicles/common/w.cdae": "x"})
    make(mods / "addon.zip", {"vehicles/pigeon/a.jbeam": addon("x", "y", "z", slot="bed")})
    assert warnings() == {}
