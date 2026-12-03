/* 田园校本课程教学智能体 v0.1 · 单页 H5
 * 原生 JS，无框架、无构建、无 CDN。所有数据走同源 /api。
 * 角色路由：#/teacher/plan | cards | review | dashboard
 *           #/student/qa | quiz
 */
(function () {
  'use strict';

  var QKEY = 'pcai.outbox.v1';
  var MENU = {
    teacher: [
      { id: 'plan', label: '备课生成' },
      { id: 'cards', label: '任务卡与打印' },
      { id: 'review', label: '题目审核' },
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
  }
  function route() {
    var r = parseHash();
    if (!r) { go('teacher', 'plan'); return; }
    state.role = r.role;
    state.view = r.view;
    renderShell();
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
    var d = await api('/api/task-cards?band=' + encodeURIComponent(band));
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
  /* 教师端 · 掌握度看板                                                  */
  /* ------------------------------------------------------------------ */
  VIEWS.dashboard = async function () {
    var cid = state.classId || 'C506-01';
    var d = await api('/api/dashboard?class_id=' + encodeURIComponent(cid));
    state.dash = d;
    $('main').innerHTML = head('教师掌握度看板', '班级 → 小组 → 知识点，不含个人标识；错项分布比正确率更能指向误解。') +
      '<div class="card"><div class="row">' +
        '<label class="field">班级码<input type="text" id="d-class" value="' + esc(cid) + '" size="14"></label>' +
        '<button type="button" class="btn primary" data-action="load-dash">刷新看板</button>' +
      '</div></div>' +
      '<div class="card"><h2>薄弱知识点 Top3</h2>' +
      (d.weak_kp.length ? '<div class="kv">' + d.weak_kp.map(function (w) {
        return '<span>' + esc(w.kp || w.name || JSON.stringify(w)) + '</span>';
      }).join('') + '</div>' : '<div class="empty">样本不足，暂无薄弱点</div>') + '</div>' +
      '<div class="card"><h2>小组 × 知识点掌握度</h2>' +
      (d.mastery.length ? '<table><thead><tr><th>小组</th><th>知识点</th><th>正确 / 已批</th><th>作答率</th><th>档位</th><th></th></tr></thead><tbody>' +
        d.mastery.map(function (r) {
          var acc = Number(r.acc == null ? (r.correct_rate == null ? 0 : r.correct_rate) : r.acc);
          return '<tr><td>' + esc(r.grp_id || r.group || '—') + '</td><td>' + esc(r.kp || '—') + '</td>' +
            '<td>' + esc(r.correct == null ? '—' : r.correct) + ' / ' + esc(r.graded == null ? '—' : r.graded) + '</td>' +
            '<td>' + esc(r.answer_rate == null ? '—' : r.answer_rate) + '</td><td>' + esc(r.level || r.band || '—') + '</td>' +
            '<td><div class="heat"><i style="width:' + Math.max(0, Math.min(100, Math.round(acc * 100))) + '%"></i></div></td></tr>';
        }).join('') + '</tbody></table>' : '<div class="empty">暂无作答数据</div>') + '</div>' +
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
        '<button type="button" class="btn primary" data-action="ask">提问</button>' +
      '</div></div><div id="qa-body">' +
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
          method: 'POST', body: { band: state.planBand, period: state.planPeriod }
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
        window.open('/api/task-cards/all/print?band=' + encodeURIComponent($('c-band').value), '_blank');
      } else if (act === 'review') {
        state.by = $('r-by').value.trim();
        var body = { action: el.getAttribute('data-act'), by: state.by, note: $('r-note').value.trim() };
        await api('/api/questions/' + encodeURIComponent(el.getAttribute('data-qid')) + '/review',
                  { method: 'POST', body: body });
        toast('审核已写回：' + body.action);
        renderView();
      } else if (act === 'load-dash') {
        state.classId = $('d-class').value.trim() || 'C506-01';
        renderView();
      } else if (act === 'ask') {
        var q = $('q-text').value.trim();
        if (!q) { toast('先写问题', true); return; }
        state.qa = await api('/api/qa', {
          method: 'POST', body: { question: q, band: $('q-band').value,
                                  class_id: 'C506-01', grp_id: 'G01' }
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
        state.quiz = await api('/api/quiz?band=' + encodeURIComponent($('z-band').value) +
                               '&n=' + encodeURIComponent($('z-n').value));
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
