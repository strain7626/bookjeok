"""정보나루 `closed` 휴관일 문구 해석 / 오늘 휴관 판정."""
import re
from datetime import date, timedelta

import holidays as kr_holidays

DAYS = "월화수목금토일"
ORD = {"첫": 1, "둘": 2, "셋": 3, "넷": 4, "다섯": 5}
_ORD = r"(?:첫|둘|셋|넷|다섯)째"
NTH = re.compile(rf"({_ORD}(?:\s*(?:[·,]|및)\s*{_ORD})*)\s*(?:주\s*)?([{DAYS}])요일")
LAST = re.compile(rf"마지막\s*(?:주\s*)?([{DAYS}])요일")
WEEKDAY = re.compile(rf"([{DAYS}])요일")
MONTH_DAY = re.compile(r"(\d{1,2})월\s*(\d{1,2})일")


def parse_closed(text: str | None) -> dict:
    s = re.sub(r"\([^)]*\)", " ", text or "")  # "(공휴일인 경우 다음날)" 같은 예외 문구는 무시
    nth = []
    for m in NTH.finditer(s):
        nth += [[ORD[o], DAYS.index(m.group(2))] for o in re.findall(r"(첫|둘|셋|넷|다섯)째", m.group(1))]
    nth += [[-1, DAYS.index(d)] for d in LAST.findall(s)]
    s = LAST.sub(" ", NTH.sub(" ", s))  # n째·마지막 요일은 매주 요일로 다시 읽지 않게 지운다
    weekdays = sorted({DAYS.index(d) for d in WEEKDAY.findall(s)})
    dates = [f"{int(m):02d}-{int(d):02d}" for m, d in MONTH_DAY.findall(s)]
    rules = {"weekdays": weekdays, "nth": nth, "holidays": "공휴일" in s, "dates": dates}
    return rules if weekdays or nth or dates or rules["holidays"] else {}


def is_closed(rules: dict, day: date) -> bool:
    if not rules:
        return False
    wd = day.weekday()
    week = (day.day - 1) // 7 + 1
    last = (day + timedelta(7)).month != day.month
    return (
        wd in rules["weekdays"]
        or any(d == wd and (n == week or (n == -1 and last)) for n, d in rules["nth"])
        or f"{day.month:02d}-{day.day:02d}" in rules["dates"]
        or (rules["holidays"] and day in kr_holidays.KR(years=day.year))
    )
