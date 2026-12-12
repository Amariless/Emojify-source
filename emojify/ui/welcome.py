"""Welcome window: shown once, the first time Emojify starts, to set the basics in a few clicks.

Each choice is saved at once (like the picker's own buttons); closing the window is all it takes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QKeyEvent, QPaintEvent
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from .. import i18n
from ..desktop import WINDOWS
from ..emojidata import TONE_SWATCHES
from ..i18n import _
from . import icons, theme
from .effects import fade_in
from .chrome import SHADOW, CardMixin, Switch, TitleBar, keycap, lift, stylesheet
from .picker import TONE_NAMES

if TYPE_CHECKING:
    from ..app import EmojifyApp

THEMES = {"system": "Seguir el sistema", "light": "Claro", "dark": "Oscuro"}
POSITIONS = {"tray": "Sobre la bandeja del sistema", "center": "Centrada en la pantalla", "cursor": "Encima del ratón"}


class WelcomeWindow(CardMixin, QWidget):
    def __init__(self, app: "EmojifyApp") -> None:
        super().__init__(None)
        self.app = app
        self._init_card()
        self.setWindowIcon(app.icon)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._body: QWidget | None = None
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(SHADOW + 6, SHADOW + 8, SHADOW + 6, SHADOW + 6)
        self.build()

    def build(self) -> None:
        """(Re)build in the current language and theme."""
        cfg = self.app.cfg
        self.colors = theme.colors(cfg.window.theme, cfg.window.blur)
        self.setWindowTitle(_("Bienvenida a Emojify"))
        if self._body is not None:
            self.outer.removeWidget(self._body)
            self._body.deleteLater()
        body = self._body = QWidget(self)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 0, 8, 8)  # room for the card's shadow
        lay.setSpacing(10)
        bar = TitleBar(_("Bienvenida a Emojify"), self.app.icon, body, self.colors)
        bar.close_clicked.connect(self.close)
        lay.addWidget(bar)

        hello = QLabel(_("Emojify está activo"), body)
        hello.setObjectName("pageTitle")
        lay.addWidget(hello)
        key = cfg.general.shortcut.replace("Meta", "Win" if WINDOWS else "Meta")
        intro = QLabel(_("Pulsa <b>{key}</b> en cualquier app para abrir el selector, busca y pulsa Enter.")
                       .format(key=key) + " " + _("Elige lo básico; todo lo demás está en Ajustes."), body)
        intro.setWordWrap(True)
        lay.addWidget(intro)

        card = QFrame(body)
        card.setObjectName("card")
        self._rows = QVBoxLayout(card)
        self._rows.setContentsMargins(14, 4, 14, 4)
        self._rows.setSpacing(0)
        lay.addWidget(lift(card, self.colors))

        lang = QComboBox()
        lang.addItem(_("Automático ({language})").format(language=i18n.UI_LANGUAGES[i18n.system_language()]), "")
        for code, name in i18n.UI_LANGUAGES.items():
            lang.addItem(name, code)
        lang.setCurrentIndex(max(0, lang.findData(cfg.general.ui_language)))
        lang.currentIndexChanged.connect(lambda _i: self._language(lang.currentData()))
        # The globe and the English word help whoever can't read the current language.
        self._row(_("Idioma"), lang, "" if i18n.current() == "en" else "Language", icon="language")

        self._row(_("Tema"), self._combo(THEMES, cfg.window.theme, self._theme))
        tone = QComboBox()
        for i, (sw, name) in enumerate(zip(TONE_SWATCHES, TONE_NAMES)):
            tone.addItem(f"{sw}  {_(name)}", i)
        tone.setCurrentIndex(cfg.general.skin_tone)
        tone.currentIndexChanged.connect(lambda i: self._set(lambda: setattr(cfg.general, "skin_tone", i)))
        self._row(_("Tono de piel"), tone)
        self._row(_("Dónde aparece"), self._combo(
            POSITIONS, cfg.window.position, lambda v: self._set(lambda: setattr(cfg.window, "position", v))))
        close = Switch(self.colors, cfg.general.close_on_select)
        close.toggled.connect(lambda on: self._set(lambda: setattr(cfg.general, "close_on_select", on)))
        self._row(_("Cerrar al elegir un emoji"), close,
                  _("Desactivado: sigue abierta para elegir varios seguidos."))
        start = Switch(self.colors, cfg.system.autostart)
        start.toggled.connect(lambda on: self._set(lambda: setattr(cfg.system, "autostart", on)))
        self._row(_("Abrir Emojify al iniciar sesión"), start)

        tips = QGridLayout()
        tips.setContentsMargins(2, 2, 0, 2)
        tips.setHorizontalSpacing(10)
        tips.setVerticalSpacing(6)
        for i, (keys, what) in enumerate((("Ctrl+Tab", _("Cambiar de apartado")), ("Ctrl+D", _("Añadir a favoritos")),
                                          (_("Espacio"), _("Tono de piel")))):
            tips.addWidget(keycap(keys), i, 0, Qt.AlignmentFlag.AlignLeft)
            label = QLabel(what)
            label.setObjectName("muted")
            tips.addWidget(label, i, 1)
        tips.setColumnStretch(1, 1)
        lay.addLayout(tips)

        buttons = QHBoxLayout()
        more = QPushButton(_("Más ajustes…"), body)
        more.setObjectName("flat")
        more.clicked.connect(self._more)
        buttons.addWidget(more)
        buttons.addStretch(1)
        go = QPushButton(_("Empezar"), body)
        go.setObjectName("primary")
        go.setDefault(True)
        go.clicked.connect(self.close)
        buttons.addWidget(go)
        lay.addLayout(buttons)

        self.outer.addWidget(body)
        self.setStyleSheet(stylesheet(self.colors))
        self.setFixedWidth(560 + 2 * SHADOW)
        self.adjustSize()
        self.update()

    def _row(self, title: str, widget: QWidget, help_text: str = "", icon: str = "") -> None:
        if self._rows.count():
            sep = QFrame()
            sep.setObjectName("separator")
            self._rows.addWidget(sep)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 7, 0, 7)
        if icon:
            pic = QLabel()
            pic.setPixmap(icons.icon(icon, self.colors.text, size=22, dpr=max(2.0, self.devicePixelRatioF()))
                          .pixmap(icons.icon_size(22)))
            h.addWidget(pic, 0, Qt.AlignmentFlag.AlignVCenter)
            h.addSpacing(4)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        label = QLabel(title)
        label.setBuddy(widget)
        widget.setAccessibleName(title)
        if help_text:
            widget.setAccessibleDescription(help_text)
        texts.addWidget(label)
        if help_text:
            hl = QLabel(help_text)
            hl.setObjectName("muted")
            hl.setWordWrap(True)
            texts.addWidget(hl)
        h.addLayout(texts, 1)
        if isinstance(widget, QComboBox):
            widget.setMinimumWidth(250)
            widget.setFixedHeight(32)
        h.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self._rows.addWidget(row)

    def _combo(self, options: dict[str, str], current: str, changed) -> QComboBox:
        box = QComboBox()
        for k, label in options.items():
            box.addItem(_(label), k)
        box.setCurrentIndex(max(0, box.findData(current)))
        box.currentIndexChanged.connect(lambda _i: changed(box.currentData()))
        return box

    def _set(self, change) -> None:
        change()
        self.app.cfg.validate()
        self.app.save_config()

    def _language(self, code: str) -> None:
        self._set(lambda: setattr(self.app.cfg.general, "ui_language", code))
        i18n.set_language(code)  # the app rebuilds its windows on the next turn; this one now
        self.build()

    def _theme(self, value: str) -> None:
        self._set(lambda: setattr(self.app.cfg.window, "theme", value))
        self.build()

    def _more(self) -> None:
        self.close()
        self.app.show_settings()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.apply_blur(self.app.cfg.window.blur)
        if not event.spontaneous():
            fade_in(self, 160)

    def paintEvent(self, event: QPaintEvent) -> None:
        self.paint_card()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.app.welcome_closed()
        super().closeEvent(event)
