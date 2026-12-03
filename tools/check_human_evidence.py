# -*- coding: utf-8 -*-
"""真人验收材料「回收完整性」校验：只检查有没有被真人填好，不代填、不代评。

    python tools/check_human_evidence.py
    python tools/check_human_evidence.py --dir out/真人验收材料包_v0.1
    python tools/check_human_evidence.py --demo    # 临时样例自测校验器本身，进 CI

覆盖范围（对应用户指定的第 1、2 个真人项）：
- C02 教师评分：CSV 是否有 ≥5 条有效记录、真名/日期/分数是否合法、
  是否混入 demo / 系统 / 教研组等占位、≥4 分占比是否 ≥70%。
- 看板薄弱点认可表：Top3、逐条判断、总体判断、任课教师真名、班级码、日期、
  签字是否填全；「部分认可 / 不认可」是否写了理由。

刻意不做的两件事：
1) 不把 `--demo` 的临时样例写进 out/，也不把它算作真人证据。
2) 不读逐人姓名进任何会提交到公开仓库的文档；本脚本只在本地打印汇总数字。
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import re
import sys
import tempfile

from score_c02 import COLS, MIN_SAMPLE, THRESH_RATIO, analyze

DEFAULT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "out", "真人验收材料包_v0.1")

C02_CSV = "C02_评分记录.csv"
DASH_MD = "看板薄弱点认可表.md"

FORBIDDEN = (
    "示例", "样例", "demo", "test", "selftest", "ci", "系统", "教研组",
    "ai", "agent", "测试", "自检", "sample", "example", "bootstrap",
    "机器人", "模型", "占位", "待填", "n/a", "none"
)
PLACEHOLDER = ("", "____________", "____", "待填", "n/a", "none", "无", "-", "—")

DASH_KEYS = (
    "TEACHER", "CLASS_ID", "DATE", "OVERALL",
    "TOP3_1", "TOP3_2", "TOP3_3",
    "JUDGE_1", "JUDGE_2", "JUDGE_3",
    "REASON_IF_NOT", "SIGNATURE"
)
OVERALLS = ("认可", "部分认可", "不认可")
JUDGES = ("认可", "不认可", "说不清")


def suspicious(text: str) -> bool:
    s = (text or "").strip().lower()
    return any(word in s for word in FORBIDDEN)


def blank(text: str) -> bool:
    s = (text or "").strip()
    return s.lower() in PLACEHOLDER or set(s) <= {"_", " ", "　"}


def parse_dashboard(md: str) -> dict:
    """读「回收校验区」的 KEY: value，并顺带核对表格与签字行。"""
    lines = md.splitlines()
    kv = {}
    for line in lines:
        if line.lstrip().startswith(("#", ">", "|")):
            continue
        m = re.match(r"^\s*([A-Z_0-9]+)\s*[:：]\s*(.*)$", line)
        if m:
            kv[m.group(1).upper()] = m.group(2).strip()
    return {"kv": kv, "lines": lines}


def check_c02(path: str) -> tuple:
    problems, summary = [], {}
    if not os.path.exists(path):
        return ["缺少文件：" + path], summary
    with io.open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        missing = [c for c in COLS if c not in fields]
        if missing:
            return ["C02 CSV 缺列：" + "、".join(missing)], summary
        rows = list(reader)

    if not rows:
        return ["C02 评分记录只有表头，教师评分尚未回收"], summary

    seen = set()
    for i, r in enumerate(rows, start=2):
        for key in ("teacher", "date", "band", "period", "minutes", "score"):
            if blank(r.get(key)):
                problems.append(f"第 {i} 行 {key} 为空或仍是占位")
        teacher = (r.get("teacher") or "").strip()
        if teacher and suspicious(teacher):
            problems.append(f"第 {i} 行教师名含占位词：{teacher!r}")
        date = (r.get("date") or "").strip()
        if date and not re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", date):
            problems.append(f"第 {i} 行日期格式应为 YYYY-MM-DD：{date!r}")
        band = (r.get("band") or "").strip()
        if band and band not in ("3-4", "5-6", "7-9"):
            problems.append(f"第 {i} 行 band 非法：{band!r}")
        period = (r.get("period") or "").strip()
        if period and period not in ("1", "2", "3", "4"):
            problems.append(f"第 {i} 行 period 非法：{period!r}")
        minutes = (r.get("minutes") or "").strip()
        if minutes:
            try:
                if float(minutes) < 0:
                    problems.append(f"第 {i} 行 minutes 不能为负：{minutes!r}")
            except ValueError:
                problems.append(f"第 {i} 行 minutes 不是数字：{minutes!r}")
        score = (r.get("score") or "").strip()
        if score:
            try:
                if int(score) < 1 or int(score) > 5:
                    problems.append(f"第 {i} 行 score 越界：{score!r}")
            except ValueError:
                problems.append(f"第 {i} 行 score 不是 1—5 整数：{score!r}")
        sig = (teacher, date, band, period)
        if all(sig):
            if sig in seen:
                problems.append(f"第 {i} 行与前面记录重复：{sig}")
            seen.add(sig)

    a = analyze(rows)
    summary = {
        "n": a["n"], "good": a["good"], "ratio": a["ratio"],
        "verdict": a["verdict"], "teachers": a["teachers"],
        "within_time": a["within_time"], "pilot_note": a["pilot_note"]
    }
    if a["problems"]:
        problems += ["C02 统计：" + p for p in a["problems"]]
    if a["n"] < MIN_SAMPLE:
        problems.append(f"C02 有效记录 {a['n']} 条 < {MIN_SAMPLE} 条，样本不足")
    if a["verdict"] != "PASS":
        problems.append("C02 统计结论不是 PASS：" + a["reason"])
    if a["ratio"] < THRESH_RATIO:
        problems.append(f"C02 ≥4 分占比 {a['ratio']:.1%} < {THRESH_RATIO:.0%}")
    return problems, summary


def check_dashboard(path: str) -> tuple:
    problems, summary = [], {}
    if not os.path.exists(path):
        return ["缺少文件：" + path], summary
    md = io.open(path, encoding="utf-8").read()
    parsed = parse_dashboard(md)
    kv, lines = parsed["kv"], parsed["lines"]

    absent = [k for k in DASH_KEYS if k not in kv]
    if absent:
        problems.append("看板认可表缺回收校验字段：" + "、".join(absent))
        return problems, summary

    for k in DASH_KEYS:
        v = kv.get(k, "")
        if k != "REASON_IF_NOT" and blank(v):
            problems.append(f"看板认可表 {k} 为空或仍是占位")
        if k in ("TEACHER", "SIGNATURE") and v and suspicious(v):
            problems.append(f"看板认可表 {k} 含占位词：{v!r}")

    teacher = kv.get("TEACHER", "").strip()
    signature = kv.get("SIGNATURE", "").strip()
    if teacher and signature and teacher != signature:
        problems.append("看板认可表 TEACHER 与 SIGNATURE 不一致，签字须本人")

    date = kv.get("DATE", "").strip()
    if date and not re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", date):
        problems.append(f"看板认可表 DATE 格式应为 YYYY-MM-DD：{date!r}")

    overall = kv.get("OVERALL", "").strip()
    if overall and overall not in OVERALLS:
        problems.append(f"看板认可表 OVERALL 应为 认可 / 部分认可 / 不认可：{overall!r}")

    top3 = [kv.get(f"TOP3_{i}", "").strip() for i in (1, 2, 3)]
    judges = [kv.get(f"JUDGE_{i}", "").strip() for i in (1, 2, 3)]
    if not any(blank(x) for x in top3) and len(set(top3)) != 3:
        problems.append("看板认可表 Top3 有重复，三条应为不同知识点")
    for i, j in enumerate(judges, start=1):
        if j and j not in JUDGES:
            problems.append(f"看板认可表 JUDGE_{i} 非法：{j!r}")

    reason = kv.get("REASON_IF_NOT", "").strip()
    need_reason = (overall in ("部分认可", "不认可")) or any(j != "认可" for j in judges if j)
    if need_reason and blank(reason):
        problems.append("总体判断为部分认可/不认可，或逐条有不认可，必须写 REASON_IF_NOT")
    if not blank(reason) and suspicious(reason):
        problems.append("看板认可表 REASON_IF_NOT 含占位词")

    # 表格三行必须与结构化 Top3 / 判断一致，避免只填校验区、表还是空的
    rows = {}
    for line in lines:
        if re.match(r"^\|\s*[123]\s*\|", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4:
                rows[cells[0]] = cells
    if len(rows) != 3:
        problems.append(f"看板认可表逐条判断表应有 3 行，实际 {len(rows)} 行")
    for i in (1, 2, 3):
        row = rows.get(str(i))
        if not row:
            continue
        if blank(row[1]) or row[1] != top3[i - 1]:
            problems.append(f"表格第 {i} 行知识点与 TOP3_{i} 不一致或为空")
        if blank(row[2]) or row[2] != judges[i - 1]:
            problems.append(f"表格第 {i} 行判断与 JUDGE_{i} 不一致或为空")
        if row[2] and row[2] != "认可" and blank(row[3]):
            problems.append(f"表格第 {i} 行选了「{row[2]}」却没写为什么")

    # 总体判断必须真的勾了（把 □ 改成 ☑ / √ / [x] 任一种都认）
    overall_line = next((x for x in lines if "像，可以据此决定下一步教什么" in x), "")
    if overall_line and not re.search(r"☑|√|\[[xX]\]", overall_line):
        problems.append("看板认可表「总体判断」一行没有勾选标记")

    # 页脚签字行也必须与结构化字段一致
    sign_line = next((x for x in lines if "任课教师（真名）" in x), "")
    m = re.search(r"任课教师（真名）：(.+?)　班级码：(.+?)　日期：(.+)$", sign_line)
    if not m:
        problems.append("看板认可表页脚签字行格式不对或未填")
    else:
        vals = [v.strip() for v in m.groups()]
        if any(blank(v) for v in vals):
            problems.append("看板认可表页脚签字行仍有下划线占位")
        elif vals[0] != teacher or vals[1] != kv.get("CLASS_ID", "").strip() or vals[2] != date:
            problems.append("看板认可表页脚签字行与回收校验区不一致")

    summary = {
        "teacher": teacher, "class_id": kv.get("CLASS_ID", "").strip(),
        "date": date, "overall": overall, "top3": top3, "judges": judges
    }
    return problems, summary


def check_dir(dirpath: str) -> tuple:
    problems, summary = [], {}
    p1, s1 = check_c02(os.path.join(dirpath, C02_CSV))
    p2, s2 = check_dashboard(os.path.join(dirpath, DASH_MD))
    problems += ["C02｜" + p for p in p1]
    problems += ["看板｜" + p for p in p2]
    summary = {"c02": s1, "dashboard": s2}
    return problems, summary


def render(problems, summary) -> str:
    c = summary.get("c02", {})
    d = summary.get("dashboard", {})
    L = ["真人验收材料回收校验", "=" * 46]
    if c:
        L.append(f"C02：有效 {c.get('n', 0)} 条｜≥4 分 {c.get('good', 0)} 条"
                 f"（{c.get('ratio', 0):.1%}）｜教师 {c.get('teachers', 0)} 名"
                 f"｜≤15 分钟 {c.get('within_time', 0)} 条｜{c.get('verdict', '')}")
    else:
        L.append("C02：未读到有效汇总")
    if d:
        L.append(f"看板：总体 {d.get('overall', '')}｜教师 {d.get('teacher', '')}"
                 f"｜班级 {d.get('class_id', '')}｜日期 {d.get('date', '')}")
    else:
        L.append("看板：未读到有效汇总")
    L.append("-" * 46)
    if problems:
        L.append(f"结论 FAIL：{len(problems)} 项未通过（空表 / 占位 / 样本不足都会到这里）")
        for p in problems[:20]:
            L.append("  - " + p)
        if len(problems) > 20:
            L.append(f"  ... 另有 {len(problems) - 20} 项")
    else:
        L.append("结论 PASS：C02 评分与看板认可表均已由真人填妥，可进入签收")
        L.append("注意：这只校验材料完整性，不替代教研组签字，也不把 demo 算作真人证据。")
    return "\n".join(L)


def demo() -> int:
    """用临时目录证明：填好的样例能通过，空表 / 占位 / 少量样本会被拦下。"""
    csv_text = "teacher,date,band,period,minutes,score,note\n" + "\n".join([
        "甲老师,2026-12-03,5-6,2,12,5,demo-selfcheck",
        "乙老师,2026-12-03,5-6,2,14,4,demo-selfcheck",
        "丙老师,2026-12-03,5-6,2,9,4,demo-selfcheck",
        "丁老师,2026-12-03,3-4,1,16,3,demo-selfcheck",
        "戊老师,2026-12-03,7-9,3,11,5,demo-selfcheck",
    ]) + "\n"
    dash_text = """# 看板薄弱点 · 教师认可表

| # | 看板给出的薄弱知识点 | 教师判断（认可 / 不认可 / 说不清） | 为什么（不认可请务必写） |
|---|---|---|---|
| 1 | KP-01 | 认可 |  |
| 2 | KP-02 | 认可 |  |
| 3 | KP-03 | 认可 |  |

**总体判断**：这三条合起来，像不像「我班上卡住的地方」？
☑ 像，可以据此决定下一步教什么　□ 部分像　□ 不像，看板没说到点子上

任课教师（真名）：甲老师　班级码：C506-01　日期：2026-12-03

## 回收校验区（系统读取，任课教师本人填写）

TEACHER: 甲老师
CLASS_ID: C506-01
DATE: 2026-12-03
OVERALL: 认可
TOP3_1: KP-01
TOP3_2: KP-02
TOP3_3: KP-03
JUDGE_1: 认可
JUDGE_2: 认可
JUDGE_3: 认可
REASON_IF_NOT: 
SIGNATURE: 甲老师
"""
    cases = []
    with tempfile.TemporaryDirectory(prefix="pcai-human-evidence-") as tmp:
        good = os.path.join(tmp, "good")
        os.makedirs(good)
        io.open(os.path.join(good, C02_CSV), "w", encoding="utf-8", newline="").write(csv_text)
        io.open(os.path.join(good, DASH_MD), "w", encoding="utf-8").write(dash_text)
        p, s = check_dir(good)
        cases.append(("填好的样例应 PASS", not p, "problems=" + str(p[:2])))

        empty = os.path.join(tmp, "empty")
        os.makedirs(empty)
        io.open(os.path.join(empty, C02_CSV), "w", encoding="utf-8", newline="").write(
            "teacher,date,band,period,minutes,score,note\n")
        io.open(os.path.join(empty, DASH_MD), "w", encoding="utf-8").write(
            "# 看板薄弱点 · 教师认可表\n\nTEACHER: \nSIGNATURE: \n")
        p2, _ = check_dir(empty)
        cases.append(("空表应 FAIL", bool(p2), "problems=" + str(len(p2))))

        fake = os.path.join(tmp, "fake")
        os.makedirs(fake)
        io.open(os.path.join(fake, C02_CSV), "w", encoding="utf-8", newline="").write(
            csv_text.replace("甲老师", "示例甲"))
        io.open(os.path.join(fake, DASH_MD), "w", encoding="utf-8").write(dash_text)
        p3, _ = check_dir(fake)
        cases.append(("含「示例」占位应 FAIL", bool(p3), "problems=" + str(p3[:2])))

        small = os.path.join(tmp, "small")
        os.makedirs(small)
        io.open(os.path.join(small, C02_CSV), "w", encoding="utf-8", newline="").write(
            "\n".join(csv_text.splitlines()[:4]) + "\n")
        io.open(os.path.join(small, DASH_MD), "w", encoding="utf-8").write(dash_text)
        p4, _ = check_dir(small)
        cases.append(("少于 5 条应 FAIL", bool(p4), "problems=" + str(p4[:2])))

    ok = all(c[1] for c in cases)
    for name, passed, detail in cases:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  {detail}")
    print("\nDEMO_ASSERT " + ("PASS" if ok else "FAIL") +
          "（4 组：填好通过 / 空表拒收 / 占位拒收 / 样本不足拒收）")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="C02 与看板真人材料回收校验")
    ap.add_argument("--dir", default=DEFAULT_DIR, help="材料包目录")
    ap.add_argument("--demo", action="store_true", help="用临时样例自测校验器本身")
    args = ap.parse_args()

    if args.demo:
        return demo()

    problems, summary = check_dir(args.dir)
    print(render(problems, summary))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
