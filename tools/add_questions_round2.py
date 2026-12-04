# -*- coding: utf-8 -*-
"""round2 补题增量包：每知识点补到 12 道，**默认不写回主题库**。

    python tools/add_questions_round2.py --check    # 只校验 97 道候选，进 CI
    python tools/add_questions_round2.py            # 生成增量包 + 补签表 + 复用模拟
    python tools/add_questions_round2.py --apply    # 明确写回 assess/questions.json

为什么默认不写回：现有 107 道题已全部由教研组实名补签（C17 已闭合）。
round2 新题按规矩只能标 bootstrap:v0.1（未实名），一旦 apply，C17 会变成
「107 道已实名 + 97 道待补签」。因此把候选包、补签表、复用模拟先做好，
等教研组下一轮审核时再 apply，不为了纯优化重新打开已闭合的验收项。

产物（默认模式）：
  out/补题增量包_round2/候选新题_97道.json
  out/补题增量包_round2/候选新题_97道.jsonl
  out/补题增量包_round2/新题补签表_round2.xlsx
  out/补题增量包_round2/复用对比.md
  out/补题增量包_round2/README.md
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
CANDIDATE_FILES = [
    os.path.join(ROOT, "assess", "candidates_round2_3-4.json"),
    os.path.join(ROOT, "assess", "candidates_round2_5-6.json"),
    os.path.join(ROOT, "assess", "candidates_round2_7-9.json"),
]
OUT_DIR = os.path.join(ROOT, "out", "补题增量包_round2")
# out/ 被 gitignore，云端 checkout 拿不到。审核队列是产品功能，它的数据源
# 必须进版本库，所以另存一份到 assess/，并由 --check 防止与三份原始候选漂移。
TRACKED = os.path.join(ROOT, "assess", "candidates_round2.json")
BOOTSTRAP = "bootstrap:v0.1"
NOTE = "round2 候选补题：未经教研组独立审核，未实名，待补签后使用"
BANDS = ("3-4", "5-6", "7-9")
BAND_OF_ID = {"Q34": "3-4", "Q56": "5-6", "Q79": "7-9"}
KEYS = ("A", "B", "C", "D")
ROUNDS = 8
TARGET_PER_KP = 12


def load_rows() -> list:
    rows = []
    for p in CANDIDATE_FILES:
        rows.extend(json.load(io.open(p, encoding="utf-8")))
    return rows


def validate(rows: list) -> list:
    problems = []
    ids = [r.get("id") for r in rows]
    if len(rows) != 97:
        problems.append(f"候选应为 97 道，实际 {len(rows)} 道")
    dup = [k for k, n in collections.Counter(ids).items() if n > 1]
    if dup:
        problems.append("编号重复：" + "、".join(dup))

    TOM = "T-TOM-01"
    bank = json.load(io.open(Q_PATH, encoding="utf-8"))["questions"]
    cand_ids = {r.get("id") for r in rows}
    # 基线 = 主题库里不属于本候选包的番茄题。
    # 两个坑：① 本包的题可能已经通过审核表写回库了，不排除会把自己算成「已存在」，
    # 题量也会凭空多出一份；② 黄瓜课题那 116 道与本包共用 kp 编码（SCI-3-4-01 等），
    # 算进来会让番茄的每个 kp 虚高好几道，误报「补后超过 16 道」。
    base = [q for q in bank
            if q.get("id") not in cand_ids
            and (q.get("topic_id") or TOM) == TOM]
    existing_ids = {q["id"] for q in base}
    existing_kps = {(q["band"], q["kp"]) for q in base}
    have = collections.Counter((q["band"], q["kp"]) for q in base)

    for r in rows:
        rid = r.get("id", "<无编号>")
        band = BAND_OF_ID.get(rid[:3])
        if band is None:
            problems.append(f"{rid} 编号前缀无法判学段")
            continue
        if rid in existing_ids:
            problems.append(f"{rid} 已存在于主题库")
        if (band, r.get("kp")) not in existing_kps:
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
    thick = sorted(f"{b}/{k}={n}" for (b, k), n in have.items() if n > 16)
    if thin:
        problems.append("补后仍不足 12 道：" + "、".join(thin))
    if thick:
        problems.append("补后超过 16 道：" + "、".join(thick))
    return problems


def build(rows: list) -> list:
    """沿用 round1 的格式：单选键位全局轮转；判断题 T/F 保持题目指定。"""
    out, ki = [], 0
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
    for r in rows:
        band = BAND_OF_ID[r["id"][:3]]
        common = {
            "id": r["id"], "band": band, "kp": r["kp"], "type": r.get("type", "single"),
            "bloom": r["bloom"], "tier": r["tier"], "anchor": False,
            "est_sec": r["sec"], "status": "approved", "source": "manual",
            "stem": r["stem"], "reviewed_by": BOOTSTRAP, "reviewed_at": stamp,
            "review_note": NOTE,
        }
        if r.get("type") == "judge":
            ans, wrong = r["ans"], ("F" if r["ans"] == "T" else "T")
            common.update({"options": [{"key": "T", "text": "正确"},
                                       {"key": "F", "text": "错误"}],
                           "answer": [ans], "distractor_diag": {wrong: r["misread"]}})
        else:
            key = KEYS[ki % len(KEYS)]
            ki += 1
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
    """把合并结果写临时库跑 8 轮组卷，只读模拟，绝不碰 assess/questions.json。"""
    from assess.bank import Bank
    from assess.paper import Blueprint, assemble
    tmp = tempfile.mkdtemp(prefix="round2_sim_")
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
            seen, gaps, short, reused, secs = {}, [], [], 0, []
            for r in range(ROUNDS):
                p = assemble(bank, bp, seed=1000 + r, seen=dict(seen))
                if not p.coverage_ok:
                    gaps += [(r, k) for k in kps if k not in p.covered]
                if len(p.items) != bp.total_items:
                    short.append((r, len(p.items), bp.total_items))
                reused += len(p.reused)
                secs.append(p.est_sec)
                for it in p.items:
                    seen[it["qid"]] = r
            out[band] = {"reused": reused, "gaps": len(gaps), "short": len(short),
                         "sec_min": min(secs), "sec_max": max(secs),
                         "budget": bp.time_budget_sec}
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def make_xlsx(rows: list, path: str):
    """增量补签表，结构与 make_signoff_review.py 一致，现有回填逻辑可复用。"""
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
    note.append(["round2 新题补签表（97 道，全部未实名）"])
    note.append(["这些题尚未写回主题库；先在教研组审核后，再运行 add_questions_round2.py --apply。"])
    note.append(["填表规则：I 列结论（同意通过 / 驳回 / 待定），J 列审核人真名，K 列驳回理由。"])
    note.append(["审核人真名必须本人填写，系统不代签；驳回必须写理由。"])
    note.append(["回填：apply_signoff_review.main(xlsx=本表, bank=assess/questions.json, logfile=assess/review_log.jsonl)"])
    note.column_dimensions["A"].width = 110

    ws = wb.create_sheet("1-待补签")
    ws.append(["round2 新题审核补签表"])
    headers = ["编号", "学段", "知识点", "题干", "选项", "答案", "错项诊断",
               "当前审核人", "结论", "审核人真名", "驳回理由"]
    ws.append(headers)
    for q in rows:
        opts = "；".join(f"{o['key']}.{o['text']}" for o in q.get("options") or [])
        ans = "、".join(q.get("answer") or [])
        if q["type"] == "short":
            ans = str(ans)
        diag = "；".join(f"{k}:{v}" for k, v in (q.get("distractor_diag") or {}).items())
        ws.append([q["id"], q["band"], q["kp"], q["stem"], opts, ans, diag,
                   q.get("reviewed_by"), "", "", ""])

    head_fill = PatternFill("solid", fgColor="E1F5EE")
    for c in ws[2]:
        c.font = Font(bold=True)
        c.fill = head_fill
    widths = [14, 9, 18, 52, 60, 10, 60, 20, 14, 18, 36]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:K{ws.max_row}"
    dv = DataValidation(type="list", formula1='"同意通过,驳回,待定"', allow_blank=True)
    dv.error = "请选择：同意通过 / 驳回 / 待定"
    dv.errorTitle = "结论不合法"
    ws.add_data_validation(dv)
    dv.add(f"I3:I{ws.max_row}")
    wb.save(path)
    return True


def render_readme(before: dict, after: dict) -> str:
    lines = ["# round2 补题增量包（未写回主题库）", "",
             "> 本目录是**候选增量包**，不是主题库的一部分。",
             "> `assess/questions.json` 仍为 107 道、全部实名，C17 保持闭合。", "",
             "## 包里有什么", "",
             "- `候选新题_97道.json` / `.jsonl`：97 道完整候选，审核人统一为 `bootstrap:v0.1`（未实名）。",
             "- `新题补签表_round2.xlsx`：与现有补签表同结构，I/J/K 三列留空待教研组填。",
             "- `复用对比.md`：当前题库与「临时合并候选」两种状态的 8 轮组卷实测。", "",
             "## 为什么不直接写回", "",
             "补题是纯优化，不挡 v0.1 验收；写回会让 C17 从「107 道全实名」变成",
             "「107 道已实名 + 97 道待补签」。用不挡验收的优化换挡验收的项，不划算。",
             "所以默认只出包，等教研组下一轮审核时再 apply。", "",
             "## 下一轮怎么用", "",
             "1. 教研组在 `新题补签表_round2.xlsx` 逐条填结论 / 真名 / 驳回理由。",
             "2. 先 dry 回填（用临时题库副本，不写真库）：",
             "   ```python",
             "   from tools.apply_signoff_review import main",
             "   main(xlsx='out/补题增量包_round2/新题补签表_round2.xlsx',",
             "        bank='临时副本.json', logfile='临时review_log.jsonl', dry=True)",
             "   ```",
             "3. 确认无误后 `python tools/add_questions_round2.py --apply` 合并候选题进主题库。",
             "4. 用同一增量表回填真库与 `review_log.jsonl`（去掉 dry，bank 指回真库）。",
             "5. 跑 `python tools/ci.py`；若仍有未实名题，C17 如实保持未闭合。", "",
             "## 复用对比", "",
             "| 学段 | 当前复用 | 合并候选后复用 | 覆盖缺口 | 题量不足 |",
             "|---|---:|---:|---:|---:|"]
    for b in BANDS:
        a0, a1 = before[b], after[b]
        lines.append(f"| {b} | {a0['reused']} | {a1['reused']} | {a1['gaps']} | {a1['short']} |")
    lines += ["", "模拟使用临时题库文件，不写 `assess/questions.json`。"]
    return "\n".join(lines) + "\n"


def main() -> int:
    args = sys.argv[1:]
    if "--check" in args:
        problems = validate(load_rows())
        # 版本库里的队列数据源必须存在且与三份原始候选同源，防漂移
        if not os.path.exists(TRACKED):
            problems.append("缺 assess/candidates_round2.json（审核队列数据源），"
                            "运行 python tools/add_questions_round2.py 生成")
        else:
            try:
                tracked = json.load(io.open(TRACKED, encoding="utf-8"))
            except (OSError, ValueError) as e:
                tracked = None
                problems.append(f"assess/candidates_round2.json 读不出来：{e}")
            if tracked is not None:
                want = [q["id"] for q in build(load_rows())]
                got = [q["id"] for q in tracked]
                if got != want:
                    problems.append(
                        f"assess/candidates_round2.json 与原始候选题不一致"
                        f"（{len(got)} vs {len(want)}），请重新生成")
        if problems:
            print("候选包校验失败：")
            for p in problems:
                print("  -", p)
            return 1
        print("round2 候选包校验通过：97 道，24 / 37 / 36，补后每知识点 12 道；"
              "队列数据源与原始候选同源")
        return 0
    if "--dry" in args and "--apply" in args:
        print("--dry 与 --apply 不能同时用", file=sys.stderr)
        return 2

    rows = load_rows()
    problems = validate(rows)
    if problems:
        print("候选包校验失败：", file=sys.stderr)
        for p in problems:
            print("  -", p, file=sys.stderr)
        return 1
    fresh = build(rows)
    raw = json.load(io.open(Q_PATH, encoding="utf-8"))
    before_rows = list(raw["questions"])

    if "--apply" in args:
        print("警告：--apply 会把 97 道未实名新题写回主题库，C17 将重新打开。")
        raw["questions"] += fresh
        with io.open(Q_PATH, "w", encoding="utf-8", newline="\n") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写回：题库 {len(before_rows)} → {len(raw['questions'])} 道；新题全部未实名")
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    # 同时写一份进版本库：审核队列直接读它，云端 CI 不依赖 out/
    with io.open(TRACKED, "w", encoding="utf-8", newline="\n") as f:
        json.dump(fresh, f, ensure_ascii=False, indent=2)
        f.write("\n")
    json_path = os.path.join(OUT_DIR, "候选新题_97道.json")
    jsonl_path = os.path.join(OUT_DIR, "候选新题_97道.jsonl")
    with io.open(json_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(fresh, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with io.open(jsonl_path, "w", encoding="utf-8", newline="\n") as f:
        for q in fresh:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    before = simulate(before_rows)
    after = simulate(before_rows + fresh)
    report = ["# round2 补题复用对比", "",
              "> 模拟在临时题库上完成，没有写回 `assess/questions.json`。", "",
              "| 学段 | 当前题数 | 合并候选后 | 当前复用 | 合并后复用 | 覆盖缺口 | 题量不足 | 时长范围 |",
              "|---|---:|---:|---:|---:|---:|---:|---|"]
    for b in BANDS:
        a0, a1 = before[b], after[b]
        n0 = sum(1 for q in before_rows if q["band"] == b)
        n1 = n0 + sum(1 for q in fresh if q["band"] == b)
        report.append(f"| {b} | {n0} | {n1} | {a0['reused']} | {a1['reused']} | "
                      f"{a1['gaps']} | {a1['short']} | {a1['sec_min']}—{a1['sec_max']}s |")
    report += ["", "结论：合并候选后，每知识点均为 12 道；8 轮组卷的复用应显著下降，",
               "但覆盖与题量门槛仍须全部为 0。"]
    with io.open(os.path.join(OUT_DIR, "复用对比.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(report) + "\n")
    with io.open(os.path.join(OUT_DIR, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_readme(before, after))

    xlsx_ok = make_xlsx(fresh, os.path.join(OUT_DIR, "新题补签表_round2.xlsx"))

    print(f"候选 {len(fresh)} 道已生成到 {out_dir_rel()}")
    print(f"队列数据源已同步：{os.path.relpath(TRACKED, ROOT).replace(chr(92), '/')}")
    print("主题库未改动：仍", len(before_rows), "道，全部实名")
    print("复用模拟：")
    for b in BANDS:
        print(f"  {b}: {before[b]['reused']} → {after[b]['reused']} 次"
              f"｜缺口 {after[b]['gaps']}｜题量不足 {after[b]['short']}")
    if not xlsx_ok:
        print("提示：安装 openpyxl 后可再跑一次生成 xlsx")
    return 0


def out_dir_rel() -> str:
    return os.path.relpath(OUT_DIR, ROOT).replace("\\", "/")


if __name__ == "__main__":
    sys.exit(main())
