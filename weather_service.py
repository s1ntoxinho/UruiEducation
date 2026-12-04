"""City-level forecasts shared by the Telegram bot and Expo HTTP bridge."""
import math
import time
from functools import lru_cache
from urllib.parse import urlencode

from bot.clients import ApiError, request


@lru_cache(maxsize=128)
def locate(city):
    if city.casefold() == "якутск":
        return 62.03, 129.73
    query = urlencode({"name": city, "count": 1, "language": "ru"})
    matches = request("https://geocoding-api.open-meteo.com/v1/search?" + query, "Геокодер", timeout=6)
    if not isinstance(matches, dict):
        raise ApiError("Геокодер")
    rows = matches.get("results") or []
    for row in rows:
        if isinstance(row, dict) and str(row.get("name", "")).casefold() == city.casefold():
            coordinates = (row.get("latitude"), row.get("longitude"))
            if all(isinstance(n, (float, int)) and math.isfinite(n) for n in coordinates):
                return coordinates
            raise ApiError("Геокодер")
    raise ValueError("Город не найден. Укажите название населённого пункта.")


def forecast(city="Якутск"):
    return cached(city, int(time.time()) // 900)


@lru_cache(maxsize=128)
def cached(city, quarter_hour):
    lat, lon = locate(city)
    query = dict(latitude=lat, longitude=lon, timezone="auto", wind_speed_unit="ms", forecast_days=7,
                 current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                 hourly="temperature_2m,weather_code",
                 daily="temperature_2m_min,temperature_2m_max,apparent_temperature_min,weather_code,wind_speed_10m_max,precipitation_probability_max")
    raw = request("https://api.open-meteo.com/v1/forecast?" + urlencode(query), "Open-Meteo", timeout=7)
    try:
        c, h, daily = (raw[key] for key in ("current","hourly","daily"))
        now = c["time"][:13]
        current = dict(temperature=c["temperature_2m"], feels=c["apparent_temperature"], code=c["weather_code"],
                       humidity=c["relative_humidity_2m"], wind=c["wind_speed_10m"])
        days = []
        for i, stamp in enumerate(daily["time"]):
            row = dict(date=stamp, low=daily["temperature_2m_min"][i],high=daily["temperature_2m_max"][i],
                       feelsLow=daily["apparent_temperature_min"][i],code=daily["weather_code"][i],
                       wind=daily["wind_speed_10m_max"][i], precipitation=daily["precipitation_probability_max"][i])
            if all(isinstance(row[k],(int,float)) and math.isfinite(row[k]) for k in ("low","high","feelsLow","code","wind")):
                days.append(row)
        hours = [dict(label=stamp[11:16],temperature=temp,code=code) for stamp,temp,code in
                 zip(h["time"],h["temperature_2m"],h["weather_code"],strict=True)
                 if stamp[:13]>=now and isinstance(temp,(int,float)) and isinstance(code,int)][:9]
        if not days or not all(isinstance(current[k],(int,float)) and math.isfinite(current[k])
                               for k in ("temperature","feels","code","wind")):
            raise ValueError()
        return dict(provider="Open-Meteo",days=days,current=current,hours=hours)
    except (KeyError,IndexError,TypeError,ValueError) as error:
        raise ApiError("Open-Meteo") from error


def weather_text(city, day):
    try:
        result = forecast(city)
        row = next((r for r in result["days"] if r["date"] == day.isoformat()), None)
        if row is None:
            return f"{city} · на {day:%d.%m} прогноз пока недоступен."
        temp = row["feelsLow"]
        clothes = ("Пуховик, шапка, варежки и зимняя обувь." if temp <= -8 else
                   "Тёплая куртка и закрытая обувь." if temp <= 8 else
                   "Лёгкая куртка на утро." if temp <= 18 else "Лёгкая одежда.")
        if row["code"] in (71, 73, 75, 77, 85, 86):
            clothes += " Выбери обувь с нескользящей подошвой."
        elif 51 <= row["code"] <= 67 or 80 <= row["code"] <= 82 or row["code"] >= 95:
            clothes += " Возьми дождевик."
        if row["wind"] >= 8:
            clothes += " Пригодится капюшон от ветра."
        return (f"{city} · {day:%d.%m} · от {row['low']:+.0f} до {row['high']:+.0f} °C, "
                f"ветер до {row['wind']:.0f} м/с · {result['provider']}. {clothes}")
    except (ApiError, ValueError):
        return f"{city} · прогноз сейчас недоступен."

