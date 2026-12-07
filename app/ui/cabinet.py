from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QScrollArea, QVBoxLayout, QWidget

from ..services import fmt_date
from ..mobile_export import scenario_export
from .common import btn
from .forecast_panel import ForecastPanel
from .theme import LEVEL_COLORS
from .widgets import card, label

HELLO = {"low": ("Всё идёт хорошо", "Ты молодец! Продолжай в том же духе — мы рядом, если понадобится помощь."),
         "medium": ("Стоит уделить внимание", "Есть над чем поработать, и это нормально. Тьютор поможет составить план."),
         "high": ("Нужна поддержка", "Давай вместе вернёмся в ритм: тьютор уже подготовил шаги, которые помогут.")}


class CabinetWindow(QMainWindow):
    logout = Signal()

    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        self.setWindowTitle("EduPulse AI — кабинет студента")
        self.resize(1180, 780)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(60, 24, 60, 24)
        lay.setSpacing(16)
        top = QHBoxLayout()
        top.addWidget(label("EduPulse AI", "h1"))
        top.addStretch()
        top.addWidget(label(svc.user["full_name"], "muted"))
        top.addWidget(btn("Выйти", "ghost", self.logout.emit))
        lay.addLayout(top)
        sid = svc.db.val("SELECT student_id FROM students WHERE user_id=?", (svc.user["user_id"],))
        if not sid:
            lay.addWidget(label("Ваша учётная запись пока не связана с карточкой студента. Обратитесь к тьютору.", "h2", True))
            lay.addStretch()
            return
        d = svc.students.profile(sid)
        st, risk, m = d["student"], d["risk"], d["risk"]["metrics"]
        title, text = HELLO[risk["level"]]
        lay.addWidget(label(f"Привет, {st['full_name'].split()[0]}!", "h1"))
        lay.addWidget(label(text, "muted", True))
        row = QHBoxLayout()
        row.setSpacing(14)
        c = card()
        c.layout().addWidget(label("Мой уровень внимания", "muted"))
        t = label(title, "h1")
        t.setStyleSheet(f"color:{LEVEL_COLORS[risk['level']][1]};")
        c.layout().addWidget(t)
        c.layout().addWidget(label(f"Индекс: {risk['score']} из 100", "muted"))
        row.addWidget(c, 1)
        for name, val, sub in (("Посещаемость", f"{100 - m['absence_pct']:.0f}%", f"пропущено {m['absence_pct']:.0f}% занятий"),
                               ("Средний балл", f"{m['avg_grade']}", "по всем предметам"),
                               ("Открытые долги", f"{m['open_debts']}", "ближайшие пересдачи — в списке ниже")):
            k = card()
            k.layout().addWidget(label(name, "muted"))
            k.layout().addWidget(label(val, "kpi"))
            k.layout().addWidget(label(sub, "muted"))
            row.addWidget(k, 1)
        lay.addLayout(row)
        cols = QHBoxLayout()
        cols.setSpacing(14)
        rc = card()
        rc.layout().addWidget(label("Рекомендации тьютора", "h2"))
        acts = [a for a in d["actions"] if a["status"] in ("Запланировано", "В процессе")]
        for a in acts:
            rc.layout().addWidget(label(f"• {a['action_type']} — до {fmt_date(a['deadline'])} ({a['responsible'] or 'тьютор'})", None, True))
        for dbt in [x for x in d["debts"] if x["status"] == "открыт"]:
            rc.layout().addWidget(label(f"• Пересдача: {dbt['subject']} — до {fmt_date(dbt['deadline'])}", None, True))
        if not acts and not d["debts"]:
            rc.layout().addWidget(label("Пока всё спокойно — новых заданий нет.", "muted"))
        rc.layout().addStretch()
        cols.addWidget(rc, 1)
        nc = card()
        nc.layout().addWidget(label("Уведомления", "h2"))
        notes = [n for n in svc.alerts.list(student_id=sid) if n["recipient"] == "student"]
        for n in notes[:6]:
            nc.layout().addWidget(label(f"{fmt_date(n['created_at'])} — {n['message']}", None, True))
        if not notes:
            nc.layout().addWidget(label("Новых уведомлений нет.", "muted"))
        nc.layout().addStretch()
        cols.addWidget(nc, 1)
        lay.addLayout(cols)
        fc = card()
        fc.layout().addWidget(label("Учебный прогноз", "h2"))
        fc.layout().addWidget(label("Узнайте, какие оценки нужны для вашей цели, проверьте условия стипендии и риск задолженности. "
                                    "Сценарии «Что, если?» ничего не меняют в ваших оценках.", "muted", True))
        panel = ForecastPanel(svc)
        panel.setMinimumHeight(430)
        panel.load(sid)
        fc.layout().addWidget(panel)
        fc.layout().addWidget(btn("Копировать сценарии для EduPulse Mobile", "ghost", self.copy_scenarios))
        self.export_status = label("", "muted", True)
        fc.layout().addWidget(self.export_status)
        lay.addWidget(fc)

    def copy_scenarios(self):
        QGuiApplication.clipboard().setText(scenario_export(self.svc.db, self.svc.user["user_id"]))
        self.export_status.setText("Сценарии скопированы. Вставьте их в разделе сценариев EduPulse Mobile.")
