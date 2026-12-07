"""전국 도서관 목록을 받아 DB에 저장: python -m server.build_db"""
import json
from collections import Counter

from server import naru
from server.app import load_env
from server.closed import parse_closed
from server.db import connect, region_code


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def build(conn, libs: list[dict]) -> int:
    rows = []
    for lib in libs:
        lat, lng = _num(lib.get("latitude")), _num(lib.get("longitude"))
        if not lat or not lng:
            continue
        rows.append((lib["libCode"], lib.get("libName", ""), lib.get("address", ""), region_code(lib.get("address", "")),
                     lat, lng, lib.get("homepage", ""), lib.get("closed", ""), json.dumps(parse_closed(lib.get("closed"))),
                     lib.get("tel", ""), lib.get("operatingTime", ""), _int(lib.get("BookCount"))))
    conn.executemany("INSERT OR REPLACE INTO libraries (lib_code, name, address, region, lat, lng, homepage, closed_raw,"
                     " closed_rules, tel, operating_time, book_count) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    return len(rows)


if __name__ == "__main__":
    load_env()
    libs = naru.all_libraries()
    conn = connect()
    print(f"받은 도서관 {len(libs)}곳, 저장 {build(conn, libs)}곳")
    unknown = Counter(r["closed_raw"] for r in conn.execute(
        "SELECT closed_raw FROM libraries WHERE closed_rules = '{}' AND closed_raw NOT IN ('', '-')"))
    print(f"해석 못 한 휴관일 문구 {sum(unknown.values())}곳 (개관으로 간주). 상위 20개:")
    for text, n in unknown.most_common(20):
        print(f"  {n:4d}  {text[:80]}")
    no_region = conn.execute("SELECT COUNT(*) FROM libraries WHERE region IS NULL").fetchone()[0]
    print(f"시도코드 없는 도서관 {no_region}곳")
