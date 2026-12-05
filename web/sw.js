/* Service Worker · 基地弱网骨架
 *
 * 策略（与 C19 服务端 Outbox 配套，但职责不同）：
 * - 静态外壳：缓存优先，装好就能离线打开页面。
 * - 只读 /api：网络优先，成功时按白名单留一份；断网时回退缓存，
 *   让「看已发过的卷 / 看上次看板」仍然可用。
 * - 写操作（qa / attempt / review）一律不缓存，交给 app.js 的
 *   浏览器侧 Outbox 暂存，恢复网络后按 attempt_uid 幂等补传。
 * - 完全断网且无缓存的 API：返回结构化 503，前端能明确提示，不假装成功。
 */
// 缓存名带版本号：改名即整体失效。看板改版后不改这个名字，
// 已装过 PWA 的设备会一直拿旧 app.js，新功能怎么都刷不出来。
var CACHE = 'pcai-v1.0-1';
var SHELL = ['/', '/index.html', '/app.js', '/style.css', '/manifest.webmanifest'];
var CACHEABLE = [
  /^\/api\/topics(\/|$)/,
  /^\/api\/kp-map/,
  /^\/api\/task-cards/,
  /^\/api\/dashboard/,
  /^\/api\/questions\/pending$/
];

function cacheable(path) {
  return CACHEABLE.some(function (re) { return re.test(path); });
}

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(CACHE).then(function (c) {
      return c.addAll(SHELL);
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) { return k !== CACHE; })
        .map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') { return; }
  var url = new URL(req.url);
  var isApi = url.pathname.indexOf('/api/') === 0;

  if (isApi) {
    e.respondWith(
      fetch(req).then(function (res) {
        if (res.ok && cacheable(url.pathname)) {
          var copy = res.clone();
          caches.open(CACHE).then(function (c) { c.put(req, copy); });
        }
        return res;
      }).catch(function () {
        return caches.match(req).then(function (hit) {
          return hit || new Response(
            JSON.stringify({ ok: false, error: '离线：该接口需要联网，作答已暂存在本机队列' }),
            { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } }
          );
        });
      })
    );
    return;
  }

  e.respondWith(
    caches.match(req).then(function (hit) {
      if (hit) { return hit; }
      return fetch(req).then(function (res) {
        if (res.ok) {
          var copy = res.clone();
          caches.open(CACHE).then(function (c) { c.put(req, copy); });
        }
        return res;
      });
    })
  );
});
