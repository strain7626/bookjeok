from datetime import date, timedelta

import pytest

from server.closed import is_closed, parse_closed


def rules(weekdays=(), nth=(), holidays=False, dates=()):
    return {"weekdays": list(weekdays), "nth": [list(x) for x in nth], "holidays": holidays, "dates": list(dates)}


@pytest.mark.parametrize("text,expected", [
    ("매주 월요일", rules([0])),
    ("매주 월요일, 법정공휴일", rules([0], holidays=True)),
    ("매월 둘째·넷째 월요일", rules(nth=[(2, 0), (4, 0)])),
    ("매월 둘째, 넷째 주 금요일 및 공휴일", rules(nth=[(2, 4), (4, 4)], holidays=True)),
    ("매주 월요일(공휴일인 경우 다음날), 1월 1일", rules([0], dates=["01-01"])),
    ("매월 마지막 주 월요일", rules(nth=[(-1, 0)])),
    # 실제 정보나루 문구
    ("매주 월요일 / 법정공휴일(일요일을 제외한 관공서 공휴일), 도서관 및 기타 사정으로 위탁기관장이 정하는 날",
     rules([0], holidays=True)),
    ("매주 토요일, 일요일 / 법정공휴일", rules([5, 6], holidays=True)),
])
def test_parse_closed(text, expected):
    assert parse_closed(text) == expected


@pytest.mark.parametrize("text", ["연중무휴 아님 문의", "", None, "-"])
def test_parse_unknown_is_empty(text):
    assert parse_closed(text) == {}


def test_is_closed_cases():
    mon = date(2026, 11, 16)  # 월요일, 11월 셋째 월요일
    assert is_closed(parse_closed("매주 월요일"), mon)
    assert not is_closed(parse_closed("매주 월요일"), mon + timedelta(1))
    assert is_closed(parse_closed("매월 둘째·넷째 월요일"), date(2026, 11, 9))
    assert not is_closed(parse_closed("매월 둘째·넷째 월요일"), mon)
    assert is_closed(parse_closed("매월 마지막 주 월요일"), date(2026, 11, 30))
    assert not is_closed(parse_closed("매월 마지막 주 월요일"), date(2026, 11, 23))
    assert is_closed(parse_closed("법정공휴일"), date(2026, 1, 1))
    assert is_closed(parse_closed("1월 1일"), date(2027, 1, 1))
    assert not is_closed({}, mon)
