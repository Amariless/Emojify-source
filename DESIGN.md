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

<!-- impeccable:design-map -->
Name: Emojify
Colors: primary: accent-fallback #3daee9; neutral: window-dark #202326; semantic: danger #e5484d; neutral: text-dark #fcfcfc; neutral: base-dark #141618; neutral: window-light #f7f7f8 (+3 more in the sidecar)
Fonts: system UI font (Noto Sans on Plasma (page-title); system UI font (section-title, body, label, keycap)
Type sizes: page-title 15pt, section-title system default (10pt), body system default (10pt), label 9pt, keycap 9pt
Spacing: shadow-margin 18px, card-x 14px, card-y 6px, row-y 8px, section-gap 10px, window-x 12px
Radius: window 14px, card 10px, button 8px, menu 8px, input 7px, tab 7px, item 6px, keycap 5px
North Star: "The Pocket Tool"
Rules:
- The Two Palettes Rule. Colors come from the app's own light/dark palette or, with "System colors", the desktop's; a new color
- The Readable Secondary Rule. Muted text is computed, not picked: it must reach 4.5:1 against the window
- The One Family Rule. Hierarchy comes from weight (400/600) and one small size step; adding a second
- The Single Lift Rule. A card may lift from the window; nothing lifts from a card.
- The No Nested Fade Rule. Never put an opacity effect on a widget whose children carry their own
Elevation:
- Window shadow (pre-rendered blurred rounded rect, 18px spread, alpha 120 dark / 70 light): every
- Card lift: QGraphicsDropShadowEffect
Don't:
- Don't uppercase or letter-space labels, or put eyebrow text above headings.
- Don't put emoji or Unicode glyphs where an icon belongs in the chrome (the content and the kaomoji and
- Don't add gradients, glows, colored shadows, blur as decoration, or a second shadow on a card.
- Don't leave a default Qt control unstyled (arrows, checkboxes, clear buttons, scrollbars).
- Don't animate for show: no bounce, no elastic, no staggered entrances, nothing over 200ms, nothing
Do:
- Do take every color from `theme.colors()`; add a role there before using a new color.
- Do draw icons as authored SVGs in `emojify/ui/icons.py` (24px grid, 1.9 stroke, round caps) and tint
- Do give every focusable control a visible focus state in the Focus Ring color.
- Do give icon-only buttons an accessible name and every row control its row title as accessible name.
- Do show shortcuts as keycaps and keep copy short, concrete and translated in all six catalogs.
- Do check new layouts with the German catalog, the longest.
Components (16): Buttons, Inputs, Switch, Checkboxes, Cards, Navigation and tabs, Motion, Keycap (signature), Emoji grid, Primary Button, Secondary Button, Flat Button, Combo Box, Settings Card, Keycap, Section Tabs
Map: emojify/ui/theme.py
Map: tests/test_theme.py
Map: emojify/ui/icons.py
Full: .impeccable/design-full.md (read a section when you need its detail)
