from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ..services import LEVEL_RU, fmt_date
from .common import btn, cell, make_table, page_header
from .theme import CHART, DANGER, INFO, LEVEL_COLORS, SUCCESS, TEXT, WARNING
from .widgets import BarChart, Donut, KpiCard, LineChart, RiskBadge, StatusChip, card, label, splitter


class DashboardPage(QWidget):
    open_student = Signal(int)
    goto = Signal(str)

    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(16)
        lay.addWidget(page_header("Дашборд тьютора", "Сводка по студентам и оповещениям"))

        row = QHBoxLayout()
        row.setSpacing(14)
        self.kpi = {}
        for key, title, color in (("total", "Всего студентов", TEXT), ("high", "Высокий риск", LEVEL_COLORS["high"][1]),
                                  ("medium", "Средний риск", LEVEL_COLORS["medium"][1]), ("low", "Низкий риск", LEVEL_COLORS["low"][1]),
                                  ("new", "Новые оповещения", INFO[1])):
            self.kpi[key] = KpiCard(title, color)
            row.addWidget(self.kpi[key])
        lay.addLayout(row)

        charts = []
        self.donut, self.line, self.bars = Donut(), LineChart(0, None, "%"), BarChart("%")
        for title, w in (("Распределение по уровням риска", self.donut),
                         ("Динамика риска по месяцам, %", self.line), ("Пропуски по группам", self.bars)):
            c = card()
            c.layout().addWidget(label(title, "h2"))
            c.layout().addWidget(w)
            charts.append(c)

        tc = card()
        head = QHBoxLayout()
        head.addWidget(label("Топ студентов группы риска", "h2"))
        head.addStretch()
        head.addWidget(btn("Все студенты", "ghost", lambda: self.goto.emit("students")))
        tc.layout().addLayout(head)
        self.table = make_table(["ФИО", "Группа", "% пропусков", "Долги", "Индекс", "Уровень", ""])
        self.table.setMinimumHeight(220)
        tc.layout().addWidget(self.table, 1)
        ac = card()
        ac.layout().addWidget(label("Последние оповещения", "h2"))
        self.alerts_box = QVBoxLayout()
        self.alerts_box.setSpacing(8)
        ac.layout().addLayout(self.alerts_box)
        ac.layout().addStretch()
        # все панели тянутся: ширина — разделителями между карточками, высота — разделителем между рядами
        rows = splitter([splitter(charts), splitter([tc, ac], [3, 2])], [2, 3], vertical=True)
        rows.setMinimumHeight(700)
        lay.addWidget(rows, 1)

    def refresh(self):
        d = self.svc.stats.dashboard()
        lv = d["levels"]
        t = max(d["total"], 1)
        self.kpi["total"].set(d["total"], "активных записей")
        self.kpi["high"].set(lv["high"], f"{100 * lv['high'] // t}% студентов")
        self.kpi["medium"].set(lv["medium"], f"{100 * lv['medium'] // t}% студентов")
        self.kpi["low"].set(lv["low"], f"{100 * lv['low'] // t}% студентов")
        self.kpi["new"].set(d["new_alerts"], "ожидают реакции")
        self.donut.set_data([(LEVEL_RU["low"], lv["low"], LEVEL_COLORS["low"][2]),
                             (LEVEL_RU["medium"], lv["medium"], LEVEL_COLORS["medium"][2]),
                             (LEVEL_RU["high"], lv["high"], LEVEL_COLORS["high"][2])], str(d["total"]))
        labels, high, med = self.svc.stats.dynamics()
        self.line.set_data(labels, [("Высокий", high, CHART["high"]), ("Средний", med, CHART["medium"])])
        self.bars.set_data([(r["label"], r["value"], CHART["high"] if r["value"] >= 30 else CHART["medium"] if r["value"] >= 20 else CHART["low"])
                            for r in self.svc.stats.absence_by_group()])
        self.table.setRowCount(0)
        for r in d["top"]:
            i = self.table.rowCount()
            self.table.insertRow(i)
            for c, v in enumerate((r["full_name"], r["group_code"], f"{r['absence']:.0f}%", r["debts"], r["score"])):
                self.table.setItem(i, c, cell(v, r["student_id"] if c == 0 else None, bold=(c in (0, 4))))
            b = RiskBadge(r["level"])
            self.table.setCellWidget(i, 5, b)
            ob = btn("Открыть", "ghost")
            ob.setStyleSheet("padding:5px 12px;")
            ob.clicked.connect(lambda _=False, sid=r["student_id"]: self.open_student.emit(sid))
            self.table.setCellWidget(i, 6, ob)
        while self.alerts_box.count():
            w = self.alerts_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        for a in self.svc.alerts.recent(6):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 4, 0, 4)
            col = QVBoxLayout()
            col.addWidget(label(a["full_name"], "h2"))
            col.addWidget(label(f"{a['message']} · {fmt_date(a['created_at'])}", "muted", True))
            h.addLayout(col, 1)
            h.addWidget(StatusChip(a["status"]))
            self.alerts_box.addWidget(row)
