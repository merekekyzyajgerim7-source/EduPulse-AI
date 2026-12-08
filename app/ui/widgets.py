"""Собственные виджеты: карточки KPI, бейджи, диаграммы (QPainter)."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QLabel, QSplitter, QSplitterHandle, QVBoxLayout, QWidget

from ..services import LEVEL_RU
from .theme import (ATT_COLORS, CRITICAL, DANGER, INFO, SUCCESS, WARNING, ATT_GLYPH, BORDER, CHART, LEVEL_COLORS, LEVEL_GLYPH, MUTED, NEUTRAL, STATUS_COLORS, TEXT,
                    badge_css, PRIMARY, BORDER_STRONG)


def card(layout=None, margins=(18, 16, 18, 16), spacing=10):
    f = QFrame()
    f.setObjectName("card")
    lay = layout or QVBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    f.setLayout(lay)
    return f


class WrapLabel(QLabel):
    """Подпись, которая не обрезается: при переносе строк сообщает раскладке реальную высоту текста."""

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        if self.wordWrap() and self.width() > 0:
            s.setHeight(max(s.height(), self.heightForWidth(self.width())))
        return s

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.wordWrap() and e.size().width() != e.oldSize().width():
            self.updateGeometry()


class _Grip(QSplitterHandle):
    """Ручка разделителя: короткая полоска по центру, при наведении — основной цвет."""

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(PRIMARY if self.underMouse() else BORDER_STRONG))
        w, h, r = self.width(), self.height(), self.rect()
        bar = QRectF(w / 2 - 2, h / 2 - 22, 4, 44) if self.orientation() == Qt.Orientation.Horizontal             else QRectF(w / 2 - 22, h / 2 - 2, 44, 4)
        p.drawRoundedRect(bar, 2, 2)


class _Splitter(QSplitter):
    def createHandle(self):
        return _Grip(self.orientation(), self)


def splitter(widgets, stretch=None, vertical=False, name="split"):
    """Панели, размер которых пользователь меняет мышью (ручка между ними подсвечивается)."""
    sp = _Splitter(Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal)
    sp.setObjectName(name)
    sp.setChildrenCollapsible(False)
    sp.setHandleWidth(14)
    for i, w in enumerate(widgets):
        if not isinstance(w, QWidget):           # раскладку оборачиваем в виджет
            box = QWidget()
            w.setContentsMargins(0, 0, 0, 0)
            box.setLayout(w)
            w = box
        sp.addWidget(w)
        sp.setStretchFactor(i, (stretch or [1] * len(widgets))[i])
    return sp


def label(text, name=None, wrap=False):
    lb = WrapLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


class KpiCard(QFrame):
    def __init__(self, title, color):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(4)
        self.title = label(title, "muted")
        self.value = label("0", "kpi")
        self.sub = label("", "muted")
        self.value.setStyleSheet(f"color:{color};")
        for w in (self.title, self.value, self.sub):
            lay.addWidget(w)

    def set(self, value, sub=""):
        self.value.setText(str(value))
        self.sub.setText(sub)


class RiskBadge(QLabel):
    def __init__(self, level="low", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_level(level)

    def set_level(self, level):
        bg, fg, _ = LEVEL_COLORS[level]
        self.setText(f"{LEVEL_GLYPH[level]} {LEVEL_RU[level]}")   # знак дублирует цвет
        self.setStyleSheet(badge_css(bg, fg, "3px 12px"))


class StatusChip(QLabel):
    def __init__(self, status, parent=None):
        super().__init__(status, parent)
        bg, fg = STATUS_COLORS.get(status, NEUTRAL[:2])
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(badge_css(bg, fg))


TONES = {"ok": (SUCCESS, "✓"), "warn": (WARNING, "●"), "bad": (DANGER, "✕"), "crit": (CRITICAL, "▲"),
         "info": (INFO, "i"), "none": (NEUTRAL, "–")}


class StateChip(QLabel):
    """Состояние результата: цвет + знак + текст (смысл не держится только на цвете)."""

    def __init__(self, tone="none", text="", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state(tone, text)

    def set_state(self, tone, text):
        (bg, fg, _), glyph = TONES[tone]
        self.setText(f"{glyph} {text}")
        self.setStyleSheet(badge_css(bg, fg, "4px 12px"))


class _Chart(QWidget):
    def paint_text(self, p, rect, text, color=MUTED, size=9, align=Qt.AlignmentFlag.AlignCenter, bold=False):
        f = QFont(self.font())
        f.setPointSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(rect, align, text)


class Donut(_Chart):
    def __init__(self):
        super().__init__()
        self.data, self.center = [], ""
        self.setMinimumSize(180, 150)

    def set_data(self, data, center=""):
        self.data, self.center = data, center
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.height() - 10, 160)
        rect = QRectF(10, (self.height() - size) / 2, size, size).adjusted(10, 10, -10, -10)
        total = sum(v for _, v, _ in self.data) or 1
        start = 90 * 16
        for _, v, col in self.data:
            span = -int(v / total * 360 * 16)
            pen = QPen(QColor(col), 20)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawArc(rect, start, span)
            start += span
        self.paint_text(p, rect, self.center, TEXT, 15, bold=True)
        y = self.height() / 2 - len(self.data) * 12
        for i, (name, v, col) in enumerate(self.data):
            x = size + 40
            p.setBrush(QColor(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x, y + i * 26 + 4, 10, 10), 3, 3)
            self.paint_text(p, QRectF(x + 18, y + i * 26, 170, 18), f"{name} · {v}", TEXT, 9, Qt.AlignmentFlag.AlignLeft)


class LineChart(_Chart):
    def __init__(self, ymin=None, ymax=None, suffix=""):
        super().__init__()
        self.series, self.labels, self.ymin, self.ymax, self.suffix = [], [], ymin, ymax, suffix
        self.setMinimumSize(220, 170)

    def set_data(self, labels, series):
        self.labels, self.series = labels, series
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, top, right, bottom = 36, 10, 10, 24
        area = QRectF(left, top, self.width() - left - right, self.height() - top - bottom)
        vals = [v for _, vs, _ in self.series for v in vs] or [0, 1]
        lo = self.ymin if self.ymin is not None else 0
        hi = self.ymax if self.ymax is not None else max(max(vals), 1) * 1.15
        for i in range(4):
            y = area.top() + area.height() * i / 3
            p.setPen(QPen(QColor(BORDER), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            val = hi - (hi - lo) * i / 3
            self.paint_text(p, QRectF(0, y - 8, left - 4, 16), f"{val:.0f}", MUTED, 8, Qt.AlignmentFlag.AlignRight)
        n = max(len(self.labels), 2)
        for i, lb in enumerate(self.labels):
            x = area.left() + area.width() * i / (n - 1)
            self.paint_text(p, QRectF(x - 25, area.bottom() + 4, 50, 16), lb, MUTED, 8)
        for _, vs, col in self.series:
            pts = [QPointF(area.left() + area.width() * i / (n - 1),
                           area.bottom() - area.height() * (v - lo) / ((hi - lo) or 1)) for i, v in enumerate(vs)]
            p.setPen(QPen(QColor(col), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
            p.setBrush(QColor(col))
            for pt in pts:
                p.drawEllipse(pt, 3.5, 3.5)


class BarChart(_Chart):
    def __init__(self, suffix="%"):
        super().__init__()
        self.data, self.suffix = [], suffix
        self.setMinimumSize(220, 170)

    def set_data(self, data):
        self.data = data
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.data:
            return
        mx = max(v for _, v, _ in self.data) or 1
        n = len(self.data)
        slot = self.width() / n
        bw = min(40, slot * 0.55)
        base = self.height() - 22
        for i, (lb, v, col) in enumerate(self.data):
            h = (base - 24) * v / mx
            x = slot * i + (slot - bw) / 2
            p.setBrush(QColor(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x, base - h, bw, h), 6, 6)
            self.paint_text(p, QRectF(x - 10, base - h - 18, bw + 20, 16), f"{v:g}{self.suffix}", MUTED, 8, bold=True)
            self.paint_text(p, QRectF(slot * i, base + 3, slot, 16), lb, MUTED, 8)


class Gauge(_Chart):
    def __init__(self):
        super().__init__()
        self.value, self.level = 0, "low"
        self.setFixedSize(190, 110)

    def set_value(self, value, level):
        self.value, self.level = value, level
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(14, 14, 162, 162)
        p.setPen(QPen(QColor(CHART["track"]), 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 180 * 16, -180 * 16)
        p.setPen(QPen(QColor(LEVEL_COLORS[self.level][2]), 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 180 * 16, -int(180 * 16 * self.value / 100))
        self.paint_text(p, QRectF(0, 42, 190, 40), str(self.value), TEXT, 24, bold=True)
        self.paint_text(p, QRectF(0, 80, 190, 18), "из 100", MUTED, 8)


class Heatmap(_Chart):
    COLORS = ATT_COLORS

    def __init__(self):
        super().__init__()
        self.cells = []  # список строк-недель по 7 состояний
        self.setMinimumSize(220, 170)

    def set_cells(self, weeks):
        self.cells = weeks
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        days = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        cw = min(46, (self.width() - 4) / 7)
        for i, d in enumerate(days):
            self.paint_text(p, QRectF(i * cw, 0, cw, 16), d, MUTED, 8)
        for r, week in enumerate(self.cells):
            for c, st in enumerate(week):
                p.setBrush(QColor(self.COLORS.get(st, ATT_COLORS[None])))
                p.setPen(Qt.PenStyle.NoPen)
                box = QRectF(c * cw + 2, 20 + r * 28, cw - 6, 24)
                p.drawRoundedRect(box, 6, 6)
                glyph = ATT_GLYPH.get(st, "")
                if glyph:   # знак дублирует цвет клетки
                    self.paint_text(p, box, glyph, "#FFFFFF" if st == 0 else TEXT, 9, bold=True)
