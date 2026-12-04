# -*- coding: utf-8 -*-
"""三学段组卷覆盖验收：连出 8 份卷，检查每份都覆盖全部知识点。

    python tools/check_papers.py

题库补题之前，3—4 / 7—9 每知识点只有 2—3 道，第 3 份卷就开始复用旧题；
这个脚本把「组卷能不能连着出、会不会漏知识点」变成可判定的数：
  - 每份卷必须覆盖 bank.kp_codes(band) 里的全部知识点（coverage_ok）
  - 每份卷必须出满 Blueprint 的目标题量
  - 记录复用题次数（学生会不会老撞见同一道题）
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess.bank import Bank                                   # noqa: E402
from assess.paper import Blueprint, assemble                  # noqa: E402

ROUNDS = 8


def main() -> int:
    bank = Bank()
    ok = True
    print("=" * 72)
    print("组卷覆盖验收：每学段连出 8 份单元卷")
    print("=" * 72)
    for band in ("3-4", "5-6", "7-9"):
        kps = bank.kp_codes(band)
        bp = Blueprint.for_band(band, kps)
        seen, gaps, short, reused, secs = {}, [], [], 0, []
        high0 = []          # 一份卷里 bloom>=3 一道都没有：只能测记忆，测不出迁移
        for r in range(ROUNDS):
            p = assemble(bank, bp, seed=1000 + r, seen=dict(seen))
            if not p.coverage_ok:
                gaps += [(r, k) for k in kps if k not in p.covered]
            if len(p.items) != bp.total_items:
                short.append((r, len(p.items), bp.total_items))
            if not any(it["bloom"] >= 3 for it in p.items):
                high0.append(r)
            reused += len(p.reused)
            secs.append(p.est_sec)
            for it in p.items:
                seen[it["qid"]] = r
        bad = bool(gaps or short or high0)
        ok &= not bad
        print(f"  {band}: {len(kps)} 个知识点 × {ROUNDS} 份卷｜目标 {bp.total_items} 题/卷"
              f"｜覆盖缺口 {len(gaps)}｜题量不足 {len(short)}｜高阶为 0 的卷 {len(high0)}"
              f"｜复用 {reused} 次｜时长 {min(secs)}—{max(secs)}s（预算 {bp.time_budget_sec}s）")
        if gaps:
            print("    缺口：", gaps[:6])
        if short:
            print("    题量不足：", short[:6])
        if high0:
            print(f"    ⚠️ 第 {high0[:6]} 份卷没有 bloom>=3 的题（只能测记忆）")
        if max(secs) > bp.time_budget_sec:
            print(f"    ⚠️ 最长卷 {max(secs)}s 超预算 {bp.time_budget_sec}s")
    print("-" * 72)
    print("组卷覆盖验收：通过" if ok else "组卷覆盖验收：未通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
