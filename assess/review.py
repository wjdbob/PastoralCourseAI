# -*- coding: utf-8 -*-
"""C17 题目审核入库：状态流转 + 审核凭据 + 留痕。

规格两句话：「审核通过/驳回 + 修改留痕」「进卷题目审核状态必须为 approved」。

库里已经堵住了后半句——`question_approved_needs_review_chk` 要求
approved 必须同时有 reviewed_by 与 reviewed_at。但题库是 JSON，
这条约束在 JSON 侧是空的：62 道题全标 approved、一个审核人都没有，
真导库会被整批拒掉，而报错指向 SQL，不指向那条题。所以入口必须补在写题库这一侧。

三种动作：
  approve  待审/已驳回 -> approved，写审核人与时间
  reject   -> rejected，必须写理由（驳回不写理由，下周没人知道为什么）
  sign     approved 但缺审核凭据（v0.1 存量迁移）-> 补签实名

每次动作追加一行 `review_log.jsonl`，带内容指纹。
指纹的意义：审核之后题目被改过，指纹对不上，能查出来。
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
BANK_PATH = os.path.join(_HERE, "questions.json")
LOG_PATH = os.path.join(_HERE, "review_log.jsonl")

BOOTSTRAP = "bootstrap:v0.1"
BOOTSTRAP_NOTE = "迁移补录：v0.1 题库存量，未经独立审核，待教研组实名补签"


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def fingerprint(q: dict) -> str:
    """题干、选项、答案、错项诊断的内容指纹。改任何一个字都会变。"""
    parts = [
        str(q.get("stem", "")),
        json.dumps(q.get("options") or [], ensure_ascii=False, sort_keys=True),
        json.dumps(q.get("answer"), ensure_ascii=False, sort_keys=True),
        json.dumps(q.get("distractor_diag") or {}, ensure_ascii=False, sort_keys=True),
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


# ----------------------------------------------------------------------
def load(path: Optional[str] = None) -> dict:
    p = path or BANK_PATH
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(raw: dict, path: Optional[str] = None) -> str:
    """原子写：先写临时文件再替换。手滑中断不会留下半份题库。"""
    p = path or BANK_PATH
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, p)
    return p


def log_path(path: Optional[str] = None) -> str:
    return path or LOG_PATH


def append_log(rec: dict, logfile: Optional[str] = None) -> dict:
    """logfile 是留痕文件，不是题库文件。两者搞混会把 JSON 日志写进题库。"""
    p = log_path(logfile)
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_log(logfile: Optional[str] = None, limit: int = 0) -> list:
    p = log_path(logfile)
    if not os.path.exists(p):
        return []
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows[-limit:] if limit else rows


# ----------------------------------------------------------------------
def pending(raw: dict) -> list:
    """待审：draft / rejected。rejected 的可以改完再报，所以也算待审。"""
    return [q for q in raw["questions"] if q.get("status") != "approved"]


def missing_credential(raw: dict) -> list:
    """approved 但连审核凭据都没有 —— 导库必被 CHECK 拒掉。adopt 消的是这一类。"""
    return [q for q in raw["questions"]
            if q.get("status") == "approved"
            and (not q.get("reviewed_by") or not q.get("reviewed_at"))]


def unsigned(raw: dict) -> list:
    """approved 但没有实名审核人。迁移标记也算 —— 迁移不是审核。

    两类分开是有意的：
      missing_credential  能靠 adopt 消掉，消完库能进；
      unsigned            只能靠教研组逐条 sign，消掉才算真的审过。
    混成一个数，就会出现"迁移完 62 道、清单显示 0 道待审"的假象。
    """
    return [q for q in raw["questions"]
            if q.get("status") == "approved"
            and (not q.get("reviewed_by") or q["reviewed_by"] == BOOTSTRAP
                 or not q.get("reviewed_at"))]


def title(q: dict) -> str:
    stem = (q.get("stem") or "").replace("\n", " ")
    return stem if len(stem) <= 34 else stem[:33] + "…"


def _find(raw: dict, qid: str) -> dict:
    for q in raw["questions"]:
        if q.get("id") == qid:
            return q
    raise KeyError(f"题库里没有 {qid}")


def _act(q: dict, action: str, by: str, note: str = "") -> dict:
    before_status = q.get("status")
    before_by = q.get("reviewed_by")
    if action == "approve":
        q["status"] = "approved"
        q["reviewed_by"] = by
        q["reviewed_at"] = now()
    elif action == "reject":
        q["status"] = "rejected"
        q["reviewed_by"] = by
        q["reviewed_at"] = now()
    elif action == "sign":
        q["reviewed_by"] = by
        q["reviewed_at"] = now()
    else:
        raise ValueError(f"未知动作 {action}")
    if note:
        q["review_note"] = note
    return {"qid": q["id"], "action": action, "by": by, "at": q["reviewed_at"],
            "from": before_status, "to": q.get("status"),
            "from_by": before_by, "note": note, "fp": fingerprint(q)}


def run(action: str, qids: list, by: str, note: str = "",
        path: Optional[str] = None, logfile: Optional[str] = None,
        dry: bool = False) -> list:
    """对一批题执行同一动作。返回留痕记录（dry 时只算不写）。"""
    if action in ("approve", "reject", "sign") and not (by or "").strip():
        raise ValueError("必须写审核人：没有审核人的 approved，导库会被约束拒掉")
    if action == "reject" and not (note or "").strip():
        raise ValueError("驳回必须写理由")

    raw = load(path)
    recs = []
    for qid in qids:
        q = _find(raw, qid)
        if action == "sign":
            if q.get("status") != "approved":
                raise ValueError(f"{qid} 不是 approved，不能补签；请走 approve")
            if q.get("reviewed_by") and q["reviewed_by"] != BOOTSTRAP:
                raise ValueError(f"{qid} 已由 {q['reviewed_by']} 签过，不重复签")
        recs.append(_act(q, action, by.strip(), note))
    if not dry:
        save(raw, path)
        for r in recs:
            append_log(r, logfile)
    return recs


def adopt(path: Optional[str] = None, logfile: Optional[str] = None,
          dry: bool = False) -> dict:
    """存量迁移：给「approved 但无审核凭据」的题打上迁移标记。

    只补凭据，不改状态。reviewed_at 用题库文件的最后修改时间——
    这是能拿出的最诚实的替代值，note 里写明"以文件修改时间代替"。
    reviewed_by 用 bootstrap:v0.1，而不是编一个老师名字：
    迁移不是审核，这两件事在清单里必须分得开。
    """
    p = path or BANK_PATH
    raw = load(p)
    mtime = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(os.path.getmtime(p)))
    todo = unsigned(raw)
    recs = []
    for q in todo:
        if q.get("reviewed_by") == BOOTSTRAP and q.get("reviewed_at"):
            continue
        before = q.get("reviewed_by")
        q["reviewed_by"] = BOOTSTRAP
        q["reviewed_at"] = q.get("reviewed_at") or mtime
        q["review_note"] = BOOTSTRAP_NOTE
        recs.append({"qid": q["id"], "action": "adopt", "by": BOOTSTRAP,
                     "at": q["reviewed_at"], "from": q.get("status"),
                     "to": q.get("status"), "from_by": before, "note": BOOTSTRAP_NOTE,
                     "fp": fingerprint(q)})
    if recs and not dry:
        save(raw, p)
        for r in recs:
            append_log(r, logfile)
    return {"n": len(recs), "at": mtime, "recs": recs}


def drift(path: Optional[str] = None, logfile: Optional[str] = None) -> list:
    """审核后被改过的题：留痕里的指纹与当前内容不一致。

    重排（reorder）是一个已知变更，比的是它记下的改后指纹 fp_after——
    这样「系统调了选项顺序」不会变成假红点，而「调完顺序又有人动了内容」照样能抓到。
    """
    p = path or BANK_PATH
    raw = load(p)
    last = {}
    for r in read_log(logfile):
        if r.get("action") in ("approve", "reject", "sign", "adopt", "reorder"):
            last[r["qid"]] = r
    out = []
    for q in raw["questions"]:
        r = last.get(q["id"])
        if not r:
            continue
        want = r.get("fp_after") if r.get("action") == "reorder" else r.get("fp")
        if not want:
            continue
        cur = fingerprint(q)
        if cur != want:
            out.append({"qid": q["id"], "stem": title(q), "by": r.get("by"),
                        "at": r.get("at"), "fp_log": want, "fp_now": cur})
    return out
