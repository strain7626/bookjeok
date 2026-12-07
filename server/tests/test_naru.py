import copy
import io
import json
from pathlib import Path

import pytest

from server import naru

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_search_books_maps_fields(monkeypatch):
    calls = []
    monkeypatch.setattr(naru, "call", lambda ep, **p: calls.append(p) or load("srchBooks.json"))
    books = naru.search_books("채식주의자")
    assert calls[0]["keyword"] == "채식주의자"  # keyword는 제목·저자를 함께 찾는다
    assert books[0] == {
        "isbn13": "9788936433598", "title": "채식주의자:한강 연작소설", "author": "한강",
        "publisher": "창비", "year": "2007",
        "cover": "https://bookthumb-phinf.pstatic.net/cover/033/094/03309417.jpg?type=m1&udate=20180609",
    }
    assert books[2]["cover"] == ""


def test_search_books_skips_missing_isbn(monkeypatch):
    data = load("srchBooks.json")
    data["response"]["docs"][0]["doc"]["isbn13"] = ""
    monkeypatch.setattr(naru, "call", lambda ep, **p: data)
    books = naru.search_books("x")
    assert len(books) == 2 and all(b["isbn13"] for b in books)


def test_book_status_values(monkeypatch):
    def status(has, loan):
        d = copy.deepcopy(load("bookExist_Y.json"))
        d["response"]["result"] = {"hasBook": has, "loanAvailable": loan}
        monkeypatch.setattr(naru, "call", lambda ep, **p: d)
        return naru.book_status("1", "9788936433598")
    assert [status("Y", "Y"), status("Y", "N"), status("N", "N")] == ["O", "LOAN", "X"]


def test_holders_returns_lib_codes(monkeypatch):
    seen = {}

    def fake(ep, **p):
        seen.update(p, ep=ep)
        return load("libSrchByBook.json")
    monkeypatch.setattr(naru, "call", fake)
    codes = naru.holders("9788936433598", "11")
    assert seen["ep"] == "libSrchByBook" and seen["region"] == "11" and seen["isbn"] == "9788936433598"
    assert len(codes) == 293 and "711618" in codes


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_call_raises_on_error_payload(monkeypatch):
    body = (FIX / "error.json").read_bytes()
    monkeypatch.setattr(naru.urllib.request, "urlopen", lambda url, timeout: FakeResp(body))
    monkeypatch.setenv("NARU_KEY", "k")
    with pytest.raises(naru.NaruError):
        naru.call("srchBooks", title="x")


def test_all_libraries_pages_until_short_page(monkeypatch):
    sizes = []

    def fake(ep, pageNo, pageSize):
        sizes.append(pageSize)
        n = pageSize if pageNo == 1 else 5
        return {"response": {"libs": [{"lib": {"libCode": f"{pageNo}-{i}"}} for i in range(n)]}}
    monkeypatch.setattr(naru, "call", lambda ep, **p: fake(ep, **p))
    libs = naru.all_libraries()
    assert len(sizes) == 2 and len(libs) == sizes[0] + 5 and libs[0] == {"libCode": "1-0"}


def test_call_retries_once_after_timeout(monkeypatch):
    attempts = []

    def flaky(url, timeout):
        attempts.append(timeout)
        if len(attempts) == 1:
            raise TimeoutError("hang")
        return FakeResp(b'{"response": {"docs": []}}')
    monkeypatch.setattr(naru.urllib.request, "urlopen", flaky)
    assert naru.call("srchBooks", title="x") == {"response": {"docs": []}}
    assert len(attempts) == 2


def test_popular_books_maps_fields(monkeypatch):
    calls = []
    doc = {"no": 1, "ranking": "1", "bookname": "책 ", "authors": "저자", "publisher": "p", "isbn13": "9780000000001",
           "bookImageURL": "http://img", "loan_count": "42"}
    monkeypatch.setattr(naru, "call", lambda ep, **p: calls.append((ep, p)) or {"response": {"docs": [{"doc": doc}]}})
    assert naru.popular_books("111314") == [
        {"rank": 1, "title": "책", "author": "저자", "cover": "http://img", "loanCount": 42}]
    assert calls == [("loanItemSrchByLib", {"libCode": "111314", "pageSize": 10})]


def test_popular_books_empty(monkeypatch):
    monkeypatch.setattr(naru, "call", lambda ep, **p: {"response": {"resultNum": 0}})
    assert naru.popular_books("1") == []
