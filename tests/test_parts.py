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
