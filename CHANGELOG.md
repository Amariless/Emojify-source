# Changes

## Unreleased

- Lighter in the background: about 15 MB less memory after starting and 30 MB less after using the picker and
  the settings, whose memory is given back when they close.
- Starts a third faster, and the settings open about five times faster.
- GNOME, Sway, Hyprland and other desktops where the shortcut runs `emojify`: the picker appears about 0.1 s
  sooner (installed with `install.sh`).
- Plasma: opening the picker no longer runs three programs to read the keyboard's repeat settings.
- Closing the settings during an update no longer causes an error in the log.

## 1.3.4

- Linux: the AppImage opens on desktops without `libxkbcommon-x11` or `libgthread`. It carries its own copy
  and uses it only when the system has none (`libxkbcommon-x11` needs glibc 2.33 or newer: Debian 12, Ubuntu 22.04).
- Windows: the picker closes when another window takes the focus, so the emoji is never written there.
- With the picker set to stay open, an emoji still waiting for Enter to be released is dropped if you change
  windows, instead of being written in the new one.

## 1.3.3

**Your data**
- Damaged favorites or settings files (half written, a typo) are kept as `state.json.damaged` or
  `config.toml.damaged` instead of being replaced by empty ones.
- With a full or read-only disk Emojify opens and says it can't save, instead of closing at start.
- Settings that are a symlink (dotfiles) stay a symlink.
- What you copy with the picker open, or while an emoji is being pasted, stays on the clipboard. Clipboards
  from slow apps are no longer lost, and passwords put back stay out of the clipboard history.
- GNOME custom shortcuts, KWin rules and other Plasma shortcuts are left alone when the desktop doesn't answer.

**Keyboard**
- X11: the picker closes when another window takes the focus, so the emoji is never written there.
- The picker closes when the screen locks or the computer sleeps. On X11 it also closes after 45 seconds
  without touching the keyboard or the mouse: while it was open the screen could not lock.
- Changing the keyboard layout with Emojify running no longer breaks the shortcut or pasting.
- A keyboard that is unplugged or falls asleep with the picker open no longer uses a whole CPU core.
- Ctrl is released if the desktop's remote control permission stops answering in the middle of a paste.

**Other**
- The AppImage starts with the session and from its shortcut when its folder has spaces in the name.
- Hyprland: the AppImage no longer takes its own shortcut for another program's.
- X11: the picker does not stay open off the screen when a monitor is unplugged or gets smaller.
- "Update now" waits for slow connections instead of giving up after 5 minutes.

## 1.3.2

- Linux on X11: a library was missing from the packages, so Emojify did not open on desktops without `libxcb-shape`.
- openSUSE: the package now asks for `dbus-send`, and Emojify no longer closes at start without it.
- Settings and the welcome window fit small and scaled screens; the welcome scrolls when it is too tall.

## 1.3.0

**Linux: more desktops, more ways to install**
- Works outside KDE. On Cinnamon (Linux Mint), XFCE, MATE, LXQt and GNOME on X11 it needs no special
  access: the shortcut, typing in the search and pasting all go through the X server.
- Sway, Hyprland and river: Emojify registers its shortcut and types with Wayland's virtual keyboard. For
  niri, labwc, Wayfire and COSMIC it shows the exact lines to add to your config.
- GNOME on Wayland pastes through the system's remote desktop permission. GNOME asks once and remembers;
  the welcome window has a button for it. Until then the emoji is copied and Emojify says so.
- New packages: AppImage, deb and rpm, next to the tar.gz. The AppImage opens without libfuse2 and adds
  itself to the app menu on first run.
- "Update now" in Settings → About installs a new version in place: the AppImage replaces itself, deb and
  rpm go through your package tool, the tar.gz runs its installer again. Every download is checked
  against its published SHA-256.
- Runs on older systems: Debian 11, Ubuntu 20.04, RHEL 8, openSUSE Leap 15 and newer.
- Distros without systemd (Void, MX, Devuan) start Emojify with the session through XDG autostart. On
  Alpine and other musl distros, install the system's PySide6 and run `install.sh`.
- The keyboard access rule (udev) is only needed on Plasma Wayland now. `emojify --input-access` explains
  what it grants before installing it.

**Look**
- New theme option, **System colors**: your desktop's background, text and accent colors (Plasma, GNOME and
  other GTK desktops, Windows), updated as soon as you change them. Text that would be hard to read on
  those colors is adjusted.
- New installs start on **Automatic**: Emojify's own light or dark palette, following your system.
- The welcome window can be dragged from any empty spot and minimized.

**Faster and fixed**
- Search is about twice as fast while you type.
- Fixed: a background thread woke up twice a second even when Emojify was idle; a crash when quitting
  while the clipboard was being read; Plasma froze the interface for up to 3 s at startup while
  configuring KWin; a crash at startup with the distro's Qt when a kaomoji font was missing.
- If **Super+.** is already taken, Emojify says so (on GNOME, by what) and lets you pick another.
- `install.sh` no longer fails on distros without a user systemd.
- Fedora and other distros with the newer Noto Color Emoji (COLRv1): emojis showed up blank. Emojify
  now ships its emoji font under its own name, so the system's copy can't take its place.
- Pasting works with Dvorak, Bépo, Colemak and other layouts where Ctrl+V is not on the V key of a US
  keyboard (X11 desktops and Plasma Wayland).
- The welcome window no longer reports the shortcut as missing on first start while the desktop is
  still registering it.
- `emojify --input-access` speaks your language (English by default).
- X11 desktops: after closing the picker, the next Super+. was sometimes ignored and had to be pressed twice.
- Emojis outside the grid (the skin tone menu in Settings, buttons, notices) also use Emojify's own font,
  so they no longer come out blank on Fedora.
- Settings and the welcome window are opaque unless KWin blurs what is behind them: on GNOME, Cinnamon and
  XFCE the window behind showed through the text.

## 1.2.1

- **Welcome:** the first time Emojify opens, a small window lets you pick language, theme, skin tone,
  where the picker appears, whether it closes after choosing, and whether it starts with your session.
- **Your texts:** a new Texts tab keeps what you type often (signatures, replies, your own kaomoji).
  Ctrl+N or ＋ adds one; right click to edit or remove it. They show up in search like everything else.
- **Handle to move the window:** a small bar at the top of the picker to drag it comfortably.
- **Your own words in Settings:** General lists them all; double click to change one, or remove it.
- Kaomoji have names in Portuguese, French, German and Italian, and the kaomoji and symbol categories
  can be found in those languages ("chat", "Pfeil", "gatto"...).
- Kaomoji and symbols your fonts can't draw no longer show as empty boxes, and symbols that looked like
  color emoji (☝ ⚡ ⚓) are no longer listed under Symbols.
- Right click on an emoji with skin tones offers "Skin tone... (Space)"; the chosen tone is remembered for
  that emoji.
- **Visual touches:** dropdowns with their own arrow; the language row has a globe and the word
  "Language"; calmer section titles in Settings; shortcuts shown as keys; own icons in the Texts tab; the
  empty list notice is centered.
- **More readable and accessible:** secondary text, the selection and the focus ring adjust their color to
  read well in any theme (low contrast ones too); every control focused with Tab is marked; the language
  checkboxes use the app's style; icon-only buttons and Settings controls have names for screen readers;
  Settings cards lift with a soft shadow.
- **Ctrl+C copies** the emoji, kaomoji, symbol or text under the mouse (or the selected one), and it stays
  in the clipboard even if you insert another afterwards.
- **Animations:** the selection slides between cells, the active tab and category slide, content fades in
  briefly when you change category, and windows appear smoothly. They follow the "Animations" switch and
  Plasma's animation speed.
- Linux, standalone build: uses the Plasma theme colors even when they are written as `#rrggbb`
  (Caelestia and similar) and follows them when they change.

## 1.2.0

- **Kaomoji and symbols** have their own section: Emojis · Kaomoji · Symbols tabs at the top of the picker
  (or Ctrl+Tab). Over 300 kaomoji in 10 categories (joy, love, embarrassment, sadness, anger, surprise,
  doubt, greetings, action and animals) and about 860 symbols (arrows, math, numbers, currencies,
  punctuation, accented letters, signs, shapes, ornaments, box drawing and Greek). Symbols also appear when
  you type their ASCII form: `->` gives →, `<=` gives ≤, `(c)` gives ©, `1/2` gives ½. If what you search
  is only in another section, the picker tells you.
- **Discord and Slack shortcodes:** `:sob:`, `+1`, `thumbsup` or `joy` find the emoji. The preview shows
  its shortcode.
- **Your own words:** right click an emoji, "Your own words..." (or Ctrl+T), and type the words you search it
  by, separated by commas. They come first in the results.
- **Recent counts more:** what you use often now loses half its weight every 30 days unused, so what you
  use today rises above what you used months ago.
- With some window styles (like Darkly) each row was one column short, leaving a gap on the right. The
  grid now always fills the width.

## 1.1.1

- Uses about 15 MB less memory. The search index takes half the space with the same results, and on Linux
  downloads (emoji data and version notices) run in a separate process that ends when done.

## 1.1.0

**Linux: works regardless of what you have installed**
- The release brings its own Python, Qt and the Noto Color Emoji font. If your system has Python and
  PySide6, Emojify uses them (keeping KWin's blur); if they are missing, removed or change version, it
  uses its own without you doing anything.
- No longer needs python-evdev: it reads the keyboard directly. Uninstalling another program that had
  pulled it in sent the picker back to the old mode, where a quick Enter could send the message.
- No longer needs ydotool: it pastes with its own virtual keyboard.
- Notifications no longer need libnotify.
- The installer doesn't install packages. It only asks for your password once if your session has no
  keyboard access, and you no longer need to be in the `input` group or log out.

## 1.0.1

- Linux: with a program that keeps the clipboard (`wl-clip-persist`, included in Caelestia) the emoji was
  pasted, but a notice said the window didn't accept it and the following ones were only copied.

## 1.0.0

**Windows**
- Emojify now works on Windows 10 and 11: installer (just for your user, no administrator rights) and a
  portable version.
- Win+. opens Emojify instead of the Windows emoji panel. The emoji is typed straight into the chat,
  without touching the clipboard.
- Flags and the newest emoji, with the bundled Twemoji font.

**Faster, safer inserting**
- The chat no longer loses focus when the picker opens: Emojify reads the keyboard while it is open, so
  pressing Enter many times in a row never sends the message.
- The emoji appears in about 5 ms. If you pick several while one is being pasted, they are pasted
  together.
- The clipboard is saved and restored without needing focus (Wayland data-control protocol).
- Accents and dead keys work in the search; your keyboard layout is respected.
- Clicking the chat with the picker open: the keyboard goes back to the chat and clicks on emoji keep
  inserting.

**More**
- The daily data update only notifies when there are new emoji.
- A notice when a new Emojify version is out (can be turned off).
- *Settings → Insertion → Diagnostics*: what works and how to fix what doesn't.
- The emoji's name appears on hover, and screen readers read it.
- Keyboard shortcut table in *Settings → About*.
- Unexpected errors are kept in `emojify.log`.
- The favorites star is no longer cut at the corner of the selection.

## 0.3.0

- First public version for KDE Plasma 6.
