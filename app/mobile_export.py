"""Export the signed-in student's recent grades as portable scenario inputs."""

import json


def scenario_export(db, user_id):
    grades = db.all(
        "SELECT g.subject_id, subjects.name, g.value FROM grades g "
        "JOIN subjects ON subjects.subject_id=g.subject_id "
        "JOIN students s ON s.student_id=g.student_id WHERE s.user_id=? "
        "ORDER BY subjects.name, g.grade_date DESC, g.grade_id DESC",
        (user_id,),
    )
    by_subject = {}
    for grade in grades:
        rows = by_subject.setdefault(grade["subject_id"], [])
        if len(rows) < 2:
            rows.append(grade)
    scenarios = []
    for rows in by_subject.values():
        if len(rows) == 2:
            newer, older = rows
            scenarios.append({
                "subject": older["name"], "first": older["value"],
                "second": newer["value"], "weight": 50,
            })
    return json.dumps({"format": "edupulse-scenarios-v1", "scenarios": scenarios}, ensure_ascii=False)
