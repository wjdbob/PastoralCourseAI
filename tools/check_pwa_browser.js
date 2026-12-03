/* 浏览器侧 PWA / 弱网自动化证据（零第三方依赖）
 *
 * 用法：
 *   node tools/check_pwa_browser.js
 *   PCAI_BROWSER="C:/.../chrome.exe" node tools/check_pwa_browser.js
 *
 * 做什么：
 *   1. 起一个临时 api.server（data 目录也是临时的，不碰真埋点）。
 *   2. 用本机 Chrome / Edge 的 DevTools Protocol 开一个真实浏览器页面。
 *   3. 验证 SW 注册、外壳缓存、离线打开、只读接口回退、写操作不缓存。
 *   4. 模拟真实学生操作：联网组卷 -> 断网作答 -> Outbox 暂存 -> 恢复补传 -> 重放幂等。
 *   5. 用 CDP 模拟高延迟弱网，确认请求不挂死。
 *
 * 不做什么（必须写进报告，避免冒充验收）：
 *   - 不拔网线、不切 4G、不用基地平板；offline / throttling 是浏览器内核模拟。
 *   - 不替代 out/前端与弱网验收作业单.md 里的真机六组结果。
 *   - 不填任何真人签字栏。
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const net = require('net');
const { spawn } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const OUT_DIR = path.join(ROOT, 'out');
const REPORT_MD = path.join(OUT_DIR, '浏览器弱网自动化证据.md');
const REPORT_JSON = path.join(OUT_DIR, '浏览器弱网自动化证据.json');
const PY = process.env.PCAI_PYTHON || 'python';
const BROWSER = findBrowser();

const NORMAL = { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 };
const OFFLINE = { offline: true, latency: 0, downloadThroughput: 0, uploadThroughput: 0 };
const SLOW_3G = {
  offline: false, latency: 400, downloadThroughput: 50 * 1024,
  uploadThroughput: 50 * 1024, connectionType: 'cellular3g'
};

const results = [];
let meta = {};

function findBrowser() {
  const candidates = [
    process.env.PCAI_BROWSER,
    process.env.CHROME_PATH,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser'
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) { return p; }
  }
  throw new Error('未找到 Chrome / Edge；可用 PCAI_BROWSER 指定可执行文件');
}

function sleep(ms) {
  return new Promise(r => setTimeout(r, ms));
}

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once('error', reject);
    s.listen(0, '127.0.0.1', () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
}

async function waitServer(url, server, timeoutMs = 20000) {
  const start = Date.now();
  let last = '';
  while (Date.now() - start < timeoutMs) {
    if (server.exitCode !== null) {
      throw new Error('API 服务提前退出：' + (last || '无输出'));
    }
    try {
      const r = await fetch(url, { signal: AbortSignal.timeout(1500) });
      if (r.ok) { return; }
      last = 'HTTP ' + r.status;
    } catch (e) {
      last = String(e && e.message ? e.message : e);
    }
    await sleep(150);
  }
  throw new Error('等待 API 服务超时：' + last);
}

async function waitFile(file, timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (fs.existsSync(file)) {
      const txt = fs.readFileSync(file, 'utf8').trim();
      if (txt) { return txt.split(/\r?\n/); }
    }
    await sleep(100);
  }
  throw new Error('等待 ' + file + ' 超时');
}

class CDP {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    ws.addEventListener('message', ev => {
      const msg = JSON.parse(String(ev.data));
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject, timer } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        clearTimeout(timer);
        if (msg.error) { reject(new Error(JSON.stringify(msg.error))); }
        else { resolve(msg.result || {}); }
      } else if (msg.method && this.listeners.has(msg.method)) {
        for (const fn of this.listeners.get(msg.method)) { fn(msg.params || {}); }
      }
    });
  }

  send(method, params = {}, timeoutMs = 20000) {
    return new Promise((resolve, reject) => {
      const id = this.nextId++;
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error('CDP 超时: ' + method));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) { this.listeners.set(method, []); }
    this.listeners.get(method).push(fn);
  }

  close() {
    try { this.ws.close(); } catch (_) { /* ignore */ }
  }
}

async function connect(wsUrl) {
  if (typeof WebSocket === 'undefined') {
    throw new Error('Node 22+ 需要全局 WebSocket；当前运行时没有');
  }
  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true });
    ws.addEventListener('error', reject, { once: true });
  });
  return new CDP(ws);
}

function expr(value) {
  return '(function(){ return (' + value + '); })()';
}

async function ev(cdp, expression, awaitPromise = false) {
  const r = await cdp.send('Runtime.evaluate', {
    expression, returnByValue: true, awaitPromise, userGesture: true
  });
  if (r.exceptionDetails) {
    const d = r.exceptionDetails;
    throw new Error('页面脚本异常: ' + (d.text || '') + ' ' +
      (d.exception && d.exception.description ? d.exception.description : ''));
  }
  return r.result && r.result.value;
}

async function waitEval(cdp, expression, label, timeoutMs = 12000, awaitPromise = false) {
  const start = Date.now();
  let lastErr = '';
  while (Date.now() - start < timeoutMs) {
    try {
      const v = await ev(cdp, expression, awaitPromise);
      if (v) { return v; }
    } catch (e) {
      lastErr = String(e && e.message ? e.message : e);
    }
    await sleep(120);
  }
  throw new Error('等待超时 [' + label + '] ' + lastErr);
}

function check(name, pass, detail) {
  results.push({ name, pass: !!pass, detail: String(detail == null ? '' : detail) });
  console.log('  [' + (pass ? 'PASS' : 'FAIL') + '] ' + name +
    (detail ? '  ' + detail : ''));
}

function countAttempts(dataDir, issueId) {
  const f = path.join(dataDir, 'attempt.jsonl');
  if (!fs.existsSync(f)) { return 0; }
  return fs.readFileSync(f, 'utf8').split(/\r?\n/).filter(Boolean)
    .map(line => { try { return JSON.parse(line); } catch (_) { return {}; } })
    .filter(r => r.issue_id === issueId && !r.grade_patch).length;
}

function renderReport() {
  const pass = results.filter(r => r.pass).length;
  const lines = [
    '# 浏览器侧 PWA / 弱网自动化证据',
    '',
    '> 本文件由 `node tools/check_pwa_browser.js` 生成，是**浏览器内核级自动化证据**，',
    '> 不是真机拔网线 / 4G 切换 / 基地平板验收。真机作业单结果栏仍须由真人填写。',
    '',
    '- 生成时间：' + meta.time,
    '- 浏览器：' + meta.browser,
    '- 浏览器版本：' + meta.browserVersion,
    '- 本地服务：' + meta.baseUrl + '（临时 data 目录，不污染真埋点）',
    '- 结论：**' + pass + ' / ' + results.length + ' 项 PASS**',
    '',
    '## 逐项结果',
    '',
    '| # | 检查 | 结果 | 实测 |',
    '|---|---|---|---|'
  ];
  results.forEach((r, i) => {
    lines.push('| ' + (i + 1) + ' | ' + r.name + ' | ' +
      (r.pass ? 'PASS' : 'FAIL') + ' | ' + r.detail.replace(/\|/g, '\\|') + ' |');
  });
  lines.push('', '## 覆盖到的作业单项目', '',
    '- A：Service Worker 注册与外壳缓存 —— 已自动化验证。',
    '- B：完全离线仍能打开页面 —— 已用 CDP offline 模拟验证。',
    '- C：离线作答 → 本机队列 → 恢复后幂等补传 —— 已按真实 DOM 点击流程验证。',
    '- D：只读接口离线回退、写操作不缓存 —— 已自动化验证。',
    '- E：高延迟弱网 —— 已用 CDP Throttling 模拟验证请求不挂死。',
    '- F：A4 打印预览 —— 未自动化；浏览器打印预览与真机纸张仍待人工执行。',
    '',
    '## 边界（不伪装声明）',
    '',
    '1. `offline` 与 `Slow 3G` 是 Chrome DevTools Protocol 的网络模拟，',
    '   不等于物理拔网线、蜂窝网络切换或基地现场弱网。',
    '2. 本脚本使用无头 Chrome / Edge，未验证触屏平板、不同浏览器兼容性、',
    '   打印机驱动与纸张裁切。',
    '3. `out/前端与弱网验收作业单.md` 的 6 组结果栏仍为空；',
    '   只有真人 / 真机执行并签字后，交付状态文档里「浏览器侧弱网未验」才能改成已验。',
    '4. 当前 PWA 仍没有主动预取离线卷；完全离线前必须先联网组过卷。',
    '',
    '## 复现',
    '',
    '```bash',
    'node tools/check_pwa_browser.js',
    '```',
    '',
    '脚本退出码即结果；需要指定浏览器时用 `PCAI_BROWSER=/path/to/chrome`。',
    ''
  );
  return lines.join('\n');
}

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'pcai-pwa-'));
  const userDataDir = path.join(tmpRoot, 'browser-profile');
  const dataDir = path.join(tmpRoot, 'api-data');
  fs.mkdirSync(userDataDir, { recursive: true });
  fs.mkdirSync(dataDir, { recursive: true });

  const port = await freePort();
  const baseUrl = 'http://127.0.0.1:' + port;
  meta = {
    time: new Date().toISOString(),
    browser: BROWSER,
    baseUrl
  };

  let server = null;
  let browser = null;
  let cdp = null;
  let serverErr = '';

  try {
    server = spawn(PY, ['-m', 'api.server', '--host', '127.0.0.1',
      '--port', String(port), '--data-dir', dataDir], {
      cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe']
    });
    server.stderr.on('data', b => { serverErr += String(b); });
    server.stdout.on('data', b => { serverErr += String(b); });
    await waitServer(baseUrl + '/api/health', server);

    const debugFile = path.join(userDataDir, 'DevToolsActivePort');
    const browserArgs = [
      '--headless=new',
      '--remote-debugging-port=0',
      '--user-data-dir=' + userDataDir,
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-background-networking',
      '--disable-component-update',
      '--disable-default-apps',
      '--disable-extensions',
      '--disable-sync',
      '--disable-gpu',
      '--window-size=1200,900',
      'about:blank'
    ];
    // GitHub Actions 的 ubuntu runner 以 root 跑 Chrome，必须关 sandbox；
    // 本机 Windows / 普通用户不传这个参数。
    if (process.platform === 'linux' && process.getuid && process.getuid() === 0) {
      browserArgs.push('--no-sandbox');
    }
    browser = spawn(BROWSER, browserArgs, { cwd: ROOT, stdio: 'ignore' });

    const active = await waitFile(debugFile);
    const debugPort = Number(active[0]);
    const version = await fetch('http://127.0.0.1:' + debugPort + '/json/version')
      .then(r => r.json());
    meta.browserVersion = version.Browser || 'unknown';

    const targets = await fetch('http://127.0.0.1:' + debugPort + '/json/list')
      .then(r => r.json());
    const page = targets.find(t => t.type === 'page');
    if (!page || !page.webSocketDebuggerUrl) {
      throw new Error('没有可用的浏览器页面 target');
    }
    cdp = await connect(page.webSocketDebuggerUrl);
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Network.enable');
    await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
    await cdp.send('Network.clearBrowserCache');

    // A. 首次联网加载 + SW 注册 + 外壳缓存
    await cdp.send('Page.navigate', { url: baseUrl + '/' });
    await waitEval(cdp, expr("document.readyState === 'complete' && document.querySelector('#menu') && document.querySelector('#menu').children.length >= 4"),
      '首次页面加载', 15000);
    await cdp.send('Network.emulateNetworkConditions', NORMAL);

    let sw = await ev(cdp, `(async function(){
      var r = await navigator.serviceWorker.ready;
      return {
        scope: r.scope,
        state: r.active ? r.active.state : '',
        scriptURL: r.active ? r.active.scriptURL : '',
        controller: !!navigator.serviceWorker.controller
      };
    })()`, true);
    if (!sw.controller) {
      await cdp.send('Page.reload', { ignoreCache: false });
      await waitEval(cdp, expr("document.readyState === 'complete' && document.querySelector('#menu') && document.querySelector('#menu').children.length >= 4"),
        'SW 接管后重载', 15000);
      sw = await ev(cdp, `(async function(){
        var r = await navigator.serviceWorker.ready;
        return {
          scope: r.scope,
          state: r.active ? r.active.state : '',
          scriptURL: r.active ? r.active.scriptURL : '',
          controller: !!navigator.serviceWorker.controller
        };
      })()`, true);
    }
    check('A1 Service Worker 已注册并接管页面',
      sw.controller && /\/sw\.js$/.test(sw.scriptURL) && sw.state === 'activated',
      'scope=' + sw.scope + ', state=' + sw.state + ', script=' + sw.scriptURL);

    const shellExpected = ['/', '/index.html', '/app.js', '/style.css', '/manifest.webmanifest'];
    const shellJson = JSON.stringify(shellExpected);
    let cacheInfo = {};
    try {
      await waitEval(cdp, `(async function(){
        var need = ${shellJson};
        var keys = await caches.keys();
        for (var i = 0; i < keys.length; i++) {
          var c = await caches.open(keys[i]);
          var rs = await c.keys();
          var paths = rs.map(function(r){ return new URL(r.url).pathname; });
          if (need.every(function(p){ return paths.indexOf(p) >= 0; })) { return true; }
        }
        return false;
      })()`, '外壳缓存写入', 10000, true);
      cacheInfo = await ev(cdp, `(async function(){
        var keys = await caches.keys();
        var out = {};
        for (var i = 0; i < keys.length; i++) {
          var c = await caches.open(keys[i]);
          var rs = await c.keys();
          out[keys[i]] = rs.map(function(r){ return new URL(r.url).pathname; });
        }
        return out;
      })()`, true);
    } catch (e) {
      cacheInfo = { error: String(e.message || e) };
    }
    const cachedPaths = Object.values(cacheInfo).flat();
    const shellHit = shellExpected.every(p => cachedPaths.indexOf(p) >= 0);
    check('A2 五个静态外壳资源进入 Cache Storage', shellHit,
      '实际缓存 ' + cachedPaths.length + ' 项：' + cachedPaths.join(', '));

    // B. 完全离线仍能打开页面
    await cdp.send('Network.emulateNetworkConditions', OFFLINE);
    await cdp.send('Page.reload', { ignoreCache: false });
    let offlineShell = null;
    try {
      await waitEval(cdp, `(function(){
        var m = document.querySelector('#menu');
        return !!m && m.children.length >= 4 && (document.body.innerText || '').length > 20;
      })()`, '离线页面渲染', 15000);
      offlineShell = await ev(cdp, `(function(){
        var m = document.querySelector('#menu');
        return {
          ready: document.readyState,
          menu: m ? m.children.length : 0,
          bodyLen: (document.body.innerText || '').length,
          bodyText: (document.body.innerText || '').slice(0, 120),
          netText: document.querySelector('#net-text') ? document.querySelector('#net-text').textContent : ''
        };
      })()`, false);
    } catch (e) {
      offlineShell = { error: String(e.message || e) };
    }
    check('B 离线刷新不白屏，外壳正常渲染',
      offlineShell.menu >= 4 && offlineShell.bodyLen > 20,
      JSON.stringify(offlineShell));

    // D. 写操作不缓存（先做，避免后面恢复网络后混淆）
    const writeCached = await ev(cdp, `(async function(){
      try { return !!(await caches.match('/api/attempt')); }
      catch (e) { return false; }
    })()`, true);
    const offlineWrite = await ev(cdp, `(async function(){
      try {
        var r = await fetch('/api/attempt', {
          method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({issue_id:'offline-probe', qid:'no-such-qid', answer:'A'})
        });
        return { status: r.status, ok: r.ok };
      } catch (e) { return { status: 0, ok: false, error: String(e && e.message ? e.message : e) }; }
    })()`, true);
    check('D1 写操作没有进 Cache Storage', writeCached === false,
      'caches.match(/api/attempt) = ' + writeCached);
    check('D2 离线写请求明确失败，不伪装成功', offlineWrite.ok === false,
      JSON.stringify(offlineWrite));

    // 恢复联网，预热一个可读接口，让 SW 留缓存
    await cdp.send('Network.emulateNetworkConditions', NORMAL);
    const readUrl = '/api/task-cards?band=5-6';
    const warm = await ev(cdp, `(async function(){
      var r = await fetch('${readUrl}');
      var j = await r.json();
      return { status: r.status, ok: j.ok !== false };
    })()`, true);
    check('D3 联网时只读接口成功', warm.status === 200 && warm.ok, JSON.stringify(warm));
    try {
      await waitEval(cdp, `(async function(){
        return !!(await caches.match('${readUrl}'));
      })()`, '只读响应写入 SW 缓存', 10000, true);
      check('D4 只读响应写入 SW 缓存', true, readUrl);
    } catch (e) {
      check('D4 只读响应写入 SW 缓存', false, String(e.message || e));
    }

    // D. 离线回退到缓存
    await cdp.send('Network.emulateNetworkConditions', OFFLINE);
    const offlineRead = await ev(cdp, `(async function(){
      try {
        var r = await fetch('${readUrl}');
        var j = await r.json();
        return { status: r.status, ok: j.ok !== false, count: j.data && j.data.count };
      } catch (e) { return { status: 0, ok: false, error: String(e && e.message ? e.message : e) }; }
    })()`, true);
    check('D5 离线时只读接口回退到缓存', offlineRead.status === 200 && offlineRead.ok,
      JSON.stringify(offlineRead));

    // E. 高延迟弱网
    await cdp.send('Network.emulateNetworkConditions', NORMAL);
    await cdp.send('Network.emulateNetworkConditions', SLOW_3G);
    const slow = await ev(cdp, `(async function(){
      var t0 = performance.now();
      try {
        var r = await fetch('/api/task-cards?band=5-6&_slow=1');
        var j = await r.json();
        return { ok: r.ok && j.ok !== false, ms: Math.round(performance.now() - t0), status: r.status };
      } catch (e) {
        return { ok: false, ms: Math.round(performance.now() - t0), error: String(e && e.message ? e.message : e) };
      }
    })()`, true);
    check('E 高延迟弱网下请求完成且不挂死', slow.ok && slow.ms < 5000,
      JSON.stringify(slow));
    await cdp.send('Network.emulateNetworkConditions', NORMAL);

    // C. 真实 DOM 流程：联网组卷 -> 断网作答 -> Outbox -> 恢复补传 -> 重放幂等
    await ev(cdp, expr("location.hash = '#/student/quiz'"), false);
    await waitEval(cdp, expr("!!document.querySelector('[data-action=\"new-quiz\"]')"),
      '学生自测页', 10000);
    await ev(cdp, expr("document.querySelector('[data-action=\"new-quiz\"]').click()"), false);
    await waitEval(cdp, expr("document.querySelectorAll('#quiz-body .qbox').length > 0"),
      '联网组卷', 15000);
    const issueId = await ev(cdp, `(function(){
      var el = document.querySelector('#quiz-body .callout');
      var t = el ? el.textContent : '';
      var m = t.match(/卷号\\s+([^\\s｜]+)/);
      return m ? m[1] : '';
    })()`, false);
    check('C1 联网组卷成功并拿到卷号', !!issueId, 'issue_id=' + issueId);

    await cdp.send('Network.emulateNetworkConditions', OFFLINE);
    await ev(cdp, `(function(){
      var r = document.querySelector('[data-pick="0"]');
      if (r) { r.checked = true; r.dispatchEvent(new Event('change', {bubbles:true})); }
      document.querySelector('[data-action="submit-quiz"]').click();
      return true;
    })()`, false);
    let outboxBefore = [];
    try {
      outboxBefore = await waitEval(cdp, `(function(){
        try { var x = JSON.parse(localStorage.getItem('pcai.outbox.v1') || '[]'); return x.length >= 1 ? x : false; }
        catch (e) { return false; }
      })()`, '离线作答写入 Outbox', 15000);
    } catch (e) {
      outboxBefore = [];
    }
    check('C2 断网作答进入 localStorage Outbox', outboxBefore.length >= 1,
      '待补传 ' + outboxBefore.length + ' 条');

    await cdp.send('Network.emulateNetworkConditions', NORMAL);
    let autoFlushed = false;
    try {
      await waitEval(cdp, `(function(){
        try { return JSON.parse(localStorage.getItem('pcai.outbox.v1') || '[]').length === 0; }
        catch (e) { return false; }
      })()`, '恢复网络后自动补传', 10000);
      autoFlushed = true;
    } catch (e) {
      await ev(cdp, `(function(){
        var b = document.querySelector('[data-action="flush-outbox"]');
        if (b) { b.click(); }
        return true;
      })()`, false);
      await waitEval(cdp, `(function(){
        try { return JSON.parse(localStorage.getItem('pcai.outbox.v1') || '[]').length === 0; }
        catch (e) { return false; }
      })()`, '点击补传按钮后队列清空', 10000);
    }
    const firstCount = countAttempts(dataDir, issueId);
    check('C3 恢复后队列清空且服务端收到 1 条 attempt',
      firstCount === 1, 'attempt=' + firstCount + '，自动补传=' + autoFlushed);

    // 重放同一条 body：服务端 (issue_id, qid) 幂等，不新增
    await ev(cdp, `(function(){
      localStorage.setItem('pcai.outbox.v1', ${JSON.stringify(JSON.stringify(outboxBefore))});
      return true;
    })()`, false);
    await ev(cdp, `(function(){
      var b = document.querySelector('[data-action="flush-outbox"]');
      if (b) { b.click(); }
      return true;
    })()`, false);
    await waitEval(cdp, `(function(){
      try { return JSON.parse(localStorage.getItem('pcai.outbox.v1') || '[]').length === 0; }
      catch (e) { return false; }
    })()`, '重放后队列清空', 10000);
    const replayCount = countAttempts(dataDir, issueId);
    check('C4 重放同一作答不重复计分', replayCount === 1,
      '重放后 attempt=' + replayCount);

    // 反复断连恢复后仍不丢不重
    await cdp.send('Network.emulateNetworkConditions', OFFLINE);
    await sleep(200);
    await cdp.send('Network.emulateNetworkConditions', NORMAL);
    await sleep(300);
    const finalCount = countAttempts(dataDir, issueId);
    check('C5 断连恢复往返后 attempt 仍为 1 条', finalCount === 1,
      'final attempt=' + finalCount);

    meta.serverNote = '临时目录已清理；stdout/stderr 摘要：' +
      (serverErr ? serverErr.slice(0, 160).replace(/\s+/g, ' ') : '(空)');
  } finally {
    if (cdp) { cdp.close(); }
    if (browser) { try { browser.kill(); } catch (_) { /* ignore */ } }
    if (server) { try { server.kill(); } catch (_) { /* ignore */ } }
    await sleep(300);
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch (_) { /* ignore */ }
  }

  const pass = results.filter(r => r.pass).length;
  const ok = pass === results.length;
  fs.writeFileSync(REPORT_MD, renderReport(), 'utf8');
  fs.writeFileSync(REPORT_JSON, JSON.stringify({
    meta, results, pass, total: results.length, ok
  }, null, 2), 'utf8');
  console.log('\n' + pass + ' / ' + results.length + ' 项 PASS');
  console.log('报告：' + REPORT_MD);
  console.log('JSON：' + REPORT_JSON);
  if (!ok) { process.exitCode = 1; }
}

main().catch(e => {
  console.error('浏览器弱网自动化失败：' + (e && e.stack ? e.stack : e));
  process.exitCode = 1;
});
