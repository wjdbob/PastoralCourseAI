# -*- coding: utf-8 -*-
"""API 业务逻辑：技术方案 §4 的 11 个端点，全部映射到现有模块。

设计要点：

- **零第三方依赖**，只用标准库；CI 里 openpyxl / pg8000 都不装，这里也不许装。
- **不重写业务**：备课、答疑、组卷、判卷、看板、审核都调原有模块，
  API 层只做「取数据 → 组装 → 脱敏」。
- **学生端脱敏**：GET /api/quiz 返回的题目不含答案键与错项诊断；
  POST /api/attempt 的判卷只认服务端 grade，客户端传 is_correct 会被忽略。
- **dispatch 与 HTTP 解耦**：返回 (status, bytes, content_type)，
  server.py 只负责编解码，selftest 可直接调用，也能起真端口验网络层。
"""
from __future__ import annotations

import io
import json
import os
import re
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSON_CTYPE = "application/json; charset=utf-8"

# 学生端可见字段白名单。答案键 / 错项诊断 / 审核信息一律不下发。
STUDENT_FIELDS = ("id", "band", "kp", "stem", "options", "type",
                  "est_sec", "difficulty", "bloom", "unit")


class HttpError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


class Raw:
    """非 JSON 响应（A4 打印页）。"""

    def __init__(self, text: str, ctype: str = "text/html; charset=utf-8"):
        self.text, self.ctype = text, ctype


class Context:
    """一次服务进程的数据上下文。路径可注入，便于自检用临时库、不污染真数据。"""

    def __init__(self, data_dir: Optional[str] = None,
                 bank_path: Optional[str] = None,
                 logfile: Optional[str] = None):
        self.data_dir = data_dir or os.path.join(ROOT, "data")
        self.bank_path = bank_path or os.path.join(ROOT, "assess", "questions.json")
        self.logfile = logfile or os.path.join(ROOT, "assess", "review_log.jsonl")
        self.topic_path = os.path.join(ROOT, "prep", "topic.json")
        self._bank = self._store = self._answers = self._course = self._topic = None

    def bank(self):
        if self._bank is None:
            from assess.bank import Bank
            self._bank = Bank(self.bank_path)
        return self._bank

    def reload_bank(self):
        """审核动作改过题库后必须重载，否则组卷还拿旧状态。"""
        self._bank = None
        return self.bank()

    def store(self):
        if self._store is None:
            from assess.store import Store
            self._store = Store(self.data_dir, self.bank())
        return self._store

    def answers(self):
        if self._answers is None:
            from answer.service import AnswerService
            self._answers = AnswerService(provider=None)
        return self._answers

    def course(self):
        if self._course is None:
            from prep.cards import Course
            from prep.store import PrepStore
            self._course = Course(selections_path=PrepStore().selections_path)
        return self._course

    def topic(self) -> dict:
        if self._topic is None:
            self._topic = json.load(io.open(self.topic_path, encoding="utf-8"))
        return self._topic


# ----------------------------------------------------------------------
# 1. 课题与目标卡
# ----------------------------------------------------------------------
def h_topic(ctx: Context, m, q: dict, b: dict):
    band = q.get("band", "5-6")
    d = ctx.topic()
    card = next((c for c in d["cards"] if c.get("band") == band), None)
    if card is None:
        raise HttpError(400, f"没有学段 {band} 的目标卡")
    return {
        "topic_id": m.group(1),
        "topic": d["topic"],
        "band": band,
        "objective_card": card,
        "period_design": d["period_design"].get(band, {}),
        "period_objectives": d["period_objectives"].get(band, {}),
    }


# ----------------------------------------------------------------------
# 2. 备课三件套（骨架锁定版；provider=None 走可运行基线，不依赖真实模型）
# ----------------------------------------------------------------------
def h_lesson_plan(ctx: Context, m, q: dict, b: dict):
    from prep.plan import LessonPlanner
    band = b.get("band") or q.get("band") or "5-6"
    try:
        period = int(b.get("period") or q.get("period") or 2)
    except (TypeError, ValueError):
        raise HttpError(400, "period 必须是整数")
    plan = LessonPlanner(ctx.course(), provider=None).generate_fill(band, period)
    return plan.to_dict()


# ----------------------------------------------------------------------
# 3. 任务卡列表
# ----------------------------------------------------------------------
def h_task_cards(ctx: Context, m, q: dict, b: dict):
    from prep.tasks import TaskPlanner, check_layout
    band = q.get("band", "5-6")
    cards = TaskPlanner(ctx.course(), provider=None).generate(band)
    layout = check_layout(cards) or []
    return {
        "band": band,
        "topic_id": q.get("topic_id", "T-TOM-01"),
        "count": len(cards),
        "cards": [t.to_dict() for t in cards],
        "layout_issues": [i.to_dict() if hasattr(i, "to_dict") else i for i in layout],
    }


# ----------------------------------------------------------------------
# 4. 任务卡 A4 打印（服务端排版，不让浏览器排版 —— 技术方案 §11）
# ----------------------------------------------------------------------
def h_print(ctx: Context, m, q: dict, b: dict):
    from prep.render import render_cards_html
    from prep.tasks import TaskPlanner
    band = q.get("band", "5-6")
    cards = TaskPlanner(ctx.course(), provider=None).generate(band)
    name = ctx.topic()["topic"]["name"]
    return Raw(render_cards_html(cards, name))


# ----------------------------------------------------------------------
# 5. 学生提问
# ----------------------------------------------------------------------
def h_qa(ctx: Context, m, q: dict, b: dict):
    from assess import qalog
    question = (b.get("question") or "").strip()
    if not question:
        raise HttpError(400, "question 不能为空")
    band = b.get("band") or "5-6"
    ans = ctx.answers().answer(question, band, kp_code=b.get("kp_code"))
    rec = qalog.from_answer(
        ans, question, band,
        class_id=b.get("class_id") or "C506-01",
        grp_id=b.get("grp_id") or "G01",
        topic_id=b.get("topic_id") or "T-TOM-01",
        kp_code=b.get("kp_code"))
    ctx.store().log_qa(rec)
    out = ans.to_dict()
    out.update({
        "qa_id": rec["qa_id"],
        "type": ans.route.type,
        "risk_level": ans.route.risk_level,
        "reply": ans.text,
        "hint_level": rec["hint_level"],
        "pii_hit": rec["pii_hit"],
    })
    return out


# ----------------------------------------------------------------------
# 6. 解锁下一级提示（hint_level 记「学生看到第几级」，不是生成了几级）
# ----------------------------------------------------------------------
def h_unlock(ctx: Context, m, q: dict, b: dict):
    qa_id = m.group(1)
    try:
        level = int(b.get("level") or 2)
    except (TypeError, ValueError):
        raise HttpError(400, "level 必须是整数")
    if level not in (1, 2, 3):
        raise HttpError(400, "level 只能是 1/2/3")
    rows = [r for r in ctx.store().qa_rows() if r.get("qa_id") == qa_id]
    if not rows:
        raise HttpError(404, f"qa_id 不存在: {qa_id}")
    r = rows[-1]
    # 不依赖进程内缓存：按埋点里的原话与学段重新生成，服务重启后仍可用
    ans = ctx.answers().answer(r.get("raw_q", ""), r.get("band") or "5-6")
    hint = ans.hints.by_level(level) if ans.hints else None
    ctx.store().reveal(qa_id, level)
    return {"qa_id": qa_id, "level": level,
            "text": hint.text if hint else None,
            "has_hint": bool(hint)}


# ----------------------------------------------------------------------
# 7. 组卷（仅 approved 题；派发即快照，返回 issue_id 供作答）
# ----------------------------------------------------------------------
def h_quiz(ctx: Context, m, q: dict, b: dict):
    from assess.paper import Blueprint, assemble
    band = q.get("band", "5-6")
    try:
        n = int(q.get("n") or 0) or None
        seed = int(q.get("seed") or 7)
    except (TypeError, ValueError):
        raise HttpError(400, "n / seed 必须是整数")
    bank = ctx.bank()
    kw = {"items": n} if n else {}
    bp = Blueprint.for_band(band, bank.kp_codes(band), **kw)
    paper = assemble(bank, bp, seed=seed)
    issue = ctx.store().issue(paper,
                              q.get("class_id") or "C506-01",
                              q.get("grp_id") or "G01")
    items = []
    for it in paper.items:
        src = bank.get(it["qid"]) or {}
        row = {k: src.get(k) for k in STUDENT_FIELDS if src.get(k) is not None}
        row.update({"seq": it["seq"], "qid": it["qid"], "kp": it["kp"],
                    "tier": it["tier"], "anchor": it["anchor"],
                    "est_sec": it["est_sec"]})
        items.append(row)
    meta = paper.to_dict()
    meta.pop("items", None)
    return {"issue_id": issue["issue_id"], "paper": meta,
            "questions": items, "answer_withheld": True,
            "note": "学生端不含答案键与错项诊断；判卷由服务端完成"}


# ----------------------------------------------------------------------
# 8. 提交作答（幂等键由 (issue_id, qid) 派生，重复提交不翻倍）
# ----------------------------------------------------------------------
def h_attempt(ctx: Context, m, q: dict, b: dict):
    issue_id, qid = b.get("issue_id"), b.get("qid")
    if not issue_id or not qid:
        raise HttpError(400, "issue_id / qid 必填")
    if "answer" not in b:
        raise HttpError(400, "answer 必填")
    try:
        duration = int(b.get("duration_ms") or 0)
    except (TypeError, ValueError):
        duration = 0
    try:
        rec = ctx.store().submit(issue_id, qid, b["answer"], duration_ms=duration)
    except KeyError as e:
        raise HttpError(404, str(e))
    out = dict(rec)
    out["dedup"] = bool(rec.get("_dedup"))
    out.pop("_dedup", None)
    return out


# ----------------------------------------------------------------------
# 9. 教师看板（班级 → 小组 → 知识点，不含个人）
# ----------------------------------------------------------------------
def h_dashboard(ctx: Context, m, q: dict, b: dict):
    from assess import report as rp
    class_id = q.get("class_id")
    store, bank = ctx.store(), ctx.bank()
    mastery = rp.mastery(store, class_id)
    return {
        "class_id": class_id,
        "topic_id": q.get("topic_id", "T-TOM-01"),
        "mastery": mastery,
        "weak_kp": rp.weak_kp(mastery, 3),
        "distractor": rp.distractor(store, bank, class_id),
        "qa_by_kp": rp.qa_by_kp(store, class_id),
        "signals": rp.signals(store, bank, class_id),
        "item_health": rp.item_health(store, bank, class_id),
        "markdown": rp.render(store, bank, class_id),
        "privacy": "班级 → 小组 → 知识点，不含个人标识",
    }


# ----------------------------------------------------------------------
# 10. 待审核题（三数分离，混成一个数会出现「迁移完就 0 待审」的假象）
# ----------------------------------------------------------------------
def _slim(q: dict) -> dict:
    return {"id": q.get("id"), "band": q.get("band"), "kp": q.get("kp"),
            "stem": (q.get("stem") or "")[:70], "type": q.get("type"),
            "status": q.get("status"), "reviewed_by": q.get("reviewed_by")}


def h_pending(ctx: Context, m, q: dict, b: dict):
    from assess import review
    raw = review.load(ctx.bank_path)
    p = review.pending(raw)
    mc = review.missing_credential(raw)
    us = review.unsigned(raw)
    return {
        "total": len(raw["questions"]),
        "counts": {"pending": len(p), "missing_credential": len(mc),
                   "unsigned": len(us)},
        "pending": [_slim(x) for x in p[:50]],
        "missing_credential": [_slim(x) for x in mc[:50]],
        "unsigned": [_slim(x) for x in us[:50]],
    }


# ----------------------------------------------------------------------
# 11. 题目审核（approve / reject / sign；驳回必须写理由，审核人必须真名）
# ----------------------------------------------------------------------
def h_review(ctx: Context, m, q: dict, b: dict):
    from assess import review
    qid = m.group(1)
    action = b.get("action")
    if action not in ("approve", "reject", "sign"):
        raise HttpError(400, "action 只能是 approve / reject / sign")
    by = (b.get("by") or "").strip()
    if not by:
        raise HttpError(400, "by（审核人真名）必填")
    try:
        recs = review.run(action, [qid], by, b.get("note", ""),
                          path=ctx.bank_path, logfile=ctx.logfile)
    except (ValueError, KeyError) as e:
        raise HttpError(400, str(e))
    ctx.reload_bank()
    return {"qid": qid, "action": action, "by": by, "records": recs}


def h_health(ctx: Context, m, q: dict, b: dict):
    return {"status": "ok", "endpoints": len(ROUTES) - 1,
            "zero_dependency": True,
            "note": "业务模块来自 prep / answer / assess，API 层只做编排"}


# 顺序即优先级；同一路径用动词区分
ROUTES = [
    (r"^/api/health$", "GET", h_health),
    (r"^/api/topics/([^/]+)$", "GET", h_topic),
    (r"^/api/lesson-plan$", "POST", h_lesson_plan),
    (r"^/api/task-cards$", "GET", h_task_cards),
    (r"^/api/task-cards/([^/]+)/print$", "GET", h_print),
    (r"^/api/qa$", "POST", h_qa),
    (r"^/api/qa/([^/]+)/unlock$", "POST", h_unlock),
    (r"^/api/quiz$", "GET", h_quiz),
    (r"^/api/attempt$", "POST", h_attempt),
    (r"^/api/dashboard$", "GET", h_dashboard),
    (r"^/api/questions/pending$", "GET", h_pending),
    (r"^/api/questions/([^/]+)/review$", "POST", h_review),
]


def dispatch(ctx: Context, method: str, path: str,
             query: Optional[dict] = None, body: Optional[dict] = None):
    """返回 (status, bytes, content_type)。不碰 socket，便于直接断言。"""
    query, body = query or {}, body or {}
    try:
        for pat, verb, fn in ROUTES:
            m = re.match(pat, path)
            if m and verb == method:
                result = fn(ctx, m, query, body)
                if isinstance(result, Raw):
                    return 200, result.text.encode("utf-8"), result.ctype
                payload = {"ok": True, "data": result}
                return 200, json.dumps(payload, ensure_ascii=False,
                                       default=str).encode("utf-8"), JSON_CTYPE
        # 路径对但动词不对，给 405；路径完全不认识给 404
        if any(re.match(pat, path) for pat, _, _ in ROUTES):
            raise HttpError(405, f"{method} 不允许用于 {path}")
        raise HttpError(404, f"未知端点: {path}")
    except HttpError as e:
        return e.status, _err(e.msg), JSON_CTYPE
    except Exception as e:  # 不让内部异常把堆栈泄到浏览器
        return 500, _err(f"{type(e).__name__}: {e}"), JSON_CTYPE


def _err(msg: str) -> bytes:
    return json.dumps({"ok": False, "error": msg}, ensure_ascii=False).encode("utf-8")
