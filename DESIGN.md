---
name: Emojify
description: Resident emoji, kaomoji and symbol picker that inserts into the active window.
colors:
  window-dark: "#202326"
  text-dark: "#fcfcfc"
  base-dark: "#141618"
  window-light: "#f7f7f8"
  text-light: "#232629"
  base-light: "#ffffff"
  accent-fallback: "#3daee9"
  danger: "#e5484d"
  knob: "#ffffff"
typography:
  page-title:
    fontFamily: "system UI font (Noto Sans on Plasma, Segoe UI on Windows)"
    fontSize: "15pt"
    fontWeight: 600
  section-title:
    fontFamily: "system UI font"
    fontSize: "system default (10pt)"
    fontWeight: 600
  body:
    fontFamily: "system UI font"
    fontSize: "system default (10pt)"
    fontWeight: 400
  label:
    fontFamily: "system UI font"
    fontSize: "9pt"
    fontWeight: 400
  keycap:
    fontFamily: "system UI font"
    fontSize: "9pt"
    fontWeight: 400
rounded:
  window: "14px"
  card: "10px"
  button: "8px"
  menu: "8px"
  input: "7px"
  tab: "7px"
  item: "6px"
  keycap: "5px"
spacing:
  shadow-margin: "18px"
  card-x: "14px"
  card-y: "6px"
  row-y: "8px"
  section-gap: "10px"
  window-x: "12px"
components:
  button-primary:
    backgroundColor: "accent (system Highlight)"
    textColor: "accent text (system HighlightedText)"
    rounded: "{rounded.button}"
    padding: "6px 16px"
  button-secondary:
    backgroundColor: "text at 22/255 alpha"
    textColor: "text"
    rounded: "{rounded.button}"
    padding: "6px 16px"
  button-flat:
    backgroundColor: "transparent"
    textColor: "muted"
    rounded: "{rounded.button}"
    padding: "4px 10px"
  input:
    backgroundColor: "window"
    textColor: "text"
    rounded: "{rounded.input}"
    padding: "4px 8px"
    height: "32px"
  card:
    backgroundColor: "surface"
    rounded: "{rounded.card}"
    padding: "6px 14px"
  keycap:
    backgroundColor: "text at 22/255 alpha"
    textColor: "text"
    typography: "{typography.keycap}"
    rounded: "{rounded.keycap}"
    padding: "1px 6px"
---

# Design System: Emojify

## Overview

**Creative North Star: "The Pocket Tool"**

Emojify appears, does one job and disappears. Every surface is built for a two-second visit: open with the
shortcut, type a word, press Enter, gone. Design ambition shows as precision and restraint, never as
decoration; the emoji, kaomoji and symbols are the only color and personality on screen, and the chrome around
them recedes into the user's desktop theme.

It is a native desktop tool, not a brand surface. Colors come from the Plasma color scheme (or Windows), so the
picker looks like part of the user's system in any theme, light or dark, Breeze or a custom `#rrggbb` scheme.
Surfaces have air and a gentle lift: cards float slightly over the window on one soft shadow, never stacked or
glowing.

Rejected, always: anything that reads as an AI template (gradients, glows, generic icon-heading-text cards,
decorative emoji in headings, filler copy); raw default Qt widgets (grey system checkboxes, unstyled arrows,
default clear icons); an overloaded look (many colors, strong shadows, showy animation); and a web page in a
window.

**Key Characteristics:**
- System palette first; fixed colors only as fallbacks and for semantic danger.
- One family: the system UI font, hierarchy by weight and a small size step.
- Soft lift: one ambient shadow per card and one for the window, nothing else.
- Every control themed: our own chevrons, checks, close icons, focus rings.
- Keyboard first: visible focus ring on every focusable control; shortcuts shown as keycaps.

## Colors

The palette is derived at runtime from the system palette (`emojify/ui/theme.py`); the hex values in the
frontmatter are the fallbacks used when the user forces the opposite of the system scheme.

### Primary
- **System Accent** (Plasma `Selection` / Windows accent; fallback #3daee9): primary button fill, checked
  switch track, checked checkbox fill, selected category icon, links.
- **Focus Ring** (the accent, lightened in dark or darkened in light until it reaches 3:1 against the window):
  every keyboard focus border and ring, the focused search field.

### Neutral
- **Window** (system Window; fallback #202326 dark, #f7f7f8 light): the card-shaped window body, translucent
  (alpha 226) when blur is on.
- **Surface** (window mixed 55% toward base/white): settings and welcome cards, the search field.
- **Text** (system WindowText): all primary text and icons in the active state.
- **Muted Text** (text mixed toward the window, as far as 4.5:1 contrast allows): help lines, placeholders,
  inactive icons, counts, secondary preview line.
- **Hover** (text at 22/255): hover fills, secondary button fill, keycap fill.
- **Selected** (accent at 70/255 dark, 55/255 light, lowered until the text on it keeps ~4.5:1): selected
  list item, nav item, grid cell, checked tab.
- **Border** (text at 30/255 dark, 22/255 light): card and field outlines, separators.

### Semantic
- **Danger Red** (#e5484d): hover fill of the title-bar close button only, with white glyph.

### Named Rules
**The Borrowed Palette Rule.** Never hardcode a UI color that the system palette can provide; a new color
needs a reason the theme cannot answer.

**The Readable Secondary Rule.** Muted text is computed, not picked: it must reach 4.5:1 against the window
in every scheme (see `tests/test_theme.py`). Disabled text is the only exception (text mixed 60% toward the
window).

## Typography

**Body Font:** the system UI font (Noto Sans on Plasma, Segoe UI on Windows). Emoji use the system emoji font
on Linux and the bundled Twemoji on Windows. No display or monospace faces.

### Hierarchy
- **Page title** (600, 15pt): settings page names, welcome heading, app name in About.
- **Section title** (600, body size, sentence case): settings group names above cards. Never uppercase, never
  letter-spaced.
- **Body** (400, system size): row titles, list items, button labels.
- **Label** (400, 9pt, muted): help text under a row, picker counts and preview subtitle.
- **Keycap** (400, 9pt): key combinations drawn as keys.

**The One Family Rule.** Hierarchy comes from weight (400/600) and one small size step; adding a second
family or a third weight needs a product reason.

## Layout

- Windows are frameless cards drawn inside an 18px transparent shadow margin.
- Settings: 170px navigation list, 12px gap, scrolling page; page column has 6/14px side margins so card
  shadows are not clipped, 10px between sections.
- Rows: title and optional help on the left, the control on the right, 8px vertical padding, 1px separators
  between rows inside a card.
- Picker: header (search, tone, pin, settings, close), title row with the section tabs on the right, the grid,
  preview line, category bar. The grid sizes its cells to fill every column exactly; kaomoji and texts use
  wider cells (columns / 3, columns / 4).
- Welcome: one fixed 560px column.

## Elevation & Depth

Two levels and one shadow each, nothing more.

**Shadow Vocabulary**
- **Window shadow** (pre-rendered blurred rounded rect, 18px spread, alpha 120 dark / 70 light): every
  window and dialog.
- **Card lift** (`QGraphicsDropShadowEffect`, blur 18, offset 0 2, black at 80/255 dark, 30/255 light):
  settings cards, the welcome card, the About card.

**The Single Lift Rule.** A card may lift from the window; nothing lifts from a card. No nested cards, no
colored or zero-offset glows.

## Shapes

Gently rounded throughout: window 14px, cards 10px, buttons and menus 8px, inputs and section tabs 7px, list
items 6px, keycaps 5px; switches and the drag handle are full pills. Borders are 1px in the Border color;
the keycap adds a 2px bottom edge so it reads as a key.

## Components

### Buttons
Quiet by default, one accent per view.
- **Primary** (accent fill, accent text, 8px radius, 6px 16px): the single confirming action (Aceptar,
  Empezar). Hover lightens 12%; focus draws a 2px focus-ring border; disabled falls back to the hover fill.
- **Secondary** (hover fill, 1px border): Cancelar, Aplicar, Abrir, Actualizar ahora. Hover strengthens the
  border to muted; focus turns it to the focus ring; disabled goes transparent with faded text.
- **Flat** (transparent, muted text): Restablecer, Más ajustes…; hover fills and brightens the text.

### Inputs
Combo boxes, spin boxes, line edits and text areas share one shape: window fill, 1px border, 7px radius,
32px height. Combos use our chevron (muted, text on hover/open) and a styled popup (8px radius, 28px rows,
selected tint). Spin boxes are a fixed 110px wide with small chevron steppers. The shortcut field's clear
button uses our close icon.

### Switch
40x22 pill track inside a 46x28 box (room for the focus ring): muted at 110/255 off, accent on, white knob;
120ms knob slide. Takes focus only from the keyboard and then draws a 2px focus ring.

### Checkboxes
16px, 4px radius, muted outline on the window color; checked fills with the accent and shows our check icon in
the accent-text color.

### Cards
Surface fill, 1px border, 10px radius, card lift shadow. They group settings rows; never decorative.

### Navigation and tabs
- **Settings nav**: icon + label, 8px radius items, hover fill, selected tint.
- **Picker section tabs** (Emojis, Kaomoji, Símbolos, Textos): text buttons, muted until checked, checked gets
  the selected tint and 600 weight.
- **Category bar**: 34x32 icon buttons (line icons, 1.9 stroke) or short text glyphs for kaomoji and symbol
  groups; the checked one shows the accent icon on the selected tint.

### Keycap (signature)
A key combination drawn as a key: hover fill, 1px border with a 2px bottom edge, 5px radius, 9pt. Used for
shortcut lists (About) and tips (Welcome); the description sits beside it, left-aligned.

### Emoji grid
Square cells sized from the emoji size setting; the current cell gets the selected tint and an accent outline;
favorites carry a small star mark. Empty lists show one centered muted line that teaches the next step.

## Do's and Don'ts

### Do:
- **Do** take every color from `theme.colors()`; add a role there before using a new color.
- **Do** draw icons as authored SVGs in `emojify/ui/icons.py` (24px grid, 1.9 stroke, round caps) and tint
  them with the palette.
- **Do** give every focusable control a visible focus state in the Focus Ring color.
- **Do** give icon-only buttons an accessible name and every row control its row title as accessible name.
- **Do** show shortcuts as keycaps and keep copy short, concrete and translated in all six catalogs.
- **Do** check new layouts with the German catalog, the longest.

### Don't:
- **Don't** uppercase or letter-space labels, or put eyebrow text above headings.
- **Don't** put emoji or Unicode glyphs where an icon belongs in the chrome (the content and the kaomoji and
  symbol category glyphs are the exception, by design).
- **Don't** add gradients, glows, colored shadows, blur as decoration, or a second shadow on a card.
- **Don't** leave a default Qt control unstyled (arrows, checkboxes, clear buttons, scrollbars).
- **Don't** add motion beyond state feedback: the switch knob, the optional picker fade, nothing else.
