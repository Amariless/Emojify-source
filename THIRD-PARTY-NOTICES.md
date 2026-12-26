# Third-party notices

Emojify's own code is under the MIT license (`LICENSE`). These parts are not, and keep their own terms.

| What | Where | Author | License |
|---|---|---|---|
| App icon (`emojify/resources/emojify.png` and the icons made from it) | repository, all packages | Sofyan Rofiq, [Flaticon](https://www.flaticon.com/authors/sofyan-rofiq) | [Flaticon License](https://www.flaticon.com/legal): free with this credit; not sublicensable, so not covered by the MIT license |
| Emoji data (names, keywords, groups) | `emojify/resources/emojis.json.gz` | [Emojibase](https://emojibase.dev), [Unicode CLDR](https://cldr.unicode.org) | MIT; [Unicode License v3](https://www.unicode.org/license.txt) |
| Noto Color Emoji font | Linux packages | Google | [SIL Open Font License 1.1](https://github.com/googlefonts/noto-emoji/blob/main/fonts/LICENSE) |
| Twemoji font (Mozilla build) | Windows packages | Twitter/X, Mozilla | [CC-BY 4.0](https://github.com/mozilla/twemoji-colr) |
| Qt 6 and PySide6 | self-contained builds | The Qt Company | [LGPL 3.0](https://www.qt.io/licensing/open-source-lgpl-obligations); Qt's libraries are shipped as separate shared libraries that can be replaced |
| Python | self-contained builds | Python Software Foundation | [PSF License](https://docs.python.org/3/license.html) |
| libxkbcommon and GLib's libgthread: Ubuntu's copies, with only their search path changed, used when the system has none | self-contained Linux builds (`fallback/`) | the libxkbcommon and GLib projects | [MIT](https://github.com/xkbcommon/libxkbcommon/blob/master/LICENSE); [LGPL 2.1 or later](https://gitlab.gnome.org/GNOME/glib/-/blob/main/COPYING), as a separate shared library that can be replaced |
