import io
import zipfile

from PIL import Image

from modpaddock import gameassets, state


def _zip(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def test_addon_mod_uses_game_files(env):
    client, tmp, mods, _ = env
    game = tmp / "BeamNG.drive"
    tex = io.BytesIO()
    Image.new("RGB", (4, 4)).save(tex, "DDS")
    _zip(game / "content/vehicles/common.zip", {
        "vehicles/common/wheels.dae": '<node id="a" name="steelwheel">',
        "vehicles/common/other.dae": '<node id="b" name="unrelated">',
        "vehicles/common/glass.dds": tex.getvalue(),
        "vehicles/common/main.materials.json": '{"glass": {"translucent": true, "Stages": [{"baseColorMap": "/vehicles/common/glass.dds"}]}}',
    })
    _zip(game / "content/vehicles/pigeon.zip", {
        "vehicles/pigeon/body.dae": "<x/>",
        "vehicles/pigeon/p.jbeam": '{"pigeon": {"slotType": "main", "slots": [["type","default"],["bed","stock_bed"]]},'
                                   ' "stock_bed": {"slotType": "bed"}}',
    })
    _zip(mods / "wide.zip", {
        "vehicles/pigeon/wide.dae": "<x/>",
        "vehicles/pigeon/wide.jbeam": '{"wide_bed": {"slotType": "bed"}}',
    })
    state.mutate_state(lambda s: s.update(install_dir=str(game)))
    q = {"filename": "wide.zip"}

    listed = client.get("/api/models", params=q).json()
    assert listed == {"models": ["vehicles/pigeon/body.dae", "vehicles/pigeon/wide.dae"],
                      "own": ["vehicles/pigeon/wide.dae"], "game": True}
    found = client.post("/api/models/find", json={**q, "meshes": ["steelwheel"]}).json()
    assert found == {"models": ["vehicles/common/wheels.dae"]}
    assert client.get("/api/model", params={**q, "entry": found["models"][0]}).status_code == 200

    parts = client.get("/api/parts", params=q).json()
    assert {"pigeon", "stock_bed", "wide_bed"} <= set(parts["parts"])
    assert parts["chosen"] == {"bed": "wide_bed"}

    glass = client.get("/api/materials", params=q).json()["materials"]["glass"]
    assert glass["map"] == "vehicles/common/glass.dds"
    assert client.get("/api/texture", params={**q, "entry": glass["map"]}).status_code == 200


def test_finds_steam_library_on_another_drive(tmp_path, monkeypatch):
    library = tmp_path / "lib"
    install = library / "steamapps/common/BeamNG.drive"
    (install / "content/vehicles").mkdir(parents=True)
    vdf = tmp_path / "pf/Steam/steamapps/libraryfolders.vdf"
    vdf.parent.mkdir(parents=True)
    vdf.write_text(f'"libraryfolders" {{ "0" {{ "path" "{str(library).replace(chr(92), chr(92) * 2)}" }} }}')
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "pf"))
    assert gameassets.find_install() == install
    assert gameassets.find_install(str(tmp_path)) is None
