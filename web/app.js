import { DEFAULT_N, distanceKm, isVisible, listItems, openOCount, zoomDone, formatKm, safeUrl } from './logic.js';
import * as api from './api.js';

// 카카오맵 level: 3 ≈ 반경 100m(휴대폰 화면 기준, 실제 화면 보고 조정), 12면 20km를 충분히 넘음
const START_LEVEL = 3;
const MAX_LEVEL = 12;
const STEP_MS = 900;     // 한 단계 축소 후 대기
const LEAVE_AFTER_MS = 1000; // 토글 OFF 종류가 보였다가 사라지기까지

const ICONS = {
  O: '<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="11.5" fill="#fff" fill-opacity=".85" stroke="currentColor" stroke-width="4"/></svg>',
  LOAN: '<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="12" fill="#fff" fill-opacity=".85" stroke="currentColor" stroke-width="3"/><path d="M16 9v7.5l5 3" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>',
  X: '<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M8 8l16 16M24 8L8 24" stroke="currentColor" stroke-width="4.5" stroke-linecap="round"/></svg>',
};
const LABEL = { O: '대출 가능', LOAN: '대출 중', X: '소장 안 함' };

const state = {
  book: null,
  n: DEFAULT_N,
  libs: new Map(),
  toggles: { O: true, LOAN: false, X: false, ZZZ: false },
  me: null,
  expanded: null, // 목록에서 펼친 도서관 libCode
};
const popular = new Map(); // libCode → 인기 도서 배열 | 'loading' | 'error'

const $ = (s) => document.querySelector(s);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

document.querySelectorAll('#toggles .stamp-icon').forEach((s) => { s.innerHTML = ICONS[s.classList[1]]; });

function show(id) {
  document.querySelectorAll('.screen').forEach((el) => { el.hidden = el.id !== id; });
}

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.remove('show'), 2600);
}

// ---------- 검색 / 판본 선택 ----------
$('#n').addEventListener('input', (e) => { $('#nOut').value = e.target.value; });

$('#searchForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const q = $('#q').value.trim();
  if (!q) return;
  state.n = Number($('#n').value);
  let books;
  try {
    books = await api.searchBooks(q);
  } catch {
    toast(api.RETRY_MSG);
    return;
  }
  renderBooks(q, books);
  show('results');
});

function renderBooks(q, books) {
  const ul = $('#bookList');
  ul.replaceChildren();
  $('#resultsEmpty').hidden = books.length > 0;
  $('#resultsEmpty').textContent = `‘${q}’로 찾은 책이 없어요. 제목을 줄여서 다시 검색해 보세요.`;
  $('#resultsTitle').textContent = books.length ? '빌릴 책을 골라 주세요' : '검색 결과';
  for (const b of books) {
    const btn = document.createElement('button');
    btn.type = 'button';
    const img = document.createElement('img');
    img.src = b.cover || 'img/library.svg';
    img.alt = '';
    const text = document.createElement('span');
    const title = document.createElement('span');
    title.className = 'title';
    title.textContent = b.title;
    const meta = document.createElement('span');
    meta.className = 'meta';
    meta.textContent = [b.author, b.publisher, b.year].filter(Boolean).join(', ');
    text.append(title, meta);
    btn.append(img, text);
    btn.addEventListener('click', () => { state.book = b; startMap(); });
    const li = document.createElement('li');
    li.append(btn);
    ul.append(li);
  }
}

document.querySelectorAll('[data-go]').forEach((b) =>
  b.addEventListener('click', () => { stopMap(); show(b.dataset.go); }));
$('#mapBack').addEventListener('click', () => { stopMap(); show('results'); });

// ---------- 지도 ----------
let kakaoReady = null;
let map = null;
let meOverlay = null;
let runId = 0;
let idleHandler = null;

function loadKakao() {
  kakaoReady ??= fetch('/api/config')
    .then((r) => r.json())
    .catch(() => ({ kakaoKey: '' }))
    .then(({ kakaoKey }) => new Promise((resolve, reject) => {
      if (!kakaoKey) return reject(new Error('카카오맵 키가 없어요. 서버 환경변수 KAKAO_JS_KEY를 확인해 주세요.'));
      const s = document.createElement('script');
      s.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(kakaoKey)}&autoload=false`;
      s.onload = () => window.kakao.maps.load(resolve);
      s.onerror = () => reject(new Error('카카오맵을 불러오지 못했어요. 키와 등록 도메인을 확인해 주세요.'));
      document.head.append(s);
    }));
  kakaoReady.catch(() => { kakaoReady = null; });
  return kakaoReady;
}

function getPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error('no geolocation'));
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude }),
      reject,
      { enableHighAccuracy: true, timeout: 10000 },
    );
  });
}

function stopMap() {
  runId++;
  if (map && idleHandler) window.kakao.maps.event.removeListener(map, 'idle', idleHandler);
  idleHandler = null;
  for (const lib of state.libs.values()) lib.overlay?.setMap(null);
  state.libs.clear();
  setSheet(false);
  renderList();
}

async function startMap() {
  stopMap();
  const id = runId;
  show('map');
  $('#locError').hidden = true;
  $('#chipCover').src = state.book.cover || 'img/library.svg';
  $('#chipTitle').textContent = state.book.title;
  $('#sheetSummary').textContent = '도서관을 찾는 중';

  try {
    await loadKakao();
    state.me = await getPosition();
  } catch (e) {
    if (id !== runId) return; // 이전 검색의 늦은 실패는 무시
    $('#errMsg').textContent = e instanceof Error && e.message.startsWith('카카오')
      ? e.message
      : '내 위치를 알아야 가까운 도서관을 찾을 수 있어요. 브라우저에서 위치 권한을 허용한 뒤 다시 시도해 주세요.';
    $('#locError').hidden = false;
    return;
  }
  if (id !== runId) return;

  const { maps } = window.kakao;
  const here = new maps.LatLng(state.me.lat, state.me.lng);
  if (!map) map = new maps.Map($('#mapEl'), { center: here, level: START_LEVEL });
  map.relayout();
  map.setLevel(START_LEVEL);
  map.setCenter(here);

  const me = document.createElement('div');
  me.className = 'me';
  me.innerHTML = '<img alt="내 위치">';
  me.firstChild.src = state.book.cover || 'img/library.svg';
  meOverlay?.setMap(null);
  meOverlay = new maps.CustomOverlay({ position: here, content: me, yAnchor: 1, zIndex: 10 });
  meOverlay.setMap(map);

  await autoZoom(id);
}

function viewRadiusKm() {
  const b = map.getBounds();
  const sw = b.getSouthWest();
  const ne = b.getNorthEast();
  const me = state.me;
  return Math.min(
    distanceKm(me, { lat: ne.getLat(), lng: me.lng }),
    distanceKm(me, { lat: sw.getLat(), lng: me.lng }),
    distanceKm(me, { lat: me.lat, lng: ne.getLng() }),
    distanceKm(me, { lat: me.lat, lng: sw.getLng() }),
  );
}

async function autoZoom(id) {
  let level = START_LEVEL;
  for (;;) {
    await scan(id);
    if (id !== runId) return;
    if (zoomDone([...state.libs.values()], state.n, viewRadiusKm()) || level >= MAX_LEVEL) break;
    level += 1;
    map.setLevel(level, { anchor: new window.kakao.maps.LatLng(state.me.lat, state.me.lng), animate: { duration: 600 } });
    await sleep(STEP_MS);
    if (id !== runId) return;
  }
  const m = openOCount([...state.libs.values()]);
  if (m < state.n) toast(`${state.n}곳 중 ${m}곳 찾음`);
  // 자동 축소가 끝나면 사용자가 움직인 화면도 같은 방식으로 조회
  idleHandler = () => scan(id);
  window.kakao.maps.event.addListener(map, 'idle', idleHandler);
}

const pending = new Set();
let scanning = null;

async function scan(id) {
  if (scanning) { await scanning; if (id !== runId) return; }
  scanning = doScan(id).finally(() => { scanning = null; });
  return scanning;
}

async function doScan(id) {
  const b = map.getBounds();
  const sw = b.getSouthWest();
  const ne = b.getNorthEast();
  let libs;
  try {
    libs = await api.librariesInBounds({ swLat: sw.getLat(), swLng: sw.getLng(), neLat: ne.getLat(), neLng: ne.getLng() });
  } catch {
    toast(api.RETRY_MSG);
    return;
  }
  const fresh = libs.filter((l) => !state.libs.has(l.libCode) && !pending.has(l.libCode));
  for (let i = 0; i < fresh.length; i += 200) {
    const chunk = fresh.slice(i, i + 200);
    chunk.forEach((l) => pending.add(l.libCode));
    let statuses = {};
    try {
      statuses = await api.bookStatus(state.book.isbn13, chunk.map((l) => l.libCode));
    } catch {
      toast(api.RETRY_MSG); // 실패한 도서관은 다음 조회 때 다시 시도
    }
    chunk.forEach((l) => pending.delete(l.libCode));
    if (id !== runId) return;
    for (const l of chunk) {
      if (!statuses[l.libCode]) continue;
      const lib = { ...l, status: statuses[l.libCode] };
      state.libs.set(lib.libCode, lib);
      renderMarker(lib);
    }
  }
  renderList();
}

// ---------- 상태마커 ----------
function renderMarker(lib) {
  const el = document.createElement('button');
  el.type = 'button';
  el.className = `stamp ${lib.status}`;
  el.setAttribute('aria-label', `${lib.name}, ${LABEL[lib.status]}${lib.closedToday ? ', 오늘 휴관' : ''}`);
  el.innerHTML = ICONS[lib.status] + (lib.closedToday ? '<span class="zzz" aria-hidden="true"><i>z</i><i>z</i><i>z</i></span>' : '');
  el.addEventListener('click', () => openSheet(lib.libCode));
  el.addEventListener('animationend', (e) => {
    if (e.target === el && e.animationName === 'stamp-leave') {
      lib.overlay.setMap(null);
      lib.shown = false;
    }
  });
  lib.el = el;
  lib.overlay = new window.kakao.maps.CustomOverlay({
    position: new window.kakao.maps.LatLng(lib.lat, lib.lng), content: el, clickable: true,
  });
  appear(lib);
  if (!isVisible(lib, state.toggles)) lib.leaveTimer = setTimeout(() => disappear(lib), LEAVE_AFTER_MS);
}

function appear(lib) {
  clearTimeout(lib.leaveTimer);
  lib.overlay.setMap(map);
  lib.el.classList.remove('leave', 'enter');
  void lib.el.offsetWidth; // 애니메이션 재시작
  lib.el.classList.add('enter');
  lib.shown = true;
}

function disappear(lib) {
  clearTimeout(lib.leaveTimer);
  if (!lib.shown || lib.el.classList.contains('leave')) return;
  lib.el.classList.remove('enter');
  lib.el.classList.add('leave');
}

// ---------- 토글 ----------
document.querySelectorAll('#toggles button').forEach((btn) => {
  btn.addEventListener('click', () => {
    const k = btn.dataset.k;
    state.toggles[k] = !state.toggles[k];
    btn.setAttribute('aria-pressed', String(state.toggles[k]));
    applyToggles();
  });
});

function applyToggles() {
  for (const lib of state.libs.values()) {
    const want = isVisible(lib, state.toggles);
    if (want) {
      clearTimeout(lib.leaveTimer); // 곧 사라질 예정이던 마커도 유지
      if (!lib.shown || lib.el.classList.contains('leave')) appear(lib);
    } else disappear(lib);
  }
  renderList();
}

// ---------- 거리순 목록 시트 ----------
const sheet = $('#sheet');
const handle = $('#sheetHandle');

function setSheet(open) {
  sheet.classList.toggle('open', open);
  handle.setAttribute('aria-expanded', String(open));
  $('#libList').inert = !open;
}
setSheet(false);

// 끌기는 pointerup에서, 탭·Enter·Space는 click에서. 끌고 난 직후의 click은 무시.
let dragY = null;
let dragged = false;
handle.addEventListener('pointerdown', (e) => { dragY = e.clientY; dragged = false; handle.setPointerCapture(e.pointerId); });
handle.addEventListener('pointerup', (e) => {
  if (dragY === null) return;
  const dy = e.clientY - dragY;
  dragY = null;
  if (Math.abs(dy) > 40) { dragged = true; setSheet(dy < 0); }
});
handle.addEventListener('pointercancel', () => { dragY = null; });
handle.addEventListener('click', () => {
  if (dragged) { dragged = false; return; }
  setSheet(!sheet.classList.contains('open'));
});

function renderList() {
  const ol = $('#libList');
  ol.replaceChildren();
  if (!state.me) return;
  const tpl = $('#libItem');
  for (const item of listItems([...state.libs.values()], state.toggles, state.me)) {
    const li = tpl.content.firstElementChild.cloneNode(true);
    li.dataset.lib = item.libCode;
    li.querySelector('.name').textContent = item.name;
    li.querySelector('.km').textContent = formatKm(item.km);
    li.querySelector('.row').addEventListener('click', () => toggleDetail(li, item));
    if (item.libCode === state.expanded) showDetail(li, item);
    li.addEventListener('animationend', () => li.classList.remove('flash'));
    ol.append(li);
  }
  $('#sheetSummary').textContent = `대출 가능 ${openOCount([...state.libs.values()])}곳, 목록 ${ol.children.length}곳`;
}

function toggleDetail(li, item) {
  const prev = $('#libList li.expanded');
  if (prev) {
    prev.classList.remove('expanded');
    prev.querySelector('.row').setAttribute('aria-expanded', 'false');
    prev.querySelector('.detail').hidden = true;
  }
  state.expanded = prev === li ? null : item.libCode;
  if (state.expanded) showDetail(li, item);
}

function showDetail(li, item) {
  li.classList.add('expanded');
  li.querySelector('.row').setAttribute('aria-expanded', 'true');
  const d = li.querySelector('.detail');
  d.hidden = false;
  const rows = [['주소', item.address], ['전화', item.tel], ['운영시간', item.operatingTime], ['휴관일', item.closedText],
    ['보유 도서', item.bookCount != null ? `${item.bookCount.toLocaleString()}권` : '']];
  d.querySelector('.info').replaceChildren(...rows.filter(([, v]) => v && v.trim() !== '-').flatMap(([k, v]) => {
    const dt = document.createElement('dt');
    const dd = document.createElement('dd');
    dt.textContent = k;
    if (k === '전화') dd.append(Object.assign(document.createElement('a'), { href: `tel:${v.replace(/[^\d+]/g, '')}`, textContent: v }));
    else dd.textContent = v;
    return [dt, dd];
  }));
  const url = safeUrl(item.homepage);
  const home = d.querySelector('.home');
  home.hidden = !url;
  if (url) home.href = url;
  renderPopular(li, item.libCode);
  if (!popular.has(item.libCode)) loadPopular(item.libCode);
}

async function loadPopular(code) {
  popular.set(code, 'loading');
  try {
    popular.set(code, await api.popularBooks(code));
  } catch {
    popular.set(code, 'error');
  }
  const li = $('#libList').querySelector(`[data-lib="${CSS.escape(code)}"]`);
  if (li && state.expanded === code) renderPopular(li, code); // 그 사이 다른 줄을 펼쳤으면 그리지 않음
  if (popular.get(code) === 'error') popular.delete(code); // 다음에 펼치면 다시 시도
}

function renderPopular(li, code) {
  const ol = li.querySelector('.pop');
  const v = popular.get(code);
  const msg = { loading: '불러오는 중…', error: '인기 도서를 불러오지 못했어요' }[v ?? 'loading']
    ?? (v.length ? null : '인기 도서 기록이 없어요');
  if (msg) {
    ol.replaceChildren(Object.assign(document.createElement('li'), { className: 'msg', textContent: msg }));
    return;
  }
  ol.replaceChildren(...v.map((b) => {
    const el = document.createElement('li');
    const img = Object.assign(document.createElement('img'), { src: b.cover || 'img/library.svg', alt: '', loading: 'lazy' });
    const t = Object.assign(document.createElement('span'), { className: 't', textContent: `${b.rank}. ${b.title}` });
    const a = Object.assign(document.createElement('span'), { className: 'a', textContent: b.author });
    el.append(img, t, a);
    return el;
  }));
}

function openSheet(libCode) {
  const wasOpen = sheet.classList.contains('open');
  setSheet(true);
  setTimeout(() => {
    const li = $('#libList').querySelector(`[data-lib="${CSS.escape(libCode)}"]`);
    if (!li) return;
    li.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => {
      li.classList.remove('flash');
      void li.offsetWidth;
      li.classList.add('flash');
    }, 350);
  }, wasOpen ? 0 : 320);
}
