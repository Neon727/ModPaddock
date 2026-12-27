import zipfile

from modpaddock import jbeam

CAR = '''{
// comments, missing and trailing commas are normal in jbeam
"car": {
  "information": {"name": "My Car"}
  "slotType": "main",
  "slots": [["type","default","description"] ["hood","hood_a","Hood"],],
  "flexbodies": [["mesh","[group]:"] ["body",["g"]] {"x":1}]
},
"hood_a": {"slotType": "hood" "information":{"name":"Stock Hood"},
  "flexbodies": [["mesh","[group]:"],["hood_mesh",["g"]]]},
"hood_b": {"slotType": "hood", "slots2": [["name","allowTypes","denyTypes","default","description"],["scoop",["scoop"],[],"","Scoop"]],
  "props": [["func","mesh"],["rpm","needle"],["x","SPOTLIGHT"]]}
}'''


def test_parts_read_from_jbeam(env):
    client, _, mods, _ = env
    with zipfile.ZipFile(mods / "car.zip", "w") as zf:
        zf.writestr("vehicles/x/car.jbeam", CAR)
        zf.writestr("vehicles/x/info.json", '{"default_pc": "sport"}')
        zf.writestr("vehicles/x/sport.pc", '{"parts": {"hood": "hood_b"}}')
    data = client.get("/api/parts", params={"filename": "car.zip"}).json()
    parts = data["parts"]
    assert parts["car"]["slots"] == [{"type": "hood", "allow": ["hood"], "default": "hood_a", "label": "Hood"}]
    assert parts["car"]["meshes"] == ["body"]
    assert parts["hood_b"]["slots"][0]["label"] == "Scoop"
    assert parts["hood_b"]["meshes"] == ["needle"]
    assert data["chosen"] == {"hood": "hood_b"}


def test_broken_file_is_skipped():
    assert jbeam.loads('{"a": [1 2') is None


def test_translated_names_and_slot_offsets():
    part = jbeam._part("pigeon", {
        "information": {"name": {"txt": "ui.x.name.BRAND BRAND", "ctx": {
            "brand1": "ui.vehicleconfig.brand.Ibishu", "brand2": "ui.vehicleconfig.model.Pigeon"}}},
        "slots": [["type", "default", "description"],
                  ["wheel", "w", "ui.slot.Wheels", {"nodeOffset": {"x": 0.6, "y": -1, "z": 0.3}}]],
    })
    assert part["name"] == "Ibishu Pigeon"
    assert part["slots"][0]["label"] == "Wheels"
    assert part["slots"][0]["options"] == {"nodeOffset": {"x": 0.6, "y": -1, "z": 0.3}}


def test_parts_keep_variables_options_and_bounds():
    part = jbeam._part("p", {
        "slotType": "main",
        "variables": [["name", "type", "unit", "category", "default"], ["$track", "range", "m", "x", 0.2]],
        "nodes": [["id", "posX", "posY", "posZ"], ["a", -1, -2, 0], ["b", 1, 2, 1], {"group": "g"}],
        "flexbodies": [["mesh", "g"], {"nodeMove": {"x": 1, "y": 0, "z": 0}}, ["body", []]],
        "props": [["func", "mesh"], ["rpm", "needle"]],
    })
    assert part["vars"] == {"$track": 0.2}
    assert part["bounds"] == [-1, -2, 0, 1, 2, 1]
    assert part["place"] == [{"mesh": "body", "nodeMove": {"x": 1, "y": 0, "z": 0}}, {"mesh": "needle", "prop": True}]


def test_variable_defaults_are_clamped_like_the_game():
    header = ["name", "type", "unit", "category", "default", "min", "max"]
    part = jbeam._part("p", {"variables": [
        header, ["$a", "range", "m", "x", 0.5, -0.01, 0.03], ["$b", "range", "", "x", 1, 1.015, 0.985]]})
    assert part["vars"] == {"$a": 0.03, "$b": 1}


def test_parts_keep_components():
    part = jbeam._part("p", {"components": {"six_wheel_offset": {"x": 0, "y": 0.9872, "z": 0}}})
    assert part["components"]["six_wheel_offset"]["y"] == 0.9872
