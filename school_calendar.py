"""School dates and class-specific weather outlook for the Yakutsk pilot."""

import json
import logging
import math
import os
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from bot.clients import ApiError, request


YAKUTSK_TIME = timezone(timedelta(hours=9))
FORECAST_SOURCE = "https://open-meteo.com/en/docs"


def school_today():
    return datetime.now(YAKUTSK_TIME).date()


@lru_cache(maxsize=1)
def calendar_defaults():
    path = Path(__file__).with_name("mobile") / "academic-calendar.json"
    return json.loads(path.read_text(encoding="utf-8"))


def school_data():
    path = os.environ.get("URUI_SCHOOL_CALENDAR")
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        logging.warning("Не удалось прочитать школьный календарь.")
    return {}


def valid_source(value):
    if not isinstance(value, str) or len(value) > 400:
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password


def valid_periods(values):
    if not isinstance(values, list):
        return False
    try:
        for period in values:
            if not isinstance(period.get("title"), str) or not 1 <= len(period["title"]) <= 100:
                return False
            if date.fromisoformat(period["start"]) > date.fromisoformat(period["end"]):
                return False
            if "grades" in period and (not isinstance(period["grades"], list)
                    or not period["grades"] or any(type(g) is not int or not 1 <= g <= 11 for g in period["grades"])):
                return False
            if "quarter" in period and (type(period["quarter"]) is not int or not 1 <= period["quarter"] <= 4):
                return False
            if "quarterStart" in period and date.fromisoformat(period["quarterStart"]) >= date.fromisoformat(period["start"]):
                return False
    except (AttributeError, KeyError, ValueError, TypeError):
        return False
    return True


def calendar_for_grade(grade):
    defaults = calendar_defaults()
    school = school_data()
    verified = valid_source(school.get("source")) and "vacations" in school and valid_periods(school["vacations"])
    source = school["source"] if verified else defaults["source"]
    source_label = school.get("sourceLabel", "Учебный график школы") if verified else defaults["sourceLabel"]
    if not isinstance(source_label, str) or not source_label.strip() or len(source_label) > 120:
        source_label = "Учебный график школы"
    vacations = [
        {**{key: period[key] for key in ("title", "start", "end", "quarter", "quarterStart") if key in period},
         "source": source, "sourceLabel": source_label, "confirmed": verified}
        for period in (school["vacations"] if verified else defaults["vacations"])
        if grade in period.get("grades", range(1, 12))
    ]
    holidays = [{**entry, "source": defaults["holidaySource"], "sourceLabel": "Федеральный праздник"}
                for entry in defaults["holidays"]]
    return {"vacations": sorted(vacations, key=lambda value: value["start"]), "holidays": holidays}


def threshold_for(grade, wind, day):
    rules = calendar_defaults()["actRules"]
    if type(grade) is not int or not 1 <= grade <= 11 or not 0 <= wind <= 5 or not rules["start"] <= day.isoformat() <= rules["end"]:
        return None
    return next(row["temperatures"][min(int(wind), 3)] for row in rules["thresholds"] if grade <= row["maxGrade"])


def official_act(grade, day):
    values = school_data().get("acts", [])
    if not isinstance(values, list):
        return None
    for notice in values:
        if not isinstance(notice, dict) or notice.get("date") != day.isoformat() or not valid_source(notice.get("source")):
            continue
        grades = notice.get("grades")
        if isinstance(grades, list) and grades and all(type(g) is int and 1 <= g <= 11 for g in grades):
            if grade in grades:
                return notice
    return None


def forecast_at_school_time(day):
    params = urlencode({
        "latitude": 62.03, "longitude": 129.73,
        "hourly": "temperature_2m,wind_speed_10m", "wind_speed_unit": "ms",
        "timezone": "Asia/Yakutsk", "forecast_days": 2,
    })
    response = request("https://api.open-meteo.com/v1/forecast?" + params, "Open-Meteo", timeout=5)
    try:
        hourly = response["hourly"]
        index = hourly["time"].index(day.isoformat() + "T06:00")
        if hourly["time"][index + 1] != day.isoformat() + "T07:00":
            return None
        temperature = sum(hourly["temperature_2m"][index:index + 2]) / 2
        wind = sum(hourly["wind_speed_10m"][index:index + 2]) / 2
        return (temperature, wind) if math.isfinite(temperature) and math.isfinite(wind) and wind >= 0 else None
    except (KeyError, AttributeError, IndexError, TypeError, ValueError):
        return None


def act_status(grade, day=None):
    today = school_today()
    day = day or today
    rules = calendar_defaults()["actRules"]
    if notice := official_act(grade, day):
        return {"status": "confirmed", "message": f"Актированный день для {grade} класса подтверждён.", "source": notice["source"]}
    fallback = {"status": "unknown", "message": f"Подтверждения актировки для {grade} класса пока нет.",
                "source": rules["announcements"]}
    if not today <= day <= today + timedelta(days=1):
        return fallback
    try:
        forecast = forecast_at_school_time(day)
    except ApiError:
        forecast = None
    if forecast is None:
        return fallback
    temperature, wind = forecast
    threshold = threshold_for(grade, wind, day)
    base = f"Прогноз для Якутска к 06:30: {temperature:.1f} °C, ветер {wind:.1f} м/с."
    if threshold is None:
        estimate = "Условия вне опубликованной таблицы."
        status = "unknown"
    elif temperature <= threshold:
        estimate = f"Для {grade} класса прогноз достигает порога {threshold} °C."
        status = "possible"
    else:
        estimate = f"Для {grade} класса прогноз выше порога {threshold} °C."
        status = "below_risk"
    return {"status": status, "message": base + " " + estimate + " Решение школы уточняй по официальному объявлению.",
            "source": rules["announcements"], "forecastSource": FORECAST_SOURCE, "rulesSource": rules["source"]}
