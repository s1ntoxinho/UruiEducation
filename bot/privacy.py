"""Keep precise location out of model requests about the weather."""

import re


WEATHER_REQUEST = re.compile(r"погод|прогноз|как (?:мне )?одеться|что (?:мне )?надеть", re.IGNORECASE)
PRECISE_LOCATION = re.compile(
    r"\b(?:ул\.|улиц[аеуы]|проспект(?:е|а)?|переул(?:ок|ке|ка)|координат[ыа])\s+"
    r"(?!сегодня\b|завтра\b|сейчас\b|утром\b|вечером\b|дн[её]м\b)[\w+(-]"
    r"|[-+]?\d{1,2}[.,]\d+\s*[,;]\s*[-+]?\d{1,3}[.,]\d+"
    r"|[-+]?\d{1,2}\.\d{3,}\s+[-+]?\d{1,3}\.\d{3,}",
    re.IGNORECASE,
)
CITY_ONLY = "Для прогноза достаточно названия города. Напиши только город."
