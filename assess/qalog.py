# -*- coding: utf-8 -*-
"""答疑埋点：把 answer 服务的输出落成 qa_log 记录。

两件容易被忽略的事：

1) 学生原话里可能有姓名、手机号。未成年人数据，「存下来再说」是错的。
   入库前过一遍脱敏，命中的替换成占位符，同时把命中数记下来——
   命中率高说明学生习惯在提问里带个人信息，这本身是该校的合规提醒。
2) hint_level 不是"生成了几级"，是"学生看到第几级"。初始写 1，
   学生点"还是不会"时上调。只写初始值的话，「全班卡在 L2」这个
   最有用的信号永远算不出来。
"""
from __future__ import annotations

import hashlib
import re
import time

# 只处理高频、误伤低的模式。这不是通用的 PII 识别，不能当成合规的全部保障
PII_PATTERNS = [
    (re.compile(r"我叫[\u4e00-\u9fa5A-Za-z0-9]{1,8}"), "〔姓名已隐去〕"),
    (re.compile(r"我是[\u4e00-\u9fa5A-Za-z0-9]{1,6}(?:同学|班的|班的同学)"), "〔姓名已隐去〕"),
    (re.compile(r"1[3-9]\d{9}"), "〔手机号已隐去〕"),
    (re.compile(r"\b\d{15,18}[\dXx]\b"), "〔证件号已隐去〕"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "〔邮箱已隐去〕"),
]

# 「张老师」要脱敏，「问老师」「我们老师」不能动。常见单字姓氏无法穷举，
# 用排除法：前缀最后一个字是动词/代词/量词时判定为人称而非姓名。
_TEACHER = re.compile(r"([\u4e00-\u9fa5]{1,2})(老师)")
_NOT_SURNAME = set("问和跟找请让给同替我你他她它们这那哪几大小老校班每个位")


def _strip_teacher(m: "re.Match") -> str:
    pre = m.group(1)
    if pre[-1] in _NOT_SURNAME:
        return m.group(0)
    return m.group(2)


def scrub(text: str) -> tuple:
    """返回 (脱敏后文本, 命中次数)。"""
    if not text:
        return "", 0
    hits = 0
    s, n = _TEACHER.subn(_strip_teacher, text)
    hits += n
    for pat, rep in PII_PATTERNS:
        s, n = pat.subn(rep, s)
        hits += n
    return s, hits


MAX_RAW = 200          # 原话截断长度
MAX_EXCERPT = 60       # 回复摘要长度


def _qid(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:16]


def from_answer(ans, raw_q: str, band: str, class_id: str, grp_id: str,
                sess_id: str = None, topic_id: str = None,
                task_card_id: str = None, kp_code: str = None) -> dict:
    """把 Answer 对象转成一条 qa_log。字段对齐 db/qa_log。

    hint_level 初始值：给了分级提示的记 1（学生至少看到了第一级），
    直答/安全拦截记 0。后续由 reveal() 上调。
    """
    route = ans.route
    cleaned, pii_hits = scrub(raw_q)

    kp = kp_code
    if kp is None and ans.hints is not None:
        kp = ans.hints.kp_code

    # 「转人工」和「建议找老师确认」不是一回事。混在一起算，
    # 转教师率就会被操作类的正常兜底撑高，看不出知识库到底缺不缺内容。
    confirm_flagged = route.risk_level == "confirm"
    transferred = bool(ans.transfer) and not confirm_flagged

    reply = (ans.text or "")[:MAX_EXCERPT]
    return {
        "qa_id": _qid(class_id, grp_id, sess_id or "", cleaned, round(time.time() * 1000)),
        "class_id": class_id, "grp_id": grp_id, "sess_id": sess_id,
        "topic_id": topic_id, "task_card_id": task_card_id,
        "band": band,
        "raw_q": cleaned[:MAX_RAW],
        "pii_hit": pii_hits,
        "question_type": route.type,
        "confidence": round(float(route.confidence or 0), 2),
        "risk_level": route.risk_level,
        "hint_level": 1 if ans.hints is not None else 0,
        "hint_generated": len(ans.hints.hints) if ans.hints else 0,
        "transferred": transferred,
        "confirm_flagged": confirm_flagged,
        "kb_hit": [kp] if kp else [],
        "kp": kp or "未匹配",
        "reply_excerpt": reply,
        "degraded": bool(ans.hints.degraded) if ans.hints else False,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def stuck(rows: list, min_n: int = 2) -> list:
    """哪些知识点上，学生普遍需要第二级提示才继续。

    这不是"学生不努力"，是"第一级提示没指到点子上"或"概念没讲透"。
    """
    from collections import defaultdict
    agg = defaultdict(lambda: {"n": 0, "l2": 0, "l3": 0, "none": 0})
    for r in rows:
        kp = r.get("kp") or "未匹配"
        lv = r.get("hint_level") or 0
        agg[kp]["n"] += 1
        if lv >= 3:
            agg[kp]["l3"] += 1
        elif lv >= 2:
            agg[kp]["l2"] += 1
        elif lv == 0 and r.get("hint_generated"):
            agg[kp]["none"] += 1
    out = []
    for kp, a in agg.items():
        if a["n"] < min_n:
            continue
        deep = (a["l2"] + a["l3"]) / a["n"]
        out.append({"kp": kp, "n": a["n"], "deep_rate": round(deep, 3),
                    "l3": a["l3"], "never_revealed": a["none"]})
    out.sort(key=lambda r: -r["deep_rate"])
    return out
