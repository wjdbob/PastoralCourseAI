# -*- coding: utf-8 -*-
"""v1.0 看板三级下钻自检：班级 → 小组 → 知识点。

    python -m api.selftest_v10

守四条底线，每条都对应一个真会出问题的地方：

1. **层级由参数推导，不许跳级**：给 kp 却不给 grp_id，必须 400。让后端「猜」
   一个小组出来，看板上就会出现某个组莫名其妙多了一行。
2. **到不了就 404**：不存在的小组、不属于该小组的知识点，不许拿空数组冒充
   「查到了但没有数据」——那会让老师以为这个组没作答，实际是参数错了。
3. **数字要和 /api/dashboard 对得上**：同一份作答，下钻班级层的合计必须等于
   看板 mastery 的合计。两条路径各算一遍、结果不同，是最难发现的错。
4. **不含个人**：三层响应里不得出现 student / real_name / name 之类的键。
   匿名化是这套系统的前提，漏一个字段就破了。
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

from .server import make_server
from .service import ROOT, Context

TIMEOUT = 20
GUARDED = (
    os.path.join(ROOT, "assess", "questions.json"),
    os.path.join(ROOT, "prep", "topics", "registry.json"),
)

# 两个知识点，各 3 道题——3 是 MIN_SAMPLE，凑够才谈档位
KP_A, KP_B = "SCI-5-6-01", "SCI-5-6-02"
CLASS = "C900-01"


def _digest(path):
    if not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _qids(bank_rows, kp, n=3):
    """只挑客观题。主观题（short）由老师批改，自动判卷给 None，
    混进来会让「3 题全对」这条断言不成立——那不是门功能坏了，是取题取错了。"""
    return [q["id"] for q in bank_rows
            if q.get("kp") == kp and q.get("type") in ("single", "judge")][:n]


def _right(bank_rows, qid):
    q = next(x for x in bank_rows if x["id"] == qid)
    a = q["answer"]
    return a if isinstance(a, list) else [a]


def _wrong(bank_rows, qid):
    q = next(x for x in bank_rows if x["id"] == qid)
    right = set(_right(bank_rows, qid))
    for o in q["options"]:
        if o["key"] not in right:
            return [o["key"]]
    return ["?"]


def _checks():
    out = []

    def chk(name, ok, detail=""):
        out.append((name, bool(ok), str(detail)[:150]))

    before = {p: _digest(p) for p in GUARDED}
    tmp = tempfile.mkdtemp(prefix="api_v10_")
    ctx = Context(data_dir=os.path.join(tmp, "store"),
                  bank_path=os.path.join(ROOT, "assess", "questions.json"),
                  logfile=os.path.join(tmp, "review_log.jsonl"),
                  queue_log=os.path.join(tmp, "queue_log.jsonl"))

    with open(os.path.join(ROOT, "assess", "questions.json"),
              encoding="utf-8") as f:
        raw = json.load(f)
    rows = raw["questions"] if isinstance(raw, dict) else raw
    a_ids, b_ids = _qids(rows, KP_A), _qids(rows, KP_B)
    chk("题库里两个知识点各有 3 道题可用", len(a_ids) == 3 and len(b_ids) == 3,
        (len(a_ids), len(b_ids)))

    # ---- 灌数据：G01 的 A 全对、B 全错；G02 的 A 两对一错、B 全对 ----
    store = ctx.store()
    plan = [
        ("G01", KP_A, a_ids, True),
        ("G01", KP_B, b_ids, False),
        ("G02", KP_A, a_ids, None),     # None = 前两题对、第三题错
        ("G02", KP_B, b_ids, True),
    ]
    for grp, kp, qids, mode in plan:
        items = [{"seq": i + 1, "qid": qid, "kp": kp, "tier": "base",
                  "anchor": False, "est_sec": 45} for i, qid in enumerate(qids)]
        paper = SimpleNamespace(band="5-6", topic="T-TOM-01", seed=7, items=items)
        iss = store.issue(paper, CLASS, grp, sess_id=f"{grp}-W1")
        for i, qid in enumerate(qids):
            if mode is True:
                ans = _right(rows, qid)
            elif mode is False:
                ans = _wrong(rows, qid)
            else:
                ans = _right(rows, qid) if i < 2 else _wrong(rows, qid)
            store.submit(iss["issue_id"], qid, ans, duration_ms=40000)

    # 两条答疑挂在 G01 的 B 知识点上：一条看到第 2 层提示，一条只看第 0 层
    for lvl in (2, 0):
        store.log_qa({"qa_id": f"qa-{lvl}", "class_id": CLASS, "grp_id": "G01",
                      "topic_id": "T-TOM-01", "band": "5-6", "kp": KP_B,
                      "question_type": "concept", "hint_level": lvl})

    srv = make_server(ctx, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def api(path):
        req = urllib.request.Request(base + path, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    try:
        # ---- 1. 契约：v0.1 仍 11，v0.5 仍 5，v1.0 新增 1 ----
        st, d = api("/api/health")
        h = d.get("data") or {}
        chk("v0.1 契约端点仍是 11", h.get("endpoints") == 11, h.get("endpoints"))
        chk("v0.5 扩展端点仍是 5", h.get("endpoints_v05") == 5, h.get("endpoints_v05"))
        chk("v1.0 扩展端点 = 1", h.get("endpoints_v10") == 1, h.get("endpoints_v10"))

        # ---- 2. 第一层：班级 ----
        st, d = api(f"/api/dashboard/drill?class_id={CLASS}")
        r1 = d.get("data") or {}
        chk("班级层 200 且 level=class", st == 200 and r1.get("level") == "class",
            (st, r1.get("level")))
        by = {x["grp_id"]: x for x in (r1.get("rows") or [])}
        chk("班级层 2 个小组", set(by) == {"G01", "G02"}, sorted(by))
        chk("G01 合计 6 题已批、对 3 题",
            by.get("G01", {}).get("graded") == 6
            and by.get("G01", {}).get("correct") == 3,
            {k: by.get("G01", {}).get(k) for k in ("graded", "correct")})
        chk("G01 薄弱点只报未掌握的 B",
            by.get("G01", {}).get("weak_kp") == [KP_B],
            by.get("G01", {}).get("weak_kp"))
        chk("G02 没有未掌握的知识点",
            by.get("G02", {}).get("weak_kp") == [],
            by.get("G02", {}).get("weak_kp"))
        # 班级层一行是一个「小组整体」：G02 六题对五题，档位就该是已掌握。
        # 它下面 A 是待巩固、B 是已掌握，平均之后看不出来——这正是要下钻的理由。
        chk("G02 整体 5/6 判已掌握",
            by.get("G02", {}).get("level_name") == "已掌握",
            by.get("G02", {}).get("level_name"))

        st, d = api(f"/api/dashboard/drill?class_id={CLASS}&grp_id=G02")
        g2 = {x["kp"]: x for x in ((d.get("data") or {}).get("rows") or [])}
        chk("下钻后 G02 的 A 才显出待巩固（2/3）",
            g2.get(KP_A, {}).get("level_name") == "待巩固",
            g2.get(KP_A, {}).get("level_name"))

        # ---- 3. 第二层：小组 ----
        st, d = api(f"/api/dashboard/drill?class_id={CLASS}&grp_id=G01")
        r2 = d.get("data") or {}
        chk("小组层 200 且 level=group",
            st == 200 and r2.get("level") == "group", (st, r2.get("level")))
        kp_rows = {x["kp"]: x for x in (r2.get("rows") or [])}
        chk("小组层 2 个知识点", set(kp_rows) == {KP_A, KP_B}, sorted(kp_rows))
        chk("A 已掌握、B 未掌握",
            kp_rows.get(KP_A, {}).get("level_name") == "已掌握"
            and kp_rows.get(KP_B, {}).get("level_name") == "未掌握",
            {k: kp_rows.get(k, {}).get("level_name") for k in (KP_A, KP_B)})
        chk("答疑挂到 (组, 知识点) 而不是班级",
            kp_rows.get(KP_B, {}).get("qa_n") == 2
            and kp_rows.get(KP_A, {}).get("qa_n") == 0,
            {k: kp_rows.get(k, {}).get("qa_n") for k in (KP_A, KP_B)})
        chk("看过第 2 层提示的比例 = 0.5",
            kp_rows.get(KP_B, {}).get("qa_l2plus_rate") == 0.5,
            kp_rows.get(KP_B, {}).get("qa_l2plus_rate"))

        # ---- 4. 第三层：知识点 ----
        st, d = api(f"/api/dashboard/drill?class_id={CLASS}&grp_id=G01&kp={KP_B}")
        r3 = d.get("data") or {}
        chk("知识点层 200 且 level=kp",
            st == 200 and r3.get("level") == "kp", (st, r3.get("level")))
        chk("知识点层 3 道题", len(r3.get("rows") or []) == 3,
            len(r3.get("rows") or []))
        chk("3 题全错，acc=0", all(x["acc"] == 0 for x in (r3.get("rows") or [])),
            [x.get("acc") for x in r3.get("rows") or []])
        chk("题干、题号都下发",
            all(x.get("question_id") and x.get("stem") for x in r3.get("rows") or []))
        chk("面包屑三级完整", [b["level"] for b in (r3.get("breadcrumb") or [])]
            == ["class", "group", "kp"], r3.get("breadcrumb"))

        # ---- 5. 跳级与越界 ----
        st, _ = api(f"/api/dashboard/drill?class_id={CLASS}&kp={KP_B}")
        chk("给 kp 不给 grp_id → 400（不猜小组）", st == 400, st)
        st, _ = api(f"/api/dashboard/drill?class_id={CLASS}&grp_id=G99")
        chk("不存在的小组 → 404（不拿空数组冒充）", st == 404, st)
        st, _ = api(f"/api/dashboard/drill?class_id={CLASS}&grp_id=G01&kp=SCI-9-9-99")
        chk("不属于该组的知识点 → 404", st == 404, st)
        st, _ = api("/api/dashboard/drill?class_id=C000-00")
        chk("没有派发记录的班级 → 404", st == 404, st)

        # ---- 6. 与 /api/dashboard 对账 ----
        st, d = api(f"/api/dashboard?class_id={CLASS}")
        ms = (d.get("data") or {}).get("mastery") or []
        g01 = [x for x in ms if x["grp_id"] == "G01"]
        chk("下钻合计 = 看板 mastery 合计（G01 均 6 题）",
            sum(x["graded"] for x in g01) == by["G01"]["graded"],
            (sum(x["graded"] for x in g01), by["G01"]["graded"]))

        # ---- 7. 匿名化 ----
        banned = {"student", "student_id", "real_name", "name", "stu_name"}
        blobs = [json.dumps(r1, ensure_ascii=False),
                 json.dumps(r2, ensure_ascii=False),
                 json.dumps(r3, ensure_ascii=False)]
        hit = [b for b in banned if any(f'"{b}"' in s for s in blobs)]
        chk("三层响应都不含个人标识", not hit, hit)

        # ---- 8. 只读 ----
        after = {p: _digest(p) for p in GUARDED}
        chk("自检未改动题库与注册表", before == after,
            [os.path.basename(p) for p in GUARDED if before[p] != after[p]])
    finally:
        srv.shutdown()

    return out


def main() -> int:
    res = _checks()
    print("=" * 72)
    print("看板三级下钻（v1.0）· 真实 HTTP 自检")
    print("=" * 72)
    bad = [r for r in res if not r[1]]
    for name, ok, detail in res:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"　← {detail}" if not ok and detail else ""))
    print("-" * 72)
    print(f"{'全部通过' if not bad else '未通过 %d 项' % len(bad)}（{len(res)} 项）")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
