"""New Emojify versions, published on the public releases repository, and updating in place.

Each install kind updates its own way: the AppImage replaces itself, deb/rpm go through the system's package
tool (pkexec asks for the password), the tar.gz runs its install.sh again. Every download is checked against
the .sha256 file published next to it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__

LATEST_API = "https://api.github.com/repos/Amariless/Emojify/releases/latest"
RELEASES_PAGE = "https://github.com/Amariless/Emojify/releases/latest"
OPT_DIR = "/opt/emojify"

# Asset name endings for each install kind.
ASSET_SUFFIX = {"appimage": "-x86_64.AppImage", "deb": "_amd64.deb", "rpm": ".x86_64.rpm", "tarball": "-linux.tar.gz"}


def _parse(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def is_newer(candidate: str, current: str = __version__) -> bool:
    return _parse(candidate) > _parse(current)


def _get(url: str, timeout: float = 15):
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "emojify", "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def latest_release(timeout: float = 15) -> dict:
    """{"version": "1.3.0", "assets": {name: url}}. Raises on network errors."""
    with _get(LATEST_API, timeout) as resp:
        data = json.load(resp)
    assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", []) if "name" in a}
    return {"version": str(data["tag_name"]).lstrip("v"), "assets": assets}


def latest_version(timeout: float = 15) -> str:
    """Version of the latest release, e.g. "1.0.1". Raises on network errors."""
    return latest_release(timeout)["version"]


# -- how this copy was installed -------------------------------------------------------------

def install_kind() -> str:
    """appimage | deb | rpm | tarball | windows | other (a checkout, the PKGBUILD, pip...)."""
    if sys.platform == "win32":
        return "windows"
    if os.environ.get("APPIMAGE"):
        return "appimage"
    exe = os.path.realpath(sys.executable)
    if exe.startswith(OPT_DIR + "/") or os.path.realpath(sys.argv[0] or "").startswith(OPT_DIR + "/"):
        if Path("/var/lib/dpkg/info/emojify.list").exists():
            return "deb"
        if shutil.which("rpm") and subprocess.run(["rpm", "-q", "emojify"], capture_output=True).returncode == 0:
            return "rpm"
    from . import paths

    if (paths.DATA_DIR / "app").is_dir() and Path(os.path.expanduser("~/.local/bin/emojify")).exists():
        return "tarball"
    return "other"


def can_update(kind: str | None = None) -> bool:
    return (kind or install_kind()) in ASSET_SUFFIX


def pick_asset(kind: str, assets: dict[str, str]) -> tuple[str, str] | None:
    suffix = ASSET_SUFFIX.get(kind)
    for name, url in assets.items():
        if suffix and name.endswith(suffix):
            return name, url
    return None


# -- download and apply ------------------------------------------------------------------------

def download(url: str, sha_url: str | None, dest: Path) -> Path:
    """Downloads to dest and checks the published SHA-256. Raises ValueError on a mismatch."""
    if not sha_url:
        raise ValueError("no .sha256 published for this file")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    digest = hashlib.sha256()
    with _get(url, 60) as resp, open(tmp, "wb") as out:
        while chunk := resp.read(1 << 16):
            digest.update(chunk)
            out.write(chunk)
    with _get(sha_url) as resp:
        expected = resp.read().decode().split()[0].lower()
    if digest.hexdigest() != expected:
        tmp.unlink(missing_ok=True)
        raise ValueError("the download doesn't match its SHA-256")
    os.replace(tmp, dest)
    return dest


def _privileged(*cmd: str) -> bool:
    """Runs a package tool as root through pkexec (graphical password prompt). False if not possible."""
    if shutil.which("pkexec") is None:
        return False
    return subprocess.run(["pkexec", *cmd]).returncode == 0


def apply(kind: str, file: Path) -> str:
    """Installs the downloaded file. Returns "restart" when the new version is in place, "opened" when the
    system's software installer was opened to finish it. Raises OSError on failure."""
    if kind == "appimage":
        target = Path(os.environ["APPIMAGE"])
        new = target.with_name(target.name + ".new")
        shutil.copyfile(file, new)
        os.chmod(new, 0o755)
        os.replace(new, target)  # the running copy keeps its mounted image until it quits
        file.unlink(missing_ok=True)
        return "restart"
    if kind == "deb":
        if shutil.which("apt-get") and _privileged("apt-get", "install", "-y", "--allow-downgrades", str(file)):
            return "restart"
        if _privileged("dpkg", "-i", str(file)):
            return "restart"
    elif kind == "rpm":
        for tool in (("dnf", "install", "-y"), ("zypper", "--non-interactive", "install", "--allow-unsigned-rpm"),
                     ("rpm", "-U", "--replacepkgs")):
            if shutil.which(tool[0]) and _privileged(*tool, str(file)):
                return "restart"
    elif kind == "tarball":
        import tarfile

        work = file.parent / "unpacked"
        shutil.rmtree(work, ignore_errors=True)
        with tarfile.open(file) as tar:
            tar.extractall(work, filter="data")
        script = next(work.glob("*/install.sh"), None)
        if script is None:
            raise OSError("install.sh missing in the download")
        env = {**os.environ, "EMOJIFY_UPDATING": "1"}  # no sudo prompt: the udev rule is already in place or not wanted
        if subprocess.run(["bash", str(script)], env=env, cwd=script.parent).returncode != 0:
            raise OSError("install.sh failed")
        shutil.rmtree(work, ignore_errors=True)
        return "restart"
    else:
        raise OSError(f"no updater for {kind}")
    # deb/rpm without pkexec (or cancelled): let the software installer handle the file.
    if shutil.which("xdg-open") and subprocess.run(["xdg-open", str(file)]).returncode == 0:
        return "opened"
    raise OSError("could not install the package")


def update_now() -> dict:
    """The whole update, run by `emojify --worker app-update`. Returns {"result": ..., "version": ...} or
    {"error": ...}."""
    from . import paths

    kind = install_kind()
    if not can_update(kind):
        return {"error": f"no updater for {kind}"}
    rel = latest_release()
    if not is_newer(rel["version"]):
        return {"result": "current", "version": rel["version"]}
    asset = pick_asset(kind, rel["assets"])
    if asset is None:
        return {"error": f"the release has no {ASSET_SUFFIX[kind]} file"}
    name, url = asset
    file = download(url, rel["assets"].get(name + ".sha256"), paths.CACHE_DIR / "update" / name)
    return {"result": apply(kind, file), "version": rel["version"], "file": str(file)}
