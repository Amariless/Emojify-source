# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop

<!-- Native desktop app (PySide6/Qt Widgets) for Linux (Plasma first, plus X11 desktops, GNOME, Sway,
Hyprland) and for Windows 10/11. Impeccable has
no "desktop" platform value: there are no web routes to scan and no iOS/Android rules apply. Audit from source
and from offscreen renders of the Qt windows. -->

## Users

People on Linux (Plasma, Cinnamon/Mint, XFCE, GNOME, tiling Wayland) and on Windows, in equal measure, who write a lot in chats, mail and the
browser and want to drop in an emoji, kaomoji, symbol or a saved text without leaving what they are
typing. They open it dozens of times a day with a global shortcut (Meta+. / Win+.), pick, and go back to
their text in a second or two.

## Product Purpose

A resident emoji picker that opens instantly and inserts the choice straight into the active window.
Success means the user never copies and pastes by hand, never loses focus in their chat, and finds what
they want by typing a word in their own language.

## Positioning

- **Inserts without losing focus.** On Linux the picker captures the keyboard while it is open, so the chat
  keeps focus and no key reaches it (fast Enter never sends the message by mistake); the emoji arrives
  through the clipboard and an own virtual keyboard. On Windows, low-level hooks do the same job.
- **Search in your language.** Spanish (also Latin American), English, Portuguese, French, German and Italian
  at once, ignoring accents and case, tolerant of typos ("corzon" finds "corazón").
- **Everything in one place.** Emojis, kaomoji, symbols and the user's own saved texts share one window,
  one search and one set of favorites and recents.
- **Looks native.** Takes its colors from the Plasma color scheme (also `#rrggbb` schemes such as
  Caelestia) or from Windows, and follows light/dark changes.

## Operating Context

- Opened by a global shortcut on top of whatever app is focused: WhatsApp, Discord, Telegram, browsers,
  terminals (which paste with Ctrl+Shift+V).
- Appears over the system tray, centered, or at the mouse; can be pinned where the user leaves it.
- Runs as a background service (systemd user unit on Linux, autostart + tray on Windows).
- Fully offline; once a day it may fetch new emoji data and check for a new Emojify version.

## Capabilities and Constraints

- Windows: picker, welcome window (first run only), settings window, confirmation dialogs, tray menu.
- Picker sections: Emojis, Kaomoji, Símbolos, Textos; recents and favorites per section; skin tones
  (Space, Ctrl+0…5); custom search words per emoji.
- UI languages: es (source), en, pt, fr, de, it. Every visible string goes through `_()` and the
  `emojify/locales/*.json` catalogs; German strings run longest.
- Emoji rendering: system emoji font on Linux (Noto Color Emoji usually), bundled Twemoji (COLR, FreeType)
  on Windows. Glyphs the fonts cannot draw are hidden.
- Releases are built in CI for Linux and Windows and published to the public repo
  Amariless/Emojify; source stays private.
- Not distributed through Flathub or Snap: the insertion mechanism needs input-device and compositor access
  that sandboxes do not grant.

## Brand Commitments

- **Must not look AI-generated.** No template layouts, decorative emoji in headings, filler copy, glows or
  gradients. Copy is short, concrete and in the product's own words.
- **App icon:** the astonished emoji face by Sofyan Rofiq (Flaticon), credited in Settings → Acerca de.
- **Keyboard first:** everything in the picker can be done without a mouse; shortcuts are shown where they
  help.

## Evidence on Hand

- README.md (feature list and install guide), CHANGELOG.md (release history since 1.0).
- No testimonials, user counts or press exist; do not invent any.

## Product Principles

1. **Speed over ceremony.** The picker opens, the user picks, it disappears; nothing slows that loop.
2. **Never break the user's typing.** Focus, clipboard and keystrokes are protected above all else.
3. **Native, not foreign.** Follow the desktop's colors and conventions instead of imposing an own brand.
4. **Familiar words.** Find things by the words people actually use, in their language.

## Accessibility & Inclusion

- Full keyboard operation in the picker (arrows, PgUp/PgDn, Tab, Ctrl+Tab, Enter, Esc).
- Follows the system palette, including high-contrast schemes, in light and dark.
- Six UI languages; layouts must hold the longest (German) strings.
