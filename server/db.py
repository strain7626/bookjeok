"""SQLite: 전국 도서관 목록 + (도서관, 책) 상태 캐시."""
import json
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(__file__).with_name("bookinfo.db")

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


def connect(path=DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS libraries (
          lib_code TEXT PRIMARY KEY, name TEXT, address TEXT, region TEXT, lat REAL, lng REAL,
          homepage TEXT, closed_raw TEXT, closed_rules TEXT);
        CREATE INDEX IF NOT EXISTS libraries_pos ON libraries(lat, lng);
        CREATE TABLE IF NOT EXISTS exist_cache (
          lib_code TEXT, isbn13 TEXT, status TEXT, fetched_at REAL, PRIMARY KEY (lib_code, isbn13));
    """)
    return conn


def libraries_in_bounds(conn, sw_lat, sw_lng, ne_lat, ne_lng) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM libraries WHERE lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?", (sw_lat, ne_lat, sw_lng, ne_lng))
    return [{"libCode": r["lib_code"], "name": r["name"], "lat": r["lat"], "lng": r["lng"],
             "homepage": r["homepage"], "closedRules": json.loads(r["closed_rules"])} for r in rows]


def regions_of(conn, lib_codes: list[str]) -> dict[str, str]:
    marks = ",".join("?" * len(lib_codes))
    rows = conn.execute(f"SELECT lib_code, region FROM libraries WHERE lib_code IN ({marks})", lib_codes)
    return {r["lib_code"]: r["region"] for r in rows if r["region"]}


def cache_get(conn, lib_code, isbn13, max_age=3600, now=None) -> str | None:
    row = conn.execute("SELECT status, fetched_at FROM exist_cache WHERE lib_code=? AND isbn13=?",
                       (lib_code, isbn13)).fetchone()
    now = time.time() if now is None else now
    return row["status"] if row and now - row["fetched_at"] <= max_age else None


def cache_put(conn, lib_code, isbn13, status, now=None) -> None:
    conn.execute("INSERT OR REPLACE INTO exist_cache VALUES (?, ?, ?, ?)",
                 (lib_code, isbn13, status, time.time() if now is None else now))
    conn.commit()
