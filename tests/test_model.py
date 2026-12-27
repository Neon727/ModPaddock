import zipfile

from modpaddock import mods_service as svc


def test_models_listed_and_served(env):
    client, _, mods, _ = env
    with zipfile.ZipFile(mods / "car.zip", "w") as zf:
        zf.writestr("vehicles/x/body.DAE", "<COLLADA/>")
        zf.writestr("art/prop.dae", "<COLLADA/>")
        zf.writestr("vehicles/x/secret.txt", "no")
    flags = {m["filename"]: m["has_model"] for m in svc.scan_installed()}
    assert flags == {"a.zip": False, "b.zip": False, "car.zip": True}
    q = {"filename": "car.zip"}
    assert client.get("/api/models", params=q).json()["models"] == ["vehicles/x/body.DAE"]
    assert client.get("/api/model", params={**q, "entry": "vehicles/x/body.DAE"}).text == "<COLLADA/>"
    for bad in ("vehicles/x/secret.txt", "levels/prop.dae", "../state.json"):
        assert client.get("/api/model", params={**q, "entry": bad}).status_code == 404


def test_viewer_files_served_as_javascript(env):
    client = env[0]
    for name in ("viewer.js", "three.module.js", "ColladaLoader.js", "parts.js"):
        r = client.get(f"/vendor/{name}")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]


def test_app_files_are_revalidated(env):
    client = env[0]
    for path in ("/", "/static/setup.css", "/static/tour.js", "/vendor/viewer.js"):
        assert client.get(path).headers["cache-control"] == "no-cache"
