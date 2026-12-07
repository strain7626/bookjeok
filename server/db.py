"""SQLite 전국 도서관 목록(읽기 전용으로 배포) + (도서관, 책) 상태 메모리 캐시."""
import json
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(__file__).with_name("libraries.db")
exist_cache: dict[tuple[str, str], tuple[str, float]] = {}  # Vercel은 파일 쓰기 불가라 메모리에

# libSrchByBook 시도코드 (2026-11-19 실제 호출로 확인)
REGIONS = [
    ("서울", "11"), ("부산", "21"), ("대구", "22"), ("인천", "23"), ("광주", "24"), ("대전", "25"), ("울산", "26"),
    ("세종", "29"), ("경기", "31"), ("강원", "32"), ("충청북", "33"), ("충북", "33"), ("충청남", "34"), ("충남", "34"),
    ("전라북", "35"), ("전북", "35"), ("전라남", "36"), ("전남", "36"), ("경상북", "37"), ("경북", "37"),
    ("경상남", "38"), ("경남", "38"), ("제주", "39"),
]


def region_code(address: str) -> str | None:
    first = (address or "").strip()[:4]
    return next((code for name, code in REGIONS if first.startswith(name)), None)


def connect(path=DB_PATH, readonly: bool = False) -> sqlite3.Connection:
    if readonly:  # Vercel 함수의 파일 시스템은 읽기 전용
        conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro&immutable=1", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS libraries (
          lib_code TEXT PRIMARY KEY, name TEXT, address TEXT, region TEXT, lat REAL, lng REAL,
          homepage TEXT, closed_raw TEXT, closed_rules TEXT,
          tel TEXT, operating_time TEXT, book_count INTEGER);
        CREATE INDEX IF NOT EXISTS libraries_pos ON libraries(lat, lng);
    """)
    return conn


def libraries_in_bounds(conn, sw_lat, sw_lng, ne_lat, ne_lng) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM libraries WHERE lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?", (sw_lat, ne_lat, sw_lng, ne_lng))
    return [{"libCode": r["lib_code"], "name": r["name"], "lat": r["lat"], "lng": r["lng"],
             "homepage": r["homepage"], "closedRules": json.loads(r["closed_rules"]), "address": r["address"],
             "tel": r["tel"], "operatingTime": r["operating_time"], "bookCount": r["book_count"],
             "closedText": r["closed_raw"]} for r in rows]


def regions_of(conn, lib_codes: list[str]) -> dict[str, str]:
    marks = ",".join("?" * len(lib_codes))
    rows = conn.execute(f"SELECT lib_code, region FROM libraries WHERE lib_code IN ({marks})", lib_codes)
    return {r["lib_code"]: r["region"] for r in rows if r["region"]}


def cache_get(lib_code, isbn13, max_age=3600, now=None) -> str | None:
    hit = exist_cache.get((lib_code, isbn13))
    now = time.time() if now is None else now
    return hit[0] if hit and now - hit[1] <= max_age else None


def cache_put(lib_code, isbn13, status, now=None) -> None:
    exist_cache[(lib_code, isbn13)] = (status, time.time() if now is None else now)
