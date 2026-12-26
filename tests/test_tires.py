import zipfile

from modpaddock import mods_service as svc


def test_parts_mod_with_models_under_art(env):
    client, _, mods, _ = env
    with zipfile.ZipFile(mods / "chains.zip", "w") as zf:
        zf.writestr("art/snow/chain.dae", '<node id="n" name="chain_mesh">')
        zf.writestr("art/snow/other.dae", '<node id="n" name="unused">')
        zf.writestr("vehicles/common/chains/c.jbeam", "{}")
    q = {"filename": "chains.zip"}
    assert next(m for m in svc.scan_installed() if m["filename"] == "chains.zip")["has_model"]
    assert client.get("/api/models", params=q).json()["models"] == []
    found = client.post("/api/models/find", json={**q, "meshes": ["chain_mesh"]}).json()
    assert found == {"models": ["art/snow/chain.dae"]}
    assert client.get("/api/model", params={**q, "entry": "art/snow/chain.dae"}).status_code == 200
    # Maps and props with no vehicle parts get no preview button.
    with zipfile.ZipFile(mods / "prop.zip", "w") as zf:
        zf.writestr("art/shapes/rock.dae", "x")
    assert not next(m for m in svc.scan_installed() if m["filename"] == "prop.zip")["has_model"]
