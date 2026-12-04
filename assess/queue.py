# -*- coding: utf-8 -*-
"""v0.5 题目审核队列（里程碑：题目审核队列）。

    python -m assess.queue --check        # 结构与口径校验（CI 用）
    python -m assess.queue --selftest     # 动作自测，全程临时目录
    python -m assess.queue --stats        # 看队列统计

**与真题库的关系**：队列只读本目录的 `candidates_round2.json`（97 道候选，
由 tools/add_questions_round2.py 从三份原始候选生成、进版本库），
动作留痕写独立的 assess/review_queue.jsonl，**绝不写回 assess/questions.json**。
理由：真库 107 道已全部实名、C17 闭合；候选题一旦混入，
「107 全实名」就变成「107 实名 + 97 待补签」，等于重新打开 C17。
写回必须等教研组逐条审核、实名补签后由人工决策，系统不自动做。

**口径纠正**：增量包里候选题标 status=approved / reviewed_by=bootstrap:v0.1，
那是第六轮复用模拟用的占位，不是真人审核。队列一律重置为 pending，
bootstrap 标记只作为来源留痕，绝不当成已审凭据。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import tempfile
import time
from typing import Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
CANDIDATE = os.path.join(_HERE, "candidates_round2.json")
BANK = os.path.join(ROOT, "assess", "questions.json")
QUEUE_LOG = os.path.join(_HERE, "review_queue.jsonl")
BOOTSTRAP = "bootstrap:v0.1"
PSEUDONYMS = ("示例", "demo", "系统", "教研组", "system", "bootstrap",
              "自动", "test", "selftest", "待填", "xxx")

VALID_STATUS = ("pending", "approved", "rejected")


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _is_real_name(name: str) -> bool:
    n = (name or "").strip()
    if len(n) < 2:
        return False
    low = n.lower()
    return not any(p in low for p in PSEUDONYMS)


def load_candidates(path: Optional[str] = None) -> list:
    rows = _load(path or CANDIDATE)
    out = []
    for q in rows:
        out.append({
            "id": q["id"], "band": q["band"], "kp": q["kp"],
            "type": q["type"], "stem": q["stem"],
            "status": "pending",             # 口径纠正：一律重置待审
            "source_reviewed_by": q.get("reviewed_by"),
            "topic_id": q.get("topic_id") or "T-TOM-01",
            "est_sec": q.get("est_sec"), "bloom": q.get("bloom"),
            "tier": q.get("tier"),
        })
    return out


def read_log(path: Optional[str] = None) -> list:
    p = path or QUEUE_LOG
    if not os.path.exists(p):
        return []
    rows = []
    with io.open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def state(path: Optional[str] = None) -> dict:
    """按 qid 折叠留痕，最后一次动作即当前状态。"""
    st = {}
    for r in read_log(path):
        st[r["qid"]] = r
    return st


def queue_view(filters: Optional[dict] = None,
               log: Optional[str] = None,
               candidate_path: Optional[str] = None) -> dict:
    """给 API / 前端的队列视图：筛选 + 统计 + 分页，不暴露答案与错项诊断。"""
    f = filters or {}
    st = state(log)
    rows = []
    for q in load_candidates(candidate_path):
        cur = st.get(q["id"])
        q = dict(q)
        q["status"] = cur["status"] if cur else "pending"
        q["reviewed_by"] = cur["by"] if cur else None
        q["reviewed_at"] = cur["at"] if cur else None
        q["review_note"] = cur.get("note", "") if cur else ""
        rows.append(q)

    def keep(q):
        if f.get("topic_id") and q["topic_id"] != f["topic_id"]:
            return False
        if f.get("band") and q["band"] != f["band"]:
            return False
        if f.get("kp") and q["kp"] != f["kp"]:
            return False
        if f.get("status") and q["status"] != f["status"]:
            return False
        if f.get("q") and f["q"].lower() not in q["stem"].lower():
            return False
        return True

    rows = [q for q in rows if keep(q)]
    by_status = {s: sum(1 for q in rows if q["status"] == s) for s in VALID_STATUS}
    by_band = {b: sum(1 for q in rows if q["band"] == b)
               for b in ("3-4", "5-6", "7-9")}
    try:
        offset = max(0, int(f.get("offset") or 0))
        limit = min(100, max(1, int(f.get("limit") or 20)))
    except (TypeError, ValueError):
        offset, limit = 0, 20
    page = rows[offset:offset + limit]
    # 队列视图不下发答案键与错项诊断（它们是候选题内容，审核时才看）
    slim = [{k: q[k] for k in ("id", "band", "kp", "type", "stem", "status",
                               "topic_id", "est_sec", "bloom", "tier",
                               "reviewed_by", "reviewed_at", "review_note",
                               "source_reviewed_by")} for q in page]
    return {
        "total": len(rows), "offset": offset, "limit": limit,
        "counts": by_status, "by_band": by_band,
        "items": slim,
        "note": "队列只读候选题，动作不写回主题库；bootstrap:v0.1 不算真人审核",
    }


def act(action: str, qids: list, by: str, note: str = "",
        path: Optional[str] = None, dry: bool = False) -> list:
    """批量审核动作。返回留痕记录；dry=True 只算不写。

    硬约束与 assess.review 一致：真名、驳回写理由、不重复签。
    额外约束：不写回主题库（本模块根本没有 questions.json 的写路径）。
    """
    if action not in ("approve", "reject"):
        raise ValueError("action 只能是 approve / reject")
    if not _is_real_name(by):
        raise ValueError("必须写审核人真名；系统名 / 示例 / demo 一律拒收")
    if action == "reject" and not (note or "").strip():
        raise ValueError("驳回必须写理由")
    valid = {q["id"] for q in load_candidates()}
    st = state(path)
    recs = []
    for qid in qids:
        if qid not in valid:
            raise KeyError(f"{qid} 不在候选队列")
        cur = st.get(qid)
        if cur and cur["status"] == "approved" and action == "approve":
            raise ValueError(f"{qid} 已由 {cur['by']} 审过，不重复签")
        recs.append({
            "qid": qid, "action": action,
            "status": "approved" if action == "approve" else "rejected",
            "by": by.strip(), "note": note.strip(),
            "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "source": "round2-candidates",
        })
    if not dry and recs:
        p = path or QUEUE_LOG
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        with io.open(p, "a", encoding="utf-8", newline="\n") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return recs


def check() -> list:
    out = []
    try:
        rows = _load(CANDIDATE)
    except (OSError, ValueError) as e:
        return [f"候选题增量包读不出来：{e}"]
    if len(rows) != 97:
        out.append(f"候选题应为 97 道，实际 {len(rows)}")
    ids = [q["id"] for q in rows]
    if len(set(ids)) != len(ids):
        out.append("候选题 ID 重复")
    for q in rows:
        for f in ("id", "band", "kp", "stem", "options", "answer"):
            if f not in q:
                out.append(f"{q.get('id','?')} 缺字段 {f}")
        if q.get("reviewed_by") == BOOTSTRAP:
            # 允许的占位，但必须在队列里被重置为 pending
            pass
    # 留痕里若出现系统名，说明有人绕过真名闸
    for r in read_log():
        if not _is_real_name(r.get("by", "")):
            out.append(f"留痕 {r.get('qid')} 的审核人不是真名：{r.get('by')}")
        if r.get("status") not in VALID_STATUS:
            out.append(f"留痕 {r.get('qid')} 状态非法：{r.get('status')}")
    # 队列动作绝不写回主题库；但经审核表实名审核后的合并是允许的，
    # 前提是 assess/bank_merge.json 有完整清单（谁审的、什么时候、合并了哪些题）。
    bank = _load(BANK)
    manifest_path = os.path.join(_HERE, "bank_merge.json")
    manifest = _load(manifest_path) if os.path.exists(manifest_path) else None
    applied = (manifest or {}).get("applied") or []
    expect = 107 + len(applied)
    if len(bank["questions"]) != expect:
        out.append(f"主题库应为 {expect} 道（107 + 合并清单 {len(applied)}），"
                   f"实际 {len(bank['questions'])} 道")
    # 按「题号是否来自候选包」判定合并题，而不是按 source 字段——
    # 黄瓜那批包的 source 是 cucumber-candidates，只认 round2-candidates 会把它们漏掉。
    cand_ids = set()
    for _p in (CANDIDATE,
               os.path.join(_HERE, "candidates_round3.json"),
               os.path.join(_HERE, "candidates_cucumber.json"),
               os.path.join(_HERE, "candidates_cucumber_total.json")):
        if os.path.exists(_p):
            try:
                cand_ids |= {q.get("id") for q in _load(_p)}
            except (OSError, ValueError):
                out.append(f"候选包读不出来：{os.path.basename(_p)}")
    # 合并清单里的题一律算「来自候选包」：黄瓜开课总表里有 31 道是从 round3 借的，
    # 只认 round2 + cucumber 两个包会把这 31 道漏在 merged 之外，误报「对不上」。
    cand_ids |= {a.get("qid") for a in applied}
    merged = [q for q in bank["questions"] if q.get("id") in cand_ids]
    applied_ids = {a.get("qid") for a in applied}
    if merged and not manifest:
        out.append("主题库里出现候选题，却缺 assess/bank_merge.json 合并清单")
    if manifest:
        if {q["id"] for q in merged} != applied_ids:
            out.append("合并清单与主题库里的候选题对不上")
        for a in applied:
            if not _is_real_name(a.get("by", "")):
                out.append(f"合并清单 {a.get('qid')} 的审核人不是真名：{a.get('by')}")
        for q in merged:
            if q.get("status") != "approved":
                out.append(f"{q['id']} 合并后不是 approved")
            if not _is_real_name(q.get("reviewed_by", "")):
                out.append(f"{q['id']} 合并后缺真人审核人：{q.get('reviewed_by')}")
            if not q.get("reviewed_at"):
                out.append(f"{q['id']} 合并后缺审核时间")
            if not q.get("topic_id"):
                out.append(f"{q['id']} 合并后缺 topic_id")
    return out


def selftest() -> int:
    tmp = tempfile.mkdtemp(prefix="queue_smoke_")
    log = os.path.join(tmp, "queue.jsonl")
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    try:
        v = queue_view({"band": "5-6", "status": "pending"}, log=log)
        chk("按学段筛选 pending", v["total"] == 37 and v["counts"]["pending"] == 37,
            f"total={v['total']}")
        v2 = queue_view({"kp": "SCI-3-4-01"}, log=log)
        chk("按知识点筛选", v2["total"] > 0 and all(
            i["kp"] == "SCI-3-4-01" for i in v2["items"]), f"total={v2['total']}")
        v3 = queue_view({"limit": 5}, log=log)
        chk("分页 limit 生效", len(v3["items"]) == 5 and v3["total"] == 97)
        chk("队列视图不下发答案", all("answer" not in i and "options" not in i
                                      for i in v3["items"]))

        # 假真名一律拒收
        for fake in ("", "系统", "demo", "教研组", "bootstrap:v0.1"):
            try:
                act("approve", [v3["items"][0]["id"]], fake, path=log, dry=True)
                chk(f"拒收假真名「{fake}」", False, "居然放行了")
            except ValueError:
                chk(f"拒收假真名「{fake}」", True)
        # 驳回无理由
        try:
            act("reject", [v3["items"][0]["id"]], "王景岱", "", path=log, dry=True)
            chk("驳回必须有理由", False)
        except ValueError:
            chk("驳回必须有理由", True)

        qid = v3["items"][0]["id"]
        recs = act("approve", [qid], "王景岱", "教研组复核通过", path=log)
        chk("真名 approve 落留痕", len(recs) == 1 and recs[0]["status"] == "approved")
        v4 = queue_view({"status": "approved"}, log=log)
        chk("审核后出现在 approved 筛选里", v4["total"] == 1)
        try:
            act("approve", [qid], "李教研", "重复签", path=log)
            chk("不重复签", False)
        except ValueError:
            chk("不重复签", True)
        # 动作不写回主题库
        bank_before = os.path.getmtime(BANK)
        act("reject", [v3["items"][1]["id"]], "王景岱", "题干有歧义", path=log)
        chk("动作不写回主题库", os.path.getmtime(BANK) == bank_before)
        # check() 对临时留痕不报错
        errs = check()
        chk("check() 校验通过", not errs, str(errs[:2]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 78)
    print("v0.5 题目审核队列 · 动作自测（临时目录，不写真库）")
    print("=" * 78)
    failed = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" +
              (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failed += 1
    print("-" * 78)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print(f"全部通过（{len(checks)} 项）：筛选 / 分页 / 真名闸 / 幂等 / 不写回真库")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.check:
        errs = check()
        if errs:
            for e in errs:
                print("  [FAIL] " + e)
            return 1
        v = queue_view({"limit": 1})
        n = len(_load(BANK)["questions"])
        print(f"队列校验通过：{v['total']} 道候选，状态分布 {v['counts']}；"
              f"主题库 {n} 道")
        return 0
    v = queue_view({"limit": 1})
    print(json.dumps({"total": v["total"], "counts": v["counts"],
                      "by_band": v["by_band"], "note": v["note"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
