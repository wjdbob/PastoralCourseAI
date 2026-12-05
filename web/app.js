/* 田园校本课程教学智能体 v1.0 · 单页 H5
 * 原生 JS，无框架、无构建、无 CDN。所有数据走同源 /api。
 * 角色路由：#/teacher/plan | cards | topics | kp | review | queue | dashboard
 *           #/student/qa | quiz
 * v0.5：课题库驱动。顶栏选中课题后，备课 / 任务卡 / 组卷 / 答疑全部带 topic_id；
 *       骨架课题（未填充）在内容端点上会被服务端拒绝，前端如实展示「待填充」。
 * v1.0：看板改三级下钻——班级层看小组、小组层看知识点、知识点层看每道题。
 *       层级由请求参数推导，面包屑回退；答疑次数和「看到第几层提示」跟题目并排，
 *       因为「题做错了却一次没问」和「题做对了一节课问八次」是两种不同的没懂。
 */
(function () {
  'use strict';

  var QKEY = 'pcai.outbox.v1';
  var TKEY = 'pcai.topic.v1';
  var MENU = {
    teacher: [
      { id: 'plan', label: '备课生成' },
      { id: 'cards', label: '任务卡与打印' },
      { id: 'topics', label: '课题库' },
      { id: 'kp', label: '跨学段映射' },
      { id: 'review', label: '题目审核' },
      { id: 'queue', label: '候选审核队列' },
      { id: 'dashboard', label: '掌握度看板' }
    ],
    student: [
      { id: 'qa', label: '答疑 · 分级提示' },
      { id: 'quiz', label: '自测 · 即时反馈' }
    ]
  };
  var BANDS = [{ v: '3-4', t: '三—四年级' }, { v: '5-6', t: '五—六年级' },
               { v: '7-9', t: '七—九年级' }];

  var state = {
    role: 'teacher', view: 'plan',
    topics: [], topicId: 'T-TOM-01', topicDetail: null, objective: null,
    kpMap: null, kpBand: '',
    queue: null, queuePick: {}, queueDry: true,
    lesson: null, pending: null, dash: null,
    qa: null, qaLevel: 1,
    quiz: null, picks: {}, quizResult: null,
    by: ''
  };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function opts(list, cur) {
    return list.map(function (o) {
      return '<option value="' + esc(o.v) + '"' + (String(o.v) === String(cur) ? ' selected' : '') +
             '>' + esc(o.t) + '</option>';
    }).join('');
  }
  function toast(msg, isErr) {
    var t = $('toast');
    t.textContent = msg;
    t.className = 'toast show' + (isErr ? ' err' : '');
    setTimeout(function () { t.className = 'toast'; }, 3200);
  }
  function head(title, sub) {
    return '<div class="page-head"><h1>' + esc(title) + '</h1><p>' + esc(sub) + '</p></div>';
  }
  function spin() { return '<div class="spin">正在读取数据…</div>'; }

  /* 课题：顶栏选中后，所有内容请求都带 topic_id，避免跨课题串数据。 */
  function topicOf(code) {
    var list = state.topics || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].code === code) { return list[i]; }
    }
    return null;
  }
  function curTopic() { return topicOf(state.topicId); }
  function isSkeleton() {
    var t = curTopic();
    return !!(t && t.content_status === 'skeleton');
  }
  function withTopic(path) {
    return path + (path.indexOf('?') < 0 ? '?' : '&') +
           'topic_id=' + encodeURIComponent(state.topicId);
  }
  /* 骨架课题的公共提示：不假装能备课，直接告诉他差什么。 */
  function skeletonPanel(title) {
    var t = curTopic() || {};
    var need = (t.fill_required || []).map(function (x) {
      return '<li>' + esc(x) + '</li>';
    }).join('');
    return head(title, '该课题目前只有骨架模板，学生端不可见。') +
      '<div class="callout warn"><strong>' + esc(t.name || t.code) +
      '</strong> 的内容尚未填充，备课 / 任务卡 / 组卷 / 答疑都会被服务端拒绝（409）。' +
      '这不是故障，是刻意不让空模板冒充可用课程。</div>' +
      '<div class="card"><h2>教研组需要补齐</h2><ul class="plain">' + need + '</ul>' +
      '<p class="muted">填写后把 registry.json 的 content_status 改为 filled，并完成实名审核。</p>' +
      '<button type="button" class="btn" data-action="go-topics">去课题库看填充指南</button></div>';
  }
  async function loadTopics() {
    if (state.topics.length) { return state.topics; }
    var d = await api('/api/topics');
    state.topics = (d && d.topics) || [];
    var saved = null;
    try { saved = localStorage.getItem(TKEY); } catch (e) { saved = null; }
    if (saved && topicOf(saved)) { state.topicId = saved; }
    else {
      var filled = state.topics.filter(function (t) { return t.content_status === 'filled'; })[0];
      if (filled) { state.topicId = filled.code; }
    }
    return state.topics;
  }

  async function api(path, opt) {
    var o = opt || {};
    var init = { method: o.method || 'GET', headers: {} };
    if (o.body) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(o.body);
    }
    var res;
    try {
      res = await fetch(path, init);
    } catch (e) {
      throw new Error('网络不可达：' + (e && e.message ? e.message : e));
    }
    var ct = res.headers.get('Content-Type') || '';
    if (ct.indexOf('json') < 0) {
      var txt = await res.text();
      if (!res.ok) { throw new Error('HTTP ' + res.status + ' ' + txt.slice(0, 100)); }
      return { raw: txt };
    }
    var j = await res.json();
    if (!res.ok || j.ok === false) { throw new Error(j.error || ('HTTP ' + res.status)); }
    return j.data;
  }

  function optsOf(q) {
    var o = q.options;
    if (!o) { return []; }
    if (Array.isArray(o)) {
      // 判断题的 key 是 T/F，不是 A/B —— 必须取题目自带的 key，
      // 按数组下标生成字母会把答案提交错，服务端判卷直接失效。
      return o.map(function (x, i) {
        if (typeof x === 'string') {
          return { k: String.fromCharCode(65 + i), v: x };
        }
        var k = x.key != null ? String(x.key) : String.fromCharCode(65 + i);
        var v = x.text != null ? x.text : (x.label != null ? x.label :
                (x.value != null ? x.value : ''));
        return { k: k, v: String(v) };
      });
    }
    if (typeof o === 'object') {
      return Object.keys(o).map(function (k) { return { k: k, v: String(o[k]) }; });
    }
    return [];
  }

  /* ------------------------------------------------------------------ */
  /* 路由与外壳                                                          */
  /* ------------------------------------------------------------------ */
  function parseHash() {
    var m = /^#\/(teacher|student)\/([a-z-]+)$/.exec(location.hash || '');
    if (!m) { return null; }
    var valid = MENU[m[1]].some(function (x) { return x.id === m[2]; });
    return valid ? { role: m[1], view: m[2] } : null;
  }
  function go(role, view) {
    location.hash = '#/' + role + '/' + view;
  }
  function renderShell() {
    var btns = document.querySelectorAll('.role-btn');
    for (var i = 0; i < btns.length; i++) {
      btns[i].classList.toggle('active', btns[i].getAttribute('data-role') === state.role);
    }
    $('side-label').textContent = state.role === 'teacher' ? '教师端' : '学生端';
    $('menu').innerHTML = MENU[state.role].map(function (x) {
      return '<button type="button" class="menu-btn' + (x.id === state.view ? ' active' : '') +
             '" data-view="' + x.id + '">' + esc(x.label) + '</button>';
    }).join('');
    var pick = $('topic-pick');
    if (pick && state.topics.length) {
      pick.innerHTML = state.topics.map(function (t) {
        var tag = t.content_status === 'filled' ? '' : '（待填充）';
        return '<option value="' + esc(t.code) + '"' +
          (t.code === state.topicId ? ' selected' : '') + '>' +
          esc(t.name + tag) + '</option>';
      }).join('');
    }
  }
  var CONTENT_VIEWS = { plan: 1, cards: 1, quiz: 1, qa: 1 };
  async function route() {
    var r = parseHash();
    if (!r) { go('teacher', 'plan'); return; }
    state.role = r.role;
    state.view = r.view;
    renderShell();
    try {
      await loadTopics();
    } catch (e) {
      /* 课题表读不出来时退回单课题模式，不让整页白屏 */
      toast('课题库读取失败：' + String(e.message || e), true);
    }
    renderShell();
    if (CONTENT_VIEWS[state.view] && isSkeleton()) {
      var label = { plan: '备课生成', cards: '任务卡与打印', quiz: '自测 · 即时反馈',
                    qa: '答疑 · 分级提示' }[state.view] || '本页';
      $('main').innerHTML = skeletonPanel(label);
      return;
    }
    renderView();
  }

  var VIEWS = {};
  function renderView() {
    $('main').innerHTML = spin();
    var fn = VIEWS[state.view];
    if (!fn) { $('main').innerHTML = head('未找到页面', '请从左侧菜单选择'); return; }
    Promise.resolve(fn()).catch(function (e) {
      $('main').innerHTML = head('读取失败', String(e.message || e)) +
        '<div class="callout danger">' + esc(String(e.message || e)) + '</div>';
    });
  }

  /* ------------------------------------------------------------------ */
  /* 教师端 · 备课生成                                                    */
  /* ------------------------------------------------------------------ */
  VIEWS.plan = async function () {
    var band = state.planBand || '5-6';
    var period = state.planPeriod || 2;
    $('main').innerHTML = head('备课生成', '骨架锁定版：环节与目标由课题库定，文字由模型填；本节可在页面上直接改。') +
      '<div class="card"><div class="row">' +
        '<label class="field">学段<select id="p-band">' + opts(BANDS, band) + '</select></label>' +
        '<label class="field">课时<select id="p-period">' +
          opts([1, 2, 3, 4].map(function (n) { return { v: n, t: '第 ' + n + ' 课时' }; }), period) +
        '</select></label>' +
        '<button type="button" class="btn primary" data-action="gen-plan">生成三件套</button>' +
        '<button type="button" class="btn" data-action="export-plan"' + (state.lesson ? '' : ' disabled') +
          '>导出已编辑的 JSON</button>' +
      '</div></div>' +
      '<div id="plan-body">' + (state.lesson ? planHtml(state.lesson) : '<div class="empty">点「生成三件套」开始</div>') + '</div>';
  };

  function planHtml(p) {
    var phases = (p.phases || []).map(function (ph, i) {
      return '<tr>' +
        '<td>' + esc(ph.name || ph.phase_id || ('环节 ' + (i + 1))) + '</td>' +
        '<td class="num">' + esc(ph.minutes) + ' 分</td>' +
        '<td>' + esc(ph.place || '') + '</td>' +
        '<td><textarea rows="2" data-edit="activity" data-i="' + i + '">' + esc(ph.activity || '') + '</textarea></td>' +
        '<td><textarea rows="2" data-edit="teacher" data-i="' + i + '">' + esc(ph.teacher || '') + '</textarea></td>' +
        '<td><textarea rows="2" data-edit="student" data-i="' + i + '">' + esc(ph.student || '') + '</textarea></td>' +
      '</tr>';
    }).join('');
    return '<div class="callout info">来源：' + esc(p.source || '骨架基线') +
      '｜目标 ' + ((p.objectives || []).length) + ' 条｜环节 ' + ((p.phases || []).length) +
      ' 个｜合计 ' + esc(p.minutes || 0) + ' 分钟。表格里的内容可直接改，改动只在本页，导出 JSON 后交教研组。</div>' +
      '<div class="card"><h2>' + esc(p.period_title || '教学设计') + '</h2>' +
        '<div class="kv">' + (p.objectives || []).map(function (o) {
          return '<span>' + esc(o.kp_code || '') + ' ' + esc(o.text || o.content || '') + '</span>';
        }).join('') + '</div>' +
        '<h3>环节设计（可编辑）</h3><table><thead><tr><th>环节</th><th>时长</th><th>地点</th>' +
        '<th>活动</th><th>教师</th><th>学生</th></tr></thead><tbody>' + phases + '</tbody></table>' +
        '<h3>板书 / 材料 / 安全</h3><div class="grid-3">' +
          '<div><strong>板书</strong><div>' + esc(p.board_notes || '—') + '</div></div>' +
          '<div><strong>材料</strong><div>' + esc(Array.isArray(p.materials) ? p.materials.join('、') : (p.materials || '—')) + '</div></div>' +
          '<div><strong>安全</strong><div>' + esc(Array.isArray(p.safety) ? p.safety.join('、') : (p.safety || '—')) + '</div></div>' +
        '</div></div>' +
      '<div class="card"><h2>关键问题与难点</h2><div class="grid-2">' +
        '<div><strong>重点</strong><div>' + esc(Array.isArray(p.key_points) ? p.key_points.join('、') : (p.key_points || '—')) + '</div></div>' +
        '<div><strong>难点</strong><div>' + esc(Array.isArray(p.difficult_points) ? p.difficult_points.join('、') : (p.difficult_points || '—')) + '</div></div>' +
      '</div></div>';
  }

  /* ------------------------------------------------------------------ */
  /* 教师端 · 任务卡与打印                                                */
  /* ------------------------------------------------------------------ */
  VIEWS.cards = async function () {
    var band = state.cardBand || '5-6';
    var d = await api(withTopic('/api/task-cards?band=' + encodeURIComponent(band)));
    state.cards = d;
    $('main').innerHTML = head('任务卡与打印', 'A4 单页排版由服务端生成，浏览器只负责打开打印窗口。') +
      '<div class="card"><div class="row">' +
        '<label class="field">学段<select id="c-band">' + opts(BANDS, band) + '</select></label>' +
        '<button type="button" class="btn primary" data-action="print-cards">打开 A4 打印版</button>' +
        '<span class="tag ' + (d.layout_issues && d.layout_issues.length ? 'warn' : 'ok') + '">' +
          (d.layout_issues && d.layout_issues.length ? '排版提醒 ' + d.layout_issues.length + ' 条' : 'A4 单页不溢出') +
        '</span></div></div>' +
      '<div class="card"><h2>' + d.count + ' 张任务卡</h2><table><thead><tr>' +
      '<th>#</th><th>标题</th><th>时长</th><th>知识点</th><th>层级</th></tr></thead><tbody>' +
      d.cards.map(function (c) {
        return '<tr><td class="num">' + esc(c.seq) + '</td><td>' + esc(c.title) + '</td>' +
          '<td class="num">' + esc(c.minutes) + ' 分</td><td>' +
          esc(Array.isArray(c.kp_codes) ? c.kp_codes.join('、') : (c.kp_codes || '—')) +
          '</td><td>' + esc(c.tier || '—') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  };

  /* ------------------------------------------------------------------ */
  /* 教师端 · 课题库（v0.5：6—8 个课题，1 个已填充，其余骨架）             */
  /* ------------------------------------------------------------------ */
  VIEWS.topics = async function () {
    var d = await api('/api/topics');
    state.topics = d.topics || [];
    var s = d.summary || {};
    var rows = state.topics.map(function (t) {
      var filled = t.content_status === 'filled';
      return '<tr' + (t.code === state.topicId ? ' class="picked"' : '') + '>' +
        '<td><strong>' + esc(t.name) + '</strong><div class="muted">' + esc(t.code) + '</div></td>' +
        '<td>' + esc(t.crop) + '</td>' +
        '<td>' + esc(t.season) + ' · ' + esc(t.term) + '</td>' +
        '<td>' + esc((t.bands || []).join(' / ')) + '</td>' +
        '<td><span class="tag ' + (filled ? 'ok' : 'warn') + '">' +
          (filled ? '已填充' : '骨架') + '</span></td>' +
        '<td>' + (t.student_visible ? '<span class="tag ok">学生可见</span>'
                                    : '<span class="tag">未开放</span>') + '</td>' +
        '<td><button class="btn small" data-action="topic-detail" data-code="' + esc(t.code) +
          '">详情</button> ' +
          '<button class="btn small' + (filled ? '' : ' primary') + '" data-action="objective" data-code="' +
          esc(t.code) + '">生成目标卡草案</button></td>' +
        '</tr>';
    }).join('');

    $('main').innerHTML = head('课题库', 'v0.5 里程碑：6—8 个课题。除番茄外均为骨架，' +
        '目标卡与任务卡须教研组按填充指南补齐，系统不代写、不代签。') +
      '<div class="row stats">' +
        '<div class="stat"><b>' + (s.total || 0) + '</b><span>课题总数</span></div>' +
        '<div class="stat"><b>' + (s.filled || 0) + '</b><span>已填充</span></div>' +
        '<div class="stat"><b>' + (s.skeleton || 0) + '</b><span>骨架待填</span></div>' +
        '<div class="stat"><b>' + (s.visible || 0) + '</b><span>学生可见</span></div>' +
      '</div>' +
      '<div class="card"><h2>课题清单</h2><table><thead><tr><th>课题</th><th>作物</th>' +
      '<th>季节 / 学期</th><th>学段</th><th>内容状态</th><th>学生端</th><th>操作</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>' +
      (state.topicDetail ? topicDetailHtml(state.topicDetail) : '') +
      (state.objective ? objectiveHtml(state.objective) : '');
  };

  function topicDetailHtml(det) {
    var t = det.topic || {};
    var body;
    if (t.content_status === 'skeleton') {
      var need = (t.fill_required || []).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('');
      var guide = det.fill_guide || {};
      var gk = Object.keys(guide);
      body = '<div class="callout warn">骨架课题：不能备课 / 组卷 / 答疑，学生端不可见。' +
        '以下事项须教研组填写后，把 registry.json 的 content_status 改为 filled。</div>' +
        '<h3>需补齐事项</h3><ul class="plain">' + need + '</ul>' +
        (gk.length ? '<h3>填充指南</h3><table><thead><tr><th>字段</th><th>怎么填</th></tr></thead><tbody>' +
          gk.map(function (k) {
            var v = guide[k];
            return '<tr><td>' + esc(k) + '</td><td>' + esc(typeof v === 'string' ? v : JSON.stringify(v)) + '</td></tr>';
          }).join('') + '</tbody></table>' : '') +
        '<p class="muted">注意：生成目标卡草案 ≠ 完成填充。草案一律 status=draft、无审核人，' +
        '必须逐条实名审核后才能进入课题文件。</p>';
    } else {
      var card = det.data && det.data.objective_card;
      var objs = ((card && card.objectives) || []).map(function (o) {
        return '<li>' + esc(o.verb || '') + ' ' + esc(o.content || o.text || '') +
          ' <span class="tag">' + esc(o.kp_code || '') + '</span></li>';
      }).join('');
      body = '<h3>目标卡（' + esc(det.band) + '）</h3>' +
        (objs ? '<ul class="plain">' + objs + '</ul>' : '<div class="empty">该学段暂无目标卡</div>') +
        '<p class="muted">已填充课题的目标卡为教研组确认版本，学生端可见。</p>';
    }
    return '<div class="card"><h2>课题详情 · ' + esc(t.name || det.code) + '</h2>' + body +
      '<button type="button" class="btn" data-action="topic-close">收起</button></div>';
  }

  function objectiveHtml(r) {
    var card = r.card || {};
    var objs = (card.objectives || []).map(function (o) {
      return '<li>' + esc(o.verb || '') + ' ' + esc(o.content || '（待填）') +
        ' <span class="tag">' + esc(o.kp_code || '') + '</span>' +
        (o.needs_human ? ' <span class="tag warn">待人工补全</span>' : '') + '</li>';
    }).join('');
    var issues = (r.issues || []).map(function (i) {
      return '<li><span class="tag ' + (i.level === 'blocker' ? 'danger' : 'warn') + '">' +
        esc(i.level) + '</span> ' + esc(i.msg) + '</li>';
    }).join('');
    return '<div class="card"><h2>目标卡草案 · ' + esc((r.topic || {}).name || '') + '</h2>' +
      '<div class="callout info">生成即草案：status=' + esc(card.status || 'draft') +
      '，reviewed_by=' + esc(card.reviewed_by == null ? 'null' : card.reviewed_by) + '</div>' +
      '<div class="callout danger">这份草案 <strong>不是</strong>教学目标，不能直接进备课或学生端；' +
      '须教研组逐条实名审核，且本操作不写回任何课题文件。</div>' +
      '<h3>目标行（' + (card.objectives || []).length + '）</h3>' +
      (objs ? '<ul class="plain">' + objs + '</ul>' : '<div class="empty">没有生成目标行</div>') +
      (issues ? '<h3>校验结果</h3><ul class="plain">' + issues + '</ul>'
              : '<p class="muted">校验无告警。</p>') +
      '<div class="muted">模式：' + esc(r.mode || '') + '｜可发布：' +
      (r.publishable ? '结构上可用（仍须人工审核）' : '否，存在 blocker') + '</div>' +
      '<button type="button" class="btn" data-action="objective-close">收起</button></div>';
  }

  /* ------------------------------------------------------------------ */
  /* 教师端 · 跨学段映射                                                  */
  /* ------------------------------------------------------------------ */
  VIEWS.kp = async function () {
    var d = await api('/api/kp-map' + (state.kpBand ? '?band=' + encodeURIComponent(state.kpBand) : ''));
    state.kpMap = d;
    var chains = d.chains || [];
    var body = chains.map(function (c) {
      var cells = BANDS.map(function (b) {
        var ss = (c.stages || []).filter(function (s) { return s.band === b.v; });
        if (!ss.length) { return '<td class="muted">—（本学段不设）</td>'; }
        return '<td>' + ss.map(function (s) {
          return '<div><span class="tag">' + esc(s.kp_code) + '</span> ' + esc(s.focus || '') + '</div>';
        }).join('') + '</td>';
      }).join('');
      return '<tr><td><strong>' + esc(c.concept) + '</strong><div class="muted">' +
        esc(c.id) + '</div></td>' + cells + '</tr>';
    }).join('');

    $('main').innerHTML = head('知识点跨学段映射', '只描述同一概念在不同学段的进阶深度，不新增知识点。' +
        '学段越界由三档边界判定，映射表本身不做拦截。') +
      '<div class="card"><div class="row">' +
        '<label class="field">只看学段<select id="k-band">' +
          opts([{ v: '', t: '全部学段' }].concat(BANDS), state.kpBand) + '</select></label>' +
        '<button type="button" class="btn" data-action="load-kp">筛选</button>' +
        '<span class="tag">' + chains.length + ' 条链</span>' +
      '</div></div>' +
      '<div class="card"><h2>进阶链条</h2><table><thead><tr><th>概念</th>' +
      BANDS.map(function (b) { return '<th>' + esc(b.t) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + body + '</tbody></table></div>' +
      '<div class="card"><h3>进阶说明</h3>' +
      chains.map(function (c) {
        return '<p><strong>' + esc(c.concept) + '</strong>：' + esc(c.progression || '') +
          '<br><span class="muted">' + esc(c.curriculum_note || '') + '</span></p>';
      }).join('') + '</div>';
  };

  /* ------------------------------------------------------------------ */
  /* 教师端 · 题目审核                                                    */
  /* ------------------------------------------------------------------ */
  VIEWS.review = async function () {
    var d = await api('/api/questions/pending');
    state.pending = d;
    var c = d.counts || {};
    $('main').innerHTML = head('题目审核入库', '审核人真名必须由本人填写，系统不代签；驳回必须写理由。') +
      '<div class="callout warn">此操作会写入题库与留痕日志。当前连接的题库共 ' + d.total +
      ' 道题；这里的按钮是真实写回，不是演示。</div>' +
      '<div class="card"><div class="row">' +
        '<label class="field">审核人真名<input type="text" id="r-by" value="' + esc(state.by) +
          '" placeholder="例如：王景岱" size="18"></label>' +
        '<span class="muted">三数分离：</span>' +
        '<span class="tag">待审 ' + (c.pending || 0) + '</span>' +
        '<span class="tag warn">缺凭据 ' + (c.missing_credential || 0) + '</span>' +
        '<span class="tag danger">未实名 ' + (c.unsigned || 0) + '</span>' +
      '</div></div>' +
      '<div class="card"><h2>待审 / 未实名清单</h2>' +
      (d.pending.length || d.unsigned.length
        ? '<table><thead><tr><th>编号</th><th>学段 / 知识点</th><th>题干</th><th>状态</th><th>审核人</th><th>操作</th></tr></thead><tbody>' +
          (d.pending.length ? d.pending : d.unsigned).slice(0, 40).map(function (q) {
            var acts = q.status === 'approved'
              ? '<button class="btn small" data-action="review" data-act="sign" data-qid="' + esc(q.id) + '">补签实名</button>'
              : '<button class="btn small primary" data-action="review" data-act="approve" data-qid="' + esc(q.id) + '">通过</button> ' +
                '<button class="btn small danger" data-action="review" data-act="reject" data-qid="' + esc(q.id) + '">驳回</button>';
            return '<tr><td>' + esc(q.id) + '</td><td>' + esc(q.band) + ' / ' + esc(q.kp) + '</td>' +
              '<td>' + esc(q.stem) + '</td><td>' + esc(q.status) + '</td><td>' + esc(q.reviewed_by || '—') +
              '</td><td>' + acts + '</td></tr>';
          }).join('') + '</tbody></table>'
        : '<div class="empty">没有待审或未实名的题</div>') +
      '<h3>驳回理由（选「驳回」时必填）</h3><textarea id="r-note" rows="2" placeholder="写清楚为什么驳回"></textarea>' +
      '</div>';
  };

  /* ------------------------------------------------------------------ */
  /* 教师端 · 候选审核队列（round2 的 97 道，独立留痕，不写回主题库）        */
  /* ------------------------------------------------------------------ */
  VIEWS.queue = async function () {
    var qs = [];
    if (state.queueBand) { qs.push('band=' + encodeURIComponent(state.queueBand)); }
    if (state.queueStatus) { qs.push('status=' + encodeURIComponent(state.queueStatus)); }
    qs.push('limit=100');
    var d = await api('/api/questions/queue?' + qs.join('&'));
    state.queue = d;
    var items = d.items || [];
    var c = d.counts || {};
    var picked = Object.keys(state.queuePick).filter(function (k) { return state.queuePick[k]; });

    var rows = items.map(function (q) {
      return '<tr>' +
        '<td><input type="checkbox" data-pickq="' + esc(q.id) + '"' +
          (state.queuePick[q.id] ? ' checked' : '') + '></td>' +
        '<td>' + esc(q.id) + '</td>' +
        '<td>' + esc(q.band) + ' / ' + esc(q.kp) + '</td>' +
        '<td>' + esc(q.stem) + '</td>' +
        '<td><span class="tag ' + (q.status === 'approved' ? 'ok' :
          (q.status === 'rejected' ? 'danger' : 'warn')) + '">' + esc(q.status) + '</span></td>' +
        '<td>' + esc(q.reviewed_by || '—') + '</td>' +
        '</tr>';
    }).join('');

    $('main').innerHTML = head('候选审核队列', 'round2 的 97 道候选题。队列动作只写独立留痕，' +
        '不写回 assess/questions.json —— 主题库仍保持 107 道全实名，C17 不重开。') +
      '<div class="callout warn">这里的「通过」<strong>不会</strong>让题目立刻能组卷。' +
      '真正入库需要走「题目审核」页对主题库操作，并逐题实名签字。</div>' +
      '<div class="card"><div class="row">' +
        '<label class="field">学段<select id="q-band2">' +
          opts([{ v: '', t: '全部' }].concat(BANDS), state.queueBand || '') + '</select></label>' +
        '<label class="field">状态<select id="q-status">' +
          opts([{ v: '', t: '全部' }, { v: 'pending', t: '待审' },
                { v: 'approved', t: '已通过' }, { v: 'rejected', t: '已驳回' }],
               state.queueStatus || '') + '</select></label>' +
        '<button type="button" class="btn" data-action="load-queue">筛选</button>' +
        '<span class="tag">共 ' + (d.total || 0) + '</span>' +
        '<span class="tag warn">待审 ' + (c.pending || 0) + '</span>' +
        '<span class="tag ok">通过 ' + (c.approved || 0) + '</span>' +
        '<span class="tag danger">驳回 ' + (c.rejected || 0) + '</span>' +
      '</div></div>' +
      '<div class="card"><h2>候选清单（第 1—' + items.length + ' 条，共 ' + (d.total || 0) + '）</h2>' +
      (items.length ? '<table><thead><tr><th></th><th>编号</th><th>学段 / 知识点</th>' +
        '<th>题干</th><th>状态</th><th>审核人</th></tr></thead><tbody>' + rows + '</tbody></table>'
        : '<div class="empty">当前筛选没有候选题</div>') +
      '</div>' +
      '<div class="card"><h2>提交审核</h2>' +
        '<div class="row">' +
          '<label class="field">审核人真名<input type="text" id="q-by" value="' + esc(state.by) +
            '" placeholder="例如：王景岱" size="18"></label>' +
          '<label class="field">驳回理由<input type="text" id="q-note" placeholder="驳回时必填" size="28"></label>' +
          '<label class="field"><span><input type="checkbox" id="q-dry"' +
            (state.queueDry ? ' checked' : '') + '> 干跑（只预览，不落留痕）</span></label>' +
        '</div>' +
        '<div class="row">' +
          '<button type="button" class="btn" data-action="queue-all">全选本页</button>' +
          '<button type="button" class="btn" data-action="queue-clear">清空选择</button>' +
          '<button type="button" class="btn primary" data-action="queue-review" data-act="approve">通过所选（' +
            picked.length + '）</button>' +
          '<button type="button" class="btn danger" data-action="queue-review" data-act="reject">驳回所选</button>' +
        '</div>' +
        '<p class="muted">「全选本页」最多 100 条；真实提交前建议先干跑核对条数。</p>' +
      '</div>' +
      (state.queueResult ? queueResultHtml(state.queueResult) : '');
  };

  function queueResultHtml(r) {
    var recs = r.records || [];
    return '<div class="card"><h2>上次提交结果</h2>' +
      '<div class="callout ' + (r.dry ? 'info' : 'ok') + '">动作 ' + esc(r.action) +
      '｜审核人 ' + esc(r.by || '—') + '｜' + (r.dry ? '干跑，未落留痕' : '已写独立留痕') +
      '｜' + recs.length + ' 条</div>' +
      '<pre>' + esc(JSON.stringify(recs.slice(0, 5), null, 2)) + '</pre></div>';
  }

  /* ------------------------------------------------------------------ */
  /* 教师端 · 掌握度看板（v1.0：班级 → 小组 → 知识点 三级下钻）              */
  /* ------------------------------------------------------------------ */
  async function drill(cid, grp, kp) {
    var p = '/api/dashboard/drill?class_id=' + encodeURIComponent(cid);
    if (grp) { p += '&grp_id=' + encodeURIComponent(grp); }
    if (kp) { p += '&kp=' + encodeURIComponent(kp); }
    try { return await api(withTopic(p)); } catch (e) { return null; }
  }

  function _pct(v) {
    return (v == null) ? '—' : Math.round(v * 100) + '%';
  }

  function _cell(v) {
    return (v == null) ? '—' : esc(v);
  }

  /* 面包屑：最后一级是当前所在，不可点；前面几级点回去。 */
  function _crumb(dr) {
    var bs = dr.breadcrumb || [];
    return bs.map(function (b, i) {
      var label = esc(b.label || b.key || '—');
      if (i === bs.length - 1) { return '<b>' + label + '</b>'; }
      var g = (b.level === 'class') ? '' : (b.key || '');
      return '<button class="btn small" data-action="drill-up" data-level="' +
        esc(b.level) + '" data-grp="' + esc(g) + '">' + label + '</button>';
    }).join(' <span class="muted">›</span> ');
  }

  function _drillTable(dr) {
    var rows = dr.rows || [];
    if (!rows.length) { return '<div class="empty">这一层没有数据</div>'; }

    if (dr.level === 'class') {
      return '<table><thead><tr><th>小组</th><th>知识点数</th><th>正确 / 已批</th>' +
        '<th>作答率</th><th>档位</th><th>未掌握的知识点</th><th></th></tr></thead><tbody>' +
        rows.map(function (r) {
          return '<tr><td>' + esc(r.grp_id) + '</td><td>' + _cell(r.kp_count) + '</td>' +
            '<td>' + _cell(r.correct) + ' / ' + _cell(r.graded) + '</td>' +
            '<td>' + _pct(r.answer_rate) + '</td>' +
            '<td>' + esc(r.level_name) + '</td>' +
            '<td>' + ((r.weak_kp && r.weak_kp.length) ? esc(r.weak_kp.join('、')) : '—') + '</td>' +
            '<td><button class="btn small" data-action="drill" data-grp="' +
              esc(r.grp_id) + '">看知识点</button></td></tr>';
        }).join('') + '</tbody></table>';
    }

    if (dr.level === 'group') {
      return '<table><thead><tr><th>知识点</th><th>正确 / 已批</th><th>作答率</th>' +
        '<th>档位</th><th>答疑次数</th><th>看到第 2 层提示</th><th></th></tr></thead><tbody>' +
        rows.map(function (r) {
          return '<tr><td>' + esc(r.kp) + '</td>' +
            '<td>' + _cell(r.correct) + ' / ' + _cell(r.graded) + '</td>' +
            '<td>' + _pct(r.answer_rate) + '</td>' +
            '<td>' + esc(r.level_name) + '</td>' +
            '<td>' + _cell(r.qa_n) + '</td>' +
            '<td>' + _pct(r.qa_l2plus_rate) + '</td>' +
            '<td><button class="btn small" data-action="drill" data-grp="' +
              esc(dr.grp_id) + '" data-kp="' + esc(r.kp) + '">看题目</button></td></tr>';
        }).join('') + '</tbody></table>';
    }

    return '<table><thead><tr><th>题号</th><th>题干</th><th>正确 / 已批</th>' +
      '<th>正确率</th><th>平均用时</th><th>档位</th></tr></thead><tbody>' +
      rows.map(function (r) {
        return '<tr><td>' + esc(r.question_id) + '</td>' +
          '<td>' + esc(r.stem || '—') + (r.type === 'short' ? ' <span class="tag">主观</span>' : '') + '</td>' +
          '<td>' + _cell(r.correct) + ' / ' + _cell(r.graded) + '</td>' +
          '<td>' + _pct(r.acc) + '</td>' +
          '<td>' + (r.avg_sec == null ? '—' : r.avg_sec + ' 秒') + '</td>' +
          '<td>' + esc(r.level_name) + '</td></tr>';
      }).join('') + '</tbody></table>';
  }

  VIEWS.dashboard = async function () {
    var cid = state.classId || 'C506-01';
    var d = await api(withTopic('/api/dashboard?class_id=' + encodeURIComponent(cid)));
    state.dash = d;

    // 下钻路径跟着 state 走，否则每次 renderView 都会被拉回班级层
    var path = state.drillPath || { cid: cid, grp: '', kp: '' };
    if (path.cid !== cid) { path = { cid: cid, grp: '', kp: '' }; }
    state.drillPath = path;
    var dr = await drill(cid, path.grp, path.kp);

    var leg = path.kp ? '知识点层' : (path.grp ? '小组层' : '班级层');
    $('main').innerHTML = head('教师掌握度看板',
        '班级 → 小组 → 知识点，不含个人标识。班级层报的是小组整体，' +
        '「一组人平均还行、其实有一个组全没懂」只有下钻才看得见。') +
      '<div class="card"><div class="row">' +
        '<label class="field">班级码<input type="text" id="d-class" value="' + esc(cid) + '" size="14"></label>' +
        '<button type="button" class="btn primary" data-action="load-dash">刷新看板</button>' +
        '<span class="tag">' + esc(leg) + '</span>' +
      '</div></div>' +
      '<div class="card"><h2>薄弱知识点 Top3</h2>' +
      (d.weak_kp.length ? '<div class="kv">' + d.weak_kp.map(function (w) {
        return '<span>' + esc(w.kp || w.name || JSON.stringify(w)) + '</span>';
      }).join('') + '</div>' : '<div class="empty">样本不足，暂无薄弱点</div>') + '</div>' +
      '<div class="card"><h2>逐级下钻</h2>' +
      (dr
        ? '<div class="row">' + _crumb(dr) + '</div>' + _drillTable(dr) +
          '<p class="muted">' + esc(dr.next) + '｜' + esc(dr.privacy) + '</p>'
        : '<div class="empty">这个班级还没有派发记录，看板无数据</div>') +
      '</div>' +
      '<div class="card"><details><summary>小组 × 知识点全表（平铺，便于对照）</summary>' +
      (d.mastery.length ? '<table><thead><tr><th>小组</th><th>知识点</th><th>正确 / 已批</th><th>作答率</th><th>档位</th><th></th></tr></thead><tbody>' +
        d.mastery.map(function (r) {
          var acc = Number(r.acc == null ? (r.correct_rate == null ? 0 : r.correct_rate) : r.acc);
          return '<tr><td>' + esc(r.grp_id || r.group || '—') + '</td><td>' + esc(r.kp || '—') + '</td>' +
            '<td>' + esc(r.correct == null ? '—' : r.correct) + ' / ' + esc(r.graded == null ? '—' : r.graded) + '</td>' +
            '<td>' + esc(r.answer_rate == null ? '—' : r.answer_rate) + '</td><td>' + esc(r.level || r.band || '—') + '</td>' +
            '<td><div class="heat"><i style="width:' + Math.max(0, Math.min(100, Math.round(acc * 100))) + '%"></i></div></td></tr>';
        }).join('') + '</tbody></table>' : '<div class="empty">暂无作答数据</div>') + '</details></div>' +
      '<div class="card"><h2>错项分布与答疑信号</h2><div class="grid-2">' +
        '<div><strong>错项分布</strong><pre>' + esc(JSON.stringify(d.distractor || [], null, 2)) + '</pre></div>' +
        '<div><strong>答疑信号</strong><pre>' + esc(JSON.stringify(d.signals || [], null, 2)) + '</pre></div>' +
      '</div></div>' +
      '<div class="card"><details><summary>查看原始 markdown 看板</summary><pre>' +
        esc(d.markdown || '') + '</pre></details></div>';
  };

  /* ------------------------------------------------------------------ */
  /* 学生端 · 答疑（三级提示点击展开）                                     */
  /* ------------------------------------------------------------------ */
  VIEWS.qa = function () {
    $('main').innerHTML = head('答疑 · 分级提示', '一次生成三级提示，点「还是不会」逐级展开；安全类问题一律转教师，不给答案。') +
      '<div class="card"><div class="row">' +
        '<label class="field" style="flex:1;min-width:260px">你的问题<textarea id="q-text" rows="2" placeholder="例如：为什么番茄开花了不结果"></textarea></label>' +
        '<label class="field">学段<select id="q-band">' + opts(BANDS, '5-6') + '</select></label>' +
        '<button type="button" class="btn" id="voice-btn" data-action="voice">语音输入</button>' +
        '<button type="button" class="btn primary" data-action="ask">提问</button>' +
      '</div><div class="muted">语音输入用浏览器自带识别，只在 Chrome / Edge 等支持 Web Speech API 的浏览器可用；' +
        '不上传录音，转写结果直接填进输入框，可先改再提问。</div></div><div id="qa-body">' +
      (state.qa ? qaHtml(state.qa, state.qaLevel) : '<div class="empty">输入问题开始</div>') + '</div>';
  };

  function qaHtml(a, level) {
    var hs = (a.hints && a.hints.hints) || [];
    var typeTag = { fact: '事实类', concept: '概念类', operation: '操作类', safety: '安全类' }[a.type] || a.type;
    var out = '<div class="card"><div class="row">' +
      '<span class="tag">' + esc(typeTag) + '</span>' +
      '<span class="tag ' + (a.risk_level === 'block' ? 'danger' : (a.risk_level === 'confirm' ? 'warn' : 'ok')) +
        '">风险 ' + esc(a.risk_level) + '</span>' +
      (a.transfer ? '<span class="tag danger">需转教师</span>' : '') + '</div>';
    if (a.type === 'safety' || (a.transfer && !hs.length)) {
      out += '<div class="callout danger" style="margin-top:12px">' + esc(a.reply || a.text) +
        '<br>这类问题需要老师当面判断，我不给答案。</div>';
    } else {
      out += '<h2 style="margin-top:12px">' + esc(a.reply || a.text) + '</h2>';
      for (var i = 0; i < Math.min(level, hs.length); i++) {
        out += '<div class="hint"><div class="lv">L' + hs[i].level + ' · ' + esc(hs[i].focus || '提示') +
               '</div>' + esc(hs[i].text) + '</div>';
      }
      if (level < hs.length) {
        out += '<button type="button" class="btn" data-action="unlock" data-level="' + (level + 1) +
               '">还是不会，看 L' + (level + 1) + '</button>';
      } else if (hs.length) {
        out += '<div class="muted">已展开到最后一级。还不懂就请老师过来。</div>';
      }
    }
    return out + '</div>';
  }

  /* ------------------------------------------------------------------ */
  /* 学生端 · 自测与即时反馈                                              */
  /* ------------------------------------------------------------------ */
  VIEWS.quiz = function () {
    $('main').innerHTML = head('自测 · 即时反馈', '题目不含答案，判卷在服务端完成；断网时作答会暂存，恢复后自动补传。') +
      '<div class="card"><div class="row">' +
        '<label class="field">学段<select id="z-band">' + opts(BANDS, '5-6') + '</select></label>' +
        '<label class="field">题量<select id="z-n">' + opts([{ v: 8, t: '8 题' }, { v: 10, t: '10 题' }], 8) + '</select></label>' +
        '<button type="button" class="btn primary" data-action="new-quiz">开始组卷</button>' +
        '<button type="button" class="btn" data-action="flush-outbox">补传离线作答</button>' +
        '<span class="muted" id="outbox-n"></span>' +
      '</div></div><div id="quiz-body">' +
      (state.quiz ? quizHtml(state.quiz, state.quizResult) : '<div class="empty">点「开始组卷」</div>') + '</div>';
    updateOutbox();
  };

  function quizHtml(z, result) {
    var qs = z.questions || [];
    var out = '<div class="callout info">卷号 ' + esc(z.issue_id) + '｜共 ' + qs.length +
      ' 题｜预计 ' + Math.round((z.paper && z.paper.est_sec || 0) / 60) +
      ' 分钟｜答案由服务端保管，本页不下发。</div>';
    qs.forEach(function (q, i) {
      var choices = optsOf(q);
      out += '<div class="qbox"><div class="stem">' + (i + 1) + '. ' + esc(q.stem) +
        ' <span class="tag">' + esc(q.kp) + '</span></div>';
      if (choices.length) {
        choices.forEach(function (c) {
          out += '<label class="opt"><input type="radio" name="q-' + i + '" value="' + esc(c.k) +
            '" data-pick="' + i + '">' + esc(c.k) + '. ' + esc(c.v) + '</label>';
        });
      } else {
        out += '<label class="opt">作答<input type="text" data-pick-text="' + i + '" placeholder="填空 / 简答"></label>';
      }
      if (result && result[i]) {
        var r = result[i];
        out += '<div class="callout ' + (r.graded === false ? 'warn' : (r.is_correct ? 'ok' : 'danger')) +
          '" style="margin-top:10px;margin-bottom:0">' +
          (r.graded === false ? '已提交，主观题待老师批改' :
            (r.is_correct ? '答对了' : '再想想，或问老师')) +
          (r.dedup ? '（重复提交，未重复计分）' : '') + '</div>';
      }
      out += '</div>';
    });
    out += '<div class="row end"><button type="button" class="btn primary" data-action="submit-quiz"' +
      (result ? ' disabled' : '') + '>提交整卷</button></div>';
    return out;
  }

  /* ------------------------------------------------------------------ */
  /* 离线队列（浏览器侧 Outbox，对齐 C19 的幂等补传思路）                  */
  /* ------------------------------------------------------------------ */
  function queueLoad() {
    try { return JSON.parse(localStorage.getItem(QKEY) || '[]'); } catch (e) { return []; }
  }
  function queueSave(list) { localStorage.setItem(QKEY, JSON.stringify(list)); }
  function queuePush(body) {
    var list = queueLoad();
    list.push({ uid: 'web-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8), body: body });
    queueSave(list);
    updateOutbox();
  }
  function updateOutbox() {
    var el = $('outbox-n');
    if (el) { el.textContent = '待补传 ' + queueLoad().length + ' 条'; }
  }
  async function flushOutbox(silent) {
    var list = queueLoad();
    if (!list.length) { if (!silent) { toast('没有待补传的作答'); } return 0; }
    var left = [], done = 0;
    for (var i = 0; i < list.length; i++) {
      try {
        await api('/api/attempt', { method: 'POST', body: list[i].body });
        done++;
      } catch (e) {
        left.push(list[i]);
      }
    }
    queueSave(left);
    updateOutbox();
    if (!silent) { toast('补传完成：成功 ' + done + ' 条，仍待传 ' + left.length + ' 条'); }
    return done;
  }

  /* ------------------------------------------------------------------ */
  /* 语音输入骨架（Web Speech API，浏览器自带，不引第三方 SDK）             */
  /* ------------------------------------------------------------------ */
  function startVoice() {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      toast('当前浏览器不支持语音识别，请用 Chrome / Edge，或直接打字', true);
      return;
    }
    var btn = $('voice-btn');
    var rec = new SR();
    rec.lang = 'zh-CN';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = function (ev) {
      var txt = (ev.results && ev.results[0] && ev.results[0][0] || {}).transcript || '';
      var box = $('q-text');
      if (box && txt) { box.value = (box.value ? box.value + ' ' : '') + txt; }
      if (txt) { toast('已转写：' + txt); }
    };
    rec.onerror = function (ev) {
      toast('语音识别失败：' + ((ev && ev.error) || '未知原因'), true);
    };
    rec.onend = function () {
      if (btn) { btn.disabled = false; btn.textContent = '语音输入'; }
    };
    if (btn) { btn.disabled = true; btn.textContent = '正在听…'; }
    try {
      rec.start();
    } catch (e) {
      if (btn) { btn.disabled = false; btn.textContent = '语音输入'; }
      toast('无法启动语音识别：' + String(e.message || e), true);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 事件                                                                */
  /* ------------------------------------------------------------------ */
  document.addEventListener('click', async function (ev) {
    var el = ev.target.closest('[data-role], [data-view], [data-action]');
    if (!el) { return; }
    var role = el.getAttribute('data-role');
    if (role) { go(role, MENU[role][0].id); return; }
    var view = el.getAttribute('data-view');
    if (view) { go(state.role, view); return; }

    var act = el.getAttribute('data-action');
    try {
      if (act === 'gen-plan') {
        state.planBand = $('p-band').value;
        state.planPeriod = Number($('p-period').value);
        state.lesson = await api('/api/lesson-plan', {
          method: 'POST', body: { band: state.planBand, period: state.planPeriod,
                                  topic_id: state.topicId }
        });
        renderView();
        toast('三件套已生成');
      } else if (act === 'export-plan') {
        if (!state.lesson) { return; }
        var blob = new Blob([JSON.stringify(state.lesson, null, 2)], { type: 'application/json' });
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'lesson-plan-' + state.planBand + '-p' + state.planPeriod + '.json';
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
        toast('已导出 JSON（改动在本页，不写回服务端）');
      } else if (act === 'print-cards') {
        window.open('/api/task-cards/all/print?band=' +
                    encodeURIComponent($('c-band').value) +
                    '&topic_id=' + encodeURIComponent(state.topicId), '_blank');
      } else if (act === 'review') {
        state.by = $('r-by').value.trim();
        var body = { action: el.getAttribute('data-act'), by: state.by, note: $('r-note').value.trim() };
        await api('/api/questions/' + encodeURIComponent(el.getAttribute('data-qid')) + '/review',
                  { method: 'POST', body: body });
        toast('审核已写回：' + body.action);
        renderView();
      } else if (act === 'load-dash') {
        state.classId = $('d-class').value.trim() || 'C506-01';
        state.drillPath = null;       // 换了班级就回到班级层，别停在上一个班的某个知识点上
        renderView();
      } else if (act === 'drill') {
        state.drillPath = { cid: state.classId || 'C506-01',
                            grp: el.getAttribute('data-grp') || '',
                            kp: el.getAttribute('data-kp') || '' };
        renderView();
      } else if (act === 'drill-up') {
        var upLv = el.getAttribute('data-level');
        state.drillPath = { cid: state.classId || 'C506-01',
                            grp: (upLv === 'class') ? '' : (el.getAttribute('data-grp') || ''),
                            kp: '' };
        renderView();
      } else if (act === 'ask') {
        var q = $('q-text').value.trim();
        if (!q) { toast('先写问题', true); return; }
        state.qa = await api('/api/qa', {
          method: 'POST', body: { question: q, band: $('q-band').value,
                                  class_id: 'C506-01', grp_id: 'G01',
                                  topic_id: state.topicId }
        });
        state.qaLevel = 1;
        renderView();
      } else if (act === 'unlock') {
        var lv = Number(el.getAttribute('data-level'));
        await api('/api/qa/' + encodeURIComponent(state.qa.qa_id) + '/unlock',
                  { method: 'POST', body: { level: lv } });
        state.qaLevel = lv;
        renderView();
      } else if (act === 'new-quiz') {
        state.picks = {};
        state.quizResult = null;
        state.quiz = await api(withTopic('/api/quiz?band=' +
                               encodeURIComponent($('z-band').value) +
                               '&n=' + encodeURIComponent($('z-n').value)));
        renderView();
      } else if (act === 'submit-quiz') {
        var qs = state.quiz.questions || [];
        var result = {};
        for (var i = 0; i < qs.length; i++) {
          var picked = document.querySelector('[data-pick="' + i + '"]:checked');
          var textEl = document.querySelector('[data-pick-text="' + i + '"]');
          var val = picked ? picked.value : (textEl ? textEl.value.trim() : '');
          if (!val) { continue; }
          var body2 = { issue_id: state.quiz.issue_id, qid: qs[i].qid,
                        answer: val, duration_ms: 1000 };
          try {
            result[i] = await api('/api/attempt', { method: 'POST', body: body2 });
          } catch (e) {
            queuePush(body2);
            result[i] = { graded: false, offline: true };
          }
        }
        state.quizResult = result;
        renderView();
        toast(queueLoad().length ? '部分作答已暂存，恢复网络后自动补传' : '整卷已提交');
      } else if (act === 'flush-outbox') {
        await flushOutbox(false);
      } else if (act === 'go-topics') {
        go('teacher', 'topics');
      } else if (act === 'topic-detail') {
        var code = el.getAttribute('data-code');
        var band = state.planBand || '5-6';
        state.objective = null;
        state.topicDetail = await api('/api/topics/' + encodeURIComponent(code) +
                                      '?band=' + encodeURIComponent(band));
        state.topicDetail.code = code;
        state.topicDetail.band = band;
        renderView();
      } else if (act === 'topic-close') {
        state.topicDetail = null;
        renderView();
      } else if (act === 'objective') {
        var oc = el.getAttribute('data-code');
        state.topicDetail = null;
        state.objective = await api('/api/objectives/generate', {
          method: 'POST', body: { topic_id: oc, band: state.planBand || '5-6' }
        });
        toast('已生成草案（draft，未审核，不写回）');
        renderView();
      } else if (act === 'objective-close') {
        state.objective = null;
        renderView();
      } else if (act === 'load-kp') {
        state.kpBand = $('k-band').value;
        renderView();
      } else if (act === 'load-queue') {
        state.queueBand = $('q-band2').value;
        state.queueStatus = $('q-status').value;
        state.queuePick = {};
        renderView();
      } else if (act === 'queue-all') {
        (state.queue && state.queue.items || []).forEach(function (q) { state.queuePick[q.id] = true; });
        renderView();
      } else if (act === 'queue-clear') {
        state.queuePick = {};
        renderView();
      } else if (act === 'queue-review') {
        var pick = Object.keys(state.queuePick).filter(function (k) { return state.queuePick[k]; });
        if (!pick.length) { toast('先勾选候选题', true); return; }
        state.by = $('q-by').value.trim();
        var payload = {
          action: el.getAttribute('data-act'),
          qids: pick,
          by: state.by,
          note: $('q-note').value.trim(),
          dry: $('q-dry').checked
        };
        state.queueResult = await api('/api/questions/queue/review',
                                      { method: 'POST', body: payload });
        state.queueResult.dry = payload.dry;
        toast(payload.dry ? '干跑完成，未落留痕' : '已写独立留痕（主题库未动）');
        renderView();
      } else if (act === 'voice') {
        startVoice();
      }
    } catch (e) {
      toast(String(e.message || e), true);
    }
  });

  document.addEventListener('input', function (ev) {
    var t = ev.target;
    if (t.hasAttribute && t.hasAttribute('data-edit') && state.lesson) {
      var i = Number(t.getAttribute('data-i'));
      var f = t.getAttribute('data-edit');
      if (state.lesson.phases && state.lesson.phases[i]) {
        state.lesson.phases[i][f] = t.value;
      }
    }
  });
  document.addEventListener('change', function (ev) {
    var t = ev.target;
    if (t.hasAttribute && t.hasAttribute('data-pick')) {
      state.picks[t.getAttribute('data-pick')] = t.value;
    }
    if (t.hasAttribute && t.hasAttribute('data-pickq')) {
      state.queuePick[t.getAttribute('data-pickq')] = !!t.checked;
    }
    if (t.id === 'topic-pick') {
      state.topicId = t.value;
      try { localStorage.setItem(TKEY, t.value); } catch (e) { /* 隐私模式忽略 */ }
      /* 换课题后旧的备课稿与卷子都失效，避免拿番茄的稿子当成别的课题 */
      state.lesson = null;
      state.quiz = null;
      state.quizResult = null;
      state.topicDetail = null;
      state.objective = null;
      route();
    }
  });

  function setNet() {
    var on = navigator.onLine;
    $('net').classList.toggle('off', !on);
    $('net-text').textContent = on ? '在线' : '离线 · 作答会暂存';
    if (on) { flushOutbox(true); }
  }
  window.addEventListener('online', setNet);
  window.addEventListener('offline', setNet);
  window.addEventListener('hashchange', route);

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('sw.js').catch(function () { /* 不支持时静默降级 */ });
  }
  setNet();
  route();
})();
