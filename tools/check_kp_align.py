# -*- coding: utf-8 -*-
"""目标卡 × 题库 双向对账：有课无题 / 有题无课。

    python tools/check_kp_align.py            # 对账，有课无题则退出码 1
    python tools/check_kp_align.py --strict   # 连有题无课也算失败

两个方向的严重程度不同，不能一刀切：

  - **有课无题**是硬伤。目标卡写了要教，卷子里一道题都没有，学生学完没法测。
    这个必须拦。
  - **有题无课**不是硬伤。题库里留着目标卡没挂的题，可能是别的课要用的，
    也可能是当初决定不教但没删。删题是内容变更，得教研组定，所以默认只提示。

「有题无课」真正危险的地方不在题库，在组卷——卷子如果照题库出，就会抽到
没教的内容。那一层由 `api.selftest_v05`（卷内 kp ⊆ 卡 kp）和
`tools/check_papers.py`（课程口径出卷）断，不在这里重复。

只看 filled 课题：skeleton 课题没有目标卡，无从对账。
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess.bank import Bank                                   # noqa: E402

REGISTRY = os.path.join(ROOT, "prep", "topics", "registry.json")
BANDS = ("3-4", "5-6", "7-9")


def filled_topics() -> list:
    """[(code, name, 卡片文件绝对路径)]，只取 content_status=filled。"""
    reg = json.load(open(REGISTRY, encoding="utf-8"))
    out = []
    for t in reg.get("topics", []):
        if t.get("content_status") != "filled":
            continue
        src = t.get("source") or ""
        path = os.path.join(ROOT, src) if src else ""
        if path and os.path.exists(path):
            out.append((t["code"], t.get("name") or "", path))
    return out


def main(strict: bool = False) -> int:
    bank = Bank()
    print("=" * 72)
    print("目标卡 × 题库 双向对账（只看 filled 课题）")
    print("=" * 72)

    no_q = []           # 有课无题：卡上有、库里没有
    off_card = []       # 有题无课：库里有、卡上没有

    for code, name, path in filled_topics():
        cards = json.load(open(path, encoding="utf-8")).get("cards") or []
        by_band = {c.get("band"): c for c in cards}
        print(f"{code} {name}")
        for band in BANDS:
            card = by_band.get(band)
            if not card:
                print(f"  {band}  — 无目标卡，跳过")
                continue
            kps = [o.get("kp_code") for o in (card.get("objectives") or [])
                   if o.get("kp_code")]
            have = {}
            for q in bank.approved(code):
                if q["band"] == band:
                    have[q["kp"]] = have.get(q["kp"], 0) + 1
            miss = [k for k in kps if k not in have]
            extra = {k: v for k, v in have.items() if k not in set(kps)}
            thin = [k for k in kps if 0 < have.get(k, 0) < 2]

            line = (f"  {band}  卡上 {len(kps)} 个知识点｜有题 "
                    f"{len(kps) - len(miss)} 个｜卡外 {len(extra)} 个")
            print(line)
            if miss:
                print(f"        [有课无题] {', '.join(miss)} —— 卷子会缺这块")
                no_q += [(code, band, k) for k in miss]
            if thin:
                print(f"        [题量偏少] {', '.join(f'{k} 仅 {have[k]} 道' for k in thin)}")
            if extra:
                for k, n in sorted(extra.items()):
                    print(f"        提示：{k} 有 {n} 道题不在目标卡上，组卷不会抽到")
                off_card += [(code, band, k, n) for k, n in sorted(extra.items())]

    print("-" * 72)
    print(f"有课无题：{len(no_q)} 处" + ("（必须补题或改卡）" if no_q else "（无）"))
    print(f"有题无课：{len(off_card)} 处（不拦；题留库，组卷已按卡过滤）")
    bad = bool(no_q) or (strict and bool(off_card))
    print("对账通过" if not bad else "对账未通过")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(strict="--strict" in sys.argv[1:]))
