import io
import zipfile

from PIL import Image

MATERIALS = '''{
 "paint_mat": {"mapTo": "body_paint", "instanceDiffuse": true,
   "Stages": [{"baseColorMap": "/vehicles/x/skin.png", "metallicFactor": 0.4, "roughnessFactor": 0.2}]},
 "king_glass": {"translucent": "1", "Stages": [{"diffuseColor": [1, 1, 1, 0.3],}]},
}'''
JBEAM = '''{"w": {"slotType": "main", "flexbodies": [["mesh","[group]:"],
  ["wheel",["a"],[],{"pos":{"x":1,"y":2,"z":3},"rot":{"x":0,"y":0,"z":180}}],
  {"scale":{"x":2,"y":2,"z":2}}, ["wheel",["b"],[],{"pos":{"x":-1,"y":"$bad","z":0}}],
  {"scale":""}, ["body",["c"]]]}}'''


def test_materials_textures_and_paints(env):
    client, _, mods, _ = env
    dds = io.BytesIO()
    Image.new("RGBA", (2048, 4), (255, 0, 0, 255)).save(dds, "DDS")
    with zipfile.ZipFile(mods / "car.zip", "w") as zf:
        zf.writestr("vehicles/x/main.materials.json", MATERIALS)
        zf.writestr("vehicles/x/skin.dds", dds.getvalue())
        zf.writestr("vehicles/x/info.json",
                    '{"defaultPaintName1": "Red", "paints": {"Blue": {"baseColor": [0,0,1,1]}, "Red": {"baseColor": [1,0,0,1]}}}')
        zf.writestr("vehicles/x/w.jbeam", JBEAM)
    q = {"filename": "car.zip"}
    data = client.get("/api/materials", params=q).json()
    paint = data["materials"]["body_paint"]
    # The material names a .png, but only the .dds was shipped.
    assert (paint["map"], paint["paintable"], paint["metalness"]) == ("vehicles/x/skin.dds", True, 0.4)
    glass = data["materials"]["king_glass"]
    assert (glass["translucent"], glass["opacity"], glass["map"]) == (True, 0.3, None)
    assert [p["name"] for p in data["paints"]] == ["Red", "Blue"]
    r = client.get("/api/texture", params={**q, "entry": paint["map"]})
    assert r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).size == (1024, 2)
    assert client.get("/api/texture", params={**q, "entry": "vehicles/x/w.jbeam"}).status_code == 404

    place = client.get("/api/parts", params=q).json()["parts"]["w"]["place"]
    assert place[0] == {"mesh": "wheel", "pos": [1, 2, 3], "rot": [0, 0, 180], "scale": [1, 1, 1]}
    assert place[1] == {"mesh": "wheel", "pos": [-1, 0, 0], "rot": [0, 0, 0], "scale": [2, 2, 2]}
    assert place[2] == {"mesh": "body"}
