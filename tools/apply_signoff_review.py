# -*- coding: utf-8 -*-
"""把《题库审核补签表_v0.1.xlsx》的结论回填进题库与审核留痕。

    python tools/apply_signoff_review.py --dry     # 先看会改什么
    python tools/apply_signoff_review.py           # 写回（sign / approve / reject）

结论 → 动作：
  同意通过 → sign（已是 approved）或 approve（此前被驳回）
  驳回     → reject，必须写理由
  待定     → 不动

**幂等**：以题库里的实时 reviewed_by 为准，不是以表里的快照为准。
已经是实名审核人的行会跳过，不会重复签；同一张表反复跑是安全的。
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import sys

from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess import review as rv                               # noqa: E402

BANK = os.path.join(ROOT, "assess", "questions.json")
LOG = os.path.join(ROOT, "assess", "review_log.jsonl")
XLSX = os.path.join(ROOT, "题库审核补签表_v0.1.xlsx")
DIFF = os.path.join(ROOT, "out", "signoff_diff.md")

VALID = {"同意通过", "驳回", "待定", ""}


def main(xlsx: str = XLSX, bank: str = BANK, logfile: str = LOG,
         dry: bool = False) -> int:
    if not os.path.exists(xlsx):
        print(f"找不到补签表：{xlsx}"); return 2
    wb = load_workbook(xlsx, data_only=True)
    if "1-待补签" not in wb.sheetnames:
        print("表里没有「1-待补签」"); return 2
    ws = wb["1-待补签"]

    raw = rv.load(bank)
    cur = {q["id"]: q for q in raw["questions"]}
    errors, skipped, groups = [], [], collections.defaultdict(list)
    seen = set()

    for i in range(3, ws.max_row + 1):
        qid = ws.cell(row=i, column=1).value
        if not qid:
            continue
        qid = str(qid).strip()
        if qid in seen:
            errors.append(f"第{i}行：编号 {qid} 重复"); continue
        seen.add(qid)
        if qid not in cur:
            errors.append(f"第{i}行：编号 {qid} 不在题库里"); continue

        verdict = (ws.cell(row=i, column=9).value or "").strip()
        by = (ws.cell(row=i, column=10).value or "").strip()
        note = (ws.cell(row=i, column=11).value or "").strip()
        if verdict not in VALID:
            errors.append(f"第{i}行 {qid}：结论「{verdict}」不在下拉里"); continue
        if verdict == "待定" or not verdict:
            continue
        if not by:
            errors.append(f"第{i}行 {qid}：勾了「{verdict}」但没填审核人"); continue
        if verdict == "驳回" and not note:
            errors.append(f"第{i}行 {qid}：驳回必须写理由"); continue

        q = cur[qid]
        who = q.get("reviewed_by") or ""
        if who and not who.startswith("bootstrap") and verdict == "同意通过":
            skipped.append(f"{qid}（已由 {who} 签过）")
            continue
        if verdict == "驳回" and q.get("status") == "rejected":
            # 同一张表反复回填是常态：已经驳回的别再写一条留痕
            skipped.append(f"{qid}（已驳回，理由：{(q.get('review_note') or '')[:14]}）")
            continue

        action = "reject" if verdict == "驳回" else (
            "sign" if q.get("status") == "approved" else "approve")
        groups[(action, by, note)].append(qid)

    if errors:
        print("回填中止，先修表：")
        for e in errors:
            print("  " + e)
        return 1
    if skipped:
        print(f"跳过 {len(skipped)} 条已处理：{'、'.join(skipped[:5])}"
              f"{'…' if len(skipped) > 5 else ''}")

    recs = []
    for (action, by, note), qids in groups.items():
        recs += rv.run(action, qids, by, note, path=bank, logfile=logfile, dry=dry)

    n_sign = sum(1 for r in recs if r["action"] in ("sign", "approve"))
    n_reject = sum(1 for r in recs if r["action"] == "reject")
    print(f"{'[dry] ' if dry else ''}补签/通过 {n_sign} 道｜驳回 {n_reject} 道｜"
          f"待定或空白 {len(seen) - len(recs) - len(skipped)} 道")

    if dry:
        return 0

    raw = rv.load(bank)
    unsigned = rv.unsigned(raw)
    lines = ["# 题库审核补签变更清单", "",
             f"- 时间：{datetime.datetime.now().astimezone().strftime('%Y-%m-%dT%H:%M:%S%z')}",
             f"- 补签表：`{os.path.basename(xlsx)}`",
             f"- 本轮：通过 {n_sign}、驳回 {n_reject}、跳过已实名 {len(skipped)}",
             f"- 补签后仍未实名：**{len(unsigned)} 道**", "",
             "## 明细", ""]
    for (action, by, note), qids in groups.items():
        lines.append(f"- {action} × {len(qids)}｜审核人 {by}"
                     + (f"｜理由：{note}" if note else "")
                     + f"｜{'、'.join(qids)}")
    lines += ["", "## 下一步", "",
              "`python -m assess.cli review --list` 看三数（待审 / 缺凭据 / 未实名）；",
              "`python -m assess.selftest` 回归。", ""]
    os.makedirs(os.path.dirname(DIFF), exist_ok=True)
    io.open(DIFF, "w", encoding="utf-8", newline="\n").write("\n".join(lines))
    print(f"已写回 {bank}｜变更清单 {DIFF}｜仍未实名 {len(unsigned)} 道")
    return 0


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
