# -*- coding: utf-8 -*-
"""v0.5 数据底座统一校验器（进 CI）。

    python tools/check_topics.py --check

查四件事，任何 blocker 都会挡构建：
1. 课题注册表 6—8 个、编码唯一、骨架不可见、填充项齐全；
2. 题库每道题有 topic_id 且属于已注册课题（不改内容、不动审核凭据）；
3. 知识点跨学段映射：引用的 kp 存在、band 一致、链至少跨 2 学段、
   每个 kp 至少被一条链引用（孤儿 kp 说明进阶关系漏建）；
4. 骨架文件内容确实为空，且没有审核人 / 已填学段声明。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BANDS_ORDER = {"3-4": 1, "5-6": 2, "7-9": 3}


def _load(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    from prep import registry

    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    # ---- 1. 注册表 ----
    reg_errs = registry.validate()
    blockers = [e for e in reg_errs if e["level"] == "blocker"]
    chk("课题注册表结构（6—8 个 / 编码唯一 / 骨架不可见）", not blockers,
        "; ".join(f"{e['code']}:{e['msg']}" for e in blockers[:3]))
    s = registry.summary()
    chk("里程碑课题数 6—8 个", 6 <= s["total"] <= 8, str(s["total"]))
    chk("至少 1 个已填充课题（v0.1 闭环仍可用）", s["filled"] >= 1, str(s["filled"]))
    chk("骨架课题学生端不可见", s["visible"] == s["filled"],
        f"visible={s['visible']} filled={s['filled']}")

    # ---- 2. 题库 topic_id ----
    bank = _load("assess/questions.json")
    valid_codes = {t["code"] for t in registry.topics()}
    qs = bank["questions"]
    no_tid = [q["id"] for q in qs if not q.get("topic_id")]
    bad_tid = [(q["id"], q.get("topic_id")) for q in qs
               if q.get("topic_id") and q["topic_id"] not in valid_codes]
    chk("题库每道题都有 topic_id", not no_tid, f"{len(no_tid)} 道缺")
    chk("题目归属都在注册表内", not bad_tid, str(bad_tid[:3]))
    # 元数据补全不得动审核凭据：approved 必须仍有真名与时间
    no_cred = [q["id"] for q in qs if q.get("status") == "approved"
               and (not q.get("reviewed_by") or not q.get("reviewed_at"))]
    chk("补全未破坏 C17 审核凭据", not no_cred, f"{len(no_cred)} 道")

    # ---- 3. 知识点跨学段映射 ----
    kp = {k["code"]: k for k in _load("answer/kp.json")["kp"]}
    kmap = _load("answer/kp_map.json")
    chains = kmap["chains"]
    ref_bad, band_bad, short_chain = [], [], []
    referenced = set()
    for ch in chains:
        stages = ch.get("stages") or []
        if len({st.get("band") for st in stages}) < 2:
            short_chain.append(ch["id"])
        for st in stages:
            code = st.get("kp_code")
            if code not in kp:
                ref_bad.append((ch["id"], code))
                continue
            referenced.add(code)
            if kp[code]["band"] != st.get("band"):
                band_bad.append((ch["id"], code, st.get("band"), kp[code]["band"]))
    chk("映射引用的知识点都存在", not ref_bad, str(ref_bad[:3]))
    chk("映射 stage 的 band 与 kp.band 一致", not band_bad, str(band_bad[:3]))
    chk("每条链至少跨 2 个学段", not short_chain, str(short_chain))
    orphan = sorted(set(kp) - referenced)
    chk("无孤儿知识点（全部被进阶链引用）", not orphan, f"{len(orphan)} 个：{orphan[:5]}")
    ids = [c["id"] for c in chains]
    chk("链 ID 唯一", len(set(ids)) == len(ids), "")

    # ---- 4. 骨架内容为空 ----
    sk_bad, sk_signed = [], []
    for t in registry.topics():
        if t["content_status"] != "skeleton":
            continue
        sk = _load(t["source"])
        if sk.get("meta", {}).get("content_status") == "filled":
            continue                      # 教研组已填，跳过
        for f in ("cards", "period_design", "period_objectives", "task_cards"):
            if sk.get(f):
                sk_bad.append(f"{t['code']}.{f}")
        if sk.get("topic", {}).get("reviewed_by"):
            sk_signed.append(t["code"])
    chk("骨架课题内容确实为空", not sk_bad, str(sk_bad[:4]))
    chk("骨架课题未被代签", not sk_signed, str(sk_signed))

    # ---- 输出 ----
    print("=" * 78)
    print("v0.5 数据底座校验：课题库 / 题库归属 / 知识点跨学段映射")
    print("=" * 78)
    failed = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" +
              (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failed += 1
    print("-" * 78)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print(f"全部通过（{len(checks)} 项）：{s['total']} 个课题 / "
          f"{len(qs)} 道题 / {len(chains)} 条进阶链 / {len(kp)} 个知识点")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.parse_args()
    sys.exit(main())
