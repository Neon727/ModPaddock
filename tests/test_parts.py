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
    assert part["slots"][0]["offset"] == [0.6, -1, 0.3]


def test_variables_set_positions(env):
    client, _, mods, _ = env
    part = '''{"car": {"slotType": "main",
      "variables": [["name","type","unit","category","default"], ["$track","range","m","x",0.2]],
      "slots": [["type","default","description"],["w","a","W",{"nodeOffset":{"x":"$=$track+0.5","y":"$track","z":"$nope"}}]],
      "flexbodies": [["mesh","g"],["body",[],[],{"pos":{"x":"$=__import__('os')","y":0,"z":0}}]]}}'''
    with zipfile.ZipFile(mods / "car.zip", "w") as zf:
        zf.writestr("vehicles/x/car.jbeam", part)
    car = client.get("/api/parts", params={"filename": "car.zip"}).json()["parts"]["car"]
    assert car["slots"][0]["offset"] == [0.7, 0.2, 0]
    assert car["place"][0]["pos"] == [0, 0, 0]
