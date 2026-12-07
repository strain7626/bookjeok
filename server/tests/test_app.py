from datetime import date

import pytest
from fastapi.testclient import TestClient

from server import app as app_mod
from server import db
from server import naru
from server.build_db import build
from server.db import connect

WEEKDAY = "월화수목금토일"[date.today().weekday()]


def raise_(exc):
    def f(*a, **k):
        raise exc
    return f


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    conn = connect(path)
    build(conn, [
        {"libCode": "1", "libName": "서울1", "address": "서울특별시 중구", "latitude": "37.50", "longitude": "127.00",
         "homepage": "https://a.kr", "closed": "법정공휴일"},
        {"libCode": "2", "libName": "서울2", "address": "서울특별시 중구", "latitude": "37.51", "longitude": "127.01",
         "homepage": "-", "closed": f"매주 {WEEKDAY}요일"},
        {"libCode": "3", "libName": "경기3", "address": "경기도 고양시", "latitude": "37.52", "longitude": "127.02",
         "homepage": "", "closed": ""},
    ])
    conn.close()
    monkeypatch.setattr(app_mod, "DB_PATH", path)
    app_mod.holders_cache.clear()
    app_mod.popular_cache.clear()
    db.exist_cache.clear()
    return TestClient(app_mod.app)


def test_books_passthrough(client, monkeypatch):
    books = [{"isbn13": "9780000000001", "title": "t", "author": "a", "publisher": "p", "year": "2020", "cover": ""}]
    monkeypatch.setattr(naru, "search_books", lambda q: books)
    r = client.get("/api/books", params={"q": "t"})
    assert r.status_code == 200 and r.json() == books


def test_books_naru_error_503(client, monkeypatch):
    monkeypatch.setattr(naru, "search_books", raise_(naru.NaruError("x")))
    r = client.get("/api/books", params={"q": "x"})
    assert r.status_code == 503 and r.json()["detail"] == "잠시 후 다시 시도해 주세요"


def test_libraries_closed_today(client):
    r = client.get("/api/libraries", params={"swLat": 37.4, "swLng": 126.9, "neLat": 37.6, "neLng": 127.1})
    libs = {l["libCode"]: l for l in r.json()}
    assert set(libs) == {"1", "2", "3"}
    assert libs["2"]["closedToday"] is True and libs["3"]["closedToday"] is False
    assert libs["1"]["homepage"] == "https://a.kr" and libs["1"]["name"] == "서울1"
    assert libs["1"]["closedText"] == "법정공휴일" and libs["1"]["address"] == "서울특별시 중구"
    assert {"tel", "operatingTime", "bookCount"} <= set(libs["1"])


def test_exist_uses_holders_and_cache(client, monkeypatch):
    holder_calls, status_calls = [], []
    monkeypatch.setattr(naru, "holders", lambda isbn, region: holder_calls.append(region) or {"1", "3"})
    monkeypatch.setattr(naru, "book_status", lambda lib, isbn: status_calls.append(lib) or ("O" if lib == "1" else "LOAN"))
    body = {"isbn13": "9780000000001", "libCodes": ["1", "2", "3"]}
    assert client.post("/api/exist", json=body).json() == {"1": "O", "2": "X", "3": "LOAN"}
    assert sorted(holder_calls) == ["11", "31"] and sorted(status_calls) == ["1", "3"]
    client.post("/api/exist", json=body)
    assert len(holder_calls) == 2 and len(status_calls) == 2


def test_exist_partial_failure(client, monkeypatch):
    monkeypatch.setattr(naru, "holders", lambda isbn, region: {"1", "2"})
    monkeypatch.setattr(naru, "book_status", lambda lib, isbn: "O" if lib == "1" else raise_(naru.NaruError("x"))())
    r = client.post("/api/exist", json={"isbn13": "9780000000001", "libCodes": ["1", "2"]})
    assert r.status_code == 200 and r.json() == {"1": "O"}


def test_exist_all_fail_503(client, monkeypatch):
    monkeypatch.setattr(naru, "holders", raise_(naru.NaruError("x")))
    r = client.post("/api/exist", json={"isbn13": "9780000000001", "libCodes": ["1", "2"]})
    assert r.status_code == 503


def test_exist_rejects_too_many(client):
    r = client.post("/api/exist", json={"isbn13": "9780000000001", "libCodes": [str(i) for i in range(201)]})
    assert r.status_code == 422


def test_config_returns_kakao_key(client, monkeypatch):
    monkeypatch.setenv("KAKAO_JS_KEY", "abc")
    assert client.get("/api/config").json() == {"kakaoKey": "abc"}


def test_popular_cached_and_errors_not_cached(client, monkeypatch):
    calls = []
    monkeypatch.setattr(naru, "popular_books", raise_(naru.NaruError("x")))
    assert client.get("/api/popular", params={"libCode": "1"}).status_code == 503
    monkeypatch.setattr(naru, "popular_books", lambda lib: calls.append(lib) or [{"rank": 1}])
    assert client.get("/api/popular", params={"libCode": "1"}).json() == [{"rank": 1}]
    client.get("/api/popular", params={"libCode": "1"})
    assert calls == ["1"]
    assert client.get("/api/popular").status_code == 422
