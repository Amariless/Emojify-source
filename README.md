<p align="center">
  <img src="docs/banner.png" alt="Emojify" width="100%">
</p>

> **Looking for the app?** Download it from **[Amariless/Emojify](https://github.com/Amariless/Emojify/releases/latest)**. This repository holds the source code.

<p>
  <img src="https://img.shields.io/badge/license-MIT_(icon_excluded)-3b9eda" alt="MIT license, icon excluded">
  <img src="https://img.shields.io/badge/Python-3.11+-3d444d" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/Qt-PySide6-3d444d" alt="PySide6">
</p>

Emojify is an emoji picker for Linux and Windows. It opens with <kbd>Super</kbd>+<kbd>.</kbd> and inserts the emoji into the window where you were typing, without taking the focus away from it. It is written in Python with PySide6 (Qt 6).

## How it works

Emojify stays running in the background and opens the picker when the shortcut arrives. The hard part is inserting the emoji into another app, which works differently on each system:

```mermaid
flowchart LR
  K["Shortcut<br/>Super+."] --> P["Picker<br/>emojify/ui/"]
  P --> W["Windows<br/>keyboard hook + SendInput<br/>(winhook.py, win.py)"]
  P --> X["X11<br/>XTest typing<br/>(x11.py)"]
  P --> L["Wayland compositors<br/>virtual keyboard<br/>(wayland.py)"]
  P --> D["Plasma and GNOME Wayland<br/>clipboard + Ctrl+V<br/>(insert.py, wlclip.py, portal.py)"]
```

- **Windows:** a low-level keyboard hook takes the shortcut before the system emoji panel. The picker window never activates, and the emoji is typed as Unicode with `SendInput`. The clipboard is not touched.
- **X11 desktops** (Cinnamon, XFCE, MATE, LXQt, GNOME on X11): the shortcut, typing into the search and pasting all go through the X server.
- **Sway, Hyprland, river:** Emojify registers its shortcut and types through Wayland's virtual keyboard.
- **Plasma on Wayland:** no app can type Unicode text into another window, so Emojify opens without taking focus (a KWin rule), reads the physical keyboard for the search, saves your clipboard, pastes the emoji with its own virtual keyboard (`uinput`), and restores the clipboard. The emoji is marked so Klipper does not keep it. This needs a udev rule with the `uaccess` tag, installed once.
- **GNOME on Wayland:** pastes through the remote desktop portal, which GNOME asks for once.

If inserting fails, the emoji stays in the clipboard and a notification says so. *Settings → Insertion → Diagnostics* shows what works and how to fix the rest.

## Run it from source

You need Python 3.11 or newer and PySide6 6.5 or newer.

```bash
pip install -e .
emojify              # toggle the picker (starts the background instance if needed)
emojify --settings
emojify --setup      # set up the desktop integration (KWin script, shortcut)
emojify --quit
```

Tests:

```bash
pytest
```

Packages:

```bash
tools/build_release.sh    # Linux .tar.gz: bytecode for Python 3.11-3.14 plus a self-contained build
tools/build_packages.sh   # AppImage, .deb and .rpm
```

An Arch `PKGBUILD` is in `packaging/`, and the Windows build files are in `packaging/windows/`.

## Project layout

```
emojify/
  app.py, cli.py         background instance and command line
  ui/                    picker, settings, welcome, theme, grid
  search.py              multilingual search with typo tolerance
  emojidata.py           emoji data (resources/emojis.json.gz)
  insert.py              insertion strategy per system
  x11.py, wayland.py, wlclip.py, portal.py, inputdev.py, keygrab.py
  winhook.py, win.py     Windows
  kde.py, kwin/          Plasma integration and KWin script
  locales/               translations (en, es, pt, fr, de, it)
packaging/               desktop file, systemd service, udev rule, PKGBUILD, Windows
tools/                   release and package builders
tests/                   pytest suites
```

## License

The code is MIT, see [LICENSE](LICENSE). You can use, change and share it as long as the copyright notice stays.

**The app icon is the exception.** `emojify/resources/emojify.png` and the icons made from it are by Sofyan Rofiq on [Flaticon](https://www.flaticon.com/authors/sofyan-rofiq), used under the Flaticon license. That license does not allow sublicensing, so the icon is not covered by the MIT license: replace it if you publish your own version.

Other third-party parts keep their own terms, listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md): emoji data from Emojibase (MIT) and Unicode CLDR (Unicode License v3), the Noto Color Emoji font (SIL OFL 1.1), Twemoji (CC-BY 4.0), Qt 6 and PySide6 (LGPL 3.0) and Python (PSF License).
