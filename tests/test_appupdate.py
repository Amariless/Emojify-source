import hashlib
import io
import sys

import pytest

from emojify import appupdate

ASSETS = {
    "Emojify-1.3.0-x86_64.AppImage": "u/a", "Emojify-1.3.0-x86_64.AppImage.sha256": "u/a.sha",
    "emojify_1.3.0_amd64.deb": "u/d", "emojify-1.3.0-1.x86_64.rpm": "u/r",
    "emojify-1.3.0-linux.tar.gz": "u/t", "Emojify-1.3.0-x86_64.AppImage.zsync": "u/z",
}


def test_versions():
    assert appupdate.is_newer("1.3.0", "1.2.1")
    assert appupdate.is_newer("v1.10.0", "1.9.9")
    assert not appupdate.is_newer("1.2.1", "1.2.1")


@pytest.mark.parametrize("kind, name", [
    ("appimage", "Emojify-1.3.0-x86_64.AppImage"), ("deb", "emojify_1.3.0_amd64.deb"),
    ("rpm", "emojify-1.3.0-1.x86_64.rpm"), ("tarball", "emojify-1.3.0-linux.tar.gz"),
])
def test_each_kind_picks_its_own_file(kind, name):
    assert appupdate.pick_asset(kind, ASSETS)[0] == name
    assert appupdate.can_update(kind)


def test_no_updater_for_a_checkout():
    assert not appupdate.can_update("other")
    assert appupdate.pick_asset("other", ASSETS) is None


@pytest.mark.skipif(sys.platform == "win32", reason="Linux only")
def test_appimage_is_detected(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/tmp/Emojify.AppImage")
    assert appupdate.install_kind() == "appimage"


def _fake_get(files):
    def get(url, timeout=15):
        return io.BytesIO(files[url])
    return get


def test_download_checks_the_sha256(monkeypatch, tmp_path):
    body = b"new version"
    good = hashlib.sha256(body).hexdigest().encode() + b"  Emojify.AppImage\n"
    monkeypatch.setattr(appupdate, "_get", _fake_get({"u/a": body, "u/a.sha": good, "u/bad": b"0" * 64}))
    out = appupdate.download("u/a", "u/a.sha", tmp_path / "Emojify.AppImage")
    assert out.read_bytes() == body
    with pytest.raises(ValueError):
        appupdate.download("u/a", "u/bad", tmp_path / "x.AppImage")
    assert not (tmp_path / "x.AppImage").exists() and not (tmp_path / "x.AppImage.part").exists()
    with pytest.raises(ValueError):
        appupdate.download("u/a", None, tmp_path / "y.AppImage")


@pytest.mark.skipif(sys.platform == "win32", reason="Linux only")
def test_appimage_replaces_itself(monkeypatch, tmp_path):
    target = tmp_path / "Emojify.AppImage"
    target.write_bytes(b"old")
    new = tmp_path / "dl"
    new.write_bytes(b"new")
    monkeypatch.setenv("APPIMAGE", str(target))
    assert appupdate.apply("appimage", new) == "restart"
    assert target.read_bytes() == b"new" and target.stat().st_mode & 0o111
