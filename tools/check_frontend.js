/* 前端冒烟自检：用极简 DOM shim 在 Node 里执行 web/app.js，
 * 逐个渲染六个视图，验证运行时不抛 TypeError、视图确实出内容。
 *
 *   node tools/check_frontend.js
 *
 * 不引入 jsdom / 任何 npm 包；Node 是本机与 ubuntu-latest 自带的运行时，
 * 在 tools/ci.py 里作为「有 node 就跑」的可选门禁。
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const WEB = path.join(__dirname, '..', 'web');
const code = fs.readFileSync(path.join(WEB, 'app.js'), 'utf8');
const handlers = {};
const els = {};

function makeEl(id) {
  return {
    id: id, innerHTML: '', textContent: '', value: '', className: '',
    style: {}, classList: { toggle() {}, add() {}, remove() {} },
    getAttribute() { return null; },
    hasAttribute() { return false; },
    setAttribute() {},
    appendChild() {},
    click() {},
    querySelector() { return null; },
  };
}

const document = {
  getElementById(id) { return els[id] || (els[id] = makeEl(id)); },
  querySelectorAll() { return []; },
  querySelector() { return null; },
  addEventListener(type, fn) { (handlers[type] || (handlers[type] = [])).push(fn); },
  createElement() { return makeEl('tmp'); },
};

const FIXTURES = {
  '/api/lesson-plan': {
    period_title: '第 2 课时', minutes: 40, source: '骨架基线',
    objectives: [{ verb: '说明', content: '子房发育成果实', kp_code: 'SCI-5-6-02', ref: '3.2.2' }],
    phases: [{ id: 'P1', name: '导入', place: 'classroom', minutes: 5,
               activity: '看记录表', teacher: '提问', student: '回答' }],
    board_notes: '板书', materials: ['软尺'], safety: ['不踩畦埂'],
    key_points: ['传粉'], difficult_points: ['子房发育'],
  },
  '/api/task-cards': {
    count: 4, band: '5-6', layout_issues: [],
    cards: [{ seq: 1, title: '量株高', minutes: 35, kp_codes: ['MAT-5-6-01'], tier: 'base' }],
  },
  '/api/questions/pending': {
    total: 107, counts: { pending: 0, missing_credential: 0, unsigned: 0 },
    pending: [], unsigned: [], missing_credential: [],
  },
  '/api/dashboard': {
    class_id: 'C506-01', mastery: [], weak_kp: [], distractor: [],
    qa_by_kp: {}, signals: [], item_health: [], markdown: '自测与答疑看板',
  },
  '/api/qa': {
    qa_id: 'qa-1', type: 'concept', risk_level: 'allow', transfer: false,
    reply: '先看看花有没有授粉', text: '先看看花有没有授粉', hints: null,
  },
  '/api/quiz': {
    issue_id: 'iss-1', paper: { est_sec: 480 }, answer_withheld: true,
    questions: [
      { id: 'Q1', qid: 'Q1', kp: 'SCI-5-6-02', stem: '花谢后谁发育成果实？', type: 'single',
        options: [{ key: 'A', text: '子房' }, { key: 'B', text: '花瓣' }] },
      { id: 'Q2', qid: 'Q2', kp: 'SCI-5-6-02', stem: '传粉后一定结果吗？', type: 'judge',
        options: [{ key: 'T', text: '正确' }, { key: 'F', text: '错误' }] },
    ],
  },
  '/api/attempt': { graded: true, is_correct: true, attempt_uid: 'a1' },
};

function fixture(url) {
  for (const k of Object.keys(FIXTURES)) {
    if (url.indexOf(k) === 0) { return FIXTURES[k]; }
  }
  return {};
}

const sandbox = {
  document: document,
  window: { addEventListener() {}, open() {} },
  navigator: { onLine: true, serviceWorker: { register() { return Promise.resolve(); } } },
  location: { hash: '#/teacher/plan' },
  localStorage: {
    _d: {},
    getItem(k) { return this._d[k] || null; },
    setItem(k, v) { this._d[k] = v; },
  },
  fetch(url) {
    return Promise.resolve({
      ok: true, status: 200,
      headers: { get() { return 'application/json; charset=utf-8'; } },
      json() { return Promise.resolve({ ok: true, data: fixture(url) }); },
      text() { return Promise.resolve(''); },
    });
  },
  setTimeout: setTimeout, clearTimeout: clearTimeout, console: console,
  encodeURIComponent: encodeURIComponent,
  Blob: function () {}, URL: { createObjectURL() { return ''; }, revokeObjectURL() {} },
  navigatorClipboard: undefined,
};
sandbox.window.addEventListener = function (t, fn) {
  (handlers['win:' + t] || (handlers['win:' + t] = [])).push(fn);
};

vm.createContext(sandbox);

const VIEWS = [
  ['teacher', 'plan', '备课生成'],
  ['teacher', 'cards', '任务卡'],
  ['teacher', 'review', '题目审核'],
  ['teacher', 'dashboard', '掌握度看板'],
  ['student', 'qa', '分级提示'],
  ['student', 'quiz', '即时反馈'],
];

function fire(type, ev) {
  // app.js 把 hashchange / online / offline 注册在 window 上，其余在 document 上
  const list = (handlers[type] || []).concat(handlers['win:' + type] || []);
  list.forEach(function (fn) { fn(ev || { target: makeEl('x') }); });
}
function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

(async function () {
  const failures = [];
  try {
    vm.runInContext(code, sandbox, { filename: 'web/app.js' });
  } catch (e) {
    console.error('  [FAIL] app.js 执行即抛错: ' + e.stack);
    process.exit(1);
  }
  await wait(30);

  for (const [role, view, needle] of VIEWS) {
    sandbox.location.hash = '#/' + role + '/' + view;
    fire('hashchange');
    await wait(40);
    const html = els.main ? els.main.innerHTML : '';
    const ok = html.length > 100 && html.indexOf(needle) >= 0 && html.indexOf('读取失败') < 0;
    console.log('  [' + (ok ? 'PASS' : 'FAIL') + '] 视图 ' + role + '/' + view +
                ' 渲染' + (ok ? '' : ' | html=' + html.slice(0, 160).replace(/\n/g, ' ')));
    if (!ok) { failures.push(role + '/' + view); }
  }

  // 判断题必须用题目自带的 key，不能按数组下标生成 A/B
  const keyGuard = code.indexOf('x.key != null') >= 0 && code.indexOf('T/F') >= 0;
  console.log('  [' + (keyGuard ? 'PASS' : 'FAIL') + '] 判断题选项 key 回归保护');
  if (!keyGuard) { failures.push('judge-key'); }

  // 前端调用的端点必须都在契约里
  const must = ['/api/lesson-plan', '/api/task-cards', '/api/questions/', '/api/dashboard',
                '/api/qa', '/api/quiz', '/api/attempt'];
  const missing = must.filter(function (p) { return code.indexOf(p) < 0; });
  console.log('  [' + (missing.length ? 'FAIL' : 'PASS') + '] 端点契约引用齐全' +
              (missing.length ? ' | 缺 ' + missing.join(', ') : ''));
  if (missing.length) { failures.push('endpoints'); }

  console.log('-'.repeat(60));
  if (failures.length) {
    console.log('未通过 ' + failures.length + ' 项：' + failures.join('、'));
    process.exit(1);
  }
  console.log('前端冒烟全部通过（6 个视图 + 2 项契约）');
})();
