"""Scrollable monospace tab view with click-to-edit and a playback cursor."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QMouseEvent, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit

from ..core.render import RenderResult


class TabView(QPlainTextEdit):
    noteClicked = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setUndoRedoEnabled(False)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(max(font.pointSize(), 11))
        self.setFont(font)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.result: RenderResult | None = None
        self._cursor_tick: int | None = None
        self._selected: int | None = None
        self._hover: int | None = None
        self.setPlaceholderText("Open a .wav or .mp3 file (or drop it here), choose the instrument and tuning, "
                                "then press Analyze.")

    # ------------------------------------------------------------------ content
    def set_result(self, result: RenderResult | None) -> None:
        bar = self.verticalScrollBar().value()
        self.result = result
        self.setPlainText(result.text if result else "")
        self.verticalScrollBar().setValue(bar)
        self._refresh()

    def chars_per_line(self) -> int:
        fm = self.fontMetrics()
        w = self.viewport().width() - 2 * self.document().documentMargin()
        return max(60, int(w / max(fm.horizontalAdvance("0"), 1)) - 1)

    # ------------------------------------------------------------------ mapping
    def _note_at_pos(self, pos) -> int | None:
        if not self.result:
            return None
        cur = self.cursorForPosition(pos)
        line, col = cur.blockNumber(), cur.positionInBlock()
        # cursorForPosition rounds to the nearest gap; check both neighbours
        return self.result.note_at(line, col) or self.result.note_at(line, max(col - 1, 0))

    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            nid = self._note_at_pos(e.position().toPoint())
            if nid is not None:
                self._selected = nid
                self._refresh()
                self.noteClicked.emit(nid)
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        nid = self._note_at_pos(e.position().toPoint())
        if nid != self._hover:
            self._hover = nid
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if nid else Qt.CursorShape.IBeamCursor)
            self._refresh()
        super().mouseMoveEvent(e)

    # ------------------------------------------------------------------ highlights
    def set_cursor_tick(self, tick: int | None, follow: bool = True) -> None:
        if tick == self._cursor_tick:
            return
        self._cursor_tick = tick
        self._refresh(scroll_to_cursor=follow)

    def _span_selection(self, line: int, c0: int, c1: int, color: QColor, bold: bool = False):
        sel = QTextEdit.ExtraSelection()
        block = self.document().findBlockByNumber(line)
        cur = QTextCursor(block)
        cur.setPosition(block.position() + c0)
        cur.setPosition(block.position() + min(c1, block.length() - 1), QTextCursor.MoveMode.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setBackground(color)
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        sel.format = fmt
        sel.cursor = cur
        return sel

    def _refresh(self, scroll_to_cursor: bool = False) -> None:
        sels = []
        r = self.result
        if r is not None:
            if self._cursor_tick is not None and self._cursor_tick in r.tick_positions:
                first, last, col = r.tick_positions[self._cursor_tick]
                for line in range(first, last + 1):
                    sels.append(self._span_selection(line, col, col + 1, QColor(80, 170, 255, 110)))
                if scroll_to_cursor:
                    block = self.document().findBlockByNumber(last)
                    cur = QTextCursor(block)
                    cur.setPosition(block.position() + min(col, block.length() - 1))
                    self.setTextCursor(cur)
                    self.ensureCursorVisible()
            for span in r.spans:
                if span.note_id == self._selected:
                    sels.append(self._span_selection(span.line, span.col_start, span.col_end,
                                                     QColor(255, 170, 40, 170), bold=True))
                elif span.note_id == self._hover:
                    sels.append(self._span_selection(span.line, span.col_start, span.col_end,
                                                     QColor(255, 220, 120, 120)))
        self.setExtraSelections(sels)

    def clear_selection(self) -> None:
        self._selected = None
        self._refresh()
