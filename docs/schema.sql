-- EduPulse AI: схема SQLite (25 кестелер / таблиц). Сгенерировано из app/db.py

CREATE TABLE users(
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('ADMIN','TUTOR','TEACHER','STUDENT')),
    active INTEGER NOT NULL DEFAULT 1,
    email TEXT
);

CREATE TABLE tutors(
    tutor_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE teachers(
    teacher_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE groups_(
    group_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_code TEXT NOT NULL UNIQUE,
    course INTEGER NOT NULL,
    tutor_id INTEGER REFERENCES tutors(tutor_id) ON DELETE SET NULL
);

CREATE TABLE students(
    student_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    group_id INTEGER REFERENCES groups_(group_id) ON DELETE SET NULL,
    full_name TEXT NOT NULL,
    email TEXT,
    enroll_year INTEGER,
    status TEXT NOT NULL DEFAULT 'Обучается'
);

CREATE TABLE subjects(
    subject_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE teaching_assignments(
    assignment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL REFERENCES teachers(teacher_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL REFERENCES groups_(group_id) ON DELETE CASCADE
);

CREATE TABLE grades(
    grade_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    teacher_id INTEGER REFERENCES teachers(teacher_id) ON DELETE SET NULL,
    value INTEGER NOT NULL CHECK(value BETWEEN 2 AND 5),
    grade_date TEXT NOT NULL
, component_id INTEGER REFERENCES assessment_components(component_id) ON DELETE SET NULL);

CREATE TABLE attendance(
    attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    lesson_date TEXT NOT NULL,
    present INTEGER NOT NULL CHECK(present IN (0,1,2))
);

CREATE TABLE academic_debts(
    debt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    debt_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'открыт',
    deadline TEXT
);

CREATE TABLE risk_criteria(
    criteria_id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    weight REAL NOT NULL,
    threshold REAL NOT NULL,
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);

CREATE TABLE risk_assessments(
    assessment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    score INTEGER NOT NULL,
    level TEXT NOT NULL,
    calculated_at TEXT NOT NULL
);

CREATE TABLE alerts(
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    tutor_id INTEGER REFERENCES tutors(tutor_id) ON DELETE SET NULL,
    assessment_id INTEGER REFERENCES risk_assessments(assessment_id) ON DELETE SET NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'новое',
    created_at TEXT NOT NULL
);

CREATE TABLE notifications(
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id INTEGER NOT NULL REFERENCES alerts(alert_id) ON DELETE CASCADE,
    recipient TEXT NOT NULL DEFAULT 'student',
    channel TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ожидает',
    created_at TEXT NOT NULL,
    sent_at TEXT
);

CREATE TABLE support_actions(
    action_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    tutor_id INTEGER REFERENCES tutors(tutor_id) ON DELETE SET NULL,
    alert_id INTEGER REFERENCES alerts(alert_id) ON DELETE SET NULL,
    action_type TEXT NOT NULL,
    deadline TEXT,
    responsible TEXT,
    status TEXT NOT NULL DEFAULT 'Запланировано'
);

CREATE TABLE system_settings(
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT,
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);

CREATE TABLE integration_log(
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    event TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE user_actions(
    action_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE password_resets(
    reset_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1)),
    created_at TEXT NOT NULL
);

CREATE TABLE support_options(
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

CREATE TABLE ml_training_data(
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

CREATE TABLE academic_periods(
    period_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    is_current INTEGER NOT NULL DEFAULT 0 CHECK(is_current IN (0,1))
);

CREATE TABLE grading_schemes(
    scheme_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(subject_id) ON DELETE CASCADE,
    period_id INTEGER NOT NULL REFERENCES academic_periods(period_id) ON DELETE CASCADE,
    pass_score REAL NOT NULL CHECK(pass_score BETWEEN 2 AND 5),
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE(subject_id, period_id)
);

CREATE TABLE assessment_components(
    component_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scheme_id INTEGER NOT NULL REFERENCES grading_schemes(scheme_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'current' CHECK(kind IN ('current','midterm','exam','other')),
    weight REAL NOT NULL CHECK(weight > 0 AND weight <= 100),
    expected_count INTEGER NOT NULL DEFAULT 1 CHECK(expected_count >= 1),
    UNIQUE(scheme_id, name)
);

CREATE TABLE scholarship_rules(
    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    min_avg REAL NOT NULL CHECK(min_avg BETWEEN 2 AND 5),
    max_open_debts INTEGER CHECK(max_open_debts IS NULL OR max_open_debts >= 0),
    max_absence_pct REAL CHECK(max_absence_pct IS NULL OR max_absence_pct BETWEEN 0 AND 100),
    min_grade INTEGER CHECK(min_grade IS NULL OR min_grade BETWEEN 2 AND 5),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX ux_users_email ON users(email);
