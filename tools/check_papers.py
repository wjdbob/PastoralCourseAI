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

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess.bank import Bank                                   # noqa: E402
from assess.paper import Blueprint, assemble                  # noqa: E402

ROUNDS = 8


def _filled_cards() -> list:
    """[(code, band, [kp...])]，只取 content_status=filled 的课题。

    skeleton 课题没有目标卡，课程口径无从谈起。
    """
    reg = json.load(open(os.path.join(ROOT, "prep", "topics", "registry.json"),
                         encoding="utf-8"))
    out = []
    for t in reg.get("topics", []):
        if t.get("content_status") != "filled" or not t.get("source"):
            continue
        path = os.path.join(ROOT, t["source"])
        if not os.path.exists(path):
            continue
        for c in json.load(open(path, encoding="utf-8")).get("cards") or []:
            kps = sorted({o["kp_code"] for o in (c.get("objectives") or [])
                          if o.get("kp_code")})
            if kps:
                out.append((t["code"], c["band"], kps))
    return out


def main() -> int:
    bank = Bank()
    ok = True
    print("=" * 72)
    print("组卷覆盖验收：每课题 × 每学段连出 8 份单元卷")
    print("=" * 72)
    # 必须按课题分别组卷：真实调用永远带 topic_id（api/service 必传）。
    # 两个课题混在一个池子里，判断题占比会变，客观题分母忽大忽小，
    # 「答案扎堆」的判断就跟着飘——那不是题库的问题，是验收口径的问题。
    topics = sorted({q.get("topic_id") for q in bank.approved() if q.get("topic_id")})
    for topic in topics:
      for band in ("3-4", "5-6", "7-9"):
        kps = sorted({q["kp"] for q in bank.approved(topic) if q["band"] == band})
        if not kps:
            continue
        bp = Blueprint.for_band(band, kps, topic_id=topic)
        seen, gaps, short, reused, secs = {}, [], [], 0, []
        high0 = []          # 一份卷里 bloom>=3 一道都没有：只能测记忆，测不出迁移
        keyhot = []         # 某字母扎堆到「全选它就能拿分」：卷子失效
        for r in range(ROUNDS):
            p = assemble(bank, bp, seed=1000 + r, seen=dict(seen))
            if not p.coverage_ok:
                gaps += [(r, k) for k in kps if k not in p.covered]
            if len(p.items) != bp.total_items:
                short.append((r, len(p.items), bp.total_items))
            if not any(it["bloom"] >= 3 for it in p.items):
                high0.append(r)
            # 与 paper.key_bad 同一判据：至少 3 道，且占比 >=40%。
            # 5 题里 2 道同答案（40%）是鸽笼必然，不算卷子失效。
            kc, kn = {}, 0
            for it in p.items:
                q = bank.get(it["qid"])
                if q["type"] in ("single", "multi"):
                    kn += 1
                    for k in q["answer"]:
                        kc[k] = kc.get(k, 0) + 1
            if kn >= 5:
                kto, kcnt = max(kc.items(), key=lambda x: x[1])
                if kcnt >= 3 and kcnt / kn >= 0.4:
                    keyhot.append((r, kto, kcnt, kn))
            reused += len(p.reused)
            secs.append(p.est_sec)
            for it in p.items:
                seen[it["qid"]] = r
        bad = bool(gaps or short or high0 or keyhot)
        ok &= not bad
        print(f"  {topic} {band}: {len(kps)} 个知识点 × {ROUNDS} 份卷｜目标 {bp.total_items} 题/卷"
              f"｜覆盖缺口 {len(gaps)}｜题量不足 {len(short)}｜高阶为 0 的卷 {len(high0)}"
              f"｜答案扎堆的卷 {len(keyhot)}"
              f"｜复用 {reused} 次｜时长 {min(secs)}—{max(secs)}s（预算 {bp.time_budget_sec}s）")
        if gaps:
            print("    缺口：", gaps[:6])
        if short:
            print("    题量不足：", short[:6])
        if high0:
            print(f"    ⚠️ 第 {high0[:6]} 份卷没有 bloom>=3 的题（只能测记忆）")
        if keyhot:
            print(f"    ⚠️ 答案扎堆：{keyhot[:3]}")
        if max(secs) > bp.time_budget_sec:
            print(f"    ⚠️ 最长卷 {max(secs)}s 超预算 {bp.time_budget_sec}s")
    # ---- 课程口径：卷子按目标卡出，不按题库全集 ----
    # 上面一轮证明「题库每个 kp 都能出题」，那是题库健康度；这一轮证明
    # 「卷子只出教过的内容」，那是课程契约。两件事混在一起，后者会被前者
    # 掩盖 —— 题库越全，越看不出卷子超纲。
    print("-" * 72)
    print("课程口径：按目标卡出卷（filled 课题）")
    for code, band, card_kps in _filled_cards():
        bp = Blueprint.for_band(band, card_kps, topic_id=code)
        p = assemble(bank, bp, seed=1000)
        got = {it["kp"] for it in p.items}
        over = sorted(got - set(card_kps))
        miss = sorted(set(card_kps) - got)
        ok &= not over and not miss
        flag = "" if not (over or miss) else "  ← 不一致"
        print(f"  {code} {band}: 卡上 {len(card_kps)} 个 kp｜出 {len(p.items)} 题"
              f"｜超纲 {len(over)}｜漏 {len(miss)}{flag}")
        if over:
            print(f"    超纲（没教却出了题）：{over}")
        if miss:
            print(f"    漏出（教了却没题）：{miss}")

    print("-" * 72)
    print("组卷覆盖验收：通过" if ok else "组卷覆盖验收：未通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
