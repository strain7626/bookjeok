"""도서관 정보나루 Open API 호출."""
import json
import os
import urllib.parse
import urllib.request

BASE = "http://data4library.kr/api/"


class NaruError(Exception):
    pass


def call(endpoint: str, **params) -> dict:
    query = urllib.parse.urlencode({**params, "authKey": os.environ.get("NARU_KEY", ""), "format": "json"})
    for attempt in range(2):  # 정보나루가 가끔 응답 없이 멈춰서, 오래 기다리기보다 한 번 다시 묻는다
        try:
            with urllib.request.urlopen(f"{BASE}{endpoint}?{query}", timeout=5) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except (OSError, ValueError) as e:
            if attempt:
                raise NaruError(str(e)) from e
    resp = data.get("response") or {}
    if "error" in resp or "errCode" in resp:
        raise NaruError(resp.get("error") or resp.get("errCode"))
    return data


def search_books(title: str) -> list[dict]:
    docs = call("srchBooks", keyword=title, pageSize=20)["response"].get("docs", [])
    books = [
        {"isbn13": d.get("isbn13", ""), "title": d.get("bookname", "").strip(), "author": d.get("authors", ""),
         "publisher": d.get("publisher", ""), "year": d.get("publication_year", ""), "cover": d.get("bookImageURL", "")}
        for d in (x["doc"] for x in docs)
    ]
    return [b for b in books if b["isbn13"]]


def popular_books(lib_code: str) -> list[dict]:
    docs = call("loanItemSrchByLib", libCode=lib_code, pageSize=10)["response"].get("docs", [])
    return [{"rank": int(d.get("ranking") or 0), "title": d.get("bookname", "").strip(), "author": d.get("authors", ""),
             "cover": d.get("bookImageURL", ""), "loanCount": int(d.get("loan_count") or 0)}
            for d in (x["doc"] for x in docs)]


def book_status(lib_code: str, isbn13: str) -> str:
    res = call("bookExist", libCode=lib_code, isbn13=isbn13)["response"]["result"]
    if res.get("hasBook") != "Y":
        return "X"
    return "O" if res.get("loanAvailable") == "Y" else "LOAN"


def _paged(endpoint: str, **params) -> list[dict]:
    out, page, size = [], 1, 3000
    while True:
        libs = call(endpoint, pageNo=page, pageSize=size, **params)["response"].get("libs", [])
        out += [x["lib"] for x in libs]
        if len(libs) < size:
            return out
        page += 1


def holders(isbn13: str, region: str) -> set[str]:
    """그 시도에서 이 책을 소장한 도서관 코드 (bookExist보다 훨씬 빠름: 지역당 1회)."""
    return {lib["libCode"] for lib in _paged("libSrchByBook", isbn=isbn13, region=region)}


def all_libraries() -> list[dict]:
    return _paged("libSrch")
