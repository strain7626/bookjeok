import pytest

from server.build_db import build
from server import db
from server.db import cache_get, cache_put, connect, libraries_in_bounds, region_code, regions_of


def lib(code, lat, lng, address="서울특별시 중구 세종대로 110", closed="매주 월요일"):
    return {"libCode": code, "libName": f"도서관{code}", "address": address, "latitude": str(lat),
            "longitude": str(lng), "homepage": "https://lib.example.kr", "closed": closed,
            "tel": "02-120", "operatingTime": "09:00~18:00", "BookCount": "59787"}


@pytest.fixture
def conn():
    return connect(":memory:")


@pytest.mark.parametrize("address,code", [
    ("서울특별시 노원구 동일로 1405", "11"), ("부산광역시 해운대구", "21"), ("대구광역시 중구 2&middot;28길 9", "22"),
    ("인천광역시 검단", "23"), ("광주광역시 동구", "24"), ("대전광역시 서구", "25"), ("울산광역시 북구", "26"),
    ("세종특별자치시 한누리대로", "29"), ("경기도 포천시", "31"), ("강원특별자치도 춘천시", "32"), ("강원도 원주시", "32"),
    ("충청북도 음성군", "33"), ("충청남도 당진시", "34"), ("전북특별자치도 전주시", "35"), ("전라북도 익산시", "35"),
    ("전라남도 강진군", "36"), ("경상북도 예천군", "37"), ("경상남도 김해시", "38"), ("제주특별자치도 제주시", "39"),
    ("주소 없음", None),
])
def test_region_code(address, code):
    assert region_code(address) == code


def test_missing_book_count_is_none(conn):
    build(conn, [{**lib("1", 37.5, 127.0), "BookCount": ""}])
    assert libraries_in_bounds(conn, 37, 126, 38, 128)[0]["bookCount"] is None


def test_build_skips_missing_coords(conn):
    assert build(conn, [lib("1", 37.5, 127.0), lib("2", "", ""), lib("3", 0, 0)]) == 1


def test_libraries_in_bounds(conn):
    build(conn, [lib("in", 37.50, 127.00), lib("out", 35.0, 129.0, address="부산광역시 해운대구")])
    found = libraries_in_bounds(conn, 37.4, 126.9, 37.6, 127.1)
    assert [l["libCode"] for l in found] == ["in"]
    assert found[0]["closedRules"]["weekdays"] == [0]
    assert found[0]["homepage"] == "https://lib.example.kr"
    assert (found[0]["address"], found[0]["tel"], found[0]["operatingTime"], found[0]["bookCount"],
            found[0]["closedText"]) == ("서울특별시 중구 세종대로 110", "02-120", "09:00~18:00", 59787, "매주 월요일")
    assert regions_of(conn, ["in", "out", "nope"]) == {"in": "11", "out": "21"}


def test_cache_expires():
    db.exist_cache.clear()
    cache_put("1", "9780000000001", "O", now=1000)
    assert cache_get("1", "9780000000001", now=1000 + 3599) == "O"
    assert cache_get("1", "9780000000001", now=1000 + 3601) is None


def test_readonly_connect_reads_built_db(tmp_path):
    path = tmp_path / "libs.db"
    build(connect(path), [lib("1", 37.5, 127.0)])
    ro = connect(path, readonly=True)
    assert [l["libCode"] for l in libraries_in_bounds(ro, 37, 126, 38, 128)] == ["1"]
