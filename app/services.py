"""Бизнес-логика: авторизация, расчёт индекса риска, репозитории, экспорт."""
import random
from datetime import date, datetime, timedelta

from .db import Database, check_password, hash_password, seed
from .forecast import ForecastService
from .ml_model import MLService
from .decision import DecisionService
from .account import AccountService, EmailService

LEVEL_RU = {"high": "Высокий", "medium": "Средний", "low": "Низкий"}
ALERT_STATUSES = ["новое", "просмотрено", "в работе", "закрыто"]
ACTION_STATUSES = ["Запланировано", "В процессе", "Выполнено", "Отменено"]
STUDENT_STATUSES = ["Обучается", "Академический отпуск", "Отчислен"]
ATT_RU = {1: "Присутствовал", 0: "Пропуск", 2: "Уважительная"}
ROLES = ["ADMIN", "TUTOR", "TEACHER", "STUDENT"]


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def fmt_date(s):
    if not s:
        return ""
    try:
        return datetime.fromisoformat(s[:19]).strftime("%d.%m.%Y")
    except ValueError:
        return s


def initials(name):
    return "".join(p[0] for p in name.split()[:2]).upper()


class AuthService:
    def __init__(self, db):
        self.db = db

    def login(self, login, password):
        u = self.db.one("SELECT * FROM users WHERE login=? AND active=1", (login.strip(),))
        if u and check_password(password, u["password_hash"]):
            return u
        return None


class RiskService:
    def __init__(self, db):
        self.db = db

    def criteria(self):
        return self.db.all("SELECT * FROM risk_criteria ORDER BY criteria_id")

    def limits(self):
        hi = float(self.db.val("SELECT setting_value FROM system_settings WHERE setting_key='high_level'", default=70))
        med = float(self.db.val("SELECT setting_value FROM system_settings WHERE setting_key='medium_level'", default=40))
        return hi, med

    def level_for(self, score):
        hi, med = self.limits()
        return "high" if score >= hi else "medium" if score >= med else "low"

    def metrics(self, sid):
        att = self.db.all("SELECT present FROM attendance WHERE student_id=?", (sid,))
        absent = sum(1 for a in att if a["present"] == 0)
        pct = 100.0 * absent / len(att) if att else 0.0
        grades = [g["value"] for g in self.db.all(
            "SELECT value FROM grades WHERE student_id=? ORDER BY grade_date, grade_id", (sid,))]
        streak = run = 0
        for v in grades:
            run = run + 1 if v <= 2 else 0
            streak = max(streak, run)
        drop = 0.0
        if len(grades) > 3:
            prior = sum(grades[:-3]) / len(grades[:-3])
            last = sum(grades[-3:]) / 3
            drop = max(0.0, prior - last)
        debts = self.db.val("SELECT COUNT(*) FROM academic_debts WHERE student_id=? AND status='открыт'", (sid,), 0)
        avg = round(sum(grades) / len(grades), 1) if grades else 0.0
        return {"absence_pct": round(pct, 1), "streak": streak, "open_debts": debts,
                "drop": round(drop, 2), "avg_grade": avg, "lessons": len(att)}

    def calculate(self, sid, save=True):
        m = self.metrics(sid)
        raw = {"absence": m["absence_pct"], "fails_streak": m["streak"],
               "debts": m["open_debts"], "dynamics": m["drop"]}
        crit = self.criteria()
        total_w = sum(c["weight"] for c in crit) or 1
        parts, acc = [], 0.0
        for c in crit:
            val = raw.get(c["code"], 0)
            s = min(1.0, val / c["threshold"]) if c["threshold"] else 0.0
            acc += c["weight"] * s
            parts.append({"code": c["code"], "name": c["name"], "weight": c["weight"],
                          "threshold": c["threshold"], "value": val, "score": s,
                          "contribution": 100 * c["weight"] * s / total_w})
        score = round(100 * acc / total_w)
        level = self.level_for(score)
        res = {"score": score, "level": level, "parts": parts, "metrics": m}
        if save:
            last = self.db.one("SELECT score, level FROM risk_assessments WHERE student_id=? "
                               "ORDER BY calculated_at DESC, assessment_id DESC LIMIT 1", (sid,))
            if not last or last["score"] != score or last["level"] != level:
                aid = self.db.run("INSERT INTO risk_assessments(student_id,score,level,calculated_at) VALUES(?,?,?,?)",
                                  (sid, score, level, now()))
                if level == "high":
                    self._sync_alert(sid, aid, score)
        return res

    def _sync_alert(self, sid, assessment_id, score):
        if self.db.val("SELECT COUNT(*) FROM alerts WHERE student_id=? AND status!='закрыто'", (sid,), 0):
            return
        tutor = self.db.val("SELECT g.tutor_id FROM students s JOIN groups_ g ON g.group_id=s.group_id "
                            "WHERE s.student_id=?", (sid,))
        al = self.db.run("INSERT INTO alerts(student_id,tutor_id,assessment_id,message,status,created_at) "
                         "VALUES(?,?,?,?,?,?)",
                         (sid, tutor, assessment_id, f"Высокий риск: индекс {score} из 100", "новое", now()))
        self.db.run("INSERT INTO notifications(alert_id,recipient,channel,status,created_at,sent_at) VALUES(?,?,?,?,?,?)",
                    (al, "tutor", "система", "отправлено", now(), now()))
        self.db.run("INSERT INTO notifications(alert_id,recipient,channel,status,created_at) VALUES(?,?,?,?,?)",
                    (al, "student", "email", "ожидает", now()))

    def recalc_all(self):
        for r in self.db.all("SELECT student_id FROM students"):
            self.calculate(r["student_id"])

    def recommendations(self, res):
        m, out = res["metrics"], []
        crit = {c["code"]: c for c in self.criteria()}
        if m["absence_pct"] >= crit["absence"]["threshold"]:
            out.append(f"Провести личную беседу о причинах пропусков (сейчас {m['absence_pct']:.0f}%)")
        if m["streak"] >= crit["fails_streak"]["threshold"]:
            out.append("Назначить консультацию у преподавателя по предметам с оценкой «2»")
        if m["open_debts"] > 0:
            out.append(f"Согласовать график пересдач (открытых долгов: {m['open_debts']})")
        if m["drop"] >= 1:
            out.append("Обсудить причины снижения успеваемости за последние недели")
        if res["level"] == "high":
            out.append("Уведомить студента и куратора группы")
        return out or ["Критических факторов нет — продолжить наблюдение"]


class StudentRepo:
    BASE = """SELECT * FROM (
      SELECT s.student_id, s.full_name, s.group_id, g.group_code, g.course, s.email, s.enroll_year, s.status,
        COALESCE((SELECT 100.0*SUM(CASE WHEN a.present=0 THEN 1 ELSE 0 END)/COUNT(*) FROM attendance a
                  WHERE a.student_id=s.student_id),0) AS absence,
        (SELECT COUNT(*) FROM academic_debts d WHERE d.student_id=s.student_id AND d.status='открыт') AS debts,
        COALESCE((SELECT ROUND(AVG(value),1) FROM grades gr WHERE gr.student_id=s.student_id),0) AS avg_grade,
        COALESCE((SELECT score FROM risk_assessments r WHERE r.student_id=s.student_id
                  ORDER BY calculated_at DESC, assessment_id DESC LIMIT 1),0) AS score,
        COALESCE((SELECT level FROM risk_assessments r WHERE r.student_id=s.student_id
                  ORDER BY calculated_at DESC, assessment_id DESC LIMIT 1),'low') AS level,
        COALESCE((SELECT status FROM alerts al WHERE al.student_id=s.student_id
                  ORDER BY alert_id DESC LIMIT 1),'нет') AS alert_status
      FROM students s LEFT JOIN groups_ g ON g.group_id=s.group_id) """

    def __init__(self, db, risk):
        self.db, self.risk = db, risk

    def list(self, text="", group=None, course=None, level=None, alert_status=None):
        w, p = [], []
        if text:
            w.append("(full_name LIKE ? OR group_code LIKE ?)")
            p += [f"%{text}%", f"%{text}%"]
        if group:
            w.append("group_code=?"); p.append(group)
        if course:
            w.append("course=?"); p.append(int(course))
        if level:
            w.append("level=?"); p.append(level)
        if alert_status:
            w.append("alert_status=?"); p.append(alert_status)
        sql = self.BASE + ("WHERE " + " AND ".join(w) if w else "") + " ORDER BY score DESC, full_name"
        return self.db.all(sql, p)

    def get(self, sid):
        rows = self.db.all(self.BASE + "WHERE student_id=?", (sid,))
        return rows[0] if rows else None

    def groups(self):
        return self.db.all("SELECT group_id, group_code, course FROM groups_ ORDER BY group_code")

    def subjects(self):
        return self.db.all("SELECT subject_id, name FROM subjects ORDER BY name")

    @staticmethod
    def validate(d):
        errs = []
        if not d.get("full_name", "").strip():
            errs.append("Укажите ФИО студента")
        if not d.get("group_id"):
            errs.append("Выберите группу")
        email = d.get("email", "").strip()
        if email and ("@" not in email or "." not in email.split("@")[-1]):
            errs.append("Некорректный email")
        return errs

    def add(self, d):
        errs = self.validate(d)
        if errs:
            raise ValueError("; ".join(errs))
        sid = self.db.run("INSERT INTO students(group_id,full_name,email,enroll_year,status) VALUES(?,?,?,?,?)",
                          (d["group_id"], d["full_name"].strip(), d.get("email", "").strip(),
                           d.get("enroll_year"), d.get("status", "Обучается")))
        self.risk.calculate(sid)
        return sid

    def update(self, sid, d):
        errs = self.validate(d)
        if errs:
            raise ValueError("; ".join(errs))
        self.db.run("UPDATE students SET group_id=?, full_name=?, email=?, enroll_year=?, status=? WHERE student_id=?",
                    (d["group_id"], d["full_name"].strip(), d.get("email", "").strip(),
                     d.get("enroll_year"), d.get("status", "Обучается"), sid))
        self.risk.calculate(sid)

    def delete(self, sid):
        self.db.run("DELETE FROM students WHERE student_id=?", (sid,))

    def profile(self, sid):
        st = self.get(sid)
        if not st:
            return None
        res = self.risk.calculate(sid, save=False)
        db = self.db
        return {
            "student": st, "risk": res, "recommendations": self.risk.recommendations(res),
            "attendance": db.all("SELECT a.attendance_id, a.lesson_date, a.present, sub.name AS subject FROM attendance a "
                                 "JOIN subjects sub ON sub.subject_id=a.subject_id WHERE a.student_id=? "
                                 "ORDER BY a.lesson_date DESC, a.attendance_id DESC", (sid,)),
            "grades": db.all("SELECT g.grade_id, g.grade_date, g.value, sub.name AS subject, u.full_name AS teacher "
                             "FROM grades g JOIN subjects sub ON sub.subject_id=g.subject_id "
                             "LEFT JOIN teachers t ON t.teacher_id=g.teacher_id LEFT JOIN users u ON u.user_id=t.user_id "
                             "WHERE g.student_id=? ORDER BY g.grade_date, g.grade_id", (sid,)),
            "debts": db.all("SELECT d.debt_id, sub.name AS subject, d.debt_type, d.status, d.deadline FROM academic_debts d "
                            "JOIN subjects sub ON sub.subject_id=d.subject_id WHERE d.student_id=? ORDER BY d.status DESC, d.deadline",
                            (sid,)),
            "actions": db.all("SELECT * FROM support_actions WHERE student_id=? ORDER BY deadline", (sid,)),
            "history": db.all("SELECT * FROM risk_assessments WHERE student_id=? ORDER BY calculated_at DESC, assessment_id DESC",
                              (sid,)),
            "alerts": db.all("SELECT * FROM alerts WHERE student_id=? ORDER BY alert_id DESC", (sid,)),
        }


class AlertRepo:
    def __init__(self, db):
        self.db = db

    def list(self, channel=None, nstatus=None, student_id=None):
        w, p = [], []
        if channel:
            w.append("n.channel=?"); p.append(channel)
        if nstatus:
            w.append("n.status=?"); p.append(nstatus)
        if student_id:
            w.append("a.student_id=?"); p.append(student_id)
        return self.db.all(
            "SELECT n.notification_id, a.alert_id, s.student_id, s.full_name, g.group_code, a.message, n.channel, "
            "n.status AS nstatus, n.recipient, n.created_at, n.sent_at, a.status AS astatus "
            "FROM notifications n JOIN alerts a ON a.alert_id=n.alert_id JOIN students s ON s.student_id=a.student_id "
            "LEFT JOIN groups_ g ON g.group_id=s.group_id " + ("WHERE " + " AND ".join(w) if w else "") +
            " ORDER BY n.created_at DESC, n.notification_id DESC", p)

    def set_alert_status(self, aid, st):
        self.db.run("UPDATE alerts SET status=? WHERE alert_id=?", (st, aid))

    def send(self, nid):
        n = self.db.one("SELECT * FROM notifications WHERE notification_id=?", (nid,))
        if not n:
            return False
        # Отправка имитируется: статус меняется и событие пишется в журнал интеграций.
        self.db.run("UPDATE notifications SET status='отправлено', sent_at=? WHERE notification_id=?", (now(), nid))
        self.db.run("INSERT INTO integration_log(source,event,status,message,created_at) VALUES(?,?,?,?,?)",
                    (n["channel"], "Отправка уведомления", "ok", f"Уведомление №{nid} отправлено", now()))
        return True

    def notify_tutor(self, aid):
        self.db.run("INSERT INTO notifications(alert_id,recipient,channel,status,created_at,sent_at) VALUES(?,?,?,?,?,?)",
                    (aid, "tutor", "система", "отправлено", now(), now()))

    def new_count(self):
        return self.db.val("SELECT COUNT(*) FROM alerts WHERE status='новое'", default=0)

    def recent(self, n=6):
        return self.db.all("SELECT a.alert_id, s.full_name, a.message, a.status, a.created_at FROM alerts a "
                           "JOIN students s ON s.student_id=a.student_id ORDER BY a.created_at DESC, a.alert_id DESC LIMIT ?", (n,))


class SupportRepo:
    def __init__(self, db):
        self.db = db

    def list(self, student_id=None):
        w = "WHERE a.student_id=?" if student_id else ""
        return self.db.all("SELECT a.*, s.full_name FROM support_actions a JOIN students s ON s.student_id=a.student_id "
                           + w + " ORDER BY a.deadline", (student_id,) if student_id else ())

    def create(self, student_id, action_type, deadline, responsible, status="Запланировано"):
        tutor = self.db.val("SELECT g.tutor_id FROM students s JOIN groups_ g ON g.group_id=s.group_id WHERE s.student_id=?",
                            (student_id,))
        alert = self.db.val("SELECT alert_id FROM alerts WHERE student_id=? AND status!='закрыто' ORDER BY alert_id DESC LIMIT 1",
                            (student_id,))
        return self.db.run("INSERT INTO support_actions(student_id,tutor_id,alert_id,action_type,deadline,responsible,status) "
                           "VALUES(?,?,?,?,?,?,?)", (student_id, tutor, alert, action_type, deadline, responsible, status))

    def update(self, aid, **kw):
        for k, v in kw.items():
            if k in ("action_type", "deadline", "responsible", "status", "student_id"):
                self.db.run(f"UPDATE support_actions SET {k}=? WHERE action_id=?", (v, aid))

    def delete(self, aid):
        self.db.run("DELETE FROM support_actions WHERE action_id=?", (aid,))


class RecordsRepo:
    """Посещаемость, оценки, задолженности (CRUD)."""
    def __init__(self, db, risk):
        self.db, self.risk = db, risk

    def list(self, kind, text=""):
        like = f"%{text}%"
        if kind == "attendance":
            return self.db.all("SELECT a.attendance_id AS id, s.student_id, s.full_name, g.group_code, sub.name AS subject, "
                               "a.lesson_date AS date, a.present AS value FROM attendance a JOIN students s ON s.student_id=a.student_id "
                               "LEFT JOIN groups_ g ON g.group_id=s.group_id JOIN subjects sub ON sub.subject_id=a.subject_id "
                               "WHERE s.full_name LIKE ? OR g.group_code LIKE ? ORDER BY a.lesson_date DESC, a.attendance_id DESC LIMIT 300",
                               (like, like))
        if kind == "grades":
            return self.db.all("SELECT gr.grade_id AS id, s.student_id, s.full_name, g.group_code, sub.name AS subject, "
                               "gr.grade_date AS date, gr.value AS value, u.full_name AS teacher FROM grades gr "
                               "JOIN students s ON s.student_id=gr.student_id LEFT JOIN groups_ g ON g.group_id=s.group_id "
                               "JOIN subjects sub ON sub.subject_id=gr.subject_id LEFT JOIN teachers t ON t.teacher_id=gr.teacher_id "
                               "LEFT JOIN users u ON u.user_id=t.user_id WHERE s.full_name LIKE ? OR g.group_code LIKE ? "
                               "ORDER BY gr.grade_date DESC, gr.grade_id DESC LIMIT 300", (like, like))
        return self.db.all("SELECT d.debt_id AS id, s.student_id, s.full_name, g.group_code, sub.name AS subject, "
                           "d.debt_type, d.status, d.deadline AS date FROM academic_debts d JOIN students s ON s.student_id=d.student_id "
                           "LEFT JOIN groups_ g ON g.group_id=s.group_id JOIN subjects sub ON sub.subject_id=d.subject_id "
                           "WHERE s.full_name LIKE ? OR g.group_code LIKE ? ORDER BY d.status DESC, d.deadline", (like, like))

    def add(self, kind, d):
        sid = d["student_id"]
        if kind == "attendance":
            self.db.run("INSERT INTO attendance(student_id,subject_id,lesson_date,present) VALUES(?,?,?,?)",
                        (sid, d["subject_id"], d["date"], int(d["value"])))
        elif kind == "grades":
            cid = d.get("component_id") or None
            if cid and self.db.val("SELECT g.subject_id FROM assessment_components c JOIN grading_schemes g "
                                   "ON g.scheme_id=c.scheme_id WHERE c.component_id=?", (cid,)) != d["subject_id"]:
                raise ValueError("Компонент оценивания относится к другой дисциплине")
            self.db.run("INSERT INTO grades(student_id,subject_id,value,grade_date,component_id) VALUES(?,?,?,?,?)",
                        (sid, d["subject_id"], int(d["value"]), d["date"], d.get("component_id") or None))
        else:
            self.db.run("INSERT INTO academic_debts(student_id,subject_id,debt_type,status,deadline) VALUES(?,?,?,?,?)",
                        (sid, d["subject_id"], d["debt_type"], "открыт", d["date"]))
        self.risk.calculate(sid)

    def delete(self, kind, rid, student_id):
        tbl, pk = {"attendance": ("attendance", "attendance_id"), "grades": ("grades", "grade_id"),
                   "debts": ("academic_debts", "debt_id")}[kind]
        self.db.run(f"DELETE FROM {tbl} WHERE {pk}=?", (rid,))
        self.risk.calculate(student_id)

    def close_debt(self, rid, student_id):
        self.db.run("UPDATE academic_debts SET status='погашен' WHERE debt_id=?", (rid,))
        self.risk.calculate(student_id)


class AdminRepo:
    def __init__(self, db, risk):
        self.db, self.risk = db, risk

    def users(self):
        return self.db.all("SELECT user_id, login, full_name, role, active FROM users ORDER BY user_id")

    def add_user(self, login, password, full_name, role):
        if not login.strip() or len(password) < 6:
            raise ValueError("Логин обязателен, пароль — не короче 6 символов")
        if self.db.val("SELECT COUNT(*) FROM users WHERE login=?", (login.strip(),), 0):
            raise ValueError("Такой логин уже существует")
        uid = self.db.run("INSERT INTO users(login,password_hash,full_name,role) VALUES(?,?,?,?)",
                          (login.strip(), hash_password(password), full_name.strip(), role))
        if role == "TUTOR":
            self.db.run("INSERT INTO tutors(user_id) VALUES(?)", (uid,))
        elif role == "TEACHER":
            self.db.run("INSERT INTO teachers(user_id) VALUES(?)", (uid,))
        return uid

    def update_user(self, uid, full_name, role, active):
        self.db.run("UPDATE users SET full_name=?, role=?, active=? WHERE user_id=?", (full_name, role, int(active), uid))

    def reset_password(self, uid, pw):
        if len(pw) < 6:
            raise ValueError("Пароль — не короче 6 символов")
        self.db.run("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(pw), uid))

    def delete_user(self, uid):
        self.db.run("DELETE FROM users WHERE user_id=?", (uid,))

    def save_criteria(self, rows, high, medium, user_id):
        if abs(sum(r["weight"] for r in rows) - 100) > 0.01:
            raise ValueError("Сумма весов должна быть равна 100%")
        if not 0 < medium < high <= 100:
            raise ValueError("Порог среднего риска должен быть меньше порога высокого")
        for r in rows:
            self.db.run("UPDATE risk_criteria SET weight=?, threshold=?, updated_by=? WHERE code=?",
                        (r["weight"], r["threshold"], user_id, r["code"]))
        for k, v in (("high_level", high), ("medium_level", medium)):
            self.db.run("UPDATE system_settings SET setting_value=?, updated_by=? WHERE setting_key=?", (str(v), user_id, k))
        self.risk.recalc_all()

    def log(self, n=200):
        return self.db.all("SELECT * FROM integration_log ORDER BY log_id DESC LIMIT ?", (n,))


class StatsService:
    def __init__(self, db, students):
        self.db, self.students = db, students

    def dashboard(self):
        rows = self.students.list()
        cnt = {"high": 0, "medium": 0, "low": 0}
        for r in rows:
            cnt[r["level"]] += 1
        return {"total": len(rows), "levels": cnt, "top": [r for r in rows if r["level"] != "low"][:5] or rows[:5],
                "new_alerts": self.db.val("SELECT COUNT(*) FROM alerts WHERE status='новое'", default=0)}

    def dynamics(self, months=6):
        labels, high, med = [], [], []
        today = date.today()
        total = max(1, self.db.val("SELECT COUNT(*) FROM students", default=1))
        names = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
        for k in range(months - 1, -1, -1):
            d = today - timedelta(days=30 * k)
            res = self.db.all("SELECT level, COUNT(*) AS c FROM (SELECT level, MAX(calculated_at) FROM risk_assessments "
                              "WHERE calculated_at<=? GROUP BY student_id) GROUP BY level", (d.isoformat() + " 23:59:59",))
            c = {r["level"]: r["c"] for r in res}
            labels.append(names[d.month - 1])
            high.append(round(100 * c.get("high", 0) / total, 1))
            med.append(round(100 * c.get("medium", 0) / total, 1))
        return labels, high, med

    def absence_by_group(self):
        return self.db.all("SELECT group_code AS label, ROUND(AVG(absence),1) AS value FROM (" +
                           StudentRepo.BASE.replace("SELECT * FROM (", "SELECT * FROM (", 1) + ") GROUP BY group_code ORDER BY value DESC")


class ReportsRepo:
    KINDS = ["Студенты группы риска", "Оповещения", "Задолженности", "Успеваемость по группам"]

    def __init__(self, db, students):
        self.db, self.students = db, students

    def build(self, kind):
        if kind == self.KINDS[0]:
            h = ["ФИО", "Группа", "Курс", "% пропусков", "Долги", "Ср. балл", "Индекс", "Уровень"]
            rows = [[r["full_name"], r["group_code"], r["course"], round(r["absence"], 1), r["debts"], r["avg_grade"],
                     r["score"], LEVEL_RU[r["level"]]] for r in self.students.list() if r["level"] != "low"]
        elif kind == self.KINDS[1]:
            h = ["Дата", "Студент", "Сообщение", "Статус"]
            rows = [[fmt_date(r["created_at"]), r["full_name"], r["message"], r["status"]] for r in AlertRepo(self.db).recent(500)]
        elif kind == self.KINDS[2]:
            h = ["Студент", "Группа", "Предмет", "Тип", "Статус", "Срок"]
            rows = [[r["full_name"], r["group_code"], r["subject"], r["debt_type"], r["status"], fmt_date(r["date"])]
                    for r in RecordsRepo(self.db, None).list("debts")]
        else:
            h = ["Группа", "Студентов", "Средний балл", "% пропусков", "Высокий риск"]
            rows = self.db.all("SELECT group_code, COUNT(*) c, ROUND(AVG(avg_grade),2) a, ROUND(AVG(absence),1) ab, "
                               "SUM(level='high') hi FROM (" + StudentRepo.BASE + ") GROUP BY group_code ORDER BY group_code")
            rows = [[r["group_code"], r["c"], r["a"], r["ab"], r["hi"]] for r in rows]
        return h, rows


def export_xlsx(path, title, headers, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="4F6BFF")
    for r in rows:
        ws.append(list(r))
    for i, h in enumerate(headers, 1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows]) + 3
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(width, 50)
    wb.save(path)


class Services:
    def __init__(self, db):
        self.db = db
        self.auth = AuthService(db)
        self.risk = RiskService(db)
        self.students = StudentRepo(db, self.risk)
        self.alerts = AlertRepo(db)
        self.support = SupportRepo(db)
        self.records = RecordsRepo(db, self.risk)
        self.admin = AdminRepo(db, self.risk)
        self.stats = StatsService(db, self.students)
        self.reports = ReportsRepo(db, self.students)
        self.user = None
        self.notify = lambda text: None
        self.forecast = ForecastService(db, self.risk, lambda: self.user)
        self.ml = MLService(db, self.risk)
        self.decision = DecisionService(db, self.risk, self.ml)
        self.mail = EmailService(db)
        self.account = AccountService(db, self.mail, lambda: self.user)
        self._install_audit()

    # ---- история действий: изменения данных автоматически пишутся в user_actions
    def _sname(self, sid):
        return self.db.val("SELECT full_name FROM students WHERE student_id=?", (sid,), f"id {sid}")

    def _install_audit(self):
        rec = {"attendance": "посещаемость", "grades": "оценка", "debts": "задолженность"}
        rules = [
            (self.students, "add", "Добавление студента", lambda d: d.get("full_name", "")),
            (self.students, "update", "Изменение студента", lambda sid, d: d.get("full_name", "")),
            (self.students, "delete", "Удаление студента", lambda sid: self._sname(sid)),
            (self.records, "add", "Добавление записи",
             lambda kind, d: f"{rec.get(kind, kind)}: {self._sname(d.get('student_id'))}"),
            (self.records, "delete", "Удаление записи",
             lambda kind, rid, student_id: f"{rec.get(kind, kind)}: {self._sname(student_id)}"),
            (self.records, "close_debt", "Закрытие задолженности", lambda rid, student_id: self._sname(student_id)),
            (self.support, "create", "Назначение меры поддержки",
             lambda student_id, action_type, *a, **k: f"{action_type}: {self._sname(student_id)}"),
            (self.support, "delete", "Удаление меры поддержки", lambda aid: f"id {aid}"),
            (self.admin, "add_user", "Добавление пользователя", lambda login, *a, **k: login),
            (self.admin, "delete_user", "Удаление пользователя", lambda uid: f"id {uid}"),
            (self.admin, "save_criteria", "Изменение критериев риска", lambda *a, **k: "веса и пороги"),
        ]
        for obj, name, action, describe in rules:
            setattr(obj, name, self._audited(getattr(obj, name), action, describe))

    def _audited(self, orig, action, describe):
        def wrapper(*a, **k):
            try:
                details = describe(*a, **k)
            except Exception:
                details = ""
            result = orig(*a, **k)          # если операция упала (ValueError) — в историю не пишем
            self.account.log(action, details)
            return result
        wrapper.__wrapped__ = orig
        return wrapper

    def login(self, login, password):
        user = self.auth.login(login, password)
        if user:
            self.user = user
            self.account.log("Вход в систему", f"Логин: {user['login']}", user["user_id"])
        return user

    def logout(self):
        """Завершение сеанса: запись в историю и сброс текущего пользователя (доступ к данным закрыт)."""
        if self.user:
            self.account.log("Выход из системы", f"Логин: {self.user['login']}", self.user["user_id"])
        self.user = None


def init_app(path=None):
    db = Database(path)
    svc = Services(db)
    if db.val("SELECT COUNT(*) FROM users", default=0) == 0:
        seed(db)
        svc.risk.recalc_all()
        _seed_history(svc)
    svc.ml.ensure_training_data()
    svc.decision.ensure_options()
    return svc


def _seed_history(svc):
    db, rnd, today = svc.db, random.Random(5), date.today()
    rows = db.all("SELECT student_id, score FROM risk_assessments")
    for r in rows:
        for k in range(5, 0, -1):
            sc = int(max(0, min(100, r["score"] * (0.5 + 0.1 * (5 - k)) + rnd.randint(-4, 4))))
            at = (today - timedelta(days=30 * k)).isoformat() + " 09:00:00"
            db.run("INSERT INTO risk_assessments(student_id,score,level,calculated_at) VALUES(?,?,?,?)",
                   (r["student_id"], sc, svc.risk.level_for(sc), at))
    extra = [(3, "в работе", "Риск растёт: долги по двум предметам"), (4, "просмотрено", "Индекс риска вырос с 38 до 54"),
             (5, "просмотрено", "Снижение успеваемости"), (7, "закрыто", "Консультация проведена")]
    stus = [r["student_id"] for r in db.all("SELECT student_id FROM students ORDER BY student_id")]
    tutor = db.val("SELECT tutor_id FROM tutors LIMIT 1")
    for i, (idx, st, msg) in enumerate(extra):
        at = (today - timedelta(days=1 + i)).isoformat() + " 1%d:15:00" % i
        al = db.run("INSERT INTO alerts(student_id,tutor_id,message,status,created_at) VALUES(?,?,?,?,?)",
                    (stus[idx], tutor, msg, st, at))
        ch, ns = [("email", "ошибка"), ("система", "отправлено"), ("email", "ожидает"), ("система", "отправлено")][i]
        db.run("INSERT INTO notifications(alert_id,recipient,channel,status,created_at,sent_at) VALUES(?,?,?,?,?,?)",
               (al, "student", ch, ns, at, at if ns == "отправлено" else None))
