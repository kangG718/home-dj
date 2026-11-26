"""첫 선곡과 다음 점검에 사용할 서울 날짜·시각·날씨 입력."""

import json
from dataclasses import dataclass
from datetime import datetime, time
from math import isfinite
from urllib.request import urlopen
from zoneinfo import ZoneInfo


SEOUL = ZoneInfo("Asia/Seoul")
WEATHER_CATEGORIES = ("화창", "흐림", "비")
WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=37.5665&longitude=126.9780"
    "&current=temperature_2m,weather_code&timezone=Asia%2FSeoul"
)
# Open-Meteo WMO weather codes: https://open-meteo.com/en/docs#weathervariables
WEATHER_CODES = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림",
    45: "안개", 48: "착빙 안개",
    51: "약한 이슬비", 53: "이슬비", 55: "강한 이슬비",
    56: "약한 어는 이슬비", 57: "강한 어는 이슬비",
    61: "약한 비", 63: "비", 65: "강한 비", 66: "약한 어는 비", 67: "강한 어는 비",
    71: "약한 눈", 73: "눈", 75: "강한 눈", 77: "눈알갱이",
    80: "약한 소나기", 81: "소나기", 82: "강한 소나기",
    85: "약한 소낙눈", 86: "강한 소낙눈",
    95: "뇌우", 96: "우박을 동반한 뇌우", 97: "강한 뇌우", 99: "강한 우박을 동반한 뇌우",
}


def season_for(day):
    if 3 <= day.month <= 5:
        return "봄"
    if 6 <= day.month <= 8:
        return "여름"
    if 9 <= day.month <= 11:
        return "가을"
    return "겨울"


@dataclass(frozen=True)
class SelectionContext:
    moment: datetime
    weather: str
    weather_code: int | None = None

    @property
    def period(self):
        hour = self.moment.hour
        if 5 <= hour < 12:
            return "오전"
        if 12 <= hour < 18:
            return "오후"
        return "저녁"

    @property
    def weather_category(self):
        if self.weather_code in (0, 1):
            return "화창"
        if self.weather_code in (2, 3, 45, 48, 71, 73, 75, 77, 85, 86):
            return "흐림"
        if self.weather_code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99):
            return "비"
        return None

    def __str__(self):
        weekday = "월화수목금토일"[self.moment.weekday()]
        return (f"서울, {self.moment:%Y-%m-%d} {weekday}요일, {season_for(self.moment)}, "
                f"{self.period} {self.moment:%H:%M}, {self.weather}")


def current_context():
    moment = datetime.now(SEOUL)
    try:
        with urlopen(WEATHER_URL, timeout=5) as response:
            current = json.load(response)["current"]
        temperature = current["temperature_2m"]
        label = WEATHER_CODES[current["weather_code"]]
        if type(temperature) not in (float, int) or not isfinite(temperature):
            raise ValueError("기온 누락")
        reported_at = datetime.fromisoformat(current["time"])
        weather = f"{label}, {temperature:g}°C (Open-Meteo {reported_at:%m-%d %H:%M} 기준)"
    except (OSError, ValueError, TypeError, KeyError):
        return SelectionContext(moment, "날씨 정보 없음")
    return SelectionContext(moment, weather, current["weather_code"])


def demo_context(day):
    return SelectionContext(datetime.combine(day, time(19), SEOUL), "맑음", 0)
