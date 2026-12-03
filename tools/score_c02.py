# -*- coding: utf-8 -*-
"""C02 教师评分统计：算「可直接使用」≥4/5 的占比是否 ≥70%。

    python tools/score_c02.py --csv out/真人验收材料包_v0.1/C02_评分记录.csv
    python tools/score_c02.py --demo          # 用内置样例自测算法，进 CI

判据来自需求规格 §4.11：
- 主判据：教师「可直接使用」评分 ≥4/5 的比例 ≥70%。
- 辅助：技术方案 §9.2 门槛 4 的「教师完成一次备课（含修改）≤15 分钟」。
- 三件套生成 ≤3 分钟由系统侧计时，不在这张教师表里。

刻意做的两件事：
1) 不静默丢弃坏数据 —— 缺分、非 1—5、空教师名一律报错，避免「挑好的算」。
2) 样本太少不判通过 —— 试点口径是 ≥15 名教师；v0.1 单课题至少 5 条，
   低于 5 条只出数字、不给 PASS，防止 1 个人打 5 分就宣布达标。
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys

THRESH_RATIO = 0.70
MIN_SAMPLE = 5
PILOT_TEACHERS = 15
GOOD = 4
TIME_LIMIT = 15

COLS = ("teacher", "date", "band", "period", "minutes", "score", "note")


def analyze(rows: list) -> dict:
    problems = []
    clean = []
    for i, r in enumerate(rows, start=2):
        t = (r.get("teacher") or "").strip()
        if not t:
            problems.append(f"第 {i} 行缺教师真名")
            continue
        s = (r.get("score") or "").strip()
        try:
            score = int(s)
        except ValueError:
            problems.append(f"第 {i} 行 score 非法：{s!r}（应为 1—5 整数）")
            continue
        if score < 1 or score > 5:
            problems.append(f"第 {i} 行 score 越界：{score}")
            continue
        m = (r.get("minutes") or "").strip()
        try:
            minutes = float(m) if m else None
        except ValueError:
            minutes = None
        clean.append({"teacher": t, "score": score, "minutes": minutes,
                      "date": (r.get("date") or "").strip()})

    n = len(clean)
    good = [x for x in clean if x["score"] >= GOOD]
    ratio = len(good) / n if n else 0.0
    within = [x for x in clean if x["minutes"] is not None and x["minutes"] <= TIME_LIMIT]
    teachers = sorted({x["teacher"] for x in clean})

    if n < MIN_SAMPLE:
        verdict = "INSUFFICIENT"
        reason = f"有效记录 {n} 条 < {MIN_SAMPLE} 条，只报数字不判通过"
    elif ratio < THRESH_RATIO:
        verdict = "FAIL"
        reason = f"≥4 分占比 {ratio:.1%} < {THRESH_RATIO:.0%}"
    else:
        verdict = "PASS"
        reason = f"≥4 分占比 {ratio:.1%} ≥ {THRESH_RATIO:.0%}"

    return {"n": n, "good": len(good), "ratio": ratio,
            "avg_score": sum(x["score"] for x in clean) / n if n else 0,
            "within_time": len(within), "teachers": len(teachers),
            "verdict": verdict, "reason": reason, "problems": problems,
            "pilot_note": (f"试点口径要求 ≥{PILOT_TEACHERS} 名教师，"
                           f"当前 {len(teachers)} 名；单课题验收可先按 ≥{MIN_SAMPLE} 条判读")}


def render(a: dict) -> str:
    L = ["C02 教师评分统计", "=" * 46,
         f"有效记录        {a['n']} 条（教师 {a['teachers']} 名）",
         f"≥4 分          {a['good']} 条 / 占比 {a['ratio']:.1%}",
         f"平均分          {a['avg_score']:.2f} / 5",
         f"≤15 分钟完成    {a['within_time']} 条",
         f"判据            ≥4 分占比 ≥ {THRESH_RATIO:.0%}",
         "-" * 46,
         f"结论            {a['verdict']} — {a['reason']}",
         f"                {a['pilot_note']}"]
    if a["problems"]:
        L.append("-" * 46)
        L.append(f"数据问题 {len(a['problems'])} 条（这些行未计入统计）：")
        L += ["  - " + p for p in a["problems"][:10]]
    return "\n".join(L)


DEMO = [
    {"teacher": "示例甲", "date": "2026-12-03", "band": "5-6", "period": "2",
     "minutes": "12", "score": "5", "note": "demo"},
    {"teacher": "示例乙", "date": "2026-12-03", "band": "5-6", "period": "2",
     "minutes": "14", "score": "4", "note": "demo"},
    {"teacher": "示例丙", "date": "2026-12-03", "band": "5-6", "period": "2",
     "minutes": "9", "score": "4", "note": "demo"},
    {"teacher": "示例丁", "date": "2026-12-03", "band": "3-4", "period": "1",
     "minutes": "16", "score": "3", "note": "demo"},
    {"teacher": "示例戊", "date": "2026-12-03", "band": "7-9", "period": "3",
     "minutes": "11", "score": "5", "note": "demo"},
]


def main() -> int:
    ap = argparse.ArgumentParser(description="C02 教师评分占比统计")
    ap.add_argument("--csv", help="填好的评分记录 CSV")
    ap.add_argument("--demo", action="store_true", help="用内置样例自测算法")
    args = ap.parse_args()

    if args.demo:
        a = analyze(DEMO)
        print(render(a))
        ok = a["verdict"] == "PASS" and a["n"] == 5 and a["good"] == 4
        print("\nDEMO_ASSERT " + ("PASS" if ok else "FAIL") +
              "（5 条 / 4 条 ≥4 分 / 80% / 判为 PASS）")
        return 0 if ok else 1

    if not args.csv:
        print("需要 --csv <评分记录.csv> 或 --demo", file=sys.stderr)
        return 2
    if not os.path.exists(args.csv):
        print(f"文件不存在：{args.csv}", file=sys.stderr)
        return 2
    with io.open(args.csv, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in COLS if c not in (reader.fieldnames or [])]
        if missing:
            print("CSV 缺列：" + "、".join(missing), file=sys.stderr)
            return 2
        rows = list(reader)
    a = analyze(rows)
    print(render(a))
    return 0 if a["verdict"] == "PASS" and not a["problems"] else 1


if __name__ == "__main__":
    sys.exit(main())
