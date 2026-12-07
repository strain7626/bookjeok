"""BookINFO API 서버 + web/ 정적 파일. 실행: python -m uvicorn server.app:app --port 8000"""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from server import db, naru
from server.closed import is_closed

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = db.DB_PATH
RETRY = "잠시 후 다시 시도해 주세요"
KST = timezone(timedelta(hours=9))  # 서버(OCI)가 UTC여도 '오늘 휴관'은 한국 날짜로
HOLDERS_TTL = 3600
holders_cache: dict[tuple[str, str], tuple[float, set[str]]] = {}
popular_cache: dict[str, tuple[float, list]] = {}
pool = ThreadPoolExecutor(16)  # 정보나루 1회 약 2초라 병렬로


def load_env(path: Path = ROOT / ".env") -> None:
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() and not line.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


load_env()
app = FastAPI()


@app.get("/api/config")
def config():
    return {"kakaoKey": os.environ.get("KAKAO_JS_KEY", "")}  # 카카오 JS 키는 원래 공개용(도메인 제한)


@app.get("/api/books")
def books(q: str = Query(min_length=1, max_length=100)):
    try:
        return naru.search_books(q)
    except naru.NaruError:
        raise HTTPException(503, RETRY)


@app.get("/api/libraries")
def libraries(swLat: float, swLng: float, neLat: float, neLng: float):
    today = datetime.now(KST).date()
    conn = db.connect(DB_PATH, readonly=True)
    try:
        libs = db.libraries_in_bounds(conn, swLat, swLng, neLat, neLng)
    finally:
        conn.close()
    return [{"libCode": l["libCode"], "name": l["name"], "lat": l["lat"], "lng": l["lng"],
             "homepage": l["homepage"], "closedToday": is_closed(l["closedRules"], today),
             **{k: l[k] for k in ("address", "tel", "operatingTime", "bookCount", "closedText")}} for l in libs]


@app.get("/api/popular")
def popular(libCode: str = Query(min_length=1, max_length=20)):
    hit = popular_cache.get(libCode)
    if hit and time.time() - hit[0] < HOLDERS_TTL:
        return hit[1]
    try:
        books = naru.popular_books(libCode)
    except naru.NaruError:
        raise HTTPException(503, RETRY)
    popular_cache[libCode] = (time.time(), books)
    return books


class ExistReq(BaseModel):
    isbn13: str = Field(pattern=r"^\d{13}$")
    libCodes: list[str] = Field(max_length=200)


def _holders(isbn13: str, region: str) -> set[str]:
    hit = holders_cache.get((isbn13, region))
    if hit and time.time() - hit[0] < HOLDERS_TTL:
        return hit[1]
    codes = naru.holders(isbn13, region)
    holders_cache[(isbn13, region)] = (time.time(), codes)
    return codes


def _gather(futures: dict) -> dict:
    out = {}
    for key, f in futures.items():
        try:
            out[key] = f.result()
        except naru.NaruError:
            pass  # 실패한 건 결과에서 빠지고, 프론트가 다음 조회 때 다시 묻는다
    return out


@app.post("/api/exist")
def exist(req: ExistReq):
    conn = db.connect(DB_PATH, readonly=True)
    try:
        cached, misses = {}, []
        for code in req.libCodes:
            status = db.cache_get(code, req.isbn13)
            if status:
                cached[code] = status
            else:
                misses.append(code)
        if not misses:
            return cached

        # 소장 여부는 시도 단위로 한 번에(libSrchByBook), 대출 가능 여부는 소장 도서관만 bookExist
        regions = db.regions_of(conn, misses)
        held = _gather({r: pool.submit(_holders, req.isbn13, r) for r in set(regions.values())})
        resolved, to_check = {}, []
        for code in misses:
            region = regions.get(code)
            if region is None or code in held.get(region, ()):
                to_check.append(code)
            elif region in held:
                resolved[code] = "X"
        resolved |= _gather({code: pool.submit(naru.book_status, code, req.isbn13) for code in to_check})

        for code, status in resolved.items():
            db.cache_put(code, req.isbn13, status)
        if not resolved:
            raise HTTPException(503, RETRY)
        return cached | resolved
    finally:
        conn.close()


class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"  # 코드 고친 뒤 옛 파일이 보이지 않게
        return response


# Vercel에서는 web/을 CDN이 서빙하고 이 마운트는 쓰이지 않는다 (함수 번들에 web/이 없어도 되게 check_dir=False)
app.mount("/", NoCacheStatic(directory=ROOT / "web", html=True, check_dir=False), name="web")
