'use strict';
/*
 * 홈 화면에 추가한 앱(아이폰 등)에서만 쓰는 서비스 워커.
 * 인터넷이 끊겼을 때 빈 오류 화면 대신 안내 화면을 보여 주는 일만 한다.
 * 아무것도 저장(캐시)하지 않으므로, 게임 파일을 고치면 앱에서도 항상 바로 새 파일을 받는다.
 */
const OFFLINE = `<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>보드게임 라운지</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; text-align: center; padding: 24px; box-sizing: border-box;
         background: #0b0f1a; color: #e6e9f2; font: 15px/1.6 system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif; }
  h1 { font-size: 1.3rem; margin: 0 0 10px; }
  p { color: #8f98b3; margin: 0 0 20px; }
  button { font: inherit; font-weight: 700; background: #7aa2ff; color: #0a1020; border: 0; border-radius: 9px; padding: 10px 22px; }
</style></head><body><div>
  <h1>◐ 보드게임 라운지</h1>
  <p>서버에 연결할 수 없어요.<br>인터넷 연결을 확인하고 다시 시도해 주세요.</p>
  <button onclick="location.reload()">다시 시도</button>
</div></body></html>`;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;   // 게임 통신(API)·파일은 건드리지 않는다
  e.respondWith(fetch(e.request).catch(() =>
    new Response(OFFLINE, { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
