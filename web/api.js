// 서버(Task 4) HTTP 계약과 같은 모양의 함수.
// shortcut: MOCK=true면 가짜 데이터, 정보나루 키 승인 후 서버가 생기면 false로 바꾼다.
export const MOCK = true;
export const RETRY_MSG = '잠시 후 다시 시도해 주세요';

async function getJson(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(RETRY_MSG);
  return r.json();
}

export function searchBooks(q) {
  if (MOCK) return mockDelay(mockBooks(q));
  return getJson(`/api/books?q=${encodeURIComponent(q)}`);
}

export function librariesInBounds(b) {
  if (MOCK) return mockDelay(mockLibraries(b));
  const p = new URLSearchParams({ swLat: b.swLat, swLng: b.swLng, neLat: b.neLat, neLng: b.neLng });
  return getJson(`/api/libraries?${p}`);
}

export function bookStatus(isbn13, libCodes) {
  if (MOCK) return mockDelay(Object.fromEntries(libCodes.map((c) => [c, mockAll.get(c).status])));
  return getJson('/api/exist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ isbn13, libCodes }),
  });
}

// ---- 가짜 데이터 ----
const mockDelay = (v) => new Promise((res) => setTimeout(() => res(v), 250));

function cover(title, bg) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="120" height="174"><rect width="120" height="174" fill="${bg}"/><rect x="10" y="10" width="100" height="154" fill="none" stroke="#fff" stroke-opacity=".5"/><text x="60" y="90" fill="#fff" font-size="15" text-anchor="middle" font-family="serif">${title}</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function mockBooks(q) {
  const t = q.trim();
  if (!t || t === '없는책') return [];
  return [
    { isbn13: '9788936433598', title: t, author: '한강', publisher: '창비', year: '2007', cover: cover(t, '#2F5D50') },
    { isbn13: '9788936434595', title: `${t} (개정판)`, author: '한강', publisher: '창비', year: '2022', cover: cover(t, '#7A3E2E') },
    { isbn13: '9791190090018', title: `${t} 큰글자책`, author: '한강', publisher: '창비', year: '2019', cover: cover(t, '#34495E') },
  ];
}

const mockAll = new Map();
const NAMES = ['구립', '시립', '작은', '어린이', '마을', '중앙', '꿈', '푸른'];

function mockLibraries(b) {
  if (!mockAll.size) {
    // 첫 호출 화면 중심(=내 위치) 주변 25km에 400곳을 고정 시드로 뿌린다
    const c = { lat: (b.swLat + b.neLat) / 2, lng: (b.swLng + b.neLng) / 2 };
    let seed = 42;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < 400; i++) {
      const r = 25 * Math.sqrt(rnd());
      const a = rnd() * 2 * Math.PI;
      const s = rnd();
      mockAll.set(`M${i}`, {
        libCode: `M${i}`,
        name: `${NAMES[i % NAMES.length]}도서관 ${i + 1}호`,
        lat: c.lat + (r / 111) * Math.sin(a),
        lng: c.lng + (r / (111 * Math.cos((c.lat * Math.PI) / 180))) * Math.cos(a),
        closedToday: rnd() < 0.15,
        homepage: i % 5 ? 'https://www.data4library.kr/' : '-', // 실제 값은 libSrch의 homepage, 없는 곳도 있음
        status: s < 0.35 ? 'O' : s < 0.7 ? 'LOAN' : 'X',
      });
    }
  }
  return [...mockAll.values()]
    .filter((l) => l.lat >= b.swLat && l.lat <= b.neLat && l.lng >= b.swLng && l.lng <= b.neLng)
    .map(({ status, ...l }) => l);
}
