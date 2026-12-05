# -*- coding: utf-8 -*-
"""黄瓜开课总表题包：把 33 道新出题与 83 道通用复用题合成一个候选包。

    python tools/build_cucumber_bank.py --check      # 只校验，不落盘
    python tools/build_cucumber_bank.py --plan       # 打印 16 个知识点的构成
    python tools/build_cucumber_bank.py --simulate   # 临时库验证 116 道能组出卷
    python tools/build_cucumber_bank.py --write      # 落盘 assess/candidates_cucumber_total.json
    python tools/build_cucumber_bank.py --selftest   # 自测（含故意弄坏看闸响不响）

**为什么要有这一步**：黄瓜课题要开课，16 个知识点各需 6 道已审题，共 96 道。
黄瓜自己只出了 33 道，差 69 道；题库里 107 道全归番茄，一道也借不过来。
`assess/cucumber_plan.json` 从 round2 / round3 里挑出 83 道**不带作物语境**的通用题，
加上 33 道新题，正好覆盖 16 个知识点——但这些题分散在两个包里，教研组要审两张表。

本工具把它们压成**一个包**：`assess/candidates_cucumber_total.json`（116 道），
每道题已定好归属 `T-CUC-01`，编号沿用原题号（新出的 QCU-34-01、复用的 Q79-37 一眼可分）。
之后照常用审核表出表、回收、写回：

    python tools/review_queue_sheet.py --export \\
        --candidate assess/candidates_cucumber_total.json --title 黄瓜开课总表
    python tools/review_queue_sheet.py --import out/题目审核作业包/黄瓜开课总表.xlsx \\
        --candidate assess/candidates_cucumber_total.json --write
    python tools/review_queue_sheet.py --import out/题目审核作业包/黄瓜开课总表.xlsx \\
        --candidate assess/candidates_cucumber_total.json --apply-bank --ack-c17

**三道硬规矩**：
1. 归属只能 `T-CUC-01`：这是开课总表，混进别的课题就失去意义。
2. 不代签：源包里 round2 的 83 道带 `bootstrap:v0.1` 假签名，一律清洗成
   `status=pending / reviewed_by=null`，等教研组填真名；不清洗就会带着假签入库。
3. 不带别的作物语境：题干里写着番茄的题派给黄瓜，学生一眼就知道不是自己那块地。

**与别的批次的关系**：这 83 道原本是 round2（52 道）和 round3（31 道）的候选。
借给黄瓜后，round2 还剩 45 道、round3 还剩 37 道，需要另行定归属——
番茄课题已有 107 道已审题，开课不受影响；round3 的「12→16 加厚」要重新算。
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

TOPIC = "T-CUC-01"
BATCH = "cucumber-total-v1"
PLAN = os.path.join(ROOT, "assess", "cucumber_plan.json")
OUT = os.path.join(ROOT, "assess", "candidates_cucumber_total.json")
BANK = os.path.join(ROOT, "assess", "questions.json")
KP = os.path.join(ROOT, "answer", "kp.json")
NEED = 6  # 每个知识点进主题库的最低题量，与 tools/fill_topic.py 的闸一致

# 源包：标签、路径。顺序决定同 kp 内的排序（新出的排前面，教研组先看没先例的）
SOURCES = [
    ("新出", os.path.join(ROOT, "assess", "candidates_cucumber.json")),
    ("round2复用", os.path.join(ROOT, "assess", "candidates_round2.json")),
    ("round3复用", os.path.join(ROOT, "assess", "candidates_round3.json")),
]

# 别的作物名。出现在题干里又不提黄瓜，说明这道题是拿别的作物写的，
# 派给黄瓜课题会让学生觉得「老师拿错卷子了」。
OTHER_CROPS = ["番茄", "西红柿", "菜豆", "豆角", "玉米", "青菜", "小白菜", "白菜",
               "萝卜", "土豆", "辣椒", "茄子", "小麦", "水稻", "南瓜", "向日葵"]

NOTE = ("黄瓜开课总表候选：系统按 16 个知识点配额合成，未经教研组审核、无真人签名。"
        "须在审核表逐条填真名后方可入库。")


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _rows(path):
    """候选包既可能是裸 list，也可能是 {"questions": [...]}。"""
    d = _load(path)
    return d["questions"] if isinstance(d, dict) and "questions" in d else d


def _kp_index() -> dict:
    d = _load(KP)
    rows = d.get("kp") or d.get("kps") or (d if isinstance(d, list) else [])
    return {k["code"]: k for k in rows}


def _bands() -> list:
    from prep import registry
    for t in registry.topics():
        if t["code"] == TOPIC:
            return list(t.get("bands") or [])
    raise ValueError(f"注册表里没有课题 {TOPIC}")


# ----------------------------------------------------------------------
# 合成
# ----------------------------------------------------------------------
def build(plan_path: str = None, sources: list = None) -> list:
    """按 plan 把 33 道新题与 83 道复用题拼成 116 道，返回题目列表（未校验）。"""
    pl = _load(plan_path or PLAN)["rows"]
    srcs = sources if sources is not None else SOURCES
    by_label = {}
    for label, path in srcs:
        if not os.path.exists(path):
            raise FileNotFoundError(f"缺源包：{path}")
        for q in _rows(path):
            by_label.setdefault(label, {})[q["id"]] = q

    order = [label for label, _ in srcs]
    items = []
    for key in pl:  # dict 保序：3-4 的三个 kp → 5-6 → 7-9
        row = pl[key]
        band, kp = row["band"], row["kp"]
        # 新出的题：黄瓜包里该 kp 的全部
        fresh = [q for q in by_label.get("新出", {}).values()
                 if q["band"] == band and q["kp"] == kp]
        fresh.sort(key=lambda q: q["id"])
        # 新出的排前面：这 33 道没有先例，最需要逐字看
        for q in fresh:
            items.append(_clean(q, "新出", band, kp))
        # 复用的题：plan 指定的 id，按标签分组
        for qid in row["reuse"]:
            for label in order[1:]:
                src = by_label.get(label, {}).get(qid)
                if src is not None:
                    items.append(_clean(src, label, band, kp))
                    break
            else:
                # 找不到的 id 也占个位，交给 check() 报错，不要静默丢题
                items.append({"_missing": qid, "band": band, "kp": kp,
                              "id": qid, "origin_batch": "缺失"})
    return items


def _clean(q: dict, label: str, band: str, kp: str) -> dict:
    """统一成干净候选：清掉源包里的假签名，钉死归属与批次。"""
    item = dict(q)
    item["band"] = band
    item["kp"] = kp
    item.pop("review_batch", None)
    item.update({
        "status": "pending",
        "reviewed_by": None,
        "reviewed_at": None,
        "topic_id": TOPIC,
        "review_batch": BATCH,
        "review_note": NOTE,
        "origin_batch": label,
        "origin_source": q.get("source") or "",
    })
    return item


# ----------------------------------------------------------------------
# 校验
# ----------------------------------------------------------------------
def check(items: list, plan_path: str = None, strict: bool = False,
          bank_path: str = None) -> tuple:
    """返回 (problems, warns)。problems 非空就不该落盘。

    bank_path 只在自测里用：注入一个「本包已写回」的临时库，验证闸 4 不会误判。
    """
    pl = _load(plan_path or PLAN)["rows"]
    bands = _bands()
    problems, warns = [], []
    kps = _kp_index()

    # 闸1：题目缺失（源包里找不到的复用 id）
    missing = [q["id"] for q in items if q.get("_missing")]
    if missing:
        problems.append(f"{len(missing)} 道复用题在源包里找不到：{missing[:5]}")

    real = [q for q in items if not q.get("_missing")]

    # 闸2：归属
    bad_topic = [q["id"] for q in real if q.get("topic_id") != TOPIC]
    if bad_topic:
        problems.append(f"{len(bad_topic)} 道归属不是 {TOPIC}：{bad_topic[:5]}")

    # 闸3：学段
    bad_band = [q["id"] for q in real if q.get("band") not in bands]
    if bad_band:
        problems.append(f"{len(bad_band)} 道学段不在课题范围 {bands}：{bad_band[:5]}")

    # 闸4：题号唯一，且不能撞主题库里「别人的」题
    ids = [q["id"] for q in real]
    dup = [k for k, v in collections.Counter(ids).items() if v > 1]
    if dup:
        problems.append(f"{len(dup)} 个题号重复：{dup[:5]}")
    bank_rows = {q["id"]: q for q in _load(bank_path or BANK)["questions"]}
    this_pack = os.path.basename(OUT)
    clash, merged = [], []
    for i in set(ids):
        old = bank_rows.get(i)
        if old is None:
            continue
        # 本包写回过的题当然在库里，merged_from 指向自己就是同一道题，放行。
        # 指向别的包、或者根本没有 merged_from，说明这个号被占了。
        if old.get("merged_from") == this_pack:
            merged.append(i)
        else:
            clash.append(i)
    if clash:
        problems.append(f"{len(clash)} 道题号已在主题库里且不是本包合并的：{clash[:5]}")

    # 闸5：每个知识点够 6 道（plan 的配额必须真的落成题）
    per = collections.Counter((q["band"], q["kp"]) for q in real)
    for key, row in pl.items():
        band, kp = row["band"], row["kp"]
        got = per.get((band, kp), 0)
        if got < row["need"]:
            problems.append(f"{kp}（{band}）只有 {got} 道，需 {row['need']} 道")
        if got != row["total"]:
            problems.append(f"{kp}（{band}）计划 {row['total']} 道、实际 {got} 道")

    # 闸6：知识点必须在库里
    unknown = sorted({q["kp"] for q in real if q["kp"] not in kps})
    if unknown:
        problems.append(f"{len(unknown)} 个知识点不在 answer/kp.json：{unknown[:5]}")

    # 闸7：别的作物语境——默认只警告，strict 时升级
    leak = []
    for q in real:
        text = q.get("stem", "") + "".join(o.get("text", "") for o in q.get("options") or [])
        hit = [c for c in OTHER_CROPS if c in text]
        if hit and "黄瓜" not in text:
            leak.append(f"{q['id']}（{'/'.join(hit)}）")
    if leak:
        msg = f"{len(leak)} 道题带别的作物语境且未提黄瓜：{leak[:5]}"
        (problems if strict else warns).append(msg)

    # 闸8：签名字段被清洗干净（不清洗会带着 bootstrap 假签入库）
    dirty = [q["id"] for q in real
             if q.get("reviewed_by") or q.get("status") != "pending"]
    if dirty:
        problems.append(f"{len(dirty)} 道没清洗干净（仍带审核人或非 pending）：{dirty[:5]}")

    return problems, warns


# ----------------------------------------------------------------------
# 模拟组卷
# ----------------------------------------------------------------------
def simulate(items: list, out_dir: str = None) -> dict:
    """把这 116 道当成已审入库（临时库），看三个学段能否各出一份卷。"""
    from assess.bank import Bank
    from assess.paper import Blueprint, assemble

    d = out_dir or tempfile.mkdtemp(prefix="cuc_total_")
    os.makedirs(d, exist_ok=True)
    tmp_bank = os.path.join(d, "bank.json")
    stamped = []
    for q in items:
        if q.get("_missing"):
            continue
        x = dict(q)
        x.update({"status": "approved", "reviewed_by": "模拟（不落盘）",
                  "reviewed_at": "2000-01-01T00:00:00+0800"})
        stamped.append(x)
    with io.open(tmp_bank, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": {"topic": TOPIC, "simulated": True},
                   "questions": stamped}, f, ensure_ascii=False, indent=2)

    bank = Bank(tmp_bank)
    reject = [i for i in bank.issues if i["level"] == "reject"]
    warn = [i for i in bank.issues if i["level"] == "warn"]
    papers = {}
    for band in _bands():
        kps = sorted({q["kp"] for q in stamped if q["band"] == band})
        bp = Blueprint.for_band(band, kps, topic_id=TOPIC)
        paper = assemble(bank, bp, seed=7)
        papers[band] = {"items": len(paper.items), "gaps": list(paper.gaps),
                        "warnings": list(paper.warnings),
                        "covered": paper.covered, "challenge": paper.n_challenge,
                        "coverage_ok": paper.coverage_ok}
    return {"ok": not reject and all(p["coverage_ok"] for p in papers.values()),
            "reject": reject, "warn_count": len(warn), "papers": papers,
            "bank_size": len(stamped), "tmp": d}


# ----------------------------------------------------------------------
# 自测
# ----------------------------------------------------------------------
def selftest() -> int:
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    try:
        items = build()
        real = [q for q in items if not q.get("_missing")]
        probs, warns = check(items)
        chk("合成 116 道（33 新 + 83 复用）", len(real) == 116, len(real))
        chk("校验全过", not probs, str(probs[:2]))
        chk("全部归 T-CUC-01", all(q["topic_id"] == TOPIC for q in real))
        chk("全部 pending 且无签名",
            all(q["status"] == "pending" and not q["reviewed_by"] for q in real))
        chk("题号唯一", len({q["id"] for q in real}) == 116)

        per = collections.Counter((q["band"], q["kp"]) for q in real)
        chk("16 个知识点每个 ≥6 道",
            len(per) == 16 and all(v >= NEED for v in per.values()),
            f"{len(per)} 个 kp，最少 {min(per.values())}")
        by_band = [sum(1 for q in real if q["band"] == b) for b in _bands()]
        # 2026-12-05：3-4 的 6 道卷须题并入 7-9，3-4 31→25、7-9 49→55
        chk("三学段题量 = 25/36/55", by_band == [25, 36, 55], by_band)

        # 清洗：round2 源包里 Q34-25 带 bootstrap:v0.1，合成后必须变 None
        src_boot = [q for q in _rows(SOURCES[1][1]) if q.get("reviewed_by")]
        chk("源包确实带 bootstrap 假签（否则本测试无意义）", len(src_boot) > 0,
            len(src_boot))
        chk("合成的题里没有一个 bootstrap 签名",
            not any(str(q.get("reviewed_by") or "").startswith("bootstrap")
                    for q in real))

        chk("来源列三档齐全",
            {q["origin_batch"] for q in real} == {"新出", "round2复用", "round3复用"},
            {q["origin_batch"] for q in real})

        def _fresh_first(grp):
            """同知识点内，不能出现「复用题在前、新出题在后」——教研组顺着往下审，
            先看完没先例的，再看已在别处出过一轮的。"""
            seen_other = False
            for q in grp:
                if q["origin_batch"] != "新出":
                    seen_other = True
                elif seen_other:
                    return False
            return True

        groups = collections.OrderedDict()
        for q in real:
            groups.setdefault((q["band"], q["kp"]), []).append(q)
        chk("每个知识点内新出题排在复用题前面",
            all(_fresh_first(g) for g in groups.values()),
            [k for k, g in groups.items() if not _fresh_first(g)][:3])

        # ---- 故意弄坏，看闸响不响 ----
        bad1 = [dict(q) for q in items]
        for q in bad1:
            if not q.get("_missing") and q["origin_batch"] == "round2复用":
                q["topic_id"] = "T-TOM-01"
                break
        p1, _ = check(bad1)
        chk("归属被改成番茄能查出", any("归属不是" in x for x in p1), str(p1[:1]))

        bad2 = [q for q in items if q.get("id") != real[3]["id"]]
        p2, _ = check(bad2)
        chk("少一道题能查出（配额对不上）", any("只有" in x or "计划" in x for x in p2),
            str(p2[:2]))

        bad3 = [dict(q) for q in items]
        for q in bad3:
            if not q.get("_missing"):
                q["reviewed_by"] = "bootstrap:v0.1"
                break
        p3, _ = check(bad3)
        chk("假签名没洗干净能查出", any("没清洗干净" in x for x in p3), str(p3[:1]))

        bad4 = [dict(q) for q in items]
        for q in bad4:
            if not q.get("_missing"):
                q["stem"] = "番茄的卷须有什么用？"
                q["options"] = []
                break
        p4, w4 = check(bad4)
        chk("番茄语境默认只警告", not p4 and any("别的作物" in x for x in w4), str(w4[:1]))
        p4s, _ = check(bad4, strict=True)
        chk("--strict 时番茄语境变硬拦", any("别的作物" in x for x in p4s), str(p4s[:1]))

        bad5 = items + [dict(real[0])]
        p5, _ = check(bad5)
        chk("题号重复能查出", any("重复" in x for x in p5), str(p5[:1]))

        bad6 = [dict(q) for q in items]
        for q in bad6:
            if not q.get("_missing"):
                q["band"] = "1-2"
                break
        p6, _ = check(bad6)
        chk("学段越界能查出", any("学段" in x for x in p6), str(p6[:1]))

        # 复用 id 找不到：把 plan 的某道换成不存在的号
        tmp_plan = os.path.join(tempfile.mkdtemp(prefix="cuc_plan_"), "p.json")
        pl = _load(PLAN)
        victim = next(v for v in pl["rows"].values() if v["reuse"])
        victim["reuse"] = ["Q99-999"] + victim["reuse"][1:]
        with io.open(tmp_plan, "w", encoding="utf-8", newline="\n") as f:
            json.dump(pl, f, ensure_ascii=False)
        items7 = build(plan_path=tmp_plan)
        p7, _ = check(items7, plan_path=tmp_plan)
        chk("复用题号不存在能查出", any("找不到" in x for x in p7), str(p7[:1]))

        # 写回之后的回归点：116 道全在库里。闸 4 必须能分清「本包合并的」和「被别的包占的」，
        # 否则每跑一次 --check 都报 116 个假冲突——这一轮就是这么挂的 7 项 CI。
        tmpdir8 = tempfile.mkdtemp(prefix="cuc_bank_")
        pack_name = os.path.basename(OUT)
        mine = {"meta": {}, "questions":
                [dict(q, status="approved", merged_from=pack_name) for q in real]}
        p8 = os.path.join(tmpdir8, "mine.json")
        with io.open(p8, "w", encoding="utf-8", newline="\n") as f:
            json.dump(mine, f, ensure_ascii=False)
        chk("本包已写回时不误报题号冲突", not check(items, bank_path=p8)[0],
            str(check(items, bank_path=p8)[0][:1]))
        theirs = {"meta": {}, "questions":
                  [dict(q, status="approved", merged_from="candidates_round2.json")
                   for q in real]}
        p9 = os.path.join(tmpdir8, "theirs.json")
        with io.open(p9, "w", encoding="utf-8", newline="\n") as f:
            json.dump(theirs, f, ensure_ascii=False)
        chk("题号被别的包占用时能查出",
            any("不是本包合并" in x for x in check(items, bank_path=p9)[0]),
            str(check(items, bank_path=p9)[0][:1]))

        # 模拟组卷
        sm = simulate(real, out_dir=tempfile.mkdtemp(prefix="cuc_st_"))
        chk("模拟组卷无 reject", not sm["reject"], str(sm["reject"][:1])[:120])
        chk("三个学段都能出卷且覆盖达标",
            all(p["coverage_ok"] for p in sm["papers"].values()),
            {k: (v["coverage_ok"], v["gaps"]) for k, v in sm["papers"].items()})
    finally:
        pass

    print("=" * 78)
    print("黄瓜开课总表题包 · 自测（临时目录，不动主题库）")
    print("=" * 78)
    failed = sum(1 for _, ok, _ in checks if not ok)
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" +
              (f"  {detail}" if detail and not ok else ""))
    print("-" * 78)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print(f"全部通过（{len(checks)} 项）")
    return 0


# ----------------------------------------------------------------------
def report(items: list, plan_path: str = None) -> None:
    real = [q for q in items if not q.get("_missing")]
    pl = _load(plan_path or PLAN)["rows"]
    print("=" * 78)
    print(f"黄瓜开课总表 · {len(real)} 道（{TOPIC}）")
    print("=" * 78)
    print(f"{'学段':<6}{'知识点':<18}{'新出':>5}{'复用':>5}{'合计':>5}  名称")
    kps = _kp_index()
    for key, row in pl.items():
        band, kp = row["band"], row["kp"]
        tot = sum(1 for q in real if q["band"] == band and q["kp"] == kp)
        fresh = sum(1 for q in real if q["band"] == band and q["kp"] == kp
                    and q["origin_batch"] == "新出")
        print(f"{band:<6}{kp:<18}{fresh:>5}{tot - fresh:>5}{tot:>5}  "
              f"{(kps.get(kp) or {}).get('name', '')}")
    print("-" * 78)
    by_band = collections.Counter(q["band"] for q in real)
    by_org = collections.Counter(q["origin_batch"] for q in real)
    print("按学段：" + "｜".join(f"{b} {by_band[b]} 道" for b in _bands()))
    print("按来源：" + "｜".join(f"{k} {v} 道" for k, v in by_org.items()))
    print(f"合计 {len(real)} 道，16 个知识点各 ≥{NEED} 道。")


def main() -> int:
    ap = argparse.ArgumentParser(description="黄瓜开课总表题包合成")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--strict", action="store_true", help="把作物语境警告升级为硬拦")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    items = build()
    probs, warns = check(items, strict=args.strict)

    if args.plan:
        report(items)

    if args.check or not (args.plan or args.simulate or args.write):
        print(f"\n校验：{len(items)} 道｜问题 {len(probs)}｜警告 {len(warns)}")
        for p in probs:
            print("  [拦] " + p)
        for w in warns:
            print("  [警] " + w)
        if probs:
            print("未通过，不要落盘。")
            return 1
        print("通过。")

    if args.simulate:
        sm = simulate(items)
        print(f"\n模拟组卷（临时库 {sm['bank_size']} 道）："
              f"reject {len(sm['reject'])}｜warn {sm['warn_count']}")
        for band, p in sm["papers"].items():
            print(f"  {band}: {p['items']} 题｜覆盖 {'达标' if p['coverage_ok'] else '不足'}"
                  f"｜挑战题 {p['challenge']}｜缺口 {p['gaps'] or '无'}")
            for w in p["warnings"][:3]:
                print("      警：" + str(w)[:80])
        if not sm["ok"]:
            print("模拟未通过。")
            return 1

    if args.write:
        if probs:
            print("有硬拦问题，拒绝落盘。", file=sys.stderr)
            return 1
        with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写入 {os.path.relpath(OUT, ROOT)}（{len(items)} 道）")
        print("下一步：python tools/review_queue_sheet.py --export "
              f"--candidate {os.path.relpath(OUT, ROOT)} --title 黄瓜开课总表")
    return 0


if __name__ == "__main__":
    sys.exit(main())
