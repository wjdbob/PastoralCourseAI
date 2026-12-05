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
from collections import defaultdict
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
                 logfile: Optional[str] = None,
                 registry_path: Optional[str] = None,
                 queue_log: Optional[str] = None):
        self.data_dir = data_dir or os.path.join(ROOT, "data")
        self.bank_path = bank_path or os.path.join(ROOT, "assess", "questions.json")
        self.logfile = logfile or os.path.join(ROOT, "assess", "review_log.jsonl")
        self.topic_path = os.path.join(ROOT, "prep", "topic.json")
        self.registry_path = registry_path
        self.queue_log = queue_log or os.path.join(ROOT, "assess", "review_queue.jsonl")
        self._bank = self._store = self._answers = self._topic = None
        self._courses = {}          # v0.5：按 topic_id 缓存 Course，默认键 "" 等价于 v0.1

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

    def course(self, topic_id: Optional[str] = None):
        """v0.1 调用方不传 topic_id → 读 prep/topic.json，行为逐字不变。

        v0.5：传 topic_id 时过注册表闸，骨架课题抛 TopicNotReady（转 409）。
        """
        key = topic_id or ""
        if key not in self._courses:
            from prep.cards import Course
            from prep.store import PrepStore
            self._courses[key] = Course(
                selections_path=PrepStore().selections_path,
                topic_id=topic_id)
        return self._courses[key]

    def topic(self) -> dict:
        if self._topic is None:
            self._topic = json.load(io.open(self.topic_path, encoding="utf-8"))
        return self._topic

    def registry(self):
        from prep import registry
        return registry

    def resolve_topic(self, topic_id: Optional[str]) -> str:
        """把请求里的 topic_id 归一化；未注册 → 404，骨架 → 409。

        返回已注册的 code。None 表示沿用 v0.1 单课题默认。
        """
        if not topic_id:
            return "T-TOM-01"
        reg = self.registry()
        try:
            t = reg.get(topic_id, self.registry_path)
        except KeyError:
            raise HttpError(404, f"课题 {topic_id} 不在注册表")
        if t["content_status"] != "filled":
            raise HttpError(409, f"课题 {topic_id} 内容未填充，待教研组按填充指南补齐")
        return topic_id


# ----------------------------------------------------------------------
# 1. 课题与目标卡
# ----------------------------------------------------------------------
def h_topic(ctx: Context, m, q: dict, b: dict):
    band = q.get("band", "5-6")
    code = m.group(1)
    reg = ctx.registry()
    try:
        t = reg.get(code, ctx.registry_path)
    except KeyError:
        raise HttpError(404, f"课题 {code} 不在注册表")
    if t["content_status"] != "filled":
        # 骨架课题如实返回「没有目标卡 + 该填什么」，不拿番茄内容冒充
        return {
            "topic_id": code, "topic": reg.public(t) | {"name": t["name"]},
            "band": band, "objective_card": None,
            "content_status": "skeleton", "student_visible": False,
            "period_design": {}, "period_objectives": {},
            "fill_required": t.get("fill_required", []),
            "fill_guide": reg.content(code, ctx.registry_path).get("fill_guide", {}),
            "note": "该课题仅有骨架模板，不能备课 / 组卷 / 答疑；须教研组填写并实名审核",
        }
    d = reg.content(code, ctx.registry_path)
    card = next((c for c in d["cards"] if c.get("band") == band), None)
    if card is None:
        raise HttpError(400, f"没有学段 {band} 的目标卡")
    return {
        "topic_id": code,
        "topic": d["topic"],
        "band": band,
        "objective_card": card,
        "period_design": d["period_design"].get(band, {}),
        "period_objectives": d["period_objectives"].get(band, {}),
        "content_status": "filled",
    }


# ----------------------------------------------------------------------
# 2. 备课三件套（骨架锁定版；provider=None 走可运行基线，不依赖真实模型）
# ----------------------------------------------------------------------
def h_lesson_plan(ctx: Context, m, q: dict, b: dict):
    from prep.plan import LessonPlanner
    band = b.get("band") or q.get("band") or "5-6"
    tid = ctx.resolve_topic(b.get("topic_id") or q.get("topic_id"))
    try:
        period = int(b.get("period") or q.get("period") or 2)
    except (TypeError, ValueError):
        raise HttpError(400, "period 必须是整数")
    plan = LessonPlanner(ctx.course(tid), provider=None).generate_fill(band, period)
    out = plan.to_dict()
    out["topic_id"] = tid
    return out


# ----------------------------------------------------------------------
# 3. 任务卡列表
# ----------------------------------------------------------------------
def h_task_cards(ctx: Context, m, q: dict, b: dict):
    from prep.tasks import TaskPlanner, check_layout
    band = q.get("band", "5-6")
    tid = ctx.resolve_topic(q.get("topic_id"))
    cards = TaskPlanner(ctx.course(tid), provider=None).generate(band)
    layout = check_layout(cards) or []
    return {
        "band": band,
        "topic_id": tid,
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
    tid = ctx.resolve_topic(q.get("topic_id"))
    cards = TaskPlanner(ctx.course(tid), provider=None).generate(band)
    name = ctx.registry().content(tid, ctx.registry_path)["topic"]["name"]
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
    tid = ctx.resolve_topic(b.get("topic_id"))
    # v0.5 语音提问骨架：只记录输入方式，不做后端 ASR、不收音频、不做图像识别
    mode = (b.get("input_mode") or "text").strip().lower()
    if mode not in ("text", "voice"):
        raise HttpError(400, "input_mode 只能是 text / voice")
    ans = ctx.answers().answer(question, band, kp_code=b.get("kp_code"))
    rec = qalog.from_answer(
        ans, question, band,
        class_id=b.get("class_id") or "C506-01",
        grp_id=b.get("grp_id") or "G01",
        topic_id=tid,
        kp_code=b.get("kp_code"))
    rec["input_mode"] = mode
    ctx.store().log_qa(rec)
    out = ans.to_dict()
    out.update({
        "qa_id": rec["qa_id"],
        "type": ans.route.type,
        "risk_level": ans.route.risk_level,
        "reply": ans.text,
        "hint_level": rec["hint_level"],
        "pii_hit": rec["pii_hit"],
        "topic_id": tid,
        "input_mode": mode,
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
def _kp_for_quiz(ctx: Context, tid: str, band: str) -> list:
    """组卷的知识点集合以目标卡为准，不以题库为准。

    题库里会留着目标卡上没有的题：3-4 的 SCI-3-4-02（水/阳光/空气）当初就决定
    不教，7-9 的 BIO-7-9-01（光合呼吸）属于别的单元。按题库全集组卷，这两组题
    会被抽进没教过它们的卷子——「有题无课」。卷子该照课出，不照题库出。

    目标卡取不到时退回旧行为（按题库全集），骨架课题进不到这里
    （resolve_topic 已对非 filled 抛 409）。
    """
    card = ctx.course(tid).card(band)
    codes = list(card.kp_codes) if card else []
    return codes or ctx.bank().kp_codes(band, topic_id=tid)


def h_quiz(ctx: Context, m, q: dict, b: dict):
    from assess.paper import Blueprint, assemble
    band = q.get("band", "5-6")
    try:
        n = int(q.get("n") or 0) or None
        seed = int(q.get("seed") or 7)
    except (TypeError, ValueError):
        raise HttpError(400, "n / seed 必须是整数")
    bank = ctx.bank()
    tid = ctx.resolve_topic(q.get("topic_id"))
    kw = {"items": n} if n else {}
    # 按课题隔离候选池：番茄题不会被组进别的课题卷子
    # 知识点取目标卡而非题库：没教的知识点即使有题也不组进来
    bp = Blueprint.for_band(band, _kp_for_quiz(ctx, tid, band),
                            topic_id=tid, **kw)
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
            "topic_id": tid,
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
    # 看板按班级聚合，topic_id 仅作归属标注；v1.0 才做跨课题对比
    tid = q.get("topic_id") or "T-TOM-01"
    store, bank = ctx.store(), ctx.bank()
    mastery = rp.mastery(store, class_id)
    return {
        "class_id": class_id,
        "topic_id": tid,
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
# 9b. 看板下钻（v1.0）：班级 → 小组 → 知识点
#
# 层级由「传了哪几个参数」推出来，不让前端报 level。让前端报就会收到
# 「自称在第三层、却没给 kp」这种请求，后端只能猜或者回 400；从参数推导
# 既少一个必填项，也不可能自相矛盾。
# ----------------------------------------------------------------------
def h_dashboard_drill(ctx: Context, m, q: dict, b: dict):
    from assess import report as rp
    class_id = (q.get("class_id") or "").strip()
    grp_id = (q.get("grp_id") or "").strip()
    kp = (q.get("kp") or "").strip()
    if kp and not grp_id:
        raise HttpError(400, "给了 kp 就必须给 grp_id：知识点挂在小组下面，不能跳级")
    store, bank = ctx.store(), ctx.bank()
    tid = q.get("topic_id") or "T-TOM-01"
    rows = rp.mastery(store, class_id or None)
    if not rows:
        raise HttpError(404, f"{class_id or '全部班级'} 没有派发记录，看板无数据")

    if not grp_id:
        return _drill_class(class_id, tid, rows)
    if grp_id not in {r["grp_id"] for r in rows}:
        raise HttpError(404, f"{class_id or '全部班级'} 下没有小组 {grp_id}")
    if not kp:
        return _drill_group(class_id, tid, grp_id, rows, store)
    if kp not in {r["kp"] for r in rows if r["grp_id"] == grp_id}:
        raise HttpError(404, f"小组 {grp_id} 没有知识点 {kp} 的作答记录")
    return _drill_kp(class_id, tid, grp_id, kp, store, bank)


def _drill_class(class_id: str, tid: str, rows: list) -> dict:
    """第一层：每个小组一行。小组之间可以横向比，个人不出现。"""
    from assess import report as rp
    by = defaultdict(list)
    for r in rows:
        by[r["grp_id"]].append(r)
    out = []
    for gid in sorted(by):
        rs = by[gid]
        assigned = sum(x["assigned"] for x in rs)
        answered = sum(x["answered"] for x in rs)
        graded = sum(x["graded"] for x in rs)
        correct = sum(x["correct"] for x in rs)
        acc = correct / graded if graded else None
        rate = answered / assigned if assigned else 0.0
        out.append({
            "grp_id": gid, "kp_count": len(rs),
            "assigned": assigned, "answered": answered,
            "graded": graded, "correct": correct,
            "acc": round(acc, 3) if acc is not None else None,
            "answer_rate": round(rate, 3),
            "mastery": (round(rp.W_ACC * acc + rp.W_RATE * rate, 3)
                        if acc is not None else None),
            "level_name": rp.level_of(acc, graded),
            "enough_sample": graded >= rp.MIN_SAMPLE,
            # 只报「未掌握」。三题错一题就是「待巩固」，那不是信号是噪音；
            # 把它算进薄弱点，每个组看起来都有一堆问题，看板就没人看了。
            "weak_kp": [x["kp"] for x in rs if x["level"] == rp.LEVEL_LOW],
        })
    return {"level": "class", "class_id": class_id, "topic_id": tid,
            "breadcrumb": [{"level": "class", "key": class_id,
                            "label": class_id or "全部班级"}],
            "rows": out, "next": "传 grp_id 下钻到小组",
            "privacy": "班级 → 小组 → 知识点，不含个人标识"}


def _drill_group(class_id: str, tid: str, grp_id: str, rows: list, store) -> dict:
    """第二层：该组每个知识点一行，右侧带答疑次数与「看到第几层提示」的比例。

    题和答疑要摆在一起看：题做对了但一节课问 8 次，那是没懂；题做错了却一次
    没问，那是没学。分开看两张表，谁也不会把这两件事连起来。
    """
    from assess import report as rp
    rs = [r for r in rows if r["grp_id"] == grp_id]
    qa = rp.qa_by_grp_kp(store, class_id or None)
    out = []
    for r in sorted(rs, key=lambda x: x["kp"]):
        q = qa.get((grp_id, r["kp"])) or {}
        out.append({
            "kp": r["kp"], "assigned": r["assigned"], "answered": r["answered"],
            "graded": r["graded"], "correct": r["correct"],
            "acc": round(r["acc"], 3) if r["acc"] is not None else None,
            "answer_rate": round(r["answer_rate"], 3),
            "mastery": round(r["mastery"], 3) if r["mastery"] is not None else None,
            "level_name": r["level"], "enough_sample": r["enough_sample"],
            "qa_n": q.get("n", 0),
            "qa_l2plus_rate": round(q.get("l2plus_rate", 0.0), 3),
        })
    return {"level": "group", "class_id": class_id, "topic_id": tid,
            "grp_id": grp_id,
            "breadcrumb": [
                {"level": "class", "key": class_id, "label": class_id or "全部班级"},
                {"level": "group", "key": grp_id, "label": grp_id}],
            "rows": out, "next": "传 kp 下钻到题目",
            "privacy": "班级 → 小组 → 知识点，不含个人标识"}


def _drill_kp(class_id: str, tid: str, grp_id: str, kp: str,
              store, bank) -> dict:
    """第三层：该组该知识点下每道题的明细。到这一层就到底了。"""
    from assess import report as rp
    att = {(a["issue_id"], a["question_id"]): a
           for a in store.attempts(class_id or None)}
    items = {}
    for iss in store.issues(class_id or None, grp_id):
        for it in iss["items"]:
            if it["kp"] != kp:
                continue
            d = items.setdefault(it["qid"], {"assigned": 0, "answered": 0,
                                             "graded": 0, "correct": 0, "dur": []})
            d["assigned"] += 1
            a = att.get((iss["issue_id"], it["qid"]))
            if a is None:
                continue
            d["answered"] += 1
            if not a.get("graded"):
                continue
            d["graded"] += 1
            if a.get("is_correct"):
                d["correct"] += 1
            d["dur"].append(a.get("duration_ms") or 0)
    out = []
    for qid in sorted(items):
        d = items[qid]
        q = bank.get(qid) or {}
        acc = d["correct"] / d["graded"] if d["graded"] else None
        out.append({
            "question_id": qid,
            "stem": (q.get("stem") or "")[:60],
            "type": q.get("type"),
            "assigned": d["assigned"], "answered": d["answered"],
            "graded": d["graded"], "correct": d["correct"],
            "acc": round(acc, 3) if acc is not None else None,
            "level_name": rp.level_of(acc, d["graded"]),
            "enough_sample": d["graded"] >= rp.MIN_SAMPLE,
            "avg_sec": (round(sum(d["dur"]) / len(d["dur"]) / 1000.0, 1)
                        if d["dur"] else None),
        })
    return {"level": "kp", "class_id": class_id, "topic_id": tid,
            "grp_id": grp_id, "kp": kp,
            "breadcrumb": [
                {"level": "class", "key": class_id, "label": class_id or "全部班级"},
                {"level": "group", "key": grp_id, "label": grp_id},
                {"level": "kp", "key": kp, "label": kp}],
            "rows": out, "next": "已到最细一层",
            "privacy": "班级 → 小组 → 知识点，不含个人标识"}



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


# ----------------------------------------------------------------------
# v0.5 扩展端点：课题库 / 跨学段映射 / 审核队列 / 目标卡草案
# ----------------------------------------------------------------------
def h_topics_list(ctx: Context, m, q: dict, b: dict):
    reg = ctx.registry()
    return {
        "version": "v0.5",
        "topics": [reg.public(t) for t in reg.topics(ctx.registry_path)],
        "summary": reg.summary(ctx.registry_path),
        "note": "候选课题为骨架，学生端不可见；内容须教研组填写并实名审核",
    }


def h_kp_map(ctx: Context, m, q: dict, b: dict):
    d = json.load(io.open(os.path.join(ROOT, "answer", "kp_map.json"),
                          encoding="utf-8"))
    chains = d["chains"]
    band = q.get("band")
    if band:
        chains = [c for c in chains
                  if any(s["band"] == band for s in c["stages"])]
    return {"version": d["version"], "chains": chains,
            "total": len(chains), "source": d["source"]}


def h_queue(ctx: Context, m, q: dict, b: dict):
    from assess import queue as qmod
    return qmod.queue_view(dict(q), log=ctx.queue_log)


def h_queue_review(ctx: Context, m, q: dict, b: dict):
    """批量审核动作。真名与驳回理由由 assess.queue 校验；留痕在临时/独立文件。"""
    from assess import queue as qmod
    qids = b.get("qids") or ([b["qid"]] if b.get("qid") else [])
    if not qids:
        raise HttpError(400, "qids / qid 必填")
    try:
        recs = qmod.act(b.get("action"), qids, b.get("by", ""),
                        b.get("note", ""), path=ctx.queue_log,
                        dry=bool(b.get("dry")))
    except (ValueError, KeyError) as e:
        raise HttpError(400, str(e))
    return {"action": b.get("action"), "by": b.get("by"),
            "dry": bool(b.get("dry")), "records": recs,
            "note": "审核留痕独立存放，不写回 assess/questions.json（C17 保持闭合）"}


def h_objective_generate(ctx: Context, m, q: dict, b: dict):
    """目标卡草案生成。一律 draft、不带审核人、不写回课题文件。"""
    from prep.objective_gen import generate
    code = b.get("topic_id") or "T-CUC-01"
    band = b.get("band") or "5-6"
    reg = ctx.registry()
    try:
        t = reg.get(code, ctx.registry_path)
    except KeyError:
        raise HttpError(404, f"课题 {code} 不在注册表")
    # 已填充课题也允许生成「新草案」，但绝不覆盖原目标卡
    provider = None
    if b.get("use_model"):
        from answer.provider import from_env
        provider = from_env()
    try:
        r = generate(code, band, provider=provider)
    except ValueError as e:
        raise HttpError(400, str(e))
    r["topic"] = {"code": code, "name": t["name"],
                  "content_status": t["content_status"]}
    r["note"] = "生成即草案，status=draft、reviewed_by=null，须教研组实名审核；" \
                "本端点不写回任何课题文件"
    return r


def h_health(ctx: Context, m, q: dict, b: dict):
    # endpoints 只报 v0.1 契约数（11），保证原有自检断言不变
    return {"status": "ok", "endpoints": len(ROUTES) - 1,
            "endpoints_v05": len(ROUTES_V05),
            "endpoints_v10": len(ROUTES_V10),
            "version": "v1.0",
            "zero_dependency": True,
            "note": "业务模块来自 prep / answer / assess / api；v0.1 的 11 个契约"
                    "端点未改动，v0.5 / v1.0 端点各自独立声明"}


# v0.1 契约端点（技术方案 §4）：顺序即优先级，同一路径用动词区分。
# 这一组保持 11 个业务端点 + 1 个健康检查不变，CI 与 api.selftest 都据此断言。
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

# v0.5 扩展端点：独立声明，不挤进 v0.1 契约，也不改变 h_health 的 endpoints 数。
ROUTES_V05 = [
    (r"^/api/topics$", "GET", h_topics_list),
    (r"^/api/kp-map$", "GET", h_kp_map),
    (r"^/api/questions/queue$", "GET", h_queue),
    (r"^/api/questions/queue/review$", "POST", h_queue_review),
    (r"^/api/objectives/generate$", "POST", h_objective_generate),
]

# v1.0 扩展端点：同样独立声明。看板三级下钻是新能力，不复用 /api/dashboard
# ——那条要保「一次返回七项聚合」的 v0.1 语义，加参数会把两种用途混在一条里。
ROUTES_V10 = [
    (r"^/api/dashboard/drill$", "GET", h_dashboard_drill),
]

# v0.5 精确路径优先：否则 /api/questions/queue/review 会被
# v0.1 的 ^/api/questions/([^/]+)/review$ 当成 qid="queue" 截走。
# v1.0 的 /api/dashboard/drill 与 v0.1 的 /api/dashboard 不冲突（后者有 $ 收尾），
# 但新端点仍排在最前，将来加子路径时不会被子串匹配截走。
ALL_ROUTES = ROUTES_V10 + ROUTES_V05 + ROUTES


def dispatch(ctx: Context, method: str, path: str,
             query: Optional[dict] = None, body: Optional[dict] = None):
    """返回 (status, bytes, content_type)。不碰 socket，便于直接断言。"""
    query, body = query or {}, body or {}
    try:
        for pat, verb, fn in ALL_ROUTES:
            m = re.match(pat, path)
            if m and verb == method:
                result = fn(ctx, m, query, body)
                if isinstance(result, Raw):
                    return 200, result.text.encode("utf-8"), result.ctype
                payload = {"ok": True, "data": result}
                return 200, json.dumps(payload, ensure_ascii=False,
                                       default=str).encode("utf-8"), JSON_CTYPE
        # 路径对但动词不对，给 405；路径完全不认识给 404
        if any(re.match(pat, path) for pat, _, _ in ALL_ROUTES):
            raise HttpError(405, f"{method} 不允许用于 {path}")
        raise HttpError(404, f"未知端点: {path}")
    except HttpError as e:
        return e.status, _err(e.msg), JSON_CTYPE
    except Exception as e:
        # 骨架课题漏过 resolve_topic 时由 Course 抛 TopicNotReady，转 409
        if type(e).__name__ == "TopicNotReady":
            return 409, _err(str(e)), JSON_CTYPE
        # 不让内部异常把堆栈泄到浏览器
        return 500, _err(f"{type(e).__name__}: {e}"), JSON_CTYPE


def _err(msg: str) -> bytes:
    return json.dumps({"ok": False, "error": msg}, ensure_ascii=False).encode("utf-8")
