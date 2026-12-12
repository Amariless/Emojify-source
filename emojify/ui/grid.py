"""Emoji grid: list model, painting delegate and keyboard-friendly view."""

from __future__ import annotations

from PySide6.QtCore import (QAbstractListModel, QEasingCurve, QEvent, QModelIndex, QPersistentModelIndex, QRect, QRectF,
                            QSize, Qt, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ..emojidata import Emoji
from . import icons
from .effects import fade_in, ms
from .theme import Colors

EmojiRole = Qt.ItemDataRole.UserRole + 1
SCROLLBAR_WIDTH, SCROLLBAR_MARGIN = 8, 2  # what the picker's stylesheet gives the scrollbar


class EmojiModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self._items: list[tuple[Emoji | None, str]] = []
        self.locales: list[str] = ["en"]  # for the names in tooltips and for screen readers

    def set_items(self, items: list[tuple[Emoji | None, str]]) -> None:
        self.beginResetModel()
        self._items = items
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self._items):
            return None
        emoji, text = self._items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return text
        if role == EmojiRole:
            return emoji
        if role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleTextRole) and emoji is not None:
            return emoji.name(self.locales).capitalize()
        return None

    def item(self, row: int) -> tuple[Emoji | None, str] | None:
        return self._items[row] if 0 <= row < len(self._items) else None


class EmojiDelegate(QStyledItemDelegate):
    def __init__(self, view: "EmojiGrid") -> None:
        super().__init__(view)
        self.view = view
        self.font = QFont()
        self.cell = 44  # height of a cell (and width of an emoji cell)
        self.size = QSize(44, 44)
        self.wide = False  # kaomoji: text wider than a square cell
        self.colors: Colors | None = None
        self.favorites: set[str] = set()

    def configure(self, family: str, emoji_px: int, colors: Colors) -> None:
        self.cell = emoji_px + 14
        self.colors = colors
        self.set_font(family, round(emoji_px * 0.82), QSize(self.cell, self.cell))

    def set_font(self, family: str, px: int, size: QSize) -> None:
        self.font = QFont(family)
        self.font.setPixelSize(px)
        self.font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        self.size = size

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:
        return self.size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> None:
        c = self.colors
        r = option.rect.adjusted(2, 2, -2, -2)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if c and hovered and not selected:  # the selection itself is drawn by the view (it slides)
            hover = QColor(c.hover)
            if index.row() == self.view._hover_row:
                hover.setAlphaF(hover.alphaF() * self.view._hover_t)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(hover)
            painter.drawRoundedRect(r, 9, 9)
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.setFont(self.font)
        painter.setPen(c.text if c else Qt.GlobalColor.black)
        if self.wide:  # wide cells (kaomoji): never spill into the neighbour
            text = QFontMetrics(self.font).elidedText(text, Qt.TextElideMode.ElideRight, option.rect.width() - 12)
        painter.drawText(option.rect, Qt.AlignmentFlag.AlignCenter, text)
        if text in self.favorites and self.view.mark_favorites and c:
            # Filled star tucked inside the rounded corner of the cell (radius 9), clear of the border.
            size = max(9, self.font.pixelSize() // 3)
            star = icons._pixmap("favorite_mark", c.accent.rgba(), size, max(2.0, painter.device().devicePixelRatioF()))
            painter.drawPixmap(r.right() - size - 3, r.top() + 4, star)
        painter.restore()


class EmojiGrid(QListView):
    """Grid that never takes keyboard focus; the search field forwards navigation keys."""

    activated_with = Signal(int, object)  # row, Qt.KeyboardModifiers
    context_requested = Signal(int, object)  # row, global pos

    def __init__(self) -> None:
        super().__init__()
        self.mark_favorites = True
        self.model_ = EmojiModel()
        self.delegate = EmojiDelegate(self)
        self.setModel(self.model_)
        self.setItemDelegate(self.delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setFrameShape(QListView.Shape.NoFrame)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QListView { background: transparent; }")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.context_requested.emit(self.indexAt(pos).row(), self.viewport().mapToGlobal(pos))
        )
        self.verticalScrollBar().setSingleStep(12)
        # Motion: the selection slides from cell to cell; the hover fill fades in.
        self._sel_from: QRectF | None = None  # where the sliding selection starts (content coordinates)
        self._sel_anim = QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self._sel_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sel_anim.valueChanged.connect(lambda _v: self.viewport().update())
        self._hover_row = -1
        self._hover_t = 1.0
        self._hover_anim = QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._hover_step)

    def configure(self, family: str, emoji_px: int, columns: int, rows: int, colors: Colors) -> None:
        self.delegate.configure(family, emoji_px, colors)
        cell = self.delegate.cell
        self.setGridSize(QSize(cell, cell))
        # The style's own scrollbar size can change once the picker's stylesheet applies; use ours.
        # At least `columns` cells wide, wider if the window is (its category bar can be): the cells
        # then share the extra width instead of leaving it empty on the right.
        self._hint = QSize(columns * cell + SCROLLBAR_WIDTH + 2 * SCROLLBAR_MARGIN + 2, rows * cell + 2)
        self.setMinimumWidth(self._hint.width())
        self.setFixedHeight(self._hint.height())
        self.updateGeometry()
        self.columns = columns
        self.per_row = columns
        self.delegate.wide = False

    def sizeHint(self) -> QSize:
        return getattr(self, "_hint", super().sizeHint())

    def use_cells(self, family: str, px: int, per_row: int) -> None:
        """Same grid size, other cells: `per_row` cells across the width (kaomoji are wide)."""
        self.per_row = per_row
        self.delegate.wide = per_row < self.columns
        self.delegate.set_font(family, px, QSize(self.columns * self.delegate.cell // per_row, self.delegate.cell))
        self._fit_cells()

    def _fit_cells(self) -> None:
        """Split the width the cells really get among `per_row` cells, so a row never wraps early
        and leaves a gap on the right. QListView lays out as if the scrollbar were shown, reserving the
        style's scrollbar extent, which differs between styles and changes when the stylesheet applies."""
        extent = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self.verticalScrollBar())
        width = self.maximumViewportSize().width() - extent
        if width <= 0:
            width = self.columns * self.delegate.cell
        # -1: QListView wraps once a cell reaches the last pixel column, not past the width.
        size = QSize(max(1, (width - 1) // self.per_row), self.delegate.cell)
        self.delegate.size = size
        if self.gridSize() != size:
            self.setGridSize(size)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "per_row"):
            self._fit_cells()

    def changeEvent(self, event: QEvent) -> None:  # the stylesheet changes the scrollbar extent
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange and hasattr(self, "per_row"):
            self._fit_cells()

    def set_items(self, items: list[tuple[Emoji | None, str]], select: int = 0) -> None:
        self._sel_anim.stop()
        self._sel_from = None
        self.model_.set_items(items)
        self.select(select if items else -1)

    def fade_in(self) -> None:
        """New content (another category or section): a short fade instead of a hard cut."""
        fade_in(self.viewport(), 160, 0.2)

    # -- motion -------------------------------------------------------------------------

    def _content_rect(self, index: QModelIndex) -> QRectF:
        return QRectF(self.visualRect(index)).translated(0, self.verticalOffset())

    def _selection_rect(self) -> QRectF | None:
        """Where the selection is drawn now, in content coordinates (mid-slide while animating)."""
        idx = self.currentIndex()
        if not idx.isValid() or not self.selectionModel().isSelected(idx):
            return None
        target = self._content_rect(idx)
        if self._sel_from is None or self._sel_anim.state() != QVariantAnimation.State.Running:
            return target
        t = float(self._sel_anim.currentValue())
        a = self._sel_from
        return QRectF(a.x() + (target.x() - a.x()) * t, a.y() + (target.y() - a.y()) * t,
                      a.width() + (target.width() - a.width()) * t, a.height() + (target.height() - a.height()) * t)

    def currentChanged(self, current: QModelIndex, previous: QModelIndex) -> None:
        start = self._selection_rect() if previous.isValid() else None  # mid-slide: continue from there
        if start is None and previous.isValid():
            start = self._content_rect(previous)
        super().currentChanged(current, previous)
        duration = ms(130)
        if start is not None and current.isValid() and duration > 0:
            self._sel_from = start
            self._sel_anim.stop()
            self._sel_anim.setDuration(duration)
            self._sel_anim.start()
        else:
            self._sel_from = None

    def _hover_step(self, value: float) -> None:
        self._hover_t = float(value)
        if self._hover_row >= 0:
            self.viewport().update(self.visualRect(self.model_.index(self._hover_row)))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        super().mouseMoveEvent(event)
        row = self.indexAt(event.position().toPoint()).row()
        if row != self._hover_row:
            self._hover_row = row
            duration = ms(110)
            if row >= 0 and duration > 0:
                self._hover_t = 0.0
                self._hover_anim.stop()
                self._hover_anim.setDuration(duration)
                self._hover_anim.start()
            else:
                self._hover_t = 1.0

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._hover_row = -1

    def paintEvent(self, event: QPaintEvent) -> None:
        c = self.delegate.colors
        rect = self._selection_rect()
        if c is not None and rect is not None:
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = rect.translated(0, -self.verticalOffset()).adjusted(2, 2, -2, -2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c.selected)
            p.drawRoundedRect(r, 9, 9)
            accent = QColor(c.accent)
            accent.setAlpha(200)
            p.setPen(accent)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
            p.end()
        super().paintEvent(event)

    def current_row(self) -> int:
        idx = self.currentIndex()
        return idx.row() if idx.isValid() else -1

    def select(self, row: int) -> None:
        if row < 0 or row >= self.model_.rowCount():
            self.clearSelection()
            self.setCurrentIndex(QModelIndex())
            return
        idx = self.model_.index(row)
        self.setCurrentIndex(idx)
        self.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)

    def move(self, key: int) -> bool:
        """Arrow/page navigation. Returns False if the key is not a navigation key."""
        n = self.model_.rowCount()
        if not n:
            return key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)
        row = max(self.current_row(), 0)
        cols = self._columns()
        page = cols * max(1, self.viewport().height() // self.delegate.cell)
        if key == Qt.Key.Key_Right:
            row = min(row + 1, n - 1)
        elif key == Qt.Key.Key_Left:
            row = max(row - 1, 0)
        elif key == Qt.Key.Key_Down:
            row = row + cols if row + cols < n else (row if row // cols == (n - 1) // cols else n - 1)
        elif key == Qt.Key.Key_Up:
            row = row - cols if row - cols >= 0 else row
        elif key == Qt.Key.Key_PageDown:
            row = min(row + page, n - 1)
        elif key == Qt.Key.Key_PageUp:
            row = max(row - page, 0)
        else:
            return False
        self.select(row)
        return True

    def _columns(self) -> int:
        """Items per row as actually laid out (depends on the scrollbar being visible)."""
        n = self.model_.rowCount()
        if n < 2:
            return 1
        top = self.rectForIndex(self.model_.index(0)).top()
        for i in range(1, n):
            if self.rectForIndex(self.model_.index(i)).top() != top:
                return i
        return n

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        idx = self.indexAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and idx.isValid():
            self.select(idx.row())
            self.activated_with.emit(idx.row(), event.modifiers())
            return
        super().mouseReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            return  # selection happens on release, together with the activation
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.ignore()
