"""Слой базы данных: схема SQLite (по ER-диаграмме проекта) и демо-данные."""
import hashlib
import os
import random
import secrets
import sqlite3
from datetime import date, timedelta
from pathlib import Path


def default_path():
    p = os.environ.get("EDUPULSE_DB")
    if p:
        return Path(p)
    d = Path.home() / ".edupulse"
    d.mkdir(parents=True, exist_ok=True)
    return d / "edupulse.db"


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users(
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('ADMIN','TUTOR','TEACHER','STUDENT')),
    active INTEGER NOT NULL DEFAULT 1,
    email TEXT
);
CREATE TABLE IF NOT EXISTS tutors(
    tutor_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS teachers(
    teacher_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS groups_(
    group_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_code TEXT NOT NULL UNIQUE,
    course INTEGER NOT NULL,
    tutor_id INTEGER REFERENCES tutors(tutor_id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS students(
    student_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    group_id INTEGER REFERENCES groups_(group_id) ON DELETE SET NULL,
    full_name TEXT NOT NULL,
    email TEXT,
    enroll_year INTEGER,
    status TEXT NOT NULL DEFAULT 'Обучается'
);
CREATE TABLE IF NOT EXISTS subjects(
    subject_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS teaching_assignments(
    assignment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL REFERENCES teachers(teacher_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL REFERENCES groups_(group_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS grades(
    grade_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    teacher_id INTEGER REFERENCES teachers(teacher_id) ON DELETE SET NULL,
    value INTEGER NOT NULL CHECK(value BETWEEN 2 AND 5),
    grade_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attendance(
    attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    lesson_date TEXT NOT NULL,
    present INTEGER NOT NULL CHECK(present IN (0,1,2))
);
CREATE TABLE IF NOT EXISTS academic_debts(
    debt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    debt_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'открыт',
    deadline TEXT
);
CREATE TABLE IF NOT EXISTS risk_criteria(
    criteria_id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    weight REAL NOT NULL,
    threshold REAL NOT NULL,
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS risk_assessments(
    assessment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    score INTEGER NOT NULL,
    level TEXT NOT NULL,
    calculated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts(
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    tutor_id INTEGER REFERENCES tutors(tutor_id) ON DELETE SET NULL,
    assessment_id INTEGER REFERENCES risk_assessments(assessment_id) ON DELETE SET NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'новое',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications(
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id INTEGER NOT NULL REFERENCES alerts(alert_id) ON DELETE CASCADE,
    recipient TEXT NOT NULL DEFAULT 'student',
    channel TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ожидает',
    created_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS support_actions(
    action_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    tutor_id INTEGER REFERENCES tutors(tutor_id) ON DELETE SET NULL,
    alert_id INTEGER REFERENCES alerts(alert_id) ON DELETE SET NULL,
    action_type TEXT NOT NULL,
    deadline TEXT,
    responsible TEXT,
    status TEXT NOT NULL DEFAULT 'Запланировано'
);
CREATE TABLE IF NOT EXISTS system_settings(
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT,
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS integration_log(
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    event TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT,
    created_at TEXT NOT NULL
);
-- Аккаунт (app/account.py): история действий и одноразовые коды восстановления пароля
CREATE TABLE IF NOT EXISTS user_actions(
    action_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS password_resets(
    reset_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1)),
    created_at TEXT NOT NULL
);
-- Выбор меры поддержки (app/decision.py): альтернативы и их экспертные оценки по критериям
CREATE TABLE IF NOT EXISTS support_options(
    option_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    effect REAL NOT NULL CHECK(effect BETWEEN 1 AND 10),
    hours REAL NOT NULL CHECK(hours > 0),
    weeks REAL NOT NULL CHECK(weeks > 0),
    fit_absence REAL NOT NULL DEFAULT 0 CHECK(fit_absence BETWEEN 0 AND 1),
    fit_fails REAL NOT NULL DEFAULT 0 CHECK(fit_fails BETWEEN 0 AND 1),
    fit_debts REAL NOT NULL DEFAULT 0 CHECK(fit_debts BETWEEN 0 AND 1),
    fit_dynamics REAL NOT NULL DEFAULT 0 CHECK(fit_dynamics BETWEEN 0 AND 1),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
-- ИИ: обучающая выборка для модели прогноза академической задолженности (app/ml_model.py)
CREATE TABLE IF NOT EXISTS ml_training_data(
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    absence_pct REAL NOT NULL CHECK(absence_pct BETWEEN 0 AND 100),
    avg_grade REAL NOT NULL CHECK(avg_grade BETWEEN 0 AND 5),
    fails_streak INTEGER NOT NULL CHECK(fails_streak >= 0),
    open_debts INTEGER NOT NULL CHECK(open_debts >= 0),
    grade_drop REAL NOT NULL CHECK(grade_drop >= 0),
    course INTEGER NOT NULL CHECK(course BETWEEN 1 AND 6),
    outcome INTEGER NOT NULL CHECK(outcome IN (0,1)),
    source TEXT NOT NULL DEFAULT 'архив'
);
-- Учебный прогноз (миграция 2). Правила задаёт администратор; значений по умолчанию в БД нет.
CREATE TABLE IF NOT EXISTS academic_periods(
    period_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    is_current INTEGER NOT NULL DEFAULT 0 CHECK(is_current IN (0,1))
);
CREATE TABLE IF NOT EXISTS grading_schemes(
    scheme_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    period_id INTEGER NOT NULL REFERENCES academic_periods(period_id) ON DELETE CASCADE,
    pass_score REAL NOT NULL CHECK(pass_score BETWEEN 2 AND 5),
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE(subject_id, period_id)
);
CREATE TABLE IF NOT EXISTS assessment_components(
    component_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scheme_id INTEGER NOT NULL REFERENCES grading_schemes(scheme_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'current' CHECK(kind IN ('current','midterm','exam','other')),
    weight REAL NOT NULL CHECK(weight > 0 AND weight <= 100),
    expected_count INTEGER NOT NULL DEFAULT 1 CHECK(expected_count >= 1),
    UNIQUE(scheme_id, name)
);
CREATE TABLE IF NOT EXISTS scholarship_rules(
    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    min_avg REAL NOT NULL CHECK(min_avg BETWEEN 2 AND 5),
    max_open_debts INTEGER CHECK(max_open_debts IS NULL OR max_open_debts >= 0),
    max_absence_pct REAL CHECK(max_absence_pct IS NULL OR max_absence_pct BETWEEN 0 AND 100),
    min_grade INTEGER CHECK(min_grade IS NULL OR min_grade BETWEEN 2 AND 5),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);
"""

SCHEMA_VERSION = 3


def migrate(conn):
    """Идемпотентная миграция существующей базы: данные не удаляются и не изменяются."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(grades)").fetchall()}
    if "component_id" not in cols:
        # привязка оценки к компоненту оценивания; у прежних оценок остаётся NULL
        conn.execute("ALTER TABLE grades ADD COLUMN component_id INTEGER "
                     "REFERENCES assessment_components(component_id) ON DELETE SET NULL")
    ucols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "email" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        for login, email in DEMO_EMAILS.items():
            conn.execute("UPDATE users SET email=? WHERE login=? AND email IS NULL", (email, login))
    # email уникален (несколько NULL допускаются)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_email ON users(email)")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


DEMO_EMAILS = {"admin": "admin@edupulse.kz", "tutor": "tutor@edupulse.kz", "teacher": "teacher@edupulse.kz",
               "teacher2": "teacher2@edupulse.kz", "student": "student@edupulse.kz"}


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 60000).hex()
    return f"{salt}${h}"


def check_password(pw, stored):
    if "$" not in stored:
        return False
    salt = stored.split("$", 1)[0]
    return secrets.compare_digest(hash_password(pw, salt), stored)


class Database:
    def __init__(self, path=None):
        self.path = str(path or default_path())
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        migrate(self.conn)

    def all(self, sql, p=()):
        return [dict(r) for r in self.conn.execute(sql, p).fetchall()]

    def one(self, sql, p=()):
        r = self.conn.execute(sql, p).fetchone()
        return dict(r) if r else None

    def val(self, sql, p=(), default=None):
        r = self.conn.execute(sql, p).fetchone()
        return r[0] if r and r[0] is not None else default

    def run(self, sql, p=()):
        cur = self.conn.execute(sql, p)
        self.conn.commit()
        return cur.lastrowid


# ---------------------------------------------------------------- демо-данные
SUBJECTS = ["Базы данных", "Математический анализ", "Английский язык",
            "Программирование", "Алгоритмы", "Физика"]
GROUPS = [("ИС-21", 3), ("ПО-22", 2), ("ВТ-23", 1), ("ИС-22", 2), ("ПО-21", 4)]
# ФИО, группа, доля пропусков, открытых долгов, ранние оценки, последние оценки
STUDENTS = [
    ("Алмас Сериков", "ИС-21", .41, 2, [4, 4, 4, 5, 4], [2, 2, 2]),
    ("Динара Касымова", "ПО-22", .37, 2, [4, 4, 3, 4, 4], [3, 2, 2]),
    ("Ержан Төлеубаев", "ИС-21", .35, 2, [4, 4, 4, 3, 4], [3, 2, 2]),
    ("Руслан Ахметов", "ИС-21", .29, 2, [4, 3, 4, 4, 3], [3, 3, 3]),
    ("Асем Нургалиева", "ВТ-23", .24, 1, [4, 4, 4, 4, 4], [4, 3, 3]),
    ("Данияр Жумабаев", "ВТ-23", .22, 1, [4, 4, 3, 4, 4], [3, 3, 4]),
    ("Айдана Оспанова", "ПО-22", .18, 0, [4, 5, 4, 4, 4], [4, 4, 4]),
    ("Марат Бекенов", "ПО-22", .12, 0, [5, 4, 5, 4, 5], [4, 4, 5]),
    ("Әлия Мұратова", "ИС-22", .09, 0, [5, 5, 4, 5, 5], [5, 5, 5]),
    ("Нұрлан Кенжебаев", "ПО-21", .06, 0, [5, 5, 5, 5, 5], [5, 5, 5]),
]
DEBT_TYPES = ["Экзамен", "Курсовая работа", "Лабораторная работа"]


def seed(db):
    rnd = random.Random(11)
    today = date.today()
    now = today.strftime("%Y-%m-%d") + " 09:00:00"
    c = db.conn
    users = [("admin", "admin123", "Администратор системы", "ADMIN"),
             ("tutor", "tutor123", "Айгерим Құлмағамбет", "TUTOR"),
             ("teacher", "teacher123", "Бауыржан Омаров", "TEACHER"),
             ("teacher2", "teacher123", "Гульнара Серикова", "TEACHER"),
             ("student", "student123", "Алмас Сериков", "STUDENT")]
    uid = {}
    for login, pw, name, role in users:
        cur = c.execute("INSERT INTO users(login,password_hash,full_name,role,email) VALUES(?,?,?,?,?)",
                        (login, hash_password(pw), name, role, DEMO_EMAILS.get(login)))
        uid[login] = cur.lastrowid
    tutor_id = c.execute("INSERT INTO tutors(user_id) VALUES(?)", (uid["tutor"],)).lastrowid
    t1 = c.execute("INSERT INTO teachers(user_id) VALUES(?)", (uid["teacher"],)).lastrowid
    t2 = c.execute("INSERT INTO teachers(user_id) VALUES(?)", (uid["teacher2"],)).lastrowid
    gid = {}
    for code, course in GROUPS:
        gid[code] = c.execute("INSERT INTO groups_(group_code,course,tutor_id) VALUES(?,?,?)",
                              (code, course, tutor_id)).lastrowid
    sid = []
    for name in SUBJECTS:
        sid.append(c.execute("INSERT INTO subjects(name) VALUES(?)", (name,)).lastrowid)
    for g in gid.values():
        for t, subs in ((t1, (0, 3)), (t2, (1, 4))):
            for si in subs:
                c.execute("INSERT INTO teaching_assignments(teacher_id,subject_id,group_id) VALUES(?,?,?)",
                          (t, sid[si], g))
    days = []
    d = today
    while len(days) < 40:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    stu_ids = []
    for i, (name, grp, rate, debts, early, recent) in enumerate(STUDENTS):
        email = ["a.serikov", "d.kasymova", "e.toleubaev", "r.akhmetov", "a.nurgalieva",
                 "d.zhumabaev", "a.ospanova", "m.bekenov", "a.muratova", "n.kenzhebaev"][i] + "@university.kz"
        user_id = uid["student"] if i == 0 else None
        st = c.execute("INSERT INTO students(user_id,group_id,full_name,email,enroll_year,status) VALUES(?,?,?,?,?,?)",
                       (user_id, gid[grp], name, email, 2000 + int(grp[-2:]), "Обучается")).lastrowid
        stu_ids.append(st)
        absent = set(rnd.sample(range(40), round(rate * 40)))
        for k, day in enumerate(days):
            c.execute("INSERT INTO attendance(student_id,subject_id,lesson_date,present) VALUES(?,?,?,?)",
                      (st, sid[k % len(sid)], day.isoformat(), 0 if k in absent else 1))
        vals = early + recent
        for k, v in enumerate(vals):
            gd = today - timedelta(days=7 * (len(vals) - k))
            c.execute("INSERT INTO grades(student_id,subject_id,teacher_id,value,grade_date) VALUES(?,?,?,?,?)",
                      (st, sid[k % len(sid)], t1 if k % 2 == 0 else t2, v, gd.isoformat()))
        for k in range(debts):
            c.execute("INSERT INTO academic_debts(student_id,subject_id,debt_type,status,deadline) VALUES(?,?,?,?,?)",
                      (st, sid[k % 3], DEBT_TYPES[k % 3], "открыт", (today + timedelta(days=12 + 9 * k)).isoformat()))
        if i == 0:
            c.execute("INSERT INTO academic_debts(student_id,subject_id,debt_type,status,deadline) VALUES(?,?,?,?,?)",
                      (st, sid[2], "Экзамен", "погашен", (today - timedelta(days=25)).isoformat()))
    crit = [("absence", "Пропуски более 30%", 35, 30), ("fails_streak", "Неудовлетворительные оценки подряд", 30, 3),
            ("debts", "Академические долги", 20, 3), ("dynamics", "Динамика успеваемости", 15, 2)]
    for code, nm, w, th in crit:
        c.execute("INSERT INTO risk_criteria(code,name,weight,threshold,updated_by) VALUES(?,?,?,?,?)",
                  (code, nm, w, th, uid["admin"]))
    for k, v in (("high_level", "70"), ("medium_level", "40"), ("institution", "Университет"), ("email_enabled", "1")):
        c.execute("INSERT INTO system_settings(setting_key,setting_value,updated_by) VALUES(?,?,?)", (k, v, uid["admin"]))
    acts = [(0, "Беседа с тьютором", 3, "Қ. Айгерим", "Запланировано"), (1, "Консультация по БД", 6, "Преп. Омаров", "Запланировано"),
            (3, "График пересдач", 9, "Қ. Айгерим", "Запланировано"), (2, "Дополнительные занятия", 4, "Преп. Серикова", "В процессе"),
            (4, "Связь с родителями", 2, "Қ. Айгерим", "В процессе"), (7, "Беседа с тьютором", -7, "Қ. Айгерим", "Выполнено"),
            (6, "Консультация", -9, "Преп. Омаров", "Выполнено"), (5, "Пересмотр графика", -12, "Қ. Айгерим", "Отменено")]
    for si, tp, off, resp, stt in acts:
        c.execute("INSERT INTO support_actions(student_id,tutor_id,action_type,deadline,responsible,status) VALUES(?,?,?,?,?,?)",
                  (stu_ids[si], tutor_id, tp, (today + timedelta(days=off)).isoformat(), resp, stt))
    for src, ev, stt, msg in (("email", "SMTP-проверка", "ok", "Соединение установлено"),
                              ("lms", "Импорт оценок", "ok", "Загружено 80 записей"),
                              ("lms", "Импорт посещаемости", "ok", "Загружено 400 записей"),
                              ("email", "Отправка письма", "error", "Не удалось доставить: e.toleubaev")):
        c.execute("INSERT INTO integration_log(source,event,status,message,created_at) VALUES(?,?,?,?,?)",
                  (src, ev, stt, msg, now))
    c.commit()
