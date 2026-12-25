import io
import json
import zipfile

import pytest

from modpaddock import mods_service as svc, trash


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def add(client, name, data, **params):
    return client.post("/api/add", params={"filename": name, **params}, content=data)


@pytest.mark.parametrize("files, title, thumb", [
    ({"mod_info/M1/info.json": '{"title": "Nice Car", "username": "bo"}',
      "mod_info/M1/icon.jpg": "IMG"}, "Nice Car", b"IMG"),
    ({"vehicles/x/info.json": '{"Brand": "Acme", "Name": "Rocket", /* c */}',
      "vehicles/x/default.jpg": "CAR"}, "Acme Rocket", b"CAR"),
    ({"levels/y/info.json": '{"title": "Big Island", "previews": ["p.png",],}',
      "levels/y/p.png": "MAP"}, "Big Island", b"MAP"),
    ({"levels/y/info.json": '{"title": "levels.y.info.title"}'}, "n", None),
])
def test_name_and_thumbnail(env, files, title, thumb):
    client = env[0]
    assert add(client, "n.zip", make_zip(files)).status_code == 200
    mod = next(m for m in svc.scan_installed() if m["filename"] == "n.zip")
    assert mod["title"] == title
    if thumb is None:
        assert not mod["image_url"]
    else:
        assert client.get(mod["image_url"]).content == thumb


def test_taken_then_overwrite(env):
    client, _, mods, off = env
    svc.disable_mod("a.zip")
    data = make_zip({"new.txt": "new"})
    r = add(client, "a.zip", data)
    assert (r.status_code, r.json()["detail"]) == (409, "Cannot add file: filename already taken")
    assert add(client, "a.zip", data, overwrite=True).status_code == 200
    assert (off / "a.zip").read_bytes() == data and not (mods / "a.zip").exists()
    assert len(trash.list_items()) == 1


@pytest.mark.parametrize("name, data", [("x.zip", b"junk"), ("../x.zip", make_zip({})), ("x.rar", b"")])
def test_rejects(env, name, data):
    client, tmp, mods, _ = env
    assert add(client, name, data).status_code == 400
    assert sorted(p.name for p in mods.iterdir()) == ["a.zip", "b.zip"]
    assert not (tmp / "x.zip").exists()
