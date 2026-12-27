"""Settings window. Changes are edited on a draft and saved with Aplicar / Aceptar."""

from __future__ import annotations

import copy
from dataclasses import asdict
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import (QAction, QCloseEvent, QDesktopServices, QKeyEvent, QKeySequence, QPaintEvent,
                           QTextDocumentFragment)
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QKeySequenceEdit, QLabel, QListWidget, QListWidgetItem,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from .. import __version__, builder, config, i18n, paths, state
from .. import desktop
from ..desktop import WINDOWS

desk = desktop.current()
from ..i18n import _
from ..emojidata import TONE_SWATCHES
from . import icons, theme
from .effects import fade_in, see_through
from .fontcheck import emoji_family
from .chrome import SHADOW, CardDialog, CardMixin, ResizeGrip, Switch, TitleBar, keycap, lift, stylesheet
from .picker import TONE_NAMES

if TYPE_CHECKING:
    from ..app import EmojifyApp

LANGUAGE_NAMES = {
    "en": "Inglés", "en-gb": "Inglés (Reino Unido)", "es": "Español", "es-419": "Español (Latinoamérica)",
    "es-mx": "Español (México)", "pt": "Portugués", "pt-pt": "Portugués (Portugal)", "fr": "Francés",
    "de": "Alemán", "it": "Italiano", "nl": "Neerlandés", "ca": "Catalán", "gl": "Gallego", "eu": "Euskera",
    "ru": "Ruso", "uk": "Ucraniano", "pl": "Polaco", "ja": "Japonés", "ko": "Coreano", "zh": "Chino",
    "zh-hant": "Chino tradicional", "sv": "Sueco", "da": "Danés", "fi": "Finés", "nb": "Noruego",
    "hu": "Húngaro", "et": "Estonio", "lt": "Lituano", "hi": "Hindi", "bn": "Bengalí", "th": "Tailandés",
    "ms": "Malayo",
}
OPEN_VIEW_LABELS = {"recents": "Recientes", "favorites": "Favoritos", "last_category": "Última categoría vista"}
POSITION_LABELS = {"tray": "Sobre la bandeja del sistema", "center": "Centrada en la pantalla",
                   "cursor": "Encima del ratón"}
THEME_LABELS = {"auto": "Automático", "system": "Colores del sistema", "light": "Claro", "dark": "Oscuro"}
METHOD_LABELS = {"paste": "Insertar en la ventana activa", "clipboard": "Solo copiar al portapapeles"}
PAGES = [("general", "general", "General"), ("insertion", "insertion", "Inserción"),
         ("window", "window", "Apariencia"), ("system", "system", "Sistema"), ("about", "about", "Acerca de")]
ICON_AUTHOR_URL = "https://www.flaticon.es/autores/sofyan-rofiq"


def shortcut_hint(shortcut: str) -> str:
    """What happens with the shortcut on this desktop, or why it doesn't work right now."""
    if WINDOWS:
        return _("En Windows, Win+. reemplaza al panel de emojis del sistema.")
    if desk.conflict:
        return "⚠ " + desk.shortcut_help(shortcut)
    if desk.shortcut_kind == "kwin":
        return _("Si otro programa lo usa, se le quita al aplicar y se avisa.")
    if desk.shortcut_kind == "hook":
        return _("Si otro programa ya lo usa, Emojify te avisa para que elijas otro.")
    if desk.shortcut_kind == "compositor":
        return _("Se guarda como atajo de tu escritorio; si ya lo usa otra acción, Emojify no la toca y te avisa.")
    return desk.shortcut_help(shortcut)


class SettingsWindow(CardMixin, QWidget):
    def __init__(self, app: "EmojifyApp") -> None:
        super().__init__(None)
        self.app = app
        self.colors = theme.colors(app.cfg.window.theme, see_through(app.cfg.window.blur))
        self._init_card()
        self.setWindowTitle(_("Ajustes de Emojify"))
        self.setWindowIcon(app.icon)
        self.draft = copy.deepcopy(app.cfg)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW + 12, SHADOW + 8, SHADOW + 12, SHADOW + 12)
        outer.setSpacing(10)
        self.titlebar = TitleBar(_("Ajustes de Emojify"), app.icon, self, self.colors)
        self.titlebar.close_clicked.connect(self.close)
        outer.addWidget(self.titlebar)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.nav = QListWidget(self)
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(170)
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.nav.setIconSize(QSize(18, 18))
        for _key, icon_name, label in PAGES:
            self.nav.addItem(QListWidgetItem(icons.icon(icon_name, self.colors.text), "  " + _(label)))
        body.addWidget(self.nav)
        self.stack = QStackedWidget(self)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)

        sep = QFrame(self)
        sep.setObjectName("separator")
        outer.addWidget(sep)
        bottom = QHBoxLayout()
        self.status = QLabel("", self)
        self.status.setObjectName("muted")
        bottom.addWidget(self.status, 1)
        self.cancel_btn = QPushButton(_("Cancelar"), self)
        self.cancel_btn.clicked.connect(self.cancel)
        self.apply_btn = QPushButton(_("Aplicar"), self)
        self.apply_btn.clicked.connect(self.apply)
        self.ok_btn = QPushButton(_("Aceptar"), self)
        self.ok_btn.setObjectName("primary")
        self.ok_btn.clicked.connect(self.accept)
        for b in (self.cancel_btn, self.apply_btn, self.ok_btn):
            bottom.addWidget(b)
        outer.addLayout(bottom)

        self.nav.currentRowChanged.connect(self._show_page)
        # Same card size everywhere it fits; on a small or heavily scaled screen, less.
        area = self.screen().availableGeometry()
        self.resize(min(860, area.width()), min(760, area.height()))
        self._discarding = False

    # -- lifecycle ----------------------------------------------------------------

    def load(self) -> None:
        """(Re)build from the live config, e.g. after edits to config.toml."""
        self.draft = copy.deepcopy(self.app.cfg)
        current = desk.get_shortcut()
        if current and current != self.draft.general.shortcut:
            # Changed in System Settings: KDE wins, mirror it into config.toml.
            self.app.cfg.general.shortcut = self.draft.general.shortcut = current
            self.app._applied["general"]["shortcut"] = self.draft.general.shortcut
            self.app.save_config()
        self.colors = theme.colors(self.app.cfg.window.theme, see_through(self.app.cfg.window.blur))
        self.setStyleSheet(stylesheet(self.colors))
        row = max(self.nav.currentRow(), 0)
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self._built: set[int] = set()
        for _page in PAGES:
            self.stack.addWidget(QWidget())  # each page is built the first time it is shown
        self.nav.setCurrentRow(row)
        self._show_page(row)
        self._changed()

    def _show_page(self, index: int) -> None:
        if 0 <= index < self.stack.count() and index not in self._built:
            self._replace_page(index)
        self.stack.setCurrentIndex(index)

    def _replace_page(self, index: int) -> None:
        self._built.add(index)
        old = self.stack.widget(index)
        self.stack.insertWidget(index, self._page(PAGES[index][0]))
        self.stack.removeWidget(old)
        old.deleteLater()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.apply_blur(self.app.cfg.window.blur)
        if not event.spontaneous():
            fade_in(self, 160)

    def paintEvent(self, event: QPaintEvent) -> None:
        self.paint_card()

    def dirty(self) -> bool:
        return asdict(self.draft) != asdict(self.app.cfg)

    def _changed(self) -> None:
        dirty = self.dirty()
        self.apply_btn.setEnabled(dirty)
        self.status.setText(_("Hay cambios sin aplicar") if dirty else "")

    def apply(self) -> None:
        self.draft.validate()
        cfg = self.app.cfg
        cfg.general, cfg.insertion, cfg.window, cfg.system = copy.deepcopy(
            (self.draft.general, self.draft.insertion, self.draft.window, self.draft.system))
        self.app.save_config()
        self.colors = theme.colors(cfg.window.theme, see_through(cfg.window.blur))
        self.setStyleSheet(stylesheet(self.colors))
        self._changed()

    def accept(self) -> None:
        self.apply()
        self._discarding = True
        self.close()

    def cancel(self) -> None:
        self._discarding = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._discarding and self.dirty():
            answer = CardDialog.ask(self, self.colors, self.app.icon, _("Cambios sin guardar"),
                                    _("Hay cambios sin aplicar. ¿Quieres guardarlos antes de cerrar?"),
                                    [("cancel", _("Seguir editando"), False), ("discard", _("Descartar"), False),
                                     ("save", _("Guardar"), True)])
            if answer == "save":
                self.apply()
            elif answer != "discard":
                event.ignore()
                return
        self._discarding = False
        event.accept()
        self.app.settings_closed()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # -- page building ------------------------------------------------------------

    def _set(self, section: str, key: str) -> Callable[[object], None]:
        def apply(value: object) -> None:
            setattr(getattr(self.draft, section), key, value)
            self._changed()
        return apply

    def _reset(self, section: str) -> None:
        setattr(self.draft, section, getattr(config.Config(), section))
        index = [k for k, _i, _l in PAGES].index(section)
        self._replace_page(index)
        self.stack.setCurrentIndex(index)
        self._changed()

    def _page(self, key: str) -> QWidget:
        title = next(label for k, _i, label in PAGES if k == key)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        t = QLabel(_(title))
        t.setObjectName("pageTitle")
        head.addWidget(t, 1)
        if key != "about":
            reset = QPushButton(icons.icon("reset", self.colors.muted), " " + _("Restablecer"))
            reset.setObjectName("flat")
            reset.setToolTip(_("Volver a los valores por defecto de esta sección (se guarda al aplicar)"))
            reset.clicked.connect(lambda: self._reset(key))
            head.addWidget(reset)
        lay.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self._col = QVBoxLayout(content)
        self._col.setContentsMargins(6, 2, 14, 14)  # room for the cards' shadows
        self._col.setSpacing(10)
        getattr(self, f"_build_{key}")()
        self._col.addStretch(1)
        scroll.setWidget(content)
        lay.addWidget(scroll, 1)
        return page

    # helpers that add rows to the current page

    def _section(self, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        self._col.addWidget(label)
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 6, 14, 6)
        box.setSpacing(0)
        self._col.addWidget(lift(card, self.colors))
        self._card = box

    def _row(self, title: str, widget: QWidget | None, help_text: str = "", icon: str = "") -> None:
        if self._card.count():
            sep = QFrame()
            sep.setObjectName("separator")
            self._card.addWidget(sep)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 8, 0, 8)
        if icon:
            pic = QLabel()
            pic.setPixmap(icons.icon(icon, self.colors.text, size=22, dpr=max(2.0, self.devicePixelRatioF()))
                          .pixmap(icons.icon_size(22)))
            h.addWidget(pic, 0, Qt.AlignmentFlag.AlignVCenter)
            h.addSpacing(4)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        label = QLabel(title)
        texts.addWidget(label)
        if help_text:
            hl = QLabel(help_text)
            hl.setObjectName("muted")
            hl.setWordWrap(True)
            texts.addWidget(hl)
        h.addLayout(texts, 1)
        if widget is not None:
            if not widget.accessibleName():  # what a screen reader says for the control
                widget.setAccessibleName(QTextDocumentFragment.fromHtml(title).toPlainText())
            if help_text and not widget.accessibleDescription():
                widget.setAccessibleDescription(help_text)
            label.setBuddy(widget)
            h.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self._card.addWidget(row)

    def _note(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        self._card.addWidget(label)
        return label

    def _switch(self, section: str, key: str) -> Switch:
        sw = Switch(self.colors, getattr(getattr(self.draft, section), key))
        sw.toggled.connect(self._set(section, key))
        return sw

    def _combo(self, options: dict[str, str], section: str, key: str) -> QComboBox:
        box = QComboBox()
        for k, label in options.items():
            box.addItem(_(label), k)
        box.setCurrentIndex(max(0, box.findData(getattr(getattr(self.draft, section), key))))
        box.currentIndexChanged.connect(lambda _i: self._set(section, key)(box.currentData()))
        box.setMinimumWidth(230)
        box.setFixedHeight(32)
        return box

    def _spin(self, lo: int, hi: int, section: str, key: str, suffix: str = "") -> QSpinBox:
        sb = QSpinBox()
        sb.setRange(lo, hi)
        sb.setValue(getattr(getattr(self.draft, section), key))
        sb.setSuffix(suffix)
        sb.valueChanged.connect(self._set(section, key))
        sb.setFixedSize(110, 32)
        return sb

    # pages

    def _build_general(self) -> None:
        g = self.draft.general
        self._section(_("Idioma"))
        ui = QComboBox()
        ui.addItem(_("Automático ({language})").format(language=i18n.UI_LANGUAGES[i18n.system_language()]), "")
        for code, name in i18n.UI_LANGUAGES.items():
            ui.addItem(name, code)
        ui.setCurrentIndex(max(0, ui.findData(g.ui_language)))
        ui.currentIndexChanged.connect(lambda _i: self._set("general", "ui_language")(ui.currentData()))
        ui.setMinimumWidth(230)
        ui.setFixedHeight(32)
        title = _("Idioma de la interfaz")
        if i18n.current() != "en":  # the globe and the English word help whoever can't read this language
            title += f' <span style="color:{self.colors.muted.name()}">· Language</span>'
        self._row(title, ui, _("Los nombres de los emojis siguen los idiomas de búsqueda."), icon="language")

        self._section(_("Atajo"))
        seq = QKeySequenceEdit(QKeySequence(g.shortcut))
        seq.setMaximumSequenceLength(1)
        seq.setClearButtonEnabled(True)
        for act in seq.findChildren(QAction):  # Qt's own clear icon ignores the theme
            if act.objectName() == "_q_qlineeditclearaction":
                act.setIcon(icons.icon("close", self.colors.muted, self.colors.text, 14))
        seq.setMinimumWidth(200)
        seq.keySequenceChanged.connect(
            lambda ks: self._set("general", "shortcut")(ks.toString(QKeySequence.SequenceFormat.PortableText)))
        self._row(_("Atajo global"), seq, shortcut_hint(g.shortcut))

        self._section(_("Al abrir"))
        self._row(_("Mostrar"), self._combo(OPEN_VIEW_LABELS, "general", "open_view"))
        tone = QComboBox()
        for i, (sw, name) in enumerate(zip(TONE_SWATCHES, TONE_NAMES)):
            tone.addItem(f"{sw}  {_(name)}", i)
        tone.setCurrentIndex(g.skin_tone)
        tone.currentIndexChanged.connect(lambda i: self._set("general", "skin_tone")(i))
        tone.setMinimumWidth(230)
        self._row(_("Tono de piel por defecto"), tone)

        self._section(_("Al elegir un emoji"))
        self._row(_("Cerrar la ventana"), self._switch("general", "close_on_select"),
                  _("Desactivado: la ventana sigue abierta y cada emoji que elijas se inserta al instante."))
        self._row(_("Shift hace lo contrario"), self._switch("general", "shift_inverts"),
                  _("Shift+Enter o Shift+clic inserta sin cerrar (o cierra, si la ventana no se cierra sola)."))

        self._section(_("Idiomas de búsqueda"))
        langs = QListWidget()
        langs.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        langs.setMinimumHeight(170)
        others = sorted({*builder.DEFAULT_LOCALES, *builder.EMOJIBASE_LOCALES, "pt-pt", "ca", "gl", "eu"}
                        - set(g.languages), key=lambda c: _(LANGUAGE_NAMES.get(c, c)))
        for code in [*g.languages, *others]:
            item = QListWidgetItem(f"{_(LANGUAGE_NAMES.get(code, code))}  ({code})")
            item.setData(Qt.ItemDataRole.UserRole, code)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
            item.setCheckState(Qt.CheckState.Checked if code in g.languages else Qt.CheckState.Unchecked)
            langs.addItem(item)

        def langs_changed(*_a: object) -> None:
            chosen = [langs.item(i).data(Qt.ItemDataRole.UserRole) for i in range(langs.count())
                      if langs.item(i).checkState() == Qt.CheckState.Checked]
            if chosen:
                self._set("general", "languages")(chosen)

        langs.itemChanged.connect(langs_changed)
        langs.model().rowsMoved.connect(langs_changed)
        self._card.addWidget(langs)
        self._note(_("Se busca en todos los marcados a la vez. Arrastra para ordenar: el primero da los nombres. "
                   "Los idiomas nuevos se descargan solos al aplicar."))

        self._section(_("Historial"))
        clear = QPushButton(icons.icon("clear", self.colors.text), " " + _("Borrar historial"))
        clear.clicked.connect(self._clear_history)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self._spin(0, 200, "general", "recents_max"))
        h.addWidget(clear)
        self._row(_("Recientes a guardar"), row)

        self._section(_("Palabras propias"))
        self._build_custom_words()

    def _build_custom_words(self) -> None:
        """The words the user added to emojis and kaomoji (Ctrl+T in the picker). Saved at once."""
        st = self.app.st
        tree = QTreeWidget()
        tree.setColumnCount(2)
        tree.setHeaderHidden(True)
        tree.setRootIsDecorated(False)
        tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
                             | QAbstractItemView.EditTrigger.SelectedClicked)
        emoji_font = tree.font()
        emoji_font.setFamily(emoji_family())
        emoji_font.setPixelSize(20)
        for item, words in sorted(st.custom_words.items(), key=lambda kv: kv[1][0].lower()):
            row = QTreeWidgetItem([item, ", ".join(words)])
            row.setData(0, Qt.ItemDataRole.UserRole, item)
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
            if self.app.db.find(item) is not None:
                row.setFont(0, emoji_font)
            tree.addTopLevelItem(row)
        tree.resizeColumnToContents(0)
        tree.setFixedHeight(min(240, max(40, tree.topLevelItemCount() * 32 + 6)))
        tree.setColumnWidth(0, min(max(tree.columnWidth(0) + 16, 60), 200))
        self._card.addWidget(tree)

        def save() -> None:
            st.custom_words = {}
            for i in range(tree.topLevelItemCount()):
                row = tree.topLevelItem(i)
                words = list(dict.fromkeys(w.strip() for w in row.text(1).split(",") if w.strip()))
                if words:
                    st.custom_words[row.data(0, Qt.ItemDataRole.UserRole)] = words
            self.app.index.set_custom(st.custom_words)
            self.app.picker._extra_index.clear()
            state.save(st)
            self.app.picker.refresh()

        def edited(row: QTreeWidgetItem, column: int) -> None:
            if column == 0:  # only the words can change
                tree.blockSignals(True)
                row.setText(0, row.data(0, Qt.ItemDataRole.UserRole))
                tree.blockSignals(False)
                return
            if not row.text(1).strip():
                tree.takeTopLevelItem(tree.indexOfTopLevelItem(row))
            save()

        def remove() -> None:
            for row in tree.selectedItems():
                tree.takeTopLevelItem(tree.indexOfTopLevelItem(row))
            save()

        tree.itemChanged.connect(edited)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 6, 0, 4)
        note = self._note(_("Doble clic en las palabras para cambiarlas. Para añadir, en el selector: Ctrl+T "
                            "o clic derecho sobre un emoji. Se guarda al momento.") if st.custom_words else
                          _("Aún no has añadido palabras. En el selector: Ctrl+T o clic derecho sobre un emoji, "
                            "«Palabras propias…»."))
        self._card.removeWidget(note)
        buttons.addWidget(note, 1)
        rm = QPushButton(_("Quitar"))
        rm.clicked.connect(remove)
        rm.setVisible(bool(st.custom_words))
        buttons.addWidget(rm, 0, Qt.AlignmentFlag.AlignTop)
        self._card.addLayout(buttons)
        tree.setVisible(bool(st.custom_words))

    def _build_insertion(self) -> None:
        i = self.draft.insertion
        self._section(_("Cómo se inserta"))
        self._row(_("Método"), self._combo(METHOD_LABELS, "insertion", "method"))
        if WINDOWS:
            self._row(_("Copiar también al portapapeles"), self._switch("insertion", "keep_in_clipboard"),
                      _("El emoji se escribe directamente; el portapapeles no se toca salvo que actives esto."))
        else:
            self._row(_("Dejar el emoji en el portapapeles"), self._switch("insertion", "keep_in_clipboard"),
                      _("Desactivado: después de insertar se restaura lo que tenías copiado."))
            self._row(_("Capturar el teclado"), self._switch("insertion", "capture_keyboard"),
                      _("El chat no pierde el foco mientras eliges: es más rápido y ninguna tecla llega al chat."))
            self._row(_("Espera extra antes de pegar"), self._spin(0, 1000, "insertion", "paste_delay_ms", " ms"),
                      _("0 = inmediato. Súbela solo si una app concreta no recibe el emoji."))

            self._section(_("Terminales"))
            self._note(_("Clases de ventana que pegan con Ctrl+Shift+V (una por línea)"))
            terms = QPlainTextEdit("\n".join(i.terminals))
            terms.setFixedHeight(200)
            terms.textChanged.connect(lambda: self._set("insertion", "terminals")(
                [t.strip() for t in terms.toPlainText().splitlines() if t.strip()]))
            self._card.addWidget(terms)
            self._card.addWidget(ResizeGrip(terms, self.colors))

        self._section(_("Diagnóstico"))
        rows = []
        for what, _ok, _fix in self.app.diagnostics():
            label = QLabel()
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._row(what, label)
            rows.append(label)

        def check() -> None:
            for label, (_what, ok, fix) in zip(rows, self.app.diagnostics()):
                color = "#3fb950" if ok else "#e5484d"
                text = _("Funciona") if ok else fix
                label.setText(f'<span style="color:{color}">●</span>&nbsp; {text}')
        test = QPushButton(icons.icon("refresh", self.colors.text), " " + _("Comprobar de nuevo"))
        test.clicked.connect(check)
        self._row("", test)
        check()

    def _build_window(self) -> None:
        self._section(_("Posición"))
        self._row(_("Dónde aparece"), self._combo(POSITION_LABELS, "window", "position"))
        self._row(_("Fijar donde la deje"), self._switch("window", "pinned"),
                  _("Igual que el botón de pin: arrastra la ventana y se abrirá ahí (una posición por pantalla)."))
        self._row(_("Mostrar en la barra de tareas"), self._switch("window", "show_in_taskbar"),
                  _("Solo mientras está abierta."))
        self._section(_("Aspecto"))
        self._row(_("Tema"), self._combo(THEME_LABELS, "window", "theme"))
        self._row(_("Tamaño de los emojis"), self._spin(16, 96, "window", "emoji_size", " px"))
        self._row(_("Columnas"), self._spin(4, 20, "window", "columns"))
        self._row(_("Filas"), self._spin(2, 15, "window", "rows"))
        self._row(_("Animaciones"), self._switch("window", "animations"))
        if not WINDOWS:
            self._row(_("Fondo translúcido con desenfoque"), self._switch("window", "blur"))

    def _build_system(self) -> None:
        self._section(_("Sesión"))
        self._row(_("Iniciar con la sesión"), self._switch("system", "autostart"),
                  _("Queda residente en segundo plano para abrir al instante."))
        self._row(_("Icono en la bandeja del sistema"), self._switch("system", "tray_icon"))
        self._section(_("Datos de emojis"))
        self._row(_("Buscar datos nuevos"), self._switch("system", "check_updates"), _("Una vez al día, en segundo plano. Un fallo de red no afecta a la app."))
        self._row(_("Avisar de nuevas versiones de Emojify"), self._switch("system", "check_app_updates"),
                  _("Una vez al día; solo avisa una vez por versión."))
        db = self.app.db
        src = db.sources
        origin = _("copia actualizada") if db.path == paths.USER_EMOJI_FILE else _("datos incluidos con la app")
        btn = QPushButton(icons.icon("refresh", self.colors.text), " " + _("Actualizar ahora"))
        self._row(_("Datos instalados"), btn, f"{len(db.emojis)} emojis · Emojibase {src.get('emojibase', '?')} · "
                                          f"CLDR {src.get('cldr', '?')} · {origin}")
        status = self._note("")

        def update() -> None:
            btn.setEnabled(False)
            status.setText(_("Descargando…"))

            def done(ok: bool, msg: str) -> None:
                if not isValid(btn):
                    return  # the window was closed meanwhile
                btn.setEnabled(True)
                status.setText(msg.splitlines()[-1] if msg else (_("Listo") if ok else _("Error")))
            self.app.run_update(force=False, quiet=True, done=done)
        btn.clicked.connect(update)
        self._section(_("Archivos"))
        open_cfg = QPushButton(icons.icon("open", self.colors.text), " " + _("Abrir"))
        open_cfg.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.CONFIG_FILE))))
        self._row(_("config.toml"), open_cfg, str(paths.CONFIG_FILE))

    def _build_about(self) -> None:
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(20, 20, 20, 18)
        box.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(self.app.icon.pixmap(QSize(72, 72)))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(logo)
        name = QLabel(f"Emojify {__version__}")
        name.setObjectName("pageTitle")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(name)
        desc = QLabel(_("Selector de emojis que inserta el emoji en la ventana activa."))
        desc.setObjectName("muted")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        box.addWidget(desc)
        version = QLabel()
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version.setTextFormat(Qt.TextFormat.RichText)
        version.setOpenExternalLinks(True)
        version.hide()  # shown once there is something to say
        check = QPushButton(icons.icon("refresh", self.colors.text), " " + _("Buscar actualizaciones"))
        welcome = QPushButton(_("Ver la bienvenida"))
        update = QPushButton(_("Actualizar ahora"))
        update.setObjectName("primary")
        update.setVisible(False)
        welcome.clicked.connect(self.app.show_welcome)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(check)
        row.addWidget(welcome)
        row.addWidget(update)
        row.addStretch(1)
        box.addSpacing(6)
        box.addLayout(row)
        box.addWidget(version)
        self._col.addWidget(lift(card, self.colors))

        def show(latest: str, newer: bool) -> None:
            if not isValid(check):
                return  # the window was closed meanwhile
            from ..appupdate import RELEASES_PAGE

            from ..appupdate import can_update

            check.setEnabled(True)
            if newer:
                version.show()
                version.setText(_("Hay una versión nueva: {version}").format(version=latest)
                                + f' — <a href="{RELEASES_PAGE}">' + _("Notas") + "</a>")
                update.setVisible(can_update())
            elif latest:
                version.show()
                version.setText(_("Tienes la versión más reciente."))
            else:
                version.show()
                version.setText(_("No se pudo comprobar (¿sin conexión?)."))

        def updated(ok: bool, message: str) -> None:
            if not isValid(update):
                return
            update.setEnabled(True)
            version.setText(message)

        def do_update() -> None:
            update.setEnabled(False)
            version.setText(_("Descargando e instalando…"))
            self.app.update_app(updated)

        update.clicked.connect(do_update)

        def run() -> None:
            check.setEnabled(False)
            version.show()
            version.setText(_("Comprobando…"))
            self.app.check_app_update(notify=False, done=show)
        check.clicked.connect(run)
        if self.app.latest_version:
            from ..appupdate import is_newer
            show(self.app.latest_version, is_newer(self.app.latest_version))

        self._section(_("Atajos de teclado"))
        keys = [
            (_("Enter / clic"), _("Insertar el emoji")),
            (_("Shift+Enter / Shift+clic"), _("Insertar y hacer lo contrario de «Cerrar la ventana»")),
            (_("Flechas, RePág, AvPág"), _("Moverse por los emojis")),
            (_("Espacio"), _("Elegir el tono de piel del emoji (con la búsqueda vacía)")),
            (_("Tab, Shift+← / →"), _("Cambiar de categoría")),
            ("Ctrl+Tab", _("Cambiar de apartado")),
            ("Ctrl+C", _("Copiar el emoji (el que está bajo el ratón, si lo hay)")),
            ("Ctrl+D", _("Añadir o quitar de favoritos")),
            ("Ctrl+N", _("Nuevo texto")),
            ("Ctrl+0 … 5", _("Tono de piel por defecto")),
            ("Ctrl+,", _("Ajustes")),
            ("Esc", _("Borrar la búsqueda; otra vez, cerrar")),
        ]
        for combo, what in keys:
            if self._card.count():
                sep = QFrame()
                sep.setObjectName("separator")
                self._card.addWidget(sep)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 7, 0, 7)
            h.setSpacing(12)
            cell = QWidget()
            cell.setFixedWidth(200)
            QHBoxLayout(cell).addWidget(keycap(combo), 0, Qt.AlignmentFlag.AlignLeft)
            cell.layout().setContentsMargins(0, 0, 0, 0)
            h.addWidget(cell)
            label = QLabel(what)
            label.setWordWrap(True)
            h.addWidget(label, 1)
            self._card.addWidget(row)

        self._section(_("Créditos"))
        link = lambda url, text: f'<a href="{url}">{text}</a>'
        credits = QLabel(
            _("Icono de la app: {author} (Flaticon)").format(author=link(ICON_AUTHOR_URL, "Sofyan Rofiq")) + "<br>"
            + _("Datos de emojis: {a} y {b}").format(a=link("https://emojibase.dev", "Emojibase"),
                                                      b=link("https://cldr.unicode.org", "Unicode CLDR")) + "<br>"
            + _("Emojis: {font}").format(font=self._emoji_font_credit(link)))
        credits.setTextFormat(Qt.TextFormat.RichText)
        credits.setOpenExternalLinks(True)
        credits.setWordWrap(True)
        credits.setContentsMargins(0, 8, 0, 8)
        self._card.addWidget(credits)

    @staticmethod
    def _emoji_font_credit(link) -> str:
        family = emoji_family()
        if "twemoji" in family.lower():
            return link("https://github.com/mozilla/twemoji-colr", "Twemoji") + " (Twitter/X, CC-BY 4.0)"
        if family in ("Noto Color Emoji", "Emojify Color Emoji"):  # ours is Noto under its own name
            return "Noto Color Emoji (Google)"
        return family

    def _clear_history(self) -> None:
        answer = CardDialog.ask(self, self.colors, self.app.icon, _("Borrar historial"),
                                _("¿Borrar los recientes y el conteo de uso? Los favoritos se conservan."),
                                [("no", _("Cancelar"), False), ("yes", _("Borrar"), True)])
        if answer == "yes":
            self.app.st.clear_history()
            state.save(self.app.st)
            self.app.picker.refresh()
