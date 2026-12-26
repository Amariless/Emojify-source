"""End-to-end check on a real Windows desktop (GitHub Actions runner).

Starts a test "chat" window that logs what it receives and "sends" on Enter (like WhatsApp),
starts Emojify, and types like a user: Win+. , a search, Enter, five fast Enters, Esc.
The chat must receive the emojis and must never get an Enter while the picker is open.
Then a second window takes the focus with the picker open: the emoji must not be written there.

Usage: python tools/win_e2e.py OUT_DIR EMOJIFY_COMMAND...
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import textwrap
import time
from ctypes import wintypes
from pathlib import Path

OUT = Path(sys.argv[1]).resolve()
CMD = sys.argv[2:]
OUT.mkdir(parents=True, exist_ok=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

TARGET = textwrap.dedent(f"""
    import sys
    from pathlib import Path
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QPlainTextEdit
    OUT = Path({str(OUT)!r})
    title, name = sys.argv[1:]
    class Chat(QPlainTextEdit):
        def keyPressEvent(self, e):
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                with open(OUT / (name + "-sent.txt"), "a", encoding="utf-8") as f:
                    f.write(self.toPlainText() + "\\n")
                self.clear()
                return
            super().keyPressEvent(e)
    app = QApplication(sys.argv)
    w = Chat()
    w.setWindowTitle(title)
    w.textChanged.connect(lambda: (OUT / (name + ".txt")).write_text(w.toPlainText(), encoding="utf-8"))
    w.resize(500, 200)
    w.move(40, 40)
    w.show()
    app.exec()
""")


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


VK = {"win": 0x5B, "shift": 0xA0, "alt": 0x12, "enter": 0x0D, "esc": 0x1B, "period": 0xBE, "space": 0x20}


def key(vk: int, up: bool = False) -> None:
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = 0x2 if up else 0
    if vk in (0x5B, 0x5C):
        flags |= 0x1  # extended
    inp = INPUT(type=1, ki=KEYBDINPUT(vk, scan, flags, 0, 0))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tap(*names: str, hold: float = 0.03, gap: float = 0.03) -> None:
    for n in names:
        vk = VK.get(n) or ord(n.upper())
        key(vk)
        time.sleep(hold)
        key(vk, True)
        time.sleep(gap)


def combo(*names: str) -> None:
    vks = [VK.get(n) or ord(n.upper()) for n in names]
    for vk in vks:
        key(vk)
        time.sleep(0.03)
    for vk in reversed(vks):
        key(vk, True)
        time.sleep(0.03)


def screenshot(name: str) -> None:
    try:
        from PIL import ImageGrab

        ImageGrab.grab().save(OUT / f"{name}.png")
    except Exception as exc:
        print("screenshot failed:", exc)


def focus(title: str) -> bool:
    hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        return False
    key(VK["alt"])  # lets SetForegroundWindow through the foreground lock
    user32.SetForegroundWindow(hwnd)
    key(VK["alt"], True)
    time.sleep(0.3)
    return user32.GetForegroundWindow() == hwnd


def read(name: str) -> str:
    p = OUT / name
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


# The windowed exe has no stdout: its debug log goes to the data folder.
APP_LOG = Path(os.environ["LOCALAPPDATA"]) / "Emojify" / "debug.log"


def daemon_log() -> str:
    text = read("daemon.log")
    if APP_LOG.exists():
        text += APP_LOG.read_text(encoding="utf-8", errors="replace")
    return text


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    for f in ("chat.txt", "chat-sent.txt", "popup.txt", "popup-sent.txt"):
        (OUT / f).unlink(missing_ok=True)
    APP_LOG.unlink(missing_ok=True)
    # Own config folder, in "keep open" mode: every Enter inserts and none may reach the chat.
    appdata = OUT / "appdata"
    (appdata / "Emojify").mkdir(parents=True, exist_ok=True)
    (appdata / "Emojify" / "config.toml").write_text("[general]\nclose_on_select = false\n", encoding="utf-8")
    env = dict(os.environ, EMOJIFY_DEBUG="1", APPDATA=str(appdata))
    chat = subprocess.Popen([sys.executable, "-c", TARGET, "E2E CHAT", "chat"])
    popup = None
    log = open(OUT / "daemon.log", "w", encoding="utf-8")
    daemon = subprocess.Popen(CMD + ["--daemon"], env=env, stdout=log, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 90
    while " ready " not in daemon_log() and time.monotonic() < deadline and daemon.poll() is None:
        time.sleep(0.5)
    print("daemon ready:", " ready " in daemon_log())
    time.sleep(1)
    ok = True
    try:
        print("chat focused:", focus("E2E CHAT"))
        tap("h", "i", "space")
        time.sleep(0.3)
        combo("win", "period")
        time.sleep(1.0)
        tap("f", "i", "r", "e")
        time.sleep(0.6)
        screenshot("1-picker-search")
        tap("enter")
        time.sleep(0.4)
        tap("enter", "enter", "enter", "enter", "enter", hold=0.02, gap=0.02)
        time.sleep(0.8)
        screenshot("2-after-enters")
        tap("esc", "esc")
        time.sleep(0.5)
        screenshot("3-closed")
        tap("x", "enter")
        time.sleep(0.6)
        sent = [line for line in read("chat-sent.txt").splitlines()]
        print("chat sent:", sent)
        expected = "hi " + "\U0001F525" * 6 + "x"
        if sent != [expected]:
            print("FAIL: expected exactly one message", repr(expected))
            ok = False
        else:
            print("OK: 6 emojis typed, no Enter reached the chat while the picker was open")
        combo("win", "period")
        time.sleep(1.0)
        tap("f", "i", "r", "e")
        time.sleep(0.6)
        popup = subprocess.Popen([sys.executable, "-c", TARGET, "E2E POPUP", "popup"])
        deadline = time.monotonic() + 15
        while not user32.FindWindowW(None, "E2E POPUP") and time.monotonic() < deadline:
            time.sleep(0.2)
        time.sleep(0.5)
        print("popup focused:", focus("E2E POPUP"))
        tap("enter")
        time.sleep(0.8)
        screenshot("4-popup")
        got = read("popup.txt") + read("popup-sent.txt")
        if "\U0001F525" in got:
            print("FAIL: the emoji was written in the window that took the focus:", repr(got))
            ok = False
        else:
            print("OK: nothing written in the window that took the focus")
        for window in ("--welcome", "--settings"):
            subprocess.run(CMD + [window], env=env, timeout=20)
            time.sleep(2)
            screenshot(f"5{window}")
            if daemon.poll() is not None or "Traceback" in daemon_log():
                print("FAIL: error after opening", window)
                ok = False
                break
    finally:
        subprocess.run(CMD + ["--quit"], env=env, timeout=20)
        time.sleep(1)
        for p in (daemon, chat, popup):
            if p is not None and p.poll() is None:
                p.kill()
        log.close()
    print(daemon_log()[-4000:])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
