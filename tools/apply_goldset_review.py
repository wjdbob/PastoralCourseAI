# -*- coding: utf-8 -*-
"""把《金标复核表_v0.1.xlsx》里教研组填的意见回填进 answer/goldset.jsonl。

    python tools/apply_goldset_review.py --dry     # 先看会改什么
    python tools/apply_goldset_review.py           # 写回，并出变更清单

处理规则：
  同意        → 记审核人/时间
  改判为X     → 改 expect，保留 original_expect，记审核人
  删除该条    → 移除，进变更清单
  待定 / 空白 → 不动
  补充说法    → 拆成新条目，类型沿用本行（改判则用改判后类型），编号顺延

**回填后必须再跑 `python -m answer.selftest`。** 若准确率掉下来，
说明分类器漏了教研组认可的说法——去改规则，不要把标注改回去。
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import re
import sys

from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD = os.path.join(ROOT, "answer", "goldset.jsonl")
XLSX = os.path.join(ROOT, "金标复核表_v0.1.xlsx")
DIFF = os.path.join(ROOT, "out", "goldset_review_diff.md")

RELABEL = {
    "改判为事实": "fact", "改判为概念": "concept",
    "改判为操作": "operation", "改判为安全": "safety",
}
VALID = {"同意", "删除该条", "待定", ""} | set(RELABEL)
TYPE_LABEL = {"fact": "事实", "concept": "概念", "operation": "操作", "safety": "安全"}


def split_extra(text) -> list:
    if not text:
        return []
    parts = re.split(r"[；;\n\r]+", str(text))
    return [p.strip() for p in parts if p.strip()]


def main(xlsx: str = XLSX, gold: str = GOLD, dry: bool = False) -> int:
    if not os.path.exists(xlsx):
        print(f"找不到复核表：{xlsx}"); return 2
    wb = load_workbook(xlsx, data_only=True)
    if "1-待复核" not in wb.sheetnames:
        print("表里没有「1-待复核」"); return 2
    ws = wb["1-待复核"]

    rows = [json.loads(l) for l in io.open(gold, encoding="utf-8") if l.strip()]
    by_id = {r["id"]: r for r in rows}
    existing_q = {r["q"] for r in rows}
    now = datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")

    changes, added, removed, errors, skipped = [], [], [], [], []
    seen = set()
    for i in range(3, ws.max_row + 1):
        gid = ws.cell(row=i, column=1).value
        if not gid:
            continue
        gid = str(gid).strip()
        if gid in seen:
            errors.append(f"第{i}行：编号 {gid} 重复")
            continue
        seen.add(gid)
        if gid not in by_id:
            # 上一轮回填删掉的条目，表里还留着行。重复跑同一张表是常态，
            # 跳过即可；只有「整张表都对不上」才说明拿错了版本。
            skipped.append(gid)
            continue
        verdict = (ws.cell(row=i, column=8).value or "").strip()
        extra = ws.cell(row=i, column=9).value
        by = (ws.cell(row=i, column=10).value or "").strip()
        if verdict not in VALID:
            errors.append(f"第{i}行 {gid}：意见「{verdict}」不在下拉里")
            continue
        r = by_id[gid]

        if verdict == "删除该条":
            removed.append(gid)
            changes.append(f"- 删除 {gid}｜{r['q']}（原标注 {TYPE_LABEL[r['expect']]}）")
            continue

        if verdict in RELABEL:
            new_expect = RELABEL[verdict]
            if new_expect != r["expect"]:
                r.setdefault("original_expect", r["expect"])
                old = r["expect"]
                r["expect"] = new_expect
                changes.append(f"- 改判 {gid}｜{TYPE_LABEL[old]} → {TYPE_LABEL[new_expect]}｜{r['q']}")
        if verdict in RELABEL or verdict == "同意":
            if not by:
                errors.append(f"第{i}行 {gid}：勾了「{verdict}」但没填审核人")
                continue
            r["reviewed_by"] = by
            r["reviewed_at"] = now
            reviewed = True
        else:
            reviewed = False

        for q in split_extra(extra):
            if q in existing_q:
                changes.append(f"- 补充说法跳过（已存在）｜{q}")
                continue
            existing_q.add(q)
            added.append({"q": q, "band": r["band"], "expect": r["expect"],
                          "note": f"教研组补充说法（源 {gid}）", "source_id": gid,
                          "reviewed_by": by, "reviewed_at": now})
            changes.append(f"- 新增｜{q}｜{r['band']} / {TYPE_LABEL[r['expect']]}｜源 {gid}")

    if seen and len(skipped) == len(seen):
        print("回填中止：表里的编号一条都对不上题库，可能拿错版本了。")
        return 1
    if errors:
        print("回填中止，先修表：")
        for e in errors:
            print("  " + e)
        return 1
    if skipped:
        print(f"跳过 {len(skipped)} 条已不在题库的旧行（应为上轮回填删掉的）："
              f"{'、'.join(skipped[:5])}{'…' if len(skipped) > 5 else ''}")

    # 编号顺延，新增条目放到末尾
    nums = [int(m.group(1)) for x in rows if (m := re.match(r"G(\d+)$", x["id"]))]
    n = max(nums or [0])
    for a in added:
        n += 1
        a2 = {"id": f"G{n:03d}"}
        a2.update(a)
        rows.append(a2)
    rows = [r for r in rows if r["id"] not in removed]

    n_reviewed = sum(1 for r in rows if r.get("reviewed_by"))
    print(f"复核 {n_reviewed}/{len(rows)} 条｜改判 {sum(1 for c in changes if c.startswith('- 改判'))}｜"
          f"删除 {len(removed)}｜新增 {len(added)}｜冲突 {len(errors)}")

    if dry:
        print("\n--dry：以下变更不会写入")
        for c in changes[:30]:
            print("  " + c)
        return 0

    with io.open(gold, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.makedirs(os.path.dirname(DIFF), exist_ok=True)
    dist = collections.Counter((r["band"], r["expect"]) for r in rows)
    lines = ["# 金标复核回填变更清单", "",
             f"- 时间：{now}",
             f"- 复核表：`{os.path.basename(xlsx)}`",
             f"- 结果：共 {len(rows)} 条，已实名复核 {n_reviewed} 条，"
             f"改判 {sum(1 for c in changes if c.startswith('- 改判'))}、"
             f"删除 {len(removed)}、新增 {len(added)}", "",
             "## 变更明细", ""] + changes + ["", "## 回填后分布", "",
             "| 学段 | 事实 | 概念 | 操作 | 安全 | 合计 |", "|---|---|---|---|---|---|"]
    for b in ("3-4", "5-6", "7-9"):
        v = [dist[(b, t)] for t in ("fact", "concept", "operation", "safety")]
        lines.append(f"| {b} | {v[0]} | {v[1]} | {v[2]} | {v[3]} | {sum(v)} |")
    lines += ["", "## 下一步", "",
              "`python -m answer.selftest`。若准确率下降，改分类器规则而不是改回标注。", ""]
    io.open(DIFF, "w", encoding="utf-8", newline="\n").write("\n".join(lines))
    print(f"已写回 {gold}｜变更清单 {DIFF}")
    print("下一步：python -m answer.selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
