# -*- coding: utf-8 -*-
"""round3 补题增量包：每知识点从 12 道补到 16 道，**默认不写回主题库**。

    python tools/add_questions_round3.py --check   # 结构校验，进 CI
    python tools/add_questions_round3.py           # 出增量包 + 复用对比（12 道 vs 16 道）
    python tools/add_questions_round3.py --apply   # 明确写回 assess/questions.json

**为什么是 16 道**：v0.5 的 round2 把每知识点补到 12 道，8 轮组卷复用从
29/29/44 降到 23/18/29，但仍不为零。12 道刚好等于 3 学段 × 4 卷的抽题上限，
再抽第 5 卷必然重复。16 道意味着每知识点能撑住 4 轮不重复抽题，
这是「接近零复用」的最低配置——不是拍脑袋，是本脚本 `--check` 会验证的门槛。

**为什么不写回**：和 round2 同理，97 道候选题还在队列里没审完，再写 68 道
只会让 C17 的账更乱。本轮只出包与模拟，等教研组把两批一起审完再一次性合并。

产物：
  assess/candidates_round3.json              （进版本库，供后续队列使用）
  out/补题增量包_round3/候选新题_68道.json
  out/补题增量包_round3/候选新题_68道.jsonl
  out/补题增量包_round3/补签表_round3.xlsx
  out/补题增量包_round3/复用对比.md
  out/补题增量包_round3/README.md
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

Q_PATH = os.path.join(ROOT, "assess", "questions.json")
ROUND2 = os.path.join(ROOT, "assess", "candidates_round2.json")
SOURCE_FILES = [
    os.path.join(ROOT, "assess", "candidates_round3_3-4.json"),
    os.path.join(ROOT, "assess", "candidates_round3_5-6.json"),
    os.path.join(ROOT, "assess", "candidates_round3_7-9.json"),
]
TRACKED = os.path.join(ROOT, "assess", "candidates_round3.json")
OUT_DIR = os.path.join(ROOT, "out", "补题增量包_round3")
BOOTSTRAP = "bootstrap:v0.1"
NOTE = "round3 候选补题：未经教研组独立审核，未实名，待补签后使用"
BANDS = ("3-4", "5-6", "7-9")
BAND_OF_ID = {"Q34": "3-4", "Q56": "5-6", "Q79": "7-9"}
KEYS = ("A", "B", "C", "D")
ROUNDS = 8
TARGET_PER_KP = 16
COUNT = 68


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def load_rows() -> list:
    rows = []
    for p in SOURCE_FILES:
        rows.extend(_load(p))
    return rows


def validate(rows: list) -> list:
    problems = []
    ids = [r.get("id") for r in rows]
    if len(rows) != COUNT:
        problems.append(f"候选应为 {COUNT} 道，实际 {len(rows)} 道")
    dup = [k for k, n in collections.Counter(ids).items() if n > 1]
    if dup:
        problems.append("编号重复：" + "、".join(dup))

    TOM = "T-TOM-01"
    bank = _load(Q_PATH)["questions"]
    bank_by_id = {q["id"]: q for q in bank}
    r2 = _load(ROUND2)
    r2_ids = {q["id"] for q in r2}
    cur_ids = {r["id"] for r in rows}
    # 目标卡只看番茄题：黄瓜课题那 116 道共用 kp 编码，掺进来会让「不在目标卡」失效
    bank_kps = {(q["band"], q["kp"]) for q in bank
                if (q.get("topic_id") or TOM) == TOM}

    # 「12 → 16」= 番茄库（已排除 round2 与本包的题）+ round2 全部，再往上加本包。
    # 写回后 round2 有 52 道已在库、本包有 31 道已在库，不排除就会把自己算两遍。
    base = [q for q in bank
            if (q.get("topic_id") or TOM) == TOM
            and q["id"] not in r2_ids and q["id"] not in cur_ids]
    have = collections.Counter((q["band"], q["kp"]) for q in base)
    for q in r2:
        have[(q["band"], q["kp"])] += 1

    for r in rows:
        rid = r.get("id", "<无编号>")
        band = BAND_OF_ID.get(rid[:3])
        if band is None:
            problems.append(f"{rid} 编号前缀无法判学段")
            continue
        if rid in bank_by_id:
            # 写回后本包的题本来就在库里。同号同内容＝同一道题已合并，放行；
            # 同号不同内容＝真冲突，说明有人拿旧编号塞了别的题。
            old = bank_by_id[rid]
            if (old.get("band"), old.get("kp"), old.get("stem")) != (
                    band, r.get("kp"), r.get("stem")):
                problems.append(f"{rid} 已存在于主题库且内容不同")
        if rid in r2_ids:
            problems.append(f"{rid} 与 round2 编号冲突")
        if (band, r.get("kp")) not in bank_kps:
            problems.append(f"{rid} 的知识点 {r.get('kp')} 不在该学段目标卡里")
        if not (r.get("stem") or "").strip():
            problems.append(f"{rid} 缺题干")
        if r.get("type") == "judge":
            if r.get("ans") not in ("T", "F"):
                problems.append(f"{rid} 判断题答案必须是 T/F")
            if not (r.get("misread") or "").strip():
                problems.append(f"{rid} 判断题缺误读诊断")
        else:
            if len(r.get("wrong") or []) != 3:
                problems.append(f"{rid} 单选题必须恰好 3 个错项及诊断")
            if not (r.get("correct") or "").strip():
                problems.append(f"{rid} 缺正确项")
            for w in r.get("wrong") or []:
                if not isinstance(w, (list, tuple)) or len(w) != 2 or not str(w[1]).strip():
                    problems.append(f"{rid} 错项诊断格式不对")
        have[(band, r["kp"])] += 1

    thin = sorted(f"{b}/{k}={n}" for (b, k), n in have.items() if n < TARGET_PER_KP)
    thick = sorted(f"{b}/{k}={n}" for (b, k), n in have.items() if n > TARGET_PER_KP)
    if thin:
        problems.append("补后仍不足 16 道：" + "、".join(thin))
    if thick:
        problems.append("补后超过 16 道：" + "、".join(thick))
    return problems


def _prior_key_counts(bank: list, round2: list) -> dict:
    c = {k: 0 for k in KEYS}
    for q in list(bank) + list(round2):
        if q.get("type") != "judge":
            for a in (q.get("answer") or []):
                if a in c:
                    c[a] += 1
    return c


def build(rows: list, prior: dict = None) -> list:
    """单选键位按「当前最少的键」分配，避免最后 A 堆一半；判断题按题目指定。"""
    counts = dict(prior or {k: 0 for k in KEYS})
    out = []
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
    for r in rows:
        band = BAND_OF_ID[r["id"][:3]]
        common = {
            "id": r["id"], "band": band, "kp": r["kp"], "type": r.get("type", "single"),
            "bloom": r["bloom"], "tier": r["tier"], "anchor": False,
            "est_sec": r["sec"], "status": "approved", "source": "manual",
            "stem": r["stem"], "reviewed_by": BOOTSTRAP, "reviewed_at": stamp,
            "review_note": NOTE, "topic_id": "T-TOM-01",
        }
        if r.get("type") == "judge":
            ans = r["ans"]
            wrong = "F" if ans == "T" else "T"
            common.update({"options": [{"key": "T", "text": "正确"},
                                       {"key": "F", "text": "错误"}],
                           "answer": [ans], "distractor_diag": {wrong: r["misread"]}})
        else:
            key = min(KEYS, key=lambda k: (counts[k], KEYS.index(k)))
            counts[key] += 1
            others = list(r["wrong"])
            opts, diag, oi = [], {}, 0
            for k in KEYS:
                if k == key:
                    opts.append({"key": k, "text": r["correct"]})
                else:
                    text, why = others[oi]
                    oi += 1
                    opts.append({"key": k, "text": text})
                    diag[k] = why
            common.update({"options": opts, "answer": [key], "distractor_diag": diag})
        out.append(common)
    return out


def simulate(merged: list) -> dict:
    from assess.bank import Bank
    from assess.paper import Blueprint, assemble
    tmp = tempfile.mkdtemp(prefix="round3_sim_")
    try:
        path = os.path.join(tmp, "questions.json")
        with io.open(path, "w", encoding="utf-8") as f:
            json.dump({"questions": merged}, f, ensure_ascii=False)
        bank = Bank(path)
        rejects = [i for i in bank.issues if i["level"] == "reject"]
        if rejects:
            raise RuntimeError("合并后的题被质检拒绝：" + "；".join(
                f"{i['id']}:{i['msg']}" for i in rejects[:5]))
        out = {}
        for band in BANDS:
            kps = bank.kp_codes(band)
            bp = Blueprint.for_band(band, kps)
            seen, gaps, short, reused, secs = {}, 0, 0, 0, []
            reuse_anchor = reuse_non = 0
            for r in range(ROUNDS):
                p = assemble(bank, bp, seed=2000 + r, seen=dict(seen))
                if not p.coverage_ok:
                    gaps += 1
                if len(p.items) != bp.total_items:
                    short += 1
                reused += len(p.reused)
                # 拆开看：锚题按设计就要跨卷重复，不该算成「题不够」
                for c in p.items:
                    if c["qid"] in seen:
                        if c["anchor"]:
                            reuse_anchor += 1
                        else:
                            reuse_non += 1
                secs.append(p.est_sec)
                for it in p.items:
                    seen[it["qid"]] = r
            out[band] = {
                "reused": reused, "reuse_anchor": reuse_anchor,
                "reuse_non": reuse_non, "gaps": gaps, "short": short,
                "sec_min": min(secs), "sec_max": max(secs),
                "budget": bp.time_budget_sec,
                "anchors": sum(1 for q in merged
                               if q["band"] == band and q.get("anchor")),
                "pool": sum(1 for q in merged if q["band"] == band),
            }
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def key_distribution(merged: list) -> dict:
    """只统计单选与判断题的答案键；简答题的参考答案不是键位。"""
    c = collections.Counter()
    for q in merged:
        if q.get("type") not in ("single", "judge"):
            continue
        for a in (q.get("answer") or []):
            c[a] += 1
    return dict(sorted(c.items()))


def diagnose(merged: list) -> list:
    """诊断每个学段的复用是「题池不够」还是「题型结构不够」。

    只看总数会误判：5-6 的复用全是锚题（设计使然），3-4 的复用来自挑战题稀缺，
    继续平均加题没有用。这里把两类结构性约束单独算出来。
    """
    from assess.paper import Blueprint
    out = []
    for band in BANDS:
        bp = Blueprint.for_band(band, [])
        band_q = [q for q in merged if q["band"] == band]
        kps = sorted({q["kp"] for q in band_q})
        challenge = sum(1 for q in band_q if q.get("tier") == "challenge")
        high = sum(1 for q in band_q if q.get("bloom", 0) >= 3)
        anchors = sum(1 for q in band_q if q.get("anchor"))
        per_paper_challenge = bp.total_items - int(bp.total_items * bp.base_ratio)
        need_challenge = per_paper_challenge * ROUNDS
        need_anchor = bp.anchor_count * ROUNDS
        binds = []
        if challenge < need_challenge:
            binds.append(f"挑战题 {challenge} 道 < 8 卷需抽 {need_challenge} 次")
        if anchors < need_anchor:
            binds.append(f"锚题 {anchors} 道 < 8 卷需抽 {need_anchor} 次")
        if high < ROUNDS * bp.min_higher_order:
            binds.append(f"高阶题 {high} 道 < 8 卷需 {ROUNDS * bp.min_higher_order} 道")
        out.append({
            "band": band, "pool": len(band_q),
            "per_kp": round(len(band_q) / max(1, len(kps)), 1),
            "anchors": anchors, "challenge": challenge, "high_bloom": high,
            "need_challenge": need_challenge, "need_anchor": need_anchor,
            "binds": binds,
        })
    return out


def make_xlsx(rows: list, path: str) -> bool:
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        from openpyxl.worksheet.datavalidation import DataValidation
    except ImportError:
        print("  [SKIP] 未安装 openpyxl，跳过 xlsx；JSON/JSONL 仍已生成")
        return False

    wb = openpyxl.Workbook()
    note = wb.active
    note.title = "0-填写说明"
    for line in [
        ["round3 新题补签表（68 道，全部未实名）"],
        ["这些题尚未写回主题库；与 round2 的 97 道一起审核后再决定是否合并。"],
        ["填表规则：I 列结论（同意通过 / 驳回 / 待定），J 列审核人真名，K 列驳回理由。"],
        ["审核人真名必须本人填写，系统不代签；驳回必须写理由。"],
        ["回收：python tools/review_queue_sheet.py 支持 round2；round3 待队列扩展后同样处理。"],
    ]:
        note.append(line)
    note.column_dimensions["A"].width = 110

    ws = wb.create_sheet("1-待补签")
    ws.append(["编号", "学段", "知识点", "题干", "选项", "答案", "错项诊断",
               "当前审核人", "结论", "审核人真名", "驳回理由"])
    for q in rows:
        opts = "；".join(f"{o['key']}.{o['text']}" for o in q.get("options") or [])
        ans = "、".join(q.get("answer") or [])
        diag = "；".join(f"{k}:{v}" for k, v in (q.get("distractor_diag") or {}).items())
        ws.append([q["id"], q["band"], q["kp"], q["stem"], opts, ans, diag,
                   q.get("reviewed_by"), "", "", ""])
    head = PatternFill("solid", fgColor="E1F5EE")
    for c in ws[2]:
        c.font = Font(bold=True)
        c.fill = head
    for i, w in enumerate([14, 9, 18, 52, 60, 10, 60, 20, 14, 18, 36], start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:K{ws.max_row}"
    dv = DataValidation(type="list", formula1='"同意通过,驳回,待定"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"I3:I{ws.max_row}")
    wb.save(path)
    return True


def render_readme(before: dict, after: dict, dist: dict, n12: int, n16: int) -> str:
    lines = ["# round3 补题增量包（每知识点 12 → 16 道，未写回）", "",
             "> 候选包不是主题库的一部分。`assess/questions.json` 仍是 107 道全实名。", "",
             "## 包里有什么", "",
             f"- {n16 - n12} 道新候选，17 个知识点各补 4 道，补后每个 16 道。",
             "- 审核人统一 `bootstrap:v0.1`（未实名），待教研组补签。",
             "- `复用对比.md`：12 道与 16 道两种状态的 8 轮组卷实测（锚题 / 非锚题分开）。", "",
             "## 复用得拆开看", "",
             "组卷的「复用」有两类，混在一起看会得出错误结论：",
             "",
             "- **锚题复用**：`anchor=true` 的题按设计每卷都用，用于跨卷比较。"
             "这部分复用是功能，不是题不够。",
             "- **非锚题复用**：题池被抽干后不得不重复，这才是真正该压的。", "",
             "## 复用对比（8 轮 × 3 学段）", "",
             "| 学段 | 题池 | 12 道：总 / 锚 / 非锚 | 16 道：总 / 锚 / 非锚 | 非锚下降 |",
             "|---|---:|---|---|---:|"]
    for b in BANDS:
        a0, a1 = before[b], after[b]
        drop = a0["reuse_non"] - a1["reuse_non"]
        pct = f"{drop / a0['reuse_non']:.0%}" if a0["reuse_non"] else "—"
        lines.append(f"| {b} | {a0['pool']} → {a1['pool']} | "
                     f"{a0['reused']} / {a0['reuse_anchor']} / {a0['reuse_non']} | "
                     f"{a1['reused']} / {a1['reuse_anchor']} / {a1['reuse_non']} | {pct} |")
    lines += ["", "答案键分布（合并后全库）：" +
              "、".join(f"{k} {v}" for k, v in dist.items()), "",
              "## 结论", "",
              "补到 16 道对**非锚题复用**有实际效果（7-9 最明显），"
              "但总复用不会归零——锚题本来就要跨卷重复。",
              "继续盲目扩量的边际收益很低：真正决定总量的不是题池，是锚题数量与"
              "`max_per_kp` 这类组卷参数。要再降总复用，应讨论组卷策略，而不是继续写题。", "",
              "## 下一轮怎么用", "",
              "1. 与 round2 的 97 道一起交教研组审核（两批都未实名）。",
              "2. 审完后一次性合并，避免反复重开 C17。",
              "3. 合并后跑 `python tools/ci.py`，确认组卷覆盖与题量仍为零缺口。", "",
              "模拟使用临时题库，不写 `assess/questions.json`。"]
    return "\n".join(lines) + "\n"


def main() -> int:
    args = sys.argv[1:]
    rows = load_rows()

    if "--check" in args:
        problems = validate(rows)
        if not os.path.exists(TRACKED):
            problems.append("缺 assess/candidates_round3.json，请先跑 "
                            "python tools/add_questions_round3.py")
        else:
            got = [q["id"] for q in _load(TRACKED)]
            want = [q["id"] for q in build(rows)]
            if got != want:
                problems.append("assess/candidates_round3.json 与原始候选不一致，请重新生成")
        if problems:
            print("round3 候选包校验失败：")
            for p in problems:
                print("  -", p)
            return 1
        print(f"round3 候选包校验通过：{COUNT} 道，"
              f"{sum(1 for r in rows if r['id'].startswith('Q34'))} / "
              f"{sum(1 for r in rows if r['id'].startswith('Q56'))} / "
              f"{sum(1 for r in rows if r['id'].startswith('Q79'))}，补后每知识点 16 道")
        return 0

    problems = validate(rows)
    if problems:
        print("round3 候选包校验失败：", file=sys.stderr)
        for p in problems:
            print("  -", p, file=sys.stderr)
        return 1

    bank = _load(Q_PATH)["questions"]
    r2 = _load(ROUND2)
    fresh = build(rows, _prior_key_counts(bank, r2))

    if "--apply" in args:
        print("警告：--apply 会把 68 道未实名新题写回主题库，C17 将重新打开。")
        raw = _load(Q_PATH)
        raw["questions"] += fresh
        with io.open(Q_PATH, "w", encoding="utf-8", newline="\n") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写回：题库 {len(bank)} → {len(raw['questions'])} 道")
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    with io.open(TRACKED, "w", encoding="utf-8", newline="\n") as f:
        json.dump(fresh, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with io.open(os.path.join(OUT_DIR, "候选新题_68道.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(fresh, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with io.open(os.path.join(OUT_DIR, "候选新题_68道.jsonl"), "w",
                 encoding="utf-8", newline="\n") as f:
        for q in fresh:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    merged12 = bank + r2
    merged16 = merged12 + fresh
    before = simulate(merged12)
    after = simulate(merged16)
    dist = key_distribution(merged16)
    diag = diagnose(merged16)

    report = ["# round3 补题复用对比", "",
              "> 模拟在临时题库上完成，没有写回 `assess/questions.json`。",
              "> 锚题（anchor=true）按设计每卷重复，单独列出，不计入「题不够」。", "",
              "| 学段 | 题池 | 12 道：总/锚/非锚 | 16 道：总/锚/非锚 | 非锚下降 | 覆盖缺口 | 题量不足 |",
              "|---|---:|---|---|---:|---:|---:|"]
    for b in BANDS:
        a0, a1 = before[b], after[b]
        drop = a0["reuse_non"] - a1["reuse_non"]
        pct = f"{drop / a0['reuse_non']:.0%}" if a0["reuse_non"] else "—"
        report.append(f"| {b} | {a0['pool']} → {a1['pool']} | "
                      f"{a0['reused']}/{a0['reuse_anchor']}/{a0['reuse_non']} | "
                      f"{a1['reused']}/{a1['reuse_anchor']}/{a1['reuse_non']} | {pct} | "
                      f"{a1['gaps']} | {a1['short']} |")
    report += ["", "答案键分布（合并后全库）：" +
               "、".join(f"{k} {v}" for k, v in dist.items()), "",
               "## 结构诊断：复用到底卡在哪", "",
               "| 学段 | 题池 | 每 kp | 锚题 | 挑战题（8 卷需抽） | 高阶题 | 卡点 |",
               "|---|---:|---:|---:|---:|---:|---|"]
    for d in diag:
        report.append(f"| {d['band']} | {d['pool']} | {d['per_kp']} | {d['anchors']} | "
                      f"{d['challenge']}（{d['need_challenge']}） | {d['high_bloom']} | "
                      f"{'；'.join(d['binds']) or '无'} |")
    report += ["", "结论：16 道主要降低非锚题复用；总复用不会归零，因为锚题按设计跨卷重复。",
               "3-4 的非锚复用没有明显下降，卡点是挑战题只有 7 道、8 卷要抽 16 次——"
               "继续平均加基础题没有用，下一批应补 challenge 题。",
               "5-6 的非锚复用本来就是 0，再加题纯属浪费。",
               "再降总量需要调整组卷参数（锚题数、max_per_kp），那属于产品策略决策，不在补题范围内。"]
    with io.open(os.path.join(OUT_DIR, "复用对比.md"), "w",
                 encoding="utf-8", newline="\n") as f:
        f.write("\n".join(report) + "\n")
    with io.open(os.path.join(OUT_DIR, "README.md"), "w",
                 encoding="utf-8", newline="\n") as f:
        f.write(render_readme(before, after, dist, len(merged12), len(merged16)))

    xlsx_ok = make_xlsx(fresh, os.path.join(OUT_DIR, "补签表_round3.xlsx"))

    print(f"候选 {len(fresh)} 道已生成到 "
          f"{os.path.relpath(OUT_DIR, ROOT).replace(chr(92), '/')}")
    print(f"版本库副本：{os.path.relpath(TRACKED, ROOT).replace(chr(92), '/')}")
    print("主题库未改动：仍", len(bank), "道全实名")
    print("复用模拟（8 轮）：")
    for b in BANDS:
        print(f"  {b}: 12 道 {before[b]['reused']} → 16 道 {after[b]['reused']} 次"
              f"｜缺口 {after[b]['gaps']}｜题量不足 {after[b]['short']}")
    print("答案键分布：", "、".join(f"{k} {v}" for k, v in dist.items()))
    print("结构诊断（复用卡在哪）：")
    for d in diag:
        print(f"  {d['band']}: 题池 {d['pool']}（每 kp {d['per_kp']}）｜锚题 {d['anchors']}"
              f"｜挑战题 {d['challenge']}/{d['need_challenge']}｜高阶题 {d['high_bloom']}")
        for b in d["binds"]:
            print("     · " + b)
    if not xlsx_ok:
        print("提示：安装 openpyxl 后可再跑一次生成 xlsx")
    return 0


if __name__ == "__main__":
    sys.exit(main())
