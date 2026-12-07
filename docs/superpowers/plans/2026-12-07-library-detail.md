# 도서관 상세정보 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 목록 줄을 누르면 그 아래로 도서관 정보와 인기 도서가 펼쳐진다.

**Architecture:** 고정 정보(주소·전화·운영시간·보유 도서 수·휴관일 문구)는 DB에 넣고 `/api/libraries`로 함께 보낸다. 인기 도서는 새 `/api/popular`가 `loanItemSrchByLib`를 불러 1시간 메모리 캐시한다. 프론트는 목록 `<li>` 안에 상세 영역을 펼친다.

**Tech Stack:** FastAPI, SQLite, vanilla JS 모듈, pytest, node --test

**Spec:** `docs/superpowers/specs/2026-12-07-library-detail-design.md`

## Global Constraints
- 정보나루 API만 쓴다. 우편번호·사진·주차는 넣지 않는다.
- 인기 도서: `loanItemSrchByLib`, `libCode`, `pageSize=10`. 캐시 3600초.
- 문구: "인기 도서를 불러오지 못했어요", "인기 도서 기록이 없어요", 버튼 "홈페이지 열기".
- 한 번에 한 줄만 펼친다. 같은 줄을 다시 누르면 접는다. 마커 클릭은 펼치지 않는다.

## Review Focus
- 값이 빈 항목(전화 없음, BookCount 없음, 운영시간 "-"): 그 줄은 숨긴다 → Task 3에서 확인.
- 홈페이지 주소가 없거나 http(s)가 아님: 버튼을 숨긴다 (`safeUrl`) → Task 3.
- 펼친 뒤 토글/스캔으로 목록이 다시 그려짐: 펼친 도서관이 목록에 남아 있으면 계속 펼쳐져 있어야 한다 → Task 3.
- 인기 도서 응답 전에 다른 줄을 펼침: 늦게 온 응답이 다른 줄에 그려지면 안 된다 → Task 3.
- 정보나루 실패: `/api/popular` 503, 캐시에 넣지 않는다 → Task 2 테스트.

---

### Task 1: DB와 /api/libraries에 상세 필드 추가

**Files:** Modify `server/db.py`, `server/build_db.py`, `server/app.py`; Test `server/tests/test_db.py`, `server/tests/test_app.py`

**Produces:** `/api/libraries` 항목에 `address, tel, operatingTime, bookCount(int|null), closedText` 추가.

- [ ] 테스트: `test_libraries_in_bounds`에 `found[0]["tel"]`, `["operatingTime"]`, `["bookCount"] == 59787`, `["address"]` 확인 (fixture lib()에 tel/operatingTime/BookCount 추가). BookCount가 ""이면 `bookCount is None`.
- [ ] 테스트: `test_libraries_closed_today`에서 응답에 `closedText`, `bookCount` 키가 있는지 확인.
- [ ] 실패 확인 → 구현: 테이블에 `tel, operating_time, book_count INTEGER` 컬럼 추가(INSERT 컬럼명 명시), build가 채움, `libraries_in_bounds`가 반환, app이 전달.
- [ ] `pytest server -q` 통과 → 커밋.

### Task 2: /api/popular

**Files:** Modify `server/naru.py`, `server/app.py`; Test `server/tests/test_naru.py`, `server/tests/test_app.py`

**Produces:** `naru.popular_books(lib_code: str) -> list[dict]` 각 항목 `{rank:int, title, author, cover, loanCount:int}`; `GET /api/popular?libCode=` → 그 리스트.

- [ ] 테스트: `popular_books`가 `call("loanItemSrchByLib", libCode=.., pageSize=10)`을 부르고 docs를 매핑. 빈 docs → `[]`.
- [ ] 테스트: `/api/popular` 두 번 불러도 naru 1회(캐시). NaruError → 503, 다음 호출은 다시 naru를 부른다. `libCode` 없으면 422.
- [ ] 구현 → `pytest server -q` 통과 → 커밋.

### Task 3: 목록 펼치기 UI

**Files:** Modify `web/index.html`(템플릿), `web/app.js`(renderList, 펼침 상태), `web/api.js`(`popularBooks(libCode)`), `web/style.css`

- [ ] `.row`를 `<button>`으로 바꾸고 `aria-expanded`. 그 아래 `.detail` 영역: 주소, 전화(`tel:` 링크), 운영시간, 휴관일, 보유 도서 수(`toLocaleString()`권), 인기 도서 가로 줄, "홈페이지 열기" 버튼.
- [ ] `state.expanded = libCode`. renderList가 다시 그릴 때 유지. 인기 도서는 libCode별 프론트 캐시, 응답 도착 시 현재 펼친 줄이 그 libCode일 때만 그린다.
- [ ] 브라우저에서 확인: 펼침/접힘, 다른 줄 펼치면 이전 줄 접힘, 토글 후 유지, 빈 값 숨김, 모바일 폭.
- [ ] 커밋.

### Task 4: DB 재구축과 배포
- [ ] `server/libraries.db` 삭제 후 `python -m server.build_db` (정보나루 1회). 필드가 채워졌는지 SQL로 확인.
- [ ] 테스트 전부 통과 확인, 커밋, push, `vercel deploy --prod`, 배포 주소에서 확인.
