"""Учебный прогноз: калькулятор оценок, проверка стипендии, риск академической задолженности.

Модуль состоит из двух частей:
  * чистые функции расчёта (calc_subject, check_scholarship, assess_debt_risk) — без БД и побочных эффектов;
    именно поэтому сценарий «Что, если?» не может изменить реальные оценки;
  * ForecastService — доступ к данным, проверка прав и настройка правил.

Шкала оценок — 2…5, как в таблице grades. Правила оценивания (веса компонентов, проходной балл,
условия стипендии) в код не зашиты: их задаёт администратор, а при отсутствии данных расчёт
честно сообщает «недостаточно данных».
"""
import math
from datetime import date

GRADE_MIN, GRADE_MAX = 2, 5
EPS = 1e-9
KINDS = {"current": "Текущий контроль", "midterm": "Рубежный контроль", "exam": "Экзамен", "other": "Другое"}


class AccessDenied(PermissionError):
    """Нет права на данные студента или на действие."""


def _r(x, nd=2):
    return None if x is None else round(x + 0.0, nd)


def _need(fixed, pending_w, total_w, target):
    """Какой средней оценкой надо закрыть оставшийся вес, чтобы итог был не ниже target.

    итог = (fixed + pending_w * x) / total_w  →  x = (target * total_w − fixed) / pending_w
    Возвращает (состояние, x). Состояния: achieved / reachable / unreachable.
    """
    if pending_w <= EPS:
        return ("achieved" if fixed / total_w >= target - EPS else "unreachable"), None
    x = (target * total_w - fixed) / pending_w
    if x <= GRADE_MIN + EPS:
        return "achieved", x
    if x > GRADE_MAX + EPS:
        return "unreachable", x
    return "reachable", x


# --------------------------------------------------------------------------- А. калькулятор оценок
def calc_subject(components, target=None, hypo=None, pass_score=None):
    """Взвешенный расчёт по дисциплине.

    components: [{component_id, name, kind, weight, expected_count, grades:[2..5]}]
    target: желаемый итоговый балл (2…5) или None
    hypo: {component_id: предполагаемая оценка за каждое ещё не полученное оценивание компонента}
    """
    if not components:
        return {"state": "no_scheme"}
    total_w = float(sum(c["weight"] for c in components))
    if abs(total_w - 100) > 0.01:
        return {"state": "bad_weights", "total_weight": total_w}
    if target is not None and not GRADE_MIN <= target <= GRADE_MAX:
        raise ValueError(f"Цель должна быть в диапазоне {GRADE_MIN}–{GRADE_MAX}")

    fixed = pending = 0.0
    parts = []
    for c in components:
        g = list(c["grades"])
        n, exp, w = len(g), max(int(c.get("expected_count") or 1), 1), float(c["weight"])
        s = float(sum(g))
        if n >= exp:
            fixed += w * s / n
            parts.append({**_part(c, n, exp), "done": True, "mean": _r(s / n), "pending_weight": 0.0})
        else:
            pw = w * (exp - n) / exp
            fixed += w * s / exp
            pending += pw
            parts.append({**_part(c, n, exp), "done": False, "mean": _r(s / n) if n else None, "pending_weight": pw})

    covered = total_w - pending
    res = {
        "state": "ok", "total_weight": total_w, "parts": parts,
        "pending_weight": _r(pending), "covered_weight": _r(covered),
        "current_avg": _r(fixed / covered) if covered > EPS else None,   # среднее по уже оценённому
        "min_final": _r((fixed + pending * GRADE_MIN) / total_w),         # если дальше одни «2»
        "max_final": _r((fixed + pending * GRADE_MAX) / total_w),         # если дальше одни «5»
        "final_known": pending <= EPS,
        "final": _r(fixed / total_w) if pending <= EPS else None,
    }

    # сценарий «Что, если?» — только арифметика над переданными числами
    missing = [p["component_id"] for p in parts if not p["done"] and p["component_id"] not in (hypo or {})]
    res["hypo_missing"] = missing
    if hypo and parts:
        for v in hypo.values():
            if not GRADE_MIN <= v <= GRADE_MAX:
                raise ValueError(f"Предполагаемая оценка должна быть в диапазоне {GRADE_MIN}–{GRADE_MAX}")
        if not missing:
            add = sum(p["pending_weight"] * hypo[p["component_id"]] for p in parts if not p["done"])
            res["forecast"] = _r((fixed + add) / total_w)
    if pending <= EPS:
        res["forecast"] = res["final"]

    if target is not None:
        st, x = _need(fixed, pending, total_w, target)
        res["target"] = {"value": target, "state": st, "needed_avg": _r(x) if st == "reachable" else None,
                         "needed_raw": x,
                         "needed_grade": min(GRADE_MAX, max(GRADE_MIN, math.ceil(x - EPS))) if st == "reachable" else None}
    if pass_score is not None:
        st, x = _need(fixed, pending, total_w, pass_score)
        cur = fixed / covered if covered > EPS else None
        if st == "achieved":
            ps = "secured"
        elif st == "unreachable":
            ps = "unreachable"
        elif cur is None:
            ps = "no_data"
        else:
            ps = "harder_than_now" if x > cur + EPS else "ok_if_same"
        res["pass"] = {"score": pass_score, "state": ps, "needed_avg": _r(x) if st == "reachable" else None}
    return res


def _part(c, n, exp):
    return {"component_id": c["component_id"], "name": c["name"], "kind": c.get("kind", "current"),
            "weight": float(c["weight"]), "count": n, "expected": exp, "grades": list(c["grades"])}


def explain_grade(res, target=None):
    """Объяснение расчёта простыми словами."""
    if res["state"] == "no_scheme":
        return ("Для этой дисциплины не заданы компоненты оценивания и их веса, поэтому итоговую оценку "
                "посчитать нельзя. Не используем простое среднее: итог может считаться по весам. "
                "Администратору нужно задать их в «Настройки → Учебный прогноз».")
    if res["state"] == "bad_weights":
        return (f"Сумма весов компонентов равна {res['total_weight']:g}%, а должна быть 100%. "
                "Расчёт остановлен — попросите администратора исправить веса.")
    lines = ["Итог — взвешенное среднее: " + ", ".join(f"«{p['name']}» {p['weight']:g}%" for p in res["parts"]) + "."]
    done = [p for p in res["parts"] if p["done"]]
    todo = [p for p in res["parts"] if not p["done"]]
    if res["current_avg"] is not None:
        lines.append(f"Уже оценено {res['covered_weight']:g}% веса, средняя оценка по ним — {res['current_avg']:g}.")
    else:
        lines.append("Пока нет ни одной оценки в этой дисциплине.")
    if todo:
        lines.append(f"Ещё не получено оценок на {res['pending_weight']:g}% веса ("
                     + ", ".join(f"«{p['name']}»: {p['count']} из {p['expected']}" for p in todo) + ").")
        lines.append(f"Возможный итог — от {res['min_final']:g} (если дальше одни «2») до {res['max_final']:g} (одни «5»).")
    elif done:
        lines.append(f"Все компоненты закрыты — итог {res['final']:g}.")
    if "forecast" in res and res["forecast"] is not None and todo:
        lines.append(f"При ваших предположениях итог будет около {res['forecast']:g}.")
    t = res.get("target")
    if t:
        v = t["value"]
        if t["state"] == "achieved":
            lines.append(f"Цель {v:g} уже обеспечена: даже с минимальными оценками итог не опустится ниже неё.")
        elif t["state"] == "unreachable":
            why = ("оставшихся оцениваний нет" if res["pending_weight"] <= EPS
                   else f"даже одни «5» дадут максимум {res['max_final']:g}")
            lines.append(f"Цель {v:g} недостижима: {why}.")
        else:
            lines.append(f"Чтобы получить не ниже {v:g}, оставшиеся оценки в среднем должны быть не ниже "
                         f"{t['needed_avg']:g} (например, каждая не ниже {t['needed_grade']}).")
    p = res.get("pass")
    if p:
        sc, na = f"{p['score']:g}", p.get("needed_avg")
        if p["state"] == "secured":
            lines.append(f"Проходной балл {sc} уже обеспечен.")
        elif p["state"] == "unreachable":
            lines.append(f"Проходной балл {sc} недостижим при оставшихся оцениваниях.")
        elif p["state"] == "no_data":
            lines.append(f"Проходной балл {sc}: пока недостаточно оценок, чтобы сравнить с текущим уровнем.")
        elif p["state"] == "harder_than_now":
            lines.append(f"Для проходного балла {sc} нужны оценки не ниже {na:g} — это выше текущего уровня.")
        else:
            lines.append(f"Проходной балл {sc} достигается при текущем уровне (нужно в среднем не ниже {na:g}).")
    return "\n".join(lines)


# --------------------------------------------------------------------------- Б. стипендия
def check_scholarship(grades, rule=None, threshold=None, open_debts=None, absence_pct=None, future=None, n_future=0):
    """Проверка по настраиваемым условиям. Простое среднее всех оценок периода.

    rule: {name, min_avg, max_open_debts, max_absence_pct, min_grade} (необязательные условия могут быть None)
    threshold: пользовательский порог среднего (приоритетнее rule.min_avg)
    future: предполагаемые будущие оценки; n_future: сколько оценок ещё предстоит (для расчёта необходимого результата)
    """
    cnt, total = len(grades), float(sum(grades))
    avg = total / cnt if cnt else None
    thr = threshold if threshold is not None else (rule or {}).get("min_avg")
    out = {"count": cnt, "avg": _r(avg), "threshold": thr, "conditions": [], "rule": (rule or {}).get("name"),
           "note": "Предварительная оценка по заданным правилам. Решение о стипендии принимает вуз."}
    if thr is None:
        out.update(status="insufficient_data", reasons=["Не задан порог среднего балла: выберите правило или укажите порог."])
        return out
    if not GRADE_MIN <= thr <= GRADE_MAX:
        raise ValueError(f"Порог должен быть в диапазоне {GRADE_MIN}–{GRADE_MAX}")

    conds = [{"code": "avg", "label": f"Средний балл не ниже {thr:g}", "actual": _r(avg),
              "ok": None if avg is None else avg >= thr - EPS}]
    r = rule or {}
    if r.get("max_open_debts") is not None:
        conds.append({"code": "debts", "label": f"Открытых долгов не больше {r['max_open_debts']}", "actual": open_debts,
                      "ok": None if open_debts is None else open_debts <= r["max_open_debts"]})
    if r.get("max_absence_pct") is not None:
        conds.append({"code": "absence", "label": f"Пропусков не больше {r['max_absence_pct']:g}%",
                      "actual": _r(absence_pct, 1),
                      "ok": None if absence_pct is None else absence_pct <= r["max_absence_pct"] + EPS})
    if r.get("min_grade") is not None:
        worst = min(grades) if grades else None
        conds.append({"code": "min_grade", "label": f"Ни одной оценки ниже {r['min_grade']}", "actual": worst,
                      "ok": None if worst is None else worst >= r["min_grade"]})
    out["conditions"] = conds
    reasons = []
    for c in conds:
        if c["ok"] is False:
            reasons.append(f"Не выполнено: {c['label'].lower()} (сейчас {c['actual']})")
        elif c["ok"] is None:
            reasons.append(f"Нет данных для проверки: {c['label'].lower()}")
    if any(c["ok"] is False for c in conds):
        out["status"] = "at_risk"
    elif any(c["ok"] is None for c in conds):
        out["status"] = "insufficient_data"
    else:
        out["status"] = "met"
    out["reasons"] = reasons

    n = int(n_future or 0)
    fut = list(future or [])
    for v in fut:
        if not GRADE_MIN <= v <= GRADE_MAX:
            raise ValueError(f"Предполагаемая оценка должна быть в диапазоне {GRADE_MIN}–{GRADE_MAX}")
    if fut:
        out["projected_avg"] = _r((total + sum(fut)) / (cnt + len(fut)))
        out["projected_ok"] = out["projected_avg"] >= thr - EPS
    if n > 0 and cnt > 0:
        st, x = _need(total, n, cnt + n, thr)
        out["future"] = {"n": n, "state": st, "needed_avg": _r(x) if st == "reachable" else None,
                         "needed_grade": min(GRADE_MAX, max(GRADE_MIN, math.ceil(x - EPS))) if st == "reachable" else None}
    return out


def explain_scholarship(res):
    st = {"met": "Условия на текущий момент выполнены. Это не гарантия стипендии — итог зависит от дальнейших результатов и решения вуза.",
          "at_risk": "Есть риск невыполнения условий.",
          "insufficient_data": "Недостаточно данных для вывода."}[res["status"]]
    lines = [st]
    if res["avg"] is not None:
        lines.append(f"Средний балл за период: {res['avg']:g} ({res['count']} оценок), порог: "
                     f"{res['threshold']:g}." if res["threshold"] is not None else f"Средний балл: {res['avg']:g}.")
    lines += res.get("reasons", [])
    f = res.get("future")
    if f:
        if f["state"] == "achieved":
            lines.append(f"Порог уже обеспечен: даже {f['n']} оценки «2» не опустят среднее ниже него.")
        elif f["state"] == "unreachable":
            lines.append(f"Порог недостижим за {f['n']} ближайших оценок, даже если все будут «5».")
        else:
            lines.append(f"За {f['n']} ближайших оценок нужно в среднем не ниже {f['needed_avg']:g} "
                         f"(например, каждая не ниже {f['needed_grade']}).")
    if "projected_avg" in res:
        lines.append(f"При ваших предположениях среднее станет {res['projected_avg']:g} — "
                     + ("порог выполняется." if res["projected_ok"] else "порог не выполняется."))
    lines.append("Учитывается простое среднее всех оценок: веса и кредиты дисциплин в базе не заданы.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- В. риск задолженности
def assess_debt_risk(open_debts, subjects, today=None):
    """open_debts: [{subject, debt_type, deadline}]; subjects: [{subject, state, pass:{state, score, needed_avg}}].

    Не пересчитывает индекс риска: он показывается отдельно (см. ForecastService.debt_risk).
    """
    today = (today or date.today()).isoformat()
    reasons, actions, level = [], [], "low"

    def bump(l):
        nonlocal level
        order = ["low", "medium", "high"]
        level = max(level, l, key=order.index)

    for d in open_debts:
        late = bool(d.get("deadline")) and d["deadline"] < today
        reasons.append(f"Открытая задолженность: {d['subject']} — {d['debt_type'].lower()}"
                       + (" (срок пересдачи прошёл)" if late else f" (срок {d['deadline']})" if d.get("deadline") else ""))
        actions.append(f"Согласовать пересдачу: {d['subject']}")
        bump("high" if late else "medium")
    usable = 0
    for s in subjects:
        p = s.get("pass")
        if s["state"] != "ok" or not p or p["state"] == "no_data":
            continue
        usable += 1
        if p["state"] == "unreachable":
            reasons.append(
                f"{s['subject']}: проходной балл {p['score']:g} недостижим при оставшихся оцениваниях"
            )
            actions.append(
                f"{s['subject']}: обсудить с преподавателем возможность дополнительных работ или пересдачи"
            )
            bump("high")
        elif p["state"] == "harder_than_now":
            reasons.append(f"{s['subject']}: для проходного балла {p['score']:g} нужны оценки не ниже {p['needed_avg']:g}, "
                           "что выше текущего уровня")
            actions.append(f"{s['subject']}: подтянуть результаты — оценки не ниже {p['needed_avg']:g}")
            bump("medium")
    if not open_debts and not usable:
        return {"level": "no_data", "reasons": ["Нет открытых задолженностей и не заданы правила оценивания для расчёта "
                                                  "достижимости проходного балла."], "actions": []}
    if not reasons:
        reasons.append("Открытых задолженностей нет, проходной балл достижим при текущем уровне.")
        actions.append("Продолжить наблюдение")
    return {"level": level, "reasons": reasons, "actions": actions}


LEVEL_TEXT = {"high": "Высокий", "medium": "Средний", "low": "Низкий", "no_data": "Недостаточно данных"}


# --------------------------------------------------------------------------- сервис
ALL_TIME = 0  # period_id=0 → «за всё время»; None → период по умолчанию (текущий)


class ForecastService:
    """Данные, права доступа и настройка правил. Прогнозы ничего не записывают в учебные данные."""

    def __init__(self, db, risk, get_user):
        self.db, self.risk, self._get_user = db, risk, get_user

    # ---- права
    def _user(self):
        u = self._get_user()
        if not u:
            raise AccessDenied("Требуется вход в систему")
        return u

    def _admin(self):
        u = self._user()
        if u["role"] != "ADMIN":
            raise AccessDenied("Настройки учебного прогноза доступны только администратору")
        return u

    def scope(self, sid):
        """None — доступны все дисциплины студента; множество subject_id — только они. Иначе AccessDenied."""
        u = self._user()
        deny = AccessDenied("Нет доступа к данным этого студента")
        st = self.db.one("SELECT student_id, user_id, group_id FROM students WHERE student_id=?", (sid,))
        if not st:
            raise deny
        role = u["role"]
        if role == "ADMIN":
            return None
        if role == "STUDENT":
            if st["user_id"] is not None and st["user_id"] == u["user_id"]:
                return None
            raise deny
        if role == "TUTOR":
            ok = self.db.val("SELECT COUNT(*) FROM groups_ g JOIN tutors t ON t.tutor_id=g.tutor_id "
                             "WHERE g.group_id=? AND t.user_id=?", (st["group_id"], u["user_id"]), 0)
            if ok:
                return None
            raise deny
        if role == "TEACHER":
            subs = {r["subject_id"] for r in self.db.all(
                "SELECT ta.subject_id FROM teaching_assignments ta JOIN teachers t ON t.teacher_id=ta.teacher_id "
                "WHERE t.user_id=? AND ta.group_id=?", (u["user_id"], st["group_id"]))}
            if subs:
                return subs
        raise deny

    def can_view(self, sid):
        try:
            self.scope(sid)
            return True
        except AccessDenied:
            return False

    # ---- справочники
    def periods(self):
        self._user()
        return self.db.all("SELECT * FROM academic_periods ORDER BY start_date DESC")

    def default_period(self):
        p = self.db.one("SELECT * FROM academic_periods WHERE is_current=1 ORDER BY end_date DESC LIMIT 1")
        return p or self.db.one("SELECT * FROM academic_periods ORDER BY end_date DESC LIMIT 1")

    def _period(self, period_id):
        if period_id == ALL_TIME:
            return None
        if period_id is None:
            return self.default_period()
        p = self.db.one("SELECT * FROM academic_periods WHERE period_id=?", (period_id,))
        if not p:
            raise ValueError("Учебный период не найден")
        return p

    def rules(self, active_only=True):
        self._user()
        return self.db.all("SELECT * FROM scholarship_rules " + ("WHERE active=1 " if active_only else "") + "ORDER BY name")

    def schemes(self):
        self._user()
        out = self.db.all("SELECT g.scheme_id, g.subject_id, s.name AS subject, g.period_id, p.name AS period, g.pass_score "
                          "FROM grading_schemes g JOIN subjects s ON s.subject_id=g.subject_id "
                          "JOIN academic_periods p ON p.period_id=g.period_id ORDER BY p.start_date DESC, s.name")
        for s in out:
            s["components"] = self._components(s["scheme_id"])
        return out

    def _components(self, scheme_id):
        return self.db.all("SELECT component_id, name, kind, weight, expected_count FROM assessment_components "
                           "WHERE scheme_id=? ORDER BY component_id", (scheme_id,))

    def components_for_entry(self):
        """Компоненты текущего периода — для выбора при внесении оценки (необязательное поле)."""
        self._user()
        p = self.default_period()
        if not p:
            return []
        return self.db.all("SELECT c.component_id, s.name || ' · ' || c.name AS title FROM assessment_components c "
                           "JOIN grading_schemes g ON g.scheme_id=c.scheme_id JOIN subjects s ON s.subject_id=g.subject_id "
                           "WHERE g.period_id=? ORDER BY s.name, c.component_id", (p["period_id"],))

    def subjects_for(self, sid):
        scope = self.scope(sid)
        p = self.default_period()
        rows = self.db.all(
            "SELECT DISTINCT s.subject_id, s.name FROM subjects s WHERE s.subject_id IN "
            "(SELECT subject_id FROM grades WHERE student_id=?) OR s.subject_id IN "
            "(SELECT subject_id FROM grading_schemes WHERE period_id=?) ORDER BY s.name",
            (sid, p["period_id"] if p else -1))
        return [r for r in rows if scope is None or r["subject_id"] in scope]

    # ---- А. калькулятор оценок
    def grade_forecast(self, sid, subject_id, period_id=None, target=None, hypo=None):
        scope = self.scope(sid)
        if scope is not None and subject_id not in scope:
            raise AccessDenied("Нет доступа к этой дисциплине")
        subject = self.db.one("SELECT subject_id, name FROM subjects WHERE subject_id=?", (subject_id,))
        if not subject:
            raise ValueError("Дисциплина не найдена")
        period = self._period(period_id if period_id != ALL_TIME else None)   # схема всегда привязана к периоду
        scheme, comps = None, []
        if period:
            scheme = self.db.one("SELECT * FROM grading_schemes WHERE subject_id=? AND period_id=?",
                                 (subject_id, period["period_id"]))
        if scheme:
            for c in self._components(scheme["scheme_id"]):
                c["grades"] = [r["value"] for r in self.db.all(
                    "SELECT value FROM grades WHERE student_id=? AND component_id=? ORDER BY grade_date, grade_id",
                    (sid, c["component_id"]))]
                comps.append(c)
        calc = calc_subject(comps, target, hypo, scheme["pass_score"] if scheme else None)
        w, p = "", []
        if period:
            w, p = " AND grade_date BETWEEN ? AND ?", [period["start_date"], period["end_date"]]
        plain = [r["value"] for r in self.db.all(
            "SELECT value FROM grades WHERE student_id=? AND subject_id=?" + w + " ORDER BY grade_date, grade_id",
            [sid, subject_id] + p)]
        unlinked = self.db.val("SELECT COUNT(*) FROM grades WHERE student_id=? AND subject_id=? AND component_id IS NULL" + w,
                               [sid, subject_id] + p, 0)
        return {"student_id": sid, "subject": subject, "period": period, "scheme": scheme, "calc": calc,
                "explain": explain_grade(calc, target) if period else
                           "Учебные периоды не настроены, поэтому прогноз по дисциплине недоступен. "
                           "Администратору нужно добавить период в «Настройки → Учебный прогноз».",
                "no_period": period is None, "all_grades": plain,
                "plain_avg": _r(sum(plain) / len(plain)) if plain else None, "unlinked": unlinked}

    # ---- Б. стипендия
    def scholarship_check(self, sid, period_id=None, rule_id=None, threshold=None, future=None, n_future=0):
        if self._user()["role"] == "TEACHER":
            raise AccessDenied("Проверка стипендии учитывает все дисциплины студента и недоступна преподавателю")
        self.scope(sid)
        period = self._period(period_id)
        w, p = "", []
        if period:
            w, p = " AND {c} BETWEEN ? AND ?", [period["start_date"], period["end_date"]]
        grades = [r["value"] for r in self.db.all(
            "SELECT value FROM grades WHERE student_id=?" + w.format(c="grade_date") + " ORDER BY grade_date, grade_id", [sid] + p)]
        att = self.db.all("SELECT present FROM attendance WHERE student_id=?" + w.format(c="lesson_date"), [sid] + p)
        absence = 100.0 * sum(1 for a in att if a["present"] == 0) / len(att) if att else None
        debts = self.db.val("SELECT COUNT(*) FROM academic_debts WHERE student_id=? AND status='открыт'", (sid,), 0)
        rule = None
        if rule_id:
            rule = self.db.one("SELECT * FROM scholarship_rules WHERE rule_id=? AND active=1", (rule_id,))
            if not rule:
                raise ValueError("Правило стипендии не найдено или отключено")
        res = check_scholarship(grades, rule, threshold, debts, absence, future, n_future)
        res["period"] = period
        res["all_time"] = period is None
        res["explain"] = explain_scholarship(res)
        return res

    # ---- В. риск академической задолженности
    def debt_risk(self, sid, period_id=None, today=None):
        scope = self.scope(sid)
        debts = self.db.all("SELECT d.subject_id, sub.name AS subject, d.debt_type, d.deadline FROM academic_debts d "
                            "JOIN subjects sub ON sub.subject_id=d.subject_id WHERE d.student_id=? AND d.status='открыт' "
                            "ORDER BY d.deadline", (sid,))
        subs = []
        period = self._period(period_id if period_id != ALL_TIME else None)
        if period:
            for s in self.db.all("SELECT g.subject_id, sub.name FROM grading_schemes g JOIN subjects sub ON sub.subject_id=g.subject_id "
                                 "WHERE g.period_id=? ORDER BY sub.name", (period["period_id"],)):
                if scope is not None and s["subject_id"] not in scope:
                    continue
                r = self.grade_forecast(sid, s["subject_id"], period["period_id"])
                subs.append({"subject": s["name"], "subject_id": s["subject_id"], "state": r["calc"]["state"],
                             "pass": r["calc"].get("pass"), "min_final": r["calc"].get("min_final"),
                             "max_final": r["calc"].get("max_final")})
        if scope is not None:
            debts = [d for d in debts if d["subject_id"] in scope]
        res = assess_debt_risk(debts, subs, today)
        idx = None
        if scope is None:   # существующий индекс риска показываем как справку, не смешивая с прогнозом
            r = self.risk.calculate(sid, save=False)
            idx = {"score": r["score"], "level": r["level"]}
        res.update(index=idx, subjects=subs, open_debts=debts, period=period)
        return res

    # ---- настройка (только ADMIN)
    def add_period(self, name, start, end, is_current=False):
        self._admin()
        name = (name or "").strip()
        if not name:
            raise ValueError("Укажите название периода")
        try:
            ds, de = date.fromisoformat(start), date.fromisoformat(end)
        except (TypeError, ValueError):
            raise ValueError("Некорректные даты периода")
        if ds > de:
            raise ValueError("Начало периода позже его окончания")
        if self.db.val("SELECT COUNT(*) FROM academic_periods WHERE name=?", (name,), 0):
            raise ValueError("Период с таким названием уже есть")
        pid = self.db.run("INSERT INTO academic_periods(name,start_date,end_date,is_current) VALUES(?,?,?,0)", (name, start, end))
        if is_current:
            self.set_current_period(pid)
        return pid

    def set_current_period(self, pid):
        self._admin()
        self.db.run("UPDATE academic_periods SET is_current=0")
        self.db.run("UPDATE academic_periods SET is_current=1 WHERE period_id=?", (pid,))

    def delete_period(self, pid):
        self._admin()
        self.db.run("DELETE FROM academic_periods WHERE period_id=?", (pid,))

    def save_scheme(self, subject_id, period_id, pass_score, components):
        """Создаёт или обновляет схему. Компоненты с тем же названием сохраняют id (привязка оценок не теряется)."""
        u = self._admin()
        if not GRADE_MIN <= float(pass_score) <= GRADE_MAX:
            raise ValueError(f"Проходной балл должен быть в диапазоне {GRADE_MIN}–{GRADE_MAX}")
        if not components:
            raise ValueError("Добавьте хотя бы один компонент оценивания")
        names = [c["name"].strip() for c in components]
        if any(not n for n in names) or len(set(names)) != len(names):
            raise ValueError("Названия компонентов должны быть заполнены и не повторяться")
        for c in components:
            if not 0 < float(c["weight"]) <= 100:
                raise ValueError("Вес компонента должен быть больше 0 и не больше 100")
            if int(c.get("expected_count", 1)) < 1:
                raise ValueError("Число оцениваний компонента — не меньше 1")
            if c.get("kind", "current") not in KINDS:
                raise ValueError("Неизвестный тип компонента")
        if abs(sum(float(c["weight"]) for c in components) - 100) > 0.01:
            raise ValueError("Сумма весов компонентов должна быть равна 100%")
        sc = self.db.one("SELECT scheme_id FROM grading_schemes WHERE subject_id=? AND period_id=?", (subject_id, period_id))
        if sc:
            sid = sc["scheme_id"]
            self.db.run("UPDATE grading_schemes SET pass_score=?, updated_by=? WHERE scheme_id=?", (pass_score, u["user_id"], sid))
        else:
            sid = self.db.run("INSERT INTO grading_schemes(subject_id,period_id,pass_score,updated_by) VALUES(?,?,?,?)",
                              (subject_id, period_id, pass_score, u["user_id"]))
        old = {r["name"]: r["component_id"] for r in self._components(sid)}
        for c, n in zip(components, names):
            vals = (float(c["weight"]), int(c.get("expected_count", 1)), c.get("kind", "current"))
            if n in old:
                self.db.run("UPDATE assessment_components SET weight=?, expected_count=?, kind=? WHERE component_id=?", vals + (old.pop(n),))
            else:
                self.db.run("INSERT INTO assessment_components(scheme_id,name,weight,expected_count,kind) VALUES(?,?,?,?,?)",
                            (sid, n) + vals)
        for cid in old.values():
            self.db.run("DELETE FROM assessment_components WHERE component_id=?", (cid,))
        return sid

    def delete_scheme(self, scheme_id):
        self._admin()
        self.db.run("DELETE FROM grading_schemes WHERE scheme_id=?", (scheme_id,))

    def save_rule(self, name, min_avg, max_open_debts=None, max_absence_pct=None, min_grade=None, active=True, rule_id=None):
        u = self._admin()
        name = (name or "").strip()
        if not name:
            raise ValueError("Укажите название правила")
        if not GRADE_MIN <= float(min_avg) <= GRADE_MAX:
            raise ValueError(f"Порог среднего балла должен быть в диапазоне {GRADE_MIN}–{GRADE_MAX}")
        if max_open_debts is not None and int(max_open_debts) < 0:
            raise ValueError("Число долгов не может быть отрицательным")
        if max_absence_pct is not None and not 0 <= float(max_absence_pct) <= 100:
            raise ValueError("Процент пропусков — от 0 до 100")
        if min_grade is not None and not GRADE_MIN <= int(min_grade) <= GRADE_MAX:
            raise ValueError(f"Минимальная оценка — от {GRADE_MIN} до {GRADE_MAX}")
        dup = self.db.val("SELECT rule_id FROM scholarship_rules WHERE name=?", (name,))
        if dup and dup != rule_id:
            raise ValueError("Правило с таким названием уже есть")
        vals = (name, float(min_avg), max_open_debts, max_absence_pct, min_grade, int(bool(active)), u["user_id"])
        if rule_id:
            self.db.run("UPDATE scholarship_rules SET name=?, min_avg=?, max_open_debts=?, max_absence_pct=?, min_grade=?, "
                        "active=?, updated_by=? WHERE rule_id=?", vals + (rule_id,))
            return rule_id
        return self.db.run("INSERT INTO scholarship_rules(name,min_avg,max_open_debts,max_absence_pct,min_grade,active,updated_by) "
                           "VALUES(?,?,?,?,?,?,?)", vals)

    def delete_rule(self, rule_id):
        self._admin()
        self.db.run("DELETE FROM scholarship_rules WHERE rule_id=?", (rule_id,))
