# -*- coding: utf-8 -*-
"""v0.5 数据迁移：给存量 107 道题补 topic_id，让题库能按课题隔离。

    python tools/migrate_topic_ids.py --check   # 只校验（CI 用）
    python tools/migrate_topic_ids.py --apply   # 写回（幂等，可重复跑）

**边界：这是元数据补全，不是内容改动，也不重新打开 C17。**
- 只新增 topic_id 一个字段，不改题干 / 选项 / 答案 / 错项诊断 /
  status / reviewed_by / reviewed_at / review_note 任何一个字。
- assess.review.fingerprint() 只算 stem / options / answer / distractor_diag，
  不含 topic_id，所以留痕指纹逐条不变，drift 检查不受影响。
- 默认归属 T-TOM-01：v0.1 是单课题闭环，这 107 道题全部是番茄课题的。
- 已有 topic_id 的题一律跳过，绝不覆盖教研组后来标注的归属。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
BANK = os.path.join(ROOT, "assess", "questions.json")
DEFAULT_TOPIC = "T-TOM-01"


def _load():
    with io.open(BANK, encoding="utf-8") as f:
        return json.load(f)


def check() -> list:
    from prep import registry
    out = []
    try:
        raw = _load()
    except (OSError, ValueError) as e:
        return [f"题库读不出来：{e}"]
    valid = {t["code"] for t in registry.topics()}
    missing, unknown, wrong = [], [], []
    for q in raw["questions"]:
        tid = q.get("topic_id")
        if not tid:
            missing.append(q["id"])
        elif tid not in valid:
            unknown.append((q["id"], tid))
        elif tid != DEFAULT_TOPIC:
            wrong.append((q["id"], tid))
    if missing:
        out.append(f"{len(missing)} 道题缺 topic_id：{'、'.join(missing[:6])}")
    if unknown:
        out.append(f"{len(unknown)} 道题的 topic_id 不在注册表：{unknown[:4]}")
    # 存量题归属其它课题不是错，但要显式报出来，避免悄悄串课题
    counts = {}
    for q in raw["questions"]:
        counts[q.get("topic_id", "<missing>")] = counts.get(q.get("topic_id", "<missing>"), 0) + 1
    print("  题目按课题分布：" + "，".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return out


def apply() -> int:
    raw = _load()
    raw.setdefault("meta", {})["topic_scope"] = (
        "v0.5 起每道题带 topic_id；v0.1 存量题统一归属 T-TOM-01，"
        "新课题的题目须由教研组审核后按所属课题标注")
    n = 0
    for q in raw["questions"]:
        if not q.get("topic_id"):
            q["topic_id"] = DEFAULT_TOPIC
            n += 1
    if n:
        bak = BANK + ".bak-v05"
        if not os.path.exists(bak):
            shutil.copy2(BANK, bak)
            print("  已备份原题库 → assess/questions.json.bak-v05（不进版本库）")
        tmp = BANK + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, BANK)
    print(f"  补 topic_id {n} 道（已有归属的题未改动）")
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.apply:
        apply()
        errs = check()
        if errs:
            for e in errs:
                print("  [FAIL] " + e)
            return 1
        print("  迁移后校验通过")
        return 0
    errs = check()
    if errs:
        for e in errs:
            print("  [FAIL] " + e)
        print(f"题库 topic_id 校验未通过：{len(errs)} 项")
        return 1
    print("题库 topic_id 校验通过（元数据补全，未改任何题目内容与审核凭据）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
