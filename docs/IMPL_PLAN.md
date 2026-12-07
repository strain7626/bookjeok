# BookINFO 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 책을 고르면 내 위치부터 지도를 자동 축소하며 주변 도서관의 소장·대출 상태(O/시계/X)와 휴관(zzz)을 보여주는 웹앱.

**Architecture:** OCI 서버의 FastAPI가 정보나루 API를 중계하고(인증키 숨김, 캐시), 개발 단계에 받아 둔 전국 도서관 목록(휴관일 전처리 포함)을 SQLite에서 제공한다. 프론트엔드는 빌드 도구 없는 HTML/CSS/ES 모듈이며 카카오맵 JS API로 지도를 그린다. 같은 FastAPI가 `web/` 정적 파일도 서빙하고, 배포 시 Caddy가 앞에서 HTTPS를 붙인다.

**Tech Stack:** Python 3.11+(로컬)/3.12(OCI), FastAPI, uvicorn, `holidays`(한국 공휴일), sqlite3(표준), urllib(표준), pytest + httpx(TestClient); 프론트 Vanilla JS(ES modules), 카카오맵 JS API, Node 24 `node --test`(순수 로직 테스트); 배포 Caddy + `<IP>.sslip.io`.

**Spec:** [docs/PLAN.md](./PLAN.md)

## Global Constraints

- 사용 API는 **도서관 정보나루만** (`srchBooks`, `libSrch`, `bookExist`). 호출은 `http://data4library.kr/api/<endpoint>?authKey=...&format=json`.
- 정보나루 인증키·카카오 키는 코드에 넣지 않는다. 환경변수 `NARU_KEY`, `KAKAO_JS_KEY` (로컬은 `.env`, `.gitignore`에 이미 있음).
- 찾을 도서관 수 슬라이더 **기본 3**, 범위 1~10. 최대 반경 **20km 고정**. 시작 반경 **약 100m**.
- 토글 초기값: **O=ON, 시계=OFF, X=OFF, zzz=OFF**. 배치: 화면 오른쪽 아래 세로 O / 시계 / X / 구분선 / zzz.
- 자동 축소 종료: **오늘 휴관 아닌 O 개수 ≥ N** 또는 반경 ≥ 20km. 20km에서 끝나면 `"{N}곳 중 {M}곳 찾음"` 안내.
- 휴관일 해석 못 한 도서관은 **개관으로 간주**. 원문 `closed`도 DB에 보관.
- `(libCode, isbn13)` 캐시 유효기간 **3600초**.
- 정보나루 오류/한도 초과 시 사용자 안내 문구: **"잠시 후 다시 시도해 주세요"**.
- 목록 항목: 왼쪽 큰 도서관 사진(개발 단계는 공통 이미지 `web/img/library.svg`) | 도서관 이름 + 옆에 `xx.x km`.
- 내 위치 마커 = 고른 책의 표지 이미지.

**계획상 결정 (스펙과 다른 점):** 법정공휴일은 특일 API 대신 `holidays` 패키지(`holidays.KR`)로 계산한다. data.go.kr 키를 하나 더 받지 않아도 되고 음력 공휴일도 들어 있다. 표지 이미지는 `srchBooks` 응답의 `bookImageURL`을 쓰므로 `srchDtlList`는 쓰지 않는다 (Task 0에서 필드 확인).

## Review Focus

1. **위치 권한 거부/실패** → 지도 대신 "위치 권한이 필요해요" 안내, 다시 검색 화면으로 돌아갈 수 있어야 함. (Task 7 수동 확인 항목)
2. **검색 결과 0건 또는 ISBN 없는 결과** → ISBN13 없는 항목은 빼고, 0건이면 "검색 결과가 없어요". (Task 4 `test_books_skips_missing_isbn`, Task 6 수동 확인)
3. **정보나루 오류/한도 초과** → 서버 503, 프론트는 토스트 "잠시 후 다시 시도해 주세요", 실패한 도서관은 표시하지 않고 다음 축소 단계에서 다시 시도. (Task 4 `test_exist_all_fail_503`, `test_exist_partial_failure`)
4. **좌표 없는(0/빈값) 도서관 데이터** → DB 구축 때 제외. (Task 3 `test_build_skips_missing_coords`)
5. **20km 안에 O가 하나도 없음** → 축소가 20km에서 멈추고 "3곳 중 0곳 찾음". (Task 5 `test_zoom_done_at_max_radius`)

---

## 파일 구조

```
server/
  __init__.py
  naru.py          정보나루 호출 + 응답 변환
  closed.py        휴관일 문구 해석 / 오늘 휴관 판정
  db.py            SQLite 스키마, 범위 조회, 캐시
  build_db.py      전국 도서관 목록 → DB (python -m server.build_db)
  app.py           FastAPI 앱 (API + web/ 정적 서빙)
  tests/
    fixtures/      Task 0에서 저장한 실제 응답 JSON
    test_naru.py  test_closed.py  test_db.py  test_app.py
web/
  index.html  style.css
  logic.js         순수 로직 (거리, 표시 여부, 정렬, 종료 조건)
  logic.test.js    node --test
  app.js           화면 전환, 카카오맵, 마커, 토글, 시트
  img/library.svg  도서관 기본 이미지
requirements.txt
deploy/
  Caddyfile  bookinfo.service
README.md          실행 방법
```

---

### Task 0: 키 발급과 API 실제 응답 확인 (사용자와 함께)

**Files:**
- Create: `server/tests/fixtures/srchBooks.json`, `libSrch.json`, `bookExist_Y.json`, `bookExist_N.json`, `error.json`
- Create: `.env` (커밋 안 됨)
- Modify: `docs/PLAN.md` "미확인 / 위험" 절

- [ ] **Step 1: 사용자에게 키 발급 요청**
  - 정보나루(data4library.kr) 회원가입 → 인증키 신청 (승인까지 시간이 걸릴 수 있음).
  - Kakao Developers 앱 생성 → JavaScript 키, 플랫폼 Web 사이트 도메인에 `http://localhost:8000` 등록.
  - `.env`에 `NARU_KEY=...`, `KAKAO_JS_KEY=...` 작성.

- [ ] **Step 2: 실제 응답 5개 저장** (`curl`로 `format=json` 호출, 키 값은 파일에서 제거)
  - `srchBooks?title=채식주의자&pageSize=5` → `srchBooks.json`
  - `libSrch?pageNo=1&pageSize=3` → `libSrch.json`
  - 그 도서관 중 하나로 `bookExist`를 소장 책/미소장 책 각각 → `bookExist_Y.json`, `bookExist_N.json`
  - 잘못된 authKey로 아무 호출 → `error.json`

- [ ] **Step 3: 확인하고 PLAN.md에 기록**
  - `srchBooks` 응답의 책 목록 경로와 필드명(`bookname`, `authors`, `publisher`, `publication_year`, `isbn13`, `bookImageURL`) — 다르면 Task 1 변환 코드에 반영.
  - `bookExist` 응답 경로(`response.result.hasBook` / `loanAvailable`)와 값 형식(`Y`/`N`).
  - `libSrch` 필드(`libCode`, `libName`, `latitude`, `longitude`, `closed`) 와 전체 개수 `numFound`.
  - 오류 응답 형식(예: `response.error`).
  - 매뉴얼 PDF에서 `loanAvailable` 기준 시점(실시간/전일)과 일일 호출 한도 문구를 찾아 기록. 전일 기준이면 Task 8의 안내 문구를 켠다.
  - 시연용 한도 확보: 정보나루 마이페이지에 OCI 서버 공인 IP 등록(가능한 경우).

- [ ] **Step 4: Commit**

```bash
git add server/tests/fixtures docs/PLAN.md
git commit -m "chore: 정보나루 실제 응답 샘플과 확인 결과 기록"
```

---

### Task 1: 정보나루 클라이언트

**Files:**
- Create: `requirements.txt`, `server/__init__.py`, `server/naru.py`
- Test: `server/tests/test_naru.py`

**Interfaces:**
- Produces:
  - `class NaruError(Exception)`
  - `call(endpoint: str, **params) -> dict` — `NARU_KEY` 환경변수로 authKey, `format=json` 추가, `urllib.request` 사용(timeout 10초). HTTP 오류·JSON 파싱 실패·응답에 오류 키가 있으면 `NaruError`.
  - `search_books(title: str) -> list[dict]` — 각 항목 `{"isbn13","title","author","publisher","year","cover"}`. **isbn13이 비어 있는 항목은 제외.** `pageSize=20`.
  - `book_status(lib_code: str, isbn13: str) -> str` — `"O"`(hasBook=Y & loanAvailable=Y), `"LOAN"`(hasBook=Y), `"X"`(그 외).
  - `all_libraries() -> list[dict]` — `libSrch`를 `pageSize=300`으로 끝까지 페이지 순회, 원본 lib dict 목록 반환.

`requirements.txt`: `fastapi`, `uvicorn`, `holidays`, `pytest`, `httpx`.

- [ ] **Step 1: 실패하는 테스트 작성** — `call`을 monkeypatch해 fixture JSON을 돌려준다.

```python
def test_search_books_maps_fields(monkeypatch):
    monkeypatch.setattr(naru, "call", lambda ep, **p: load("srchBooks.json"))
    books = naru.search_books("채식주의자")
    assert books and set(books[0]) == {"isbn13","title","author","publisher","year","cover"}
    assert all(len(b["isbn13"]) == 13 for b in books)

def test_search_books_skips_missing_isbn(monkeypatch):  # fixture 복사본에서 첫 항목 isbn13을 ""로 바꿔 사용
    ...
    assert all(b["isbn13"] for b in naru.search_books("x"))

def test_book_status_values(monkeypatch):
    # bookExist_Y.json 기반으로 (Y,Y)->"O", (Y,N)->"LOAN", (N,N)->"X" 세 경우를 dict 수정으로 만든다
    assert [status(Y,Y), status(Y,N), status(N,N)] == ["O", "LOAN", "X"]

def test_call_raises_on_error_payload(monkeypatch):
    # urlopen을 error.json 바이트를 돌려주도록 패치
    with pytest.raises(naru.NaruError): naru.call("srchBooks", title="x")

def test_all_libraries_pages_until_short_page(monkeypatch):
    # call이 1페이지 300개, 2페이지 5개를 돌려주도록 패치
    assert len(naru.all_libraries()) == 305
```

- [ ] **Step 2: 실패 확인** — `pip install -r requirements.txt` 후 `python -m pytest server/tests/test_naru.py -v` → FAIL (모듈 없음)
- [ ] **Step 3: `server/naru.py` 구현** (위 Interfaces 그대로, 응답 경로는 Task 0 기록 기준)
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 정보나루 클라이언트"`

---

### Task 2: 휴관일 해석

**Files:**
- Create: `server/closed.py`
- Test: `server/tests/test_closed.py`

**Interfaces:**
- Produces:
  - `parse_closed(text: str) -> dict` — `{"weekdays": [int], "nth": [[n, weekday]], "holidays": bool, "dates": ["MM-DD"]}` (weekday: 월=0 … 일=6). 아무것도 못 읽으면 `{}`.
  - `is_closed(rules: dict, day: datetime.date) -> bool` — 빈 dict는 항상 `False`. `holidays`가 참이면 `day in holidays.KR(years=day.year)`.

해석 규칙: 먼저 "n째(주) 요일" 패턴(`첫째|둘째|셋째|넷째|다섯째`, `·`, `,`, `및` 로 이어진 여러 개 허용)을 읽고 **그 부분을 문자열에서 지운 뒤** 남은 문자열에서 요일(`월요일`, `월`요일 축약 포함)을 매주로 읽는다. `공휴일`이 들어 있으면 `holidays=True`. `N월 N일`은 `dates`. 괄호 안 예외 문구(`(공휴일인 경우 다음날)` 등)는 괄호째 지우고 해석.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
@pytest.mark.parametrize("text,expected", [
  ("매주 월요일", {"weekdays":[0],"nth":[],"holidays":False,"dates":[]}),
  ("매주 월요일, 법정공휴일", {"weekdays":[0],"nth":[],"holidays":True,"dates":[]}),
  ("매월 둘째·넷째 월요일", {"weekdays":[],"nth":[[2,0],[4,0]],"holidays":False,"dates":[]}),
  ("매월 둘째, 넷째 주 금요일 및 공휴일", {"weekdays":[],"nth":[[2,4],[4,4]],"holidays":True,"dates":[]}),
  ("매주 월요일(공휴일인 경우 다음날), 1월 1일", {"weekdays":[0],"nth":[],"holidays":False,"dates":["01-01"]}),
])
def test_parse_closed(text, expected): assert parse_closed(text) == expected

def test_parse_unknown_is_empty(): assert parse_closed("연중무휴 아님 문의") == {}

def test_is_closed_cases():
    mon = date(2026, 11, 16)               # 월요일
    assert is_closed(parse_closed("매주 월요일"), mon)
    assert not is_closed(parse_closed("매주 월요일"), mon + timedelta(1))
    assert is_closed(parse_closed("매월 둘째·넷째 월요일"), date(2026, 11, 9))   # 둘째 월
    assert not is_closed(parse_closed("매월 둘째·넷째 월요일"), date(2026, 11, 16))  # 셋째 월
    assert is_closed(parse_closed("법정공휴일"), date(2026, 1, 1))
    assert not is_closed({}, mon)
```

- [ ] **Step 2: 실패 확인** — `python -m pytest server/tests/test_closed.py -v` → FAIL
- [ ] **Step 3: `server/closed.py` 구현** (정규식 + `holidays.KR`)
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 휴관일 문구 해석"`

---

### Task 3: DB와 도서관 목록 구축

**Files:**
- Create: `server/db.py`, `server/build_db.py`
- Modify: `.gitignore` (`server/*.db` 추가)
- Test: `server/tests/test_db.py`

**Interfaces:**
- Consumes: `naru.all_libraries()`, `closed.parse_closed()`
- Produces:
  - `DB_PATH = Path(__file__).with_name("bookinfo.db")`
  - `connect(path=DB_PATH) -> sqlite3.Connection` — 테이블 없으면 생성, `row_factory=sqlite3.Row`.
    - `libraries(lib_code TEXT PK, name, address, lat REAL, lng REAL, closed_raw TEXT, closed_rules TEXT /*json*/)`
    - `exist_cache(lib_code, isbn13, status TEXT, fetched_at REAL, PK(lib_code, isbn13))`
  - `libraries_in_bounds(conn, sw_lat, sw_lng, ne_lat, ne_lng) -> list[dict]` — `{"libCode","name","lat","lng","closedRules": dict}`
  - `cache_get(conn, lib_code, isbn13, max_age=3600, now=None) -> str | None`
  - `cache_put(conn, lib_code, isbn13, status, now=None) -> None`
  - `build(conn, libs: list[dict]) -> int` (build_db.py) — 좌표가 비었거나 0인 항목 제외, `closed`를 `parse_closed`로 해석해 저장, 저장 개수 반환. `python -m server.build_db`는 `build(connect(), naru.all_libraries())` 후 저장 개수와 **해석 못 한(`{}`) 휴관 문구 상위 20개**를 출력.

- [ ] **Step 1: 실패하는 테스트 작성** (`connect(":memory:")` 사용)

```python
def test_build_skips_missing_coords():
    libs = [lib("1", 37.5, 127.0), lib("2", "", ""), lib("3", 0, 0)]
    assert build(conn, libs) == 1

def test_libraries_in_bounds():
    build(conn, [lib("in", 37.50, 127.00), lib("out", 35.0, 129.0)])
    assert [l["libCode"] for l in libraries_in_bounds(conn, 37.4, 126.9, 37.6, 127.1)] == ["in"]

def test_cache_expires():
    cache_put(conn, "1", "978...", "O", now=1000)
    assert cache_get(conn, "1", "978...", now=1000 + 3599) == "O"
    assert cache_get(conn, "1", "978...", now=1000 + 3601) is None
```

- [ ] **Step 2: 실패 확인** — `python -m pytest server/tests/test_db.py -v` → FAIL
- [ ] **Step 3: `server/db.py`, `server/build_db.py` 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 실제 구축** — `python -m server.build_db` → 저장 개수(수백~천여 개)와 미해석 문구 출력. 미해석 문구 중 흔한 패턴이 있으면 Task 2에 테스트 케이스를 추가해 해석기를 보강.
- [ ] **Step 6: Commit** — `git commit -m "feat: 도서관 DB 구축"` (db 파일은 커밋하지 않음)

---

### Task 4: API 서버

**Files:**
- Create: `server/app.py`
- Test: `server/tests/test_app.py`

**Interfaces:**
- Consumes: Task 1~3 전부
- Produces (HTTP, 프론트가 사용):
  - `GET /api/config` → `{"kakaoKey": str}`
  - `GET /api/books?q=<str>` → `[{"isbn13","title","author","publisher","year","cover"}]`; `NaruError` → 503 `{"detail":"잠시 후 다시 시도해 주세요"}`
  - `GET /api/libraries?swLat&swLng&neLat&neLng` → `[{"libCode","name","lat","lng","homepage","closedToday": bool}]` (`closedToday = is_closed(rules, date.today())`)
  - `POST /api/exist` body `{"isbn13": str, "libCodes": [str]}` → `{"<libCode>": "O"|"LOAN"|"X"}`. 캐시 히트는 그대로, 미스는 `ThreadPoolExecutor(max_workers=8)`로 `naru.book_status` 병렬 호출 후 캐시 저장(DB 쓰기는 메인 스레드). 실패한 도서관은 결과에서 **빠짐**. 요청한 미스가 1개 이상인데 전부 실패하면 503. `libCodes`는 최대 200개(초과 422).
  - `/` → `web/` 정적 파일 (`StaticFiles(directory="web", html=True)`), API 라우트 뒤에 마운트.
  - `.env`는 앱 시작 시 간단히 읽어 `os.environ`에 없으면 채운다(의존성 추가 없이 몇 줄).

- [ ] **Step 1: 실패하는 테스트 작성** — `TestClient`, `naru.*` monkeypatch, DB는 임시 파일.

```python
def test_books_skips_missing_isbn(client, monkeypatch): ...   # naru.search_books 결과 그대로 반환되는지 + 200
def test_books_naru_error_503(client, monkeypatch):
    monkeypatch.setattr(naru, "search_books", raise_(naru.NaruError()))
    r = client.get("/api/books", params={"q": "x"})
    assert r.status_code == 503 and r.json()["detail"] == "잠시 후 다시 시도해 주세요"
def test_libraries_closed_today(client): ...   # 오늘 요일로 휴관인 도서관 closedToday True
def test_exist_uses_cache(client, monkeypatch):
    calls = []; monkeypatch.setattr(naru, "book_status", lambda l, i: calls.append(l) or "O")
    body = {"isbn13": "9780000000001", "libCodes": ["1", "2"]}
    assert client.post("/api/exist", json=body).json() == {"1": "O", "2": "O"}
    client.post("/api/exist", json=body)
    assert len(calls) == 2
def test_exist_partial_failure(client, monkeypatch):   # "2"만 NaruError → {"1": "O"}, 200
def test_exist_all_fail_503(client, monkeypatch):      # 전부 NaruError → 503
```

- [ ] **Step 2: 실패 확인** — `python -m pytest server/tests/test_app.py -v` → FAIL
- [ ] **Step 3: `server/app.py` 구현**
- [ ] **Step 4: 통과 확인** — `python -m pytest server -v` → 전체 PASS
- [ ] **Step 5: 실제 연동 확인** — `uvicorn server.app:app --port 8000` 후 `curl "localhost:8000/api/books?q=채식주의자"` → 책 목록 JSON
- [ ] **Step 6: Commit** — `git commit -m "feat: API 서버"`

---

### Task 5: 프론트 순수 로직

**Files:**
- Create: `web/logic.js`, `web/logic.test.js`

**Interfaces:**
- Produces (ES module exports):
  - `MAX_RADIUS_KM = 20`, `DEFAULT_N = 3`
  - `distanceKm(a: {lat,lng}, b: {lat,lng}) -> number` (하버사인)
  - `isVisible(lib: {status, closedToday}, toggles: {O, LOAN, X, ZZZ}) -> boolean` — `toggles[lib.status] && (!lib.closedToday || toggles.ZZZ)`
  - `listItems(libs, toggles, me) -> [{...lib, km}]` — 보이는 것만, 거리 오름차순
  - `openOCount(libs) -> number` — `status==="O" && !closedToday`
  - `zoomDone(libs, n, radiusKm) -> boolean` — `openOCount(libs) >= n || radiusKm >= MAX_RADIUS_KM`
  - `formatKm(km) -> string` — 소수 첫째 자리 + `" km"` (예: `"1.2 km"`)

- [ ] **Step 1: 실패하는 테스트 작성** (`node:test`, `node:assert/strict`)

```js
test('isVisible respects status and zzz toggles', () => {
  const t = { O: true, LOAN: false, X: false, ZZZ: false };
  assert.equal(isVisible({ status: 'O', closedToday: false }, t), true);
  assert.equal(isVisible({ status: 'O', closedToday: true }, t), false);
  assert.equal(isVisible({ status: 'O', closedToday: true }, { ...t, ZZZ: true }), true);
  assert.equal(isVisible({ status: 'X', closedToday: false }, t), false);
});
test('zoom stops at N open O, closed O not counted', () => {
  const libs = [{ status: 'O', closedToday: false }, { status: 'O', closedToday: true }, { status: 'O', closedToday: false }];
  assert.equal(zoomDone(libs, 3, 5), false);
  assert.equal(zoomDone(libs, 2, 5), true);
});
test('zoom_done_at_max_radius', () => assert.equal(zoomDone([], 3, 20), true));
test('listItems sorted by distance and filtered', ...);   // 가까운 순, 꺼진 종류 제외
test('distanceKm Seoul City Hall to Gangnam ~ 9km', ...); // 8.5 < d < 10
test('formatKm', () => assert.equal(formatKm(1.234), '1.2 km'));
```

- [ ] **Step 2: 실패 확인** — `node --test web/` → FAIL
- [ ] **Step 3: `web/logic.js` 구현**
- [ ] **Step 4: 통과 확인** — `node --test web/` → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 프론트 표시 로직"`

---

### Task 6: 검색 화면과 책 선택

**Files:**
- Create: `web/index.html`, `web/style.css`, `web/app.js`, `web/img/library.svg`

**Interfaces:**
- Consumes: `GET /api/config`, `GET /api/books`, `DEFAULT_N`
- Produces (app.js 내부, Task 7·8이 사용): 전역 상태 `state = { book: {isbn13, title, cover}, n: number, libs: Map<libCode, lib>, toggles: {O:true, LOAN:false, X:false, ZZZ:false}, me: {lat,lng} }`, 화면 전환 `show(screenId)` (`"search" | "results" | "map"`), `toast(msg)`.

화면: `#search`(제목 입력, 슬라이더 `<input type=range min=1 max=10 value=3>` + 현재 값 라벨 "찾을 도서관 수: 3", 검색 버튼) → `#results`(표지·제목·저자·출판사·출판연도 목록, 항목 클릭 시 `state.book` 설정 후 Task 7의 `startMap()` 호출, 뒤로가기 버튼). 0건이면 "검색 결과가 없어요", 503이면 `toast("잠시 후 다시 시도해 주세요")`. 카카오 SDK는 `/api/config`로 키를 받아 `//dapi.kakao.com/v2/maps/sdk.js?appkey=...&autoload=false`를 동적으로 로드.

- [ ] **Step 1: 화면 구현**
- [ ] **Step 2: 수동 확인** — `uvicorn server.app:app --port 8000`, 브라우저 `http://localhost:8000`
  - "채식주의자" 검색 → 여러 판본 목록이 표지와 함께 보임
  - 존재하지 않는 제목 → "검색 결과가 없어요"
  - 휴대폰 폭(375px)에서 가로 스크롤 없음
- [ ] **Step 3: Commit** — `git commit -m "feat: 검색 화면과 판본 선택"`

---

### Task 7: 지도, 자동 축소, 상태마커, 토글

**Files:**
- Modify: `web/app.js`, `web/style.css`, `web/index.html`

**Interfaces:**
- Consumes: `state`, `show`, `toast` (Task 6), `GET /api/libraries`, `POST /api/exist`, `isVisible`, `zoomDone`, `openOCount`, `distanceKm`, `MAX_RADIUS_KM` (Task 5)
- Produces: `startMap()`, `renderMarker(lib)`, `applyToggles()`, 마커 클릭 시 Task 8의 `openSheet(libCode)` 호출.

동작:
- `startMap()`: `navigator.geolocation.getCurrentPosition` → 실패 시 "위치 권한이 필요해요" 안내 + 검색으로 돌아가기 버튼. 성공 시 `state.libs` 비우고 `#map` 전체 화면, 카카오맵 level **3**에서 시작, 내 위치에 `CustomOverlay`로 책 표지(원형 클리핑, 약 56px).
- 자동 축소 루프: 각 단계마다 `map.getBounds()` → `/api/libraries` → 처음 보는 도서관만 `/api/exist`(한 번에 최대 200개) → 결과마다 `renderMarker`. 그 뒤 `radiusKm = min(내 위치→경계 동/북쪽 거리)` 계산, `zoomDone(...)`이면 정지, 아니면 `map.setLevel(level+1, {animate: {duration: 600}})` 후 **900ms** 대기하고 반복. 20km에서 끝났고 O가 N보다 적으면 `toast("{N}곳 중 {M}곳 찾음")`.
- 축소 종료 후 `idle` 이벤트마다 같은 조회(새 도서관만).
- `/api/exist`가 503이면 토스트, 해당 도서관은 "처음 보는" 상태로 남겨 다음 단계에서 재시도.
- `renderMarker(lib)`: 한 `CustomOverlay` 안에 상태 아이콘 div(`.marker.marker-O` 초록 동그라미 / `.marker-LOAN` 시계 / `.marker-X` 빨간 X) + 휴관이면 같은 div 안에 `.zzz`(z 세 개가 떠오르는 반복 애니메이션). 생성 시 `.enter`(팝 등장 300ms). `isVisible`이 거짓이면 **1000ms 뒤** `.leave`(아래로 떨어지며 사라짐 500ms) → `animationend`에 `setMap(null)`. zzz는 같은 div라 함께 생기고 사라진다.
- 토글 패널: 오른쪽 아래 세로 버튼 O / 시계 / X / `<hr>` / zzz, 초기 `state.toggles` 값 반영, 각 버튼 `aria-pressed`. `applyToggles()`: 보이게 된 마커는 `setMap(map)` + `.enter`, 숨겨진 마커는 `.leave`. 목록도 다시 그림(Task 8 `renderList()`).
- 새 검색 시 기존 오버레이 전부 제거 후 level 3부터 다시.

- [ ] **Step 1: 구현**
- [ ] **Step 2: 수동 확인** (`http://localhost:8000`, PC 브라우저 위치 허용)
  - 책 선택 → 전체 화면 지도, 내 위치에 표지
  - 지도가 단계적으로 축소되며 도서관마다 마커가 동시에 생김, 시계/X/휴관은 잠깐 보였다가 떨어지며 사라짐, O만 남음
  - O 3개(휴관 제외)에서 축소 멈춤. 슬라이더 1로 하면 더 빨리 멈춤
  - 시계·X·zzz 토글 켜면 해당 마커 다시 생김, 끄면 사라짐. zzz OFF면 휴관 도서관은 O라도 안 보임
  - 위치 권한 차단 시 안내 문구 + 돌아가기
  - 축소 끝난 뒤 지도를 끌면 새 도서관도 표시
- [ ] **Step 3: Commit** — `git commit -m "feat: 지도 자동 축소와 상태마커"`

---

### Task 8: 거리순 목록 시트

**Files:**
- Modify: `web/app.js`, `web/style.css`, `web/index.html`

**Interfaces:**
- Consumes: `state`, `listItems`, `formatKm` (Task 5)
- Produces: `renderList()`, `openSheet(libCode?)`

동작:
- 화면 아래 `#sheet`: 접힌 상태에서 손잡이만 보임. 손잡이를 위로 끌거나(포인터 이동 40px 이상) 누르면 `.open`으로 아래에서 미끄러져 올라옴(`transform` transition 300ms), 아래로 끌면 닫힘.
- `renderList()`: `listItems(...)` 순서대로 `<li data-lib>` — 왼쪽 큰 사진(`img/library.svg`, 약 72px 정사각), 오른쪽 `이름` + 옆에 `formatKm(km)`. 마커가 생기거나 토글이 바뀔 때마다 호출.
- `openSheet(libCode)`: 시트 열기 → 전환 끝난 뒤 그 항목 `scrollIntoView({behavior: "smooth", block: "center"})` → `.flash`(배경 강조 한 번, 800ms) 추가, `animationend`에 제거.
- Task 0에서 `loanAvailable`이 전일 기준으로 확인되면 목록 맨 위에 "대출 정보는 전일 기준이에요" 한 줄.

- [ ] **Step 1: 구현**
- [ ] **Step 2: 수동 확인**
  - 시트를 끌어올리면 거리순 목록, 각 항목에 사진·이름·`x.x km`
  - 시계/X 토글 켜면 목록에도 추가, 끄면 빠짐
  - O 마커를 누르면 시트가 올라오고 그 도서관까지 스크롤 후 한 번 강조
- [ ] **Step 3: Commit** — `git commit -m "feat: 거리순 목록 시트"`

---

### Task 9: OCI 배포

**Files:**
- Create: `deploy/Caddyfile`, `deploy/bookinfo.service`, `README.md`

**Interfaces:**
- Consumes: 완성된 앱 전체

`deploy/Caddyfile`: `{$SITE} { reverse_proxy 127.0.0.1:8000 }` (`SITE=<IP를 -로 이은 값>.sslip.io`). `deploy/bookinfo.service`: `/opt/bookinfo`에서 `.venv/bin/uvicorn server.app:app --host 127.0.0.1 --port 8000`, `EnvironmentFile=/opt/bookinfo/.env`, `Restart=on-failure`. README: 로컬 실행·테스트·배포 명령 정리.

- [ ] **Step 1: 사용자 확인 받기** — 서버에 패키지 설치(Caddy, python3-venv)와 방화벽 변경을 해도 되는지 묻는다. 마인크래프트(25565)는 건드리지 않는다.
- [ ] **Step 2: 업로드와 설치**
  - `ssh oci "curl -s ifconfig.me"`로 공인 IP 확인
  - 저장소를 `/opt/bookinfo`로 복사(`scp`/`tar`, `.env`·DB 포함, `.git` 제외)
  - `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`, 서버에서 `python -m server.build_db` 다시 실행(또는 DB 복사)
  - Caddy 공식 apt 저장소로 설치(arm64 지원), Caddyfile 배치, systemd 서비스 등록·시작
  - `iptables`에 80/443 허용 + 저장(`netfilter-persistent`). **OCI 콘솔 Security List에 80/443 인그레스 추가는 사용자가 직접**.
- [ ] **Step 3: 카카오 도메인 등록** — 사용자가 Kakao Developers에 `https://<SITE>` 추가
- [ ] **Step 4: 확인**
  - `curl -I https://<SITE>` → 200, 유효한 인증서
  - 휴대폰 브라우저에서 위치 권한 → 전체 흐름 동작
  - `ss -tlnp`에 25565 여전히 있음
- [ ] **Step 5: Commit** — `git commit -m "chore: OCI 배포 설정"`
