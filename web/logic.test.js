import test from 'node:test';
import assert from 'node:assert/strict';
import { isVisible, zoomDone, listItems, distanceKm, formatKm, openOCount, safeUrl, MAX_RADIUS_KM, DEFAULT_N } from './logic.js';

const T = { O: true, LOAN: false, X: false, ZZZ: false };

test('constants from spec', () => {
  assert.equal(MAX_RADIUS_KM, 20);
  assert.equal(DEFAULT_N, 3);
});

test('isVisible respects status and zzz toggles', () => {
  assert.equal(isVisible({ status: 'O', closedToday: false }, T), true);
  assert.equal(isVisible({ status: 'O', closedToday: true }, T), false);
  assert.equal(isVisible({ status: 'O', closedToday: true }, { ...T, ZZZ: true }), true);
  assert.equal(isVisible({ status: 'X', closedToday: false }, T), false);
  assert.equal(isVisible({ status: 'LOAN', closedToday: true }, { ...T, ZZZ: true }), false);
});

test('zoom stops at N open O, closed O not counted', () => {
  const libs = [{ status: 'O', closedToday: false }, { status: 'O', closedToday: true }, { status: 'O', closedToday: false }, { status: 'X', closedToday: false }];
  assert.equal(openOCount(libs), 2);
  assert.equal(zoomDone(libs, 3, 5), false);
  assert.equal(zoomDone(libs, 2, 5), true);
});

test('zoom_done_at_max_radius', () => {
  assert.equal(zoomDone([], 3, 20), true);
  assert.equal(zoomDone([], 3, 19.9), false);
});

test('listItems sorted by distance and filtered', () => {
  const me = { lat: 37.5665, lng: 126.978 };
  const libs = [
    { libCode: 'far', status: 'O', closedToday: false, lat: 37.60, lng: 126.978 },
    { libCode: 'near', status: 'O', closedToday: false, lat: 37.57, lng: 126.978 },
    { libCode: 'hidden', status: 'X', closedToday: false, lat: 37.567, lng: 126.978 },
  ];
  const items = listItems(libs, T, me);
  assert.deepEqual(items.map((i) => i.libCode), ['near', 'far']);
  assert.ok(items[0].km < items[1].km);
});

test('distanceKm Seoul City Hall to Gangnam ~ 9km', () => {
  const d = distanceKm({ lat: 37.5665, lng: 126.978 }, { lat: 37.4979, lng: 127.0276 });
  assert.ok(d > 8.5 && d < 10, `got ${d}`);
});

test('formatKm', () => {
  assert.equal(formatKm(1.234), '1.2 km');
  assert.equal(formatKm(0.04), '0.0 km');
});

test('safeUrl allows only http(s) homepages', () => {
  assert.equal(safeUrl('https://lib.example.kr/'), 'https://lib.example.kr/');
  assert.equal(safeUrl('http://lib.example.kr'), 'http://lib.example.kr');
  assert.equal(safeUrl(' www.lib.example.kr '), 'http://www.lib.example.kr');
  assert.equal(safeUrl('javascript:alert(1)'), null);
  assert.equal(safeUrl('-'), null);
  assert.equal(safeUrl(''), null);
  assert.equal(safeUrl(undefined), null);
});
