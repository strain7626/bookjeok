// 화면과 무관한 순수 로직. node --test web/ 로 검증.
export const MAX_RADIUS_KM = 20;
export const DEFAULT_N = 3;

export function distanceKm(a, b) {
  const rad = (d) => (d * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLng = rad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

export function isVisible(lib, toggles) {
  return Boolean(toggles[lib.status]) && (!lib.closedToday || toggles.ZZZ);
}

export function listItems(libs, toggles, me) {
  return libs
    .filter((l) => isVisible(l, toggles))
    .map((l) => ({ ...l, km: distanceKm(me, l) }))
    .sort((a, b) => a.km - b.km);
}

export function openOCount(libs) {
  return libs.filter((l) => l.status === 'O' && !l.closedToday).length;
}

export function zoomDone(libs, n, radiusKm) {
  return openOCount(libs) >= n || radiusKm >= MAX_RADIUS_KM;
}

export function formatKm(km) {
  return `${km.toFixed(1)} km`;
}

// 도서관 홈페이지는 외부 데이터라 http(s)만 링크로 쓴다 (javascript: 등 차단)
export function safeUrl(u) {
  const s = (u || '').trim();
  if (/^https?:\/\/\S+$/i.test(s)) return s;
  if (/^www\.\S+$/i.test(s)) return `http://${s}`;
  return null;
}
