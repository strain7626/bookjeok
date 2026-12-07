// 서버(server/app.py) 호출
export const RETRY_MSG = '잠시 후 다시 시도해 주세요';

async function getJson(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(RETRY_MSG);
  return r.json();
}

export function searchBooks(q) {
  return getJson(`/api/books?q=${encodeURIComponent(q)}`);
}

export function librariesInBounds(b) {
  const p = new URLSearchParams({ swLat: b.swLat, swLng: b.swLng, neLat: b.neLat, neLng: b.neLng });
  return getJson(`/api/libraries?${p}`);
}

export function popularBooks(libCode) {
  return getJson(`/api/popular?libCode=${encodeURIComponent(libCode)}`);
}
export function bookStatus(isbn13, libCodes) {
  return getJson('/api/exist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ isbn13, libCodes }),
  });
}
