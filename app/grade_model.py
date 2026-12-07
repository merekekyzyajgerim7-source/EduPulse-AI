"""Прогноз следующей оценки: линейная регрессия scikit-learn по упорядоченной истории оценок студента."""

import numpy as np
from sklearn.linear_model import LinearRegression

MIN_GRADES = 4


def _fit_and_predict(series):
    """Обучает LinearRegression (признак — порядковый номер оценки) и предсказывает следующую оценку."""
    X = np.arange(len(series)).reshape(-1, 1)
    model = LinearRegression().fit(X, np.array(series, dtype=float))
    value = float(model.predict(np.array([[len(series)]]))[0])
    return max(2.0, min(5.0, value)), float(model.coef_[0])


def predict_next_grade(grades):
    if len(grades) < MIN_GRADES:
        return None
    prediction, slope = _fit_and_predict(grades)
    check, _ = _fit_and_predict(grades[:-1])          # проверка: прогноз последней оценки без неё
    return {
        "prediction": round(prediction, 2),
        "count": len(grades),
        "last_error": round(abs(check - grades[-1]), 2),
        "slope": round(slope, 3),
    }
