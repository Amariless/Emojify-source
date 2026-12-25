"""Things that went wrong in real use: damaged files, full disks, other programs copying at the same time,
keyboards that disappear, desktop tools that don't answer."""

import json
import os
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEventLoop, QMimeData, QObject, QSocketNotifier, QTimer, Signal
from PySide6.QtWidgets import QApplication

from emojify import config, paths, state

linux_only = pytest.mark.skipif(sys.platform == "win32", reason="Linux only")


@pytest.fixture
def app():
    yield QApplication.instance() or QApplication([])


def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


# -- files -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("damage", [lambda raw: raw[:-30], lambda raw: b"[]", lambda raw: b"\xff\xfe" + raw])
def test_damaged_state_is_kept_aside(tmp_path, damage):
    """Half-written favorites used to load as empty, and the next emoji used wiped them for good."""
    path = tmp_path / "state.json"
    state.save(state.State(favorites=["🐙"], texts=["mi firma"]), path)
    damaged = damage(path.read_bytes())
    path.write_bytes(damaged)
    st = state.load(path)
    st.record("😀", 36)
    state.save(st, path)
    assert (tmp_path / "state.json.damaged").read_bytes() == damaged
    assert json.loads(path.read_text(encoding="utf-8"))["recents"] == ["😀"]


@pytest.mark.parametrize("extra", ["\nbroken = = 1\n".encode(), b'\nx = "\xe9"\n'])
def test_config_with_a_typo_survives_a_save(tmp_path, extra):
    path = tmp_path / "config.toml"
    cfg = config.Config()
    cfg.general.shortcut = "Ctrl+Alt+E"
    config.save(cfg, path)
    path.write_bytes(path.read_bytes() + extra)
    mine = path.read_bytes()
    assert not config.readable(path)
    config.save(config.load(path), path)
    assert (tmp_path / "config.toml.damaged").read_bytes() == mine
    assert config.readable(path)


def test_disk_full_is_reported_and_not_fatal(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    state.save(state.State(favorites=["🐙"]), path)
    before = path.read_bytes()
    seen = []
    monkeypatch.setattr(paths, "on_write_error", seen.append)

    def full(*_args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(paths.os, "replace", full)
    assert not state.save(state.State(), path)
    assert not config.save(config.Config(), tmp_path / "config.toml")
    assert [exc.errno for exc in seen] == [28, 28]
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]  # no .tmp left


@linux_only
def test_symlinked_config_stays_a_symlink(tmp_path):
    real, link = tmp_path / "dotfiles.toml", tmp_path / "config.toml"
    config.save(config.Config(), real)
    link.symlink_to(real)
    cfg = config.Config()
    cfg.window.columns = 11
    config.save(cfg, link)
    assert link.is_symlink() and config.load(real).window.columns == 11
