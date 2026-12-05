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
  '/api/topics': {
    version: 'v0.5',
    summary: { total: 8, filled: 1, skeleton: 7, visible: 1 },
    topics: [
      { code: 'T-TOM-01', name: '番茄从开花到结果', name_status: 'confirmed',
        crop: '番茄', season: '春季', term: '下学期', topic_status: 'piloted',
        content_status: 'filled', bands: ['3-4', '5-6', '7-9'],
        filled_bands: ['3-4', '5-6', '7-9'], student_visible: true,
        reviewed_by: '王景岱', fill_required: [], note: '' },
      { code: 'T-CUC-01', name: '黄瓜搭架与攀援生长', name_status: 'candidate',
        crop: '黄瓜', season: '春季', term: '下学期', topic_status: 'draft',
        content_status: 'skeleton', bands: ['3-4', '5-6', '7-9'],
        filled_bands: [], student_visible: false, reviewed_by: null,
        fill_required: ['目标卡三学段', '课时设计'], note: '骨架' },
    ],
  },
  '/api/kp-map': {
    version: 'v0.5', total: 1, source: 'answer/kp.json（只读引用）',
    chains: [{
      id: 'CH-FRUIT', concept: '开花到结果',
      stages: [
        { band: '3-4', kp_code: 'SCI-3-4-02', focus: '只讲现象' },
        { band: '5-6', kp_code: 'SCI-5-6-02', focus: '讲机制' },
        { band: '7-9', kp_code: 'CROSS-7-9-01', focus: '源库关系' },
      ],
      progression: '现象 → 机制 → 产量', curriculum_note: '学段越界由 Guardrail 拦',
    }],
  },
  '/api/questions/queue': {
    total: 97, offset: 0, limit: 100,
    counts: { pending: 97, approved: 0, rejected: 0 },
    by_band: { '3-4': 24, '5-6': 37, '7-9': 36 },
    items: [{ id: 'Q34-25', band: '3-4', kp: 'SCI-3-4-01', type: 'single',
              stem: '番茄的花长在哪里？', status: 'pending', topic_id: 'T-TOM-01',
              est_sec: 40, bloom: 2, tier: 'base', reviewed_by: null,
              reviewed_at: null, review_note: '', source_reviewed_by: 'bootstrap:v0.1' }],
  },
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

// v1.0 看板下钻的三层返回。不补这三份，dashboard 视图里那条分支会拿到 {}
// 然后走「这一层没有数据」——视图照样不报错，冒烟就白跑了。
const DRILL_CLASS = {
  level: 'class', class_id: 'C506-01', topic_id: 'T-TOM-01',
  breadcrumb: [{ level: 'class', key: 'C506-01', label: 'C506-01' }],
  rows: [{ grp_id: 'G01', kp_count: 2, assigned: 6, answered: 6, graded: 6,
           correct: 3, acc: 0.5, answer_rate: 1.0, mastery: 0.65,
           level_name: '待巩固', enough_sample: true, weak_kp: ['SCI-5-6-02'] }],
  next: '传 grp_id 下钻到小组', privacy: '班级 → 小组 → 知识点，不含个人标识',
};
const DRILL_GROUP = {
  level: 'group', class_id: 'C506-01', topic_id: 'T-TOM-01', grp_id: 'G01',
  breadcrumb: [{ level: 'class', key: 'C506-01', label: 'C506-01' },
               { level: 'group', key: 'G01', label: 'G01' }],
  rows: [{ kp: 'SCI-5-6-02', assigned: 3, answered: 3, graded: 3, correct: 0,
           acc: 0, answer_rate: 1.0, mastery: 0.3, level_name: '未掌握',
           enough_sample: true, qa_n: 2, qa_l2plus_rate: 0.5 }],
  next: '传 kp 下钻到题目', privacy: '班级 → 小组 → 知识点，不含个人标识',
};
const DRILL_KP = {
  level: 'kp', class_id: 'C506-01', topic_id: 'T-TOM-01', grp_id: 'G01',
  kp: 'SCI-5-6-02',
  breadcrumb: [{ level: 'class', key: 'C506-01', label: 'C506-01' },
               { level: 'group', key: 'G01', label: 'G01' },
               { level: 'kp', key: 'SCI-5-6-02', label: 'SCI-5-6-02' }],
  rows: [{ question_id: 'Q56-04', stem: '花谢后谁发育成果实？', type: 'single',
           assigned: 3, answered: 3, graded: 3, correct: 0, acc: 0,
           level_name: '未掌握', enough_sample: true, avg_sec: 41.2 }],
  next: '已到最细一层', privacy: '班级 → 小组 → 知识点，不含个人标识',
};

function fixture(url) {
  if (url.indexOf('/api/dashboard/drill') === 0) {
    if (url.indexOf('&kp=') > 0) { return DRILL_KP; }
    if (url.indexOf('&grp_id=') > 0) { return DRILL_GROUP; }
    return DRILL_CLASS;
  }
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
  ['teacher', 'topics', '课题库'],
  ['teacher', 'kp', '跨学段映射'],
  ['teacher', 'review', '题目审核'],
  ['teacher', 'queue', '候选审核队列'],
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

  let dashHtml = '';
  for (const [role, view, needle] of VIEWS) {
    sandbox.location.hash = '#/' + role + '/' + view;
    fire('hashchange');
    await wait(40);
    const html = els.main ? els.main.innerHTML : '';
    if (view === 'dashboard') { dashHtml = html; }
    const ok = html.length > 100 && html.indexOf(needle) >= 0 && html.indexOf('读取失败') < 0;
    console.log('  [' + (ok ? 'PASS' : 'FAIL') + '] 视图 ' + role + '/' + view +
                ' 渲染' + (ok ? '' : ' | html=' + html.slice(0, 160).replace(/\n/g, ' ')));
    if (!ok) { failures.push(role + '/' + view); }
  }

  // v1.0 三级下钻：班级层要真渲染出下一层的入口，而不是停在「这一层没有数据」。
  // 只断言不报错是不够的——fixtures 缺一份，视图照样渲染得很正常，只是没内容。
  const drillOk = dashHtml.indexOf('data-action="drill"') >= 0 &&
                  dashHtml.indexOf('看知识点') >= 0 &&
                  code.indexOf('data-action="drill-up"') >= 0;
  console.log('  [' + (drillOk ? 'PASS' : 'FAIL') + '] 看板三级下钻 · 入口与回退' +
              (drillOk ? '' : ' | html=' + dashHtml.slice(0, 200).replace(/\n/g, ' ')));
  if (!drillOk) { failures.push('drill'); }

  // 判断题必须用题目自带的 key，不能按数组下标生成 A/B
  const keyGuard = code.indexOf('x.key != null') >= 0 && code.indexOf('T/F') >= 0;
  console.log('  [' + (keyGuard ? 'PASS' : 'FAIL') + '] 判断题选项 key 回归保护');
  if (!keyGuard) { failures.push('judge-key'); }

  // 前端调用的端点必须都在契约里（v0.1 的 11 个 + v0.5 的 5 个）
  const must = ['/api/lesson-plan', '/api/task-cards', '/api/questions/', '/api/dashboard',
                '/api/dashboard/drill',
                '/api/qa', '/api/quiz', '/api/attempt',
                '/api/topics', '/api/kp-map', '/api/questions/queue',
                '/api/objectives/generate'];
  const missing = must.filter(function (p) { return code.indexOf(p) < 0; });
  console.log('  [' + (missing.length ? 'FAIL' : 'PASS') + '] 端点契约引用齐全' +
              (missing.length ? ' | 缺 ' + missing.join(', ') : ''));
  if (missing.length) { failures.push('endpoints'); }

  // v0.5 课题隔离：内容请求必须带 topic_id，不能只看默认课题
  const topicGuard = code.indexOf("'topic_id=' + encodeURIComponent(state.topicId)") >= 0 &&
                     code.indexOf('topic_id: state.topicId') >= 0;
  console.log('  [' + (topicGuard ? 'PASS' : 'FAIL') + '] 内容请求携带 topic_id 回归保护');
  if (!topicGuard) { failures.push('topic-id'); }

  console.log('-'.repeat(60));
  if (failures.length) {
    console.log('未通过 ' + failures.length + ' 项：' + failures.join('、'));
    process.exit(1);
  }
  console.log('前端冒烟全部通过（' + VIEWS.length + ' 个视图 + 4 项契约）');
})();
