"""Shared window chrome: frameless rounded card with shadow, custom title bar, switches."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QRectF, QSize, Qt, Property, Signal
from PySide6.QtGui import QColor, QIcon, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton,
                               QToolButton, QVBoxLayout, QWidget)

from ..i18n import _
from . import icons, theme
from .effects import kwindoweffects, rounded_region, shadow_pixmap

SHADOW = 18
RADIUS = 14


def rgba(col: QColor) -> str:
    return f"rgba({col.red()},{col.green()},{col.blue()},{col.alphaF():.3f})"


def stylesheet(c: theme.Colors) -> str:
    """Common look for settings-like windows."""
    field = rgba(c.surface)
    return f"""
        QWidget {{ color: {rgba(c.text)}; }}
        QLabel#muted {{ color: {rgba(c.muted)}; font-size: 9pt; }}
        QLabel#pageTitle {{ font-size: 15pt; font-weight: 600; }}
        QLabel#sectionTitle {{ font-weight: 600; padding: 10px 0 1px 2px; }}
        QLabel#keycap {{ background: {rgba(c.hover)}; border: 1px solid {rgba(c.border)};
            border-bottom-width: 2px; border-radius: 5px; padding: 1px 6px; font-size: 9pt; }}
        QLabel a {{ color: {rgba(c.accent)}; }}
        QFrame#card {{ background: {field}; border: 1px solid {rgba(c.border)}; border-radius: 10px; }}
        QFrame#separator {{ background: {rgba(c.border)}; max-height: 1px; min-height: 1px; border: none; }}
        QListWidget#nav {{ background: transparent; border: none; outline: none; padding: 2px; }}
        QListWidget#nav::item {{ padding: 8px 10px; border-radius: 8px; margin: 1px 0; }}
        QListWidget#nav::item:hover {{ background: {rgba(c.hover)}; }}
        QListWidget#nav::item:selected {{ background: {rgba(c.selected)}; color: {rgba(c.text)}; }}
        QListWidget {{ background: transparent; border: none; outline: none; }}
        QTreeWidget {{ background: transparent; border: none; outline: none; }}
        QTreeWidget::item {{ padding: 4px 4px; border-radius: 6px; }}
        QTreeWidget::item:hover {{ background: {rgba(c.hover)}; }}
        QTreeWidget::item:selected {{ background: {rgba(c.selected)}; color: {rgba(c.text)}; }}
        QListWidget::item {{ padding: 3px 4px; border-radius: 6px; }}
        QListWidget::item:hover {{ background: {rgba(c.hover)}; }}
        QListWidget::item:selected {{ background: {rgba(c.selected)}; color: {rgba(c.text)}; }}
        QComboBox, QSpinBox, QLineEdit, QPlainTextEdit, QKeySequenceEdit QLineEdit {{
            background: {rgba(c.window)}; border: 1px solid {rgba(c.border)}; border-radius: 7px;
            padding: 4px 8px; selection-background-color: {rgba(c.accent)};
        }}
        QComboBox, QSpinBox, QLineEdit {{ min-height: 22px; max-height: 30px; }}
        QComboBox:hover, QSpinBox:hover, QLineEdit:hover, QPlainTextEdit:hover {{ border-color: {rgba(c.muted)}; }}
        QComboBox:focus, QSpinBox:focus, QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {rgba(c.focus)}; }}
        QComboBox {{ padding-right: 30px; combobox-popup: 0; }}
        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 28px;
            border: none; background: transparent; }}
        QComboBox::down-arrow {{ image: url("{icons.file("chevron_down", c.muted)}"); width: 14px; height: 14px; }}
        QComboBox::down-arrow:hover, QComboBox::down-arrow:on {{ image: url("{icons.file("chevron_down", c.text)}"); }}
        QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 8px; border-radius: 6px; }}
        QComboBox QAbstractItemView::item:hover {{ background: {rgba(c.hover)}; }}
        QComboBox QAbstractItemView::item:selected {{ background: {rgba(c.selected)}; color: {rgba(c.text)}; }}
        QSpinBox {{ padding-right: 24px; }}
        QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 22px; border: none;
            background: transparent; }}
        QSpinBox::up-button {{ subcontrol-position: top right; margin: 3px 3px 0 0; }}
        QSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 3px 3px 0; }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {rgba(c.hover)}; border-radius: 4px; }}
        QSpinBox::up-arrow {{ image: url("{icons.file("chevron_up", c.muted, 12)}"); width: 11px; height: 11px; }}
        QSpinBox::down-arrow {{ image: url("{icons.file("chevron_down", c.muted, 12)}"); width: 11px; height: 11px; }}
        QComboBox QAbstractItemView {{ background: {rgba(c.window)}; border: 1px solid {rgba(c.border)};
            border-radius: 8px; padding: 4px; selection-background-color: {rgba(c.selected)}; outline: none; }}
        QPushButton {{ background: {rgba(c.hover)}; border: 1px solid {rgba(c.border)}; border-radius: 8px;
            padding: 6px 16px; }}
        QPushButton:hover {{ border-color: {rgba(c.muted)}; }}
        QPushButton:pressed {{ background: {rgba(c.selected)}; }}
        QPushButton:focus {{ border-color: {rgba(c.focus)}; }}
        QPushButton:disabled {{ color: {rgba(theme.mix(c.text, c.window, 0.6))}; background: transparent; }}
        QPushButton#primary {{ background: {rgba(c.accent)}; color: {rgba(c.accent_text)}; border: none; }}
        QPushButton#primary:hover {{ background: {rgba(c.accent.lighter(112))}; }}
        QPushButton#primary:focus {{ border: 2px solid {rgba(c.focus if theme.contrast(c.focus, c.accent) >= 1.5 else c.text)};
            padding: 4px 14px; }}
        QPushButton#primary:disabled {{ background: {rgba(c.hover)}; color: {rgba(theme.mix(c.text, c.window, 0.6))}; }}
        QPushButton#flat {{ background: transparent; border: none; padding: 4px 10px; color: {rgba(c.muted)}; }}
        QPushButton#flat:hover {{ color: {rgba(c.text)}; background: {rgba(c.hover)}; }}
        QPushButton#flat:focus {{ color: {rgba(c.text)}; border: 1px solid {rgba(c.focus)}; padding: 3px 9px; }}
        QListWidget::indicator, QTreeWidget::indicator {{ width: 16px; height: 16px; border-radius: 4px;
            border: 1px solid {rgba(c.muted)}; background: {rgba(c.window)}; }}
        QListWidget::indicator:hover, QTreeWidget::indicator:hover {{ border-color: {rgba(c.text)}; }}
        QListWidget::indicator:checked, QTreeWidget::indicator:checked {{ border-color: {rgba(c.accent)};
            background: {rgba(c.accent)}; image: url("{icons.file("check", c.accent_text, 16)}"); }}
        QToolButton#titleButton {{ border: none; border-radius: 7px; background: transparent; font-size: 13px;
            color: {rgba(c.muted)}; }}
        QToolButton#titleButton:hover {{ background: #e5484d; color: white; }}
        QScrollArea {{ background: transparent; border: none; }}
        QScrollArea > QWidget > QWidget {{ background: transparent; }}
        QScrollBar:vertical {{ background: {rgba(c.hover)}; width: 10px; margin: 0; border-radius: 5px; }}
        QScrollBar::handle:vertical {{ background: {rgba(c.muted)}; border-radius: 5px; min-height: 32px; }}
        QScrollBar::handle:vertical:hover {{ background: {rgba(c.text)}; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
            background: none; height: 0; }}
        QToolTip {{ background: {rgba(c.window)}; color: {rgba(c.text)}; border: 1px solid {rgba(c.border)};
            border-radius: 6px; padding: 4px 8px; }}
    """


def lift(widget: QWidget, colors: theme.Colors) -> QWidget:
    """A soft shadow under a card, so it rises a little from the window."""
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(18)
    shadow.setOffset(0, 2)
    shadow.setColor(QColor(0, 0, 0, 80 if colors.dark else 30))
    widget.setGraphicsEffect(shadow)
    return widget


def keycap(keys: str) -> QLabel:
    """A key combination drawn like a key ("Ctrl+D")."""
    label = QLabel(keys)
    label.setObjectName("keycap")
    return label


class CardMixin:
    """Paints the shadow + rounded translucent card and enables KWin blur."""

    colors: theme.Colors

    def _init_card(self: QWidget) -> None:  # type: ignore[misc]
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def card_rect(self: QWidget) -> QRect:  # type: ignore[misc]
        return self.rect().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)

    def paint_card(self: QWidget) -> None:  # type: ignore[misc]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = self.card_rect()
        p.drawPixmap(0, 0, shadow_pixmap(card.width(), card.height(), SHADOW, RADIUS,
                                         120 if self.colors.dark else 70, self.devicePixelRatioF()))
        p.setPen(self.colors.border)
        p.setBrush(self.colors.window)
        p.drawRoundedRect(QRectF(card).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)

    def apply_blur(self: QWidget, enabled: bool) -> None:  # type: ignore[misc]
        handle = self.windowHandle()
        if handle is not None and enabled:
            kwindoweffects.set_blur(handle, True, rounded_region(self.card_rect(), RADIUS))


class TitleBar(QWidget):
    """Icon, title and close button; dragging it moves the window."""

    close_clicked = Signal()

    def __init__(self, title: str, icon: QIcon, parent: QWidget, colors: theme.Colors, minimize: bool = False) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 0, 0)
        lay.setSpacing(8)
        self.icon = QLabel(self)
        self.icon.setPixmap(icon.pixmap(QSize(20, 20)))
        lay.addWidget(self.icon)
        self.title = QLabel(title, self)
        self.title.setStyleSheet("font-weight: 600;")
        lay.addWidget(self.title, 1)
        if minimize:
            mini = QToolButton(self)
            mini.setObjectName("titleButton")
            mini.setIcon(icons.icon("minimize", colors.muted, None, 16))
            mini.setToolTip(_("Minimizar"))
            mini.setAccessibleName(_("Minimizar"))
            mini.setFixedSize(30, 28)
            mini.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            mini.clicked.connect(lambda: self.window().showMinimized())
            lay.addWidget(mini)
        self.close_btn = QToolButton(self)
        self.close_btn.setObjectName("titleButton")
        self.close_btn.setIcon(icons.icon("close", colors.muted, None, 16))
        self.close_btn.setToolTip(_("Cerrar"))
        self.close_btn.setAccessibleName(_("Cerrar"))
        self.close_btn.setFixedSize(30, 28)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.clicked.connect(self.close_clicked.emit)
        lay.addWidget(self.close_btn)
        self.setFixedHeight(34)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()


class ResizeGrip(QWidget):
    """Bar under a text box: dragging it changes the box height."""

    def __init__(self, target: QWidget, colors: theme.Colors, minimum: int = 80, maximum: int = 700) -> None:
        super().__init__()
        self.target, self.colors, self.minimum, self.maximum = target, colors, minimum, maximum
        self.setFixedHeight(12)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip(_("Arrastra para cambiar el tamaño"))
        self._start_y = 0.0
        self._start_h = 0

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._start_y = event.globalPosition().y()
        self._start_h = self.target.height()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            h = round(self._start_h + event.globalPosition().y() - self._start_y)
            self.target.setFixedHeight(max(self.minimum, min(self.maximum, h)))

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.colors.muted)
        cx, cy = self.width() / 2, self.height() / 2
        for dx in (-8, 0, 8):
            p.drawEllipse(QRectF(cx + dx - 1.6, cy - 1.6, 3.2, 3.2))


class Switch(QCheckBox):
    """iOS/Plasma-like toggle switch drawn with the accent color."""

    def __init__(self, colors: theme.Colors, checked: bool = False) -> None:
        super().__init__()
        self.colors = colors
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 28)  # room for the focus ring around the 40x22 track
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click doesn't leave a ring behind
        self._pos = 1.0 if checked else 0.0
        self.setChecked(checked)
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(120)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def hitButton(self, pos) -> bool:  # whole widget is clickable
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        return QSize(46, 28)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.colors
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if self.hasFocus():
            p.setPen(QPen(c.focus, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            ring = r.adjusted(-2.5, -2.5, 2.5, 2.5)
            p.drawRoundedRect(ring, ring.height() / 2, ring.height() / 2)
        off = QColor(c.muted)
        off.setAlpha(110)
        on = QColor(c.accent)
        t = self._pos
        track = QColor(round(off.red() + (on.red() - off.red()) * t), round(off.green() + (on.green() - off.green()) * t),
                       round(off.blue() + (on.blue() - off.blue()) * t), round(off.alpha() + (255 - off.alpha()) * t))
        if not self.isEnabled():
            track.setAlpha(60)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.left() + 3 + (r.width() - d - 6) * t
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))


class CardDialog(CardMixin, QDialog):
    """Small confirmation dialog with the same look. Returns the clicked button's key."""

    def __init__(self, parent: QWidget, colors: theme.Colors, icon: QIcon, title: str, text: str,
                 buttons: list[tuple[str, str, bool]]) -> None:
        super().__init__(parent)
        self.colors = colors
        self._init_card()
        self.setWindowTitle(title)
        self.setModal(True)
        self.result_key = ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW + 16, SHADOW + 10, SHADOW + 16, SHADOW + 16)
        outer.setSpacing(12)
        bar = TitleBar(title, icon, self, colors)
        bar.close_clicked.connect(self.reject)
        outer.addWidget(bar)
        label = QLabel(text, self)
        label.setWordWrap(True)
        label.setMinimumWidth(340)
        outer.addWidget(label)
        row = QHBoxLayout()
        row.addStretch(1)
        for key, caption, primary in buttons:
            btn = QPushButton(caption, self)
            if primary:
                btn.setObjectName("primary")
                btn.setDefault(True)
            btn.clicked.connect(lambda _=False, k=key: self._done(k))
            row.addWidget(btn)
        outer.addLayout(row)
        self.setStyleSheet(stylesheet(colors))

    def _done(self, key: str) -> None:
        self.result_key = key
        self.accept()

    def paintEvent(self, event: QPaintEvent) -> None:
        self.paint_card()

    @staticmethod
    def ask(parent: QWidget, colors: theme.Colors, icon: QIcon, title: str, text: str,
            buttons: list[tuple[str, str, bool]]) -> str:
        dlg = CardDialog(parent, colors, icon, title, text, buttons)
        dlg.exec()
        return dlg.result_key
