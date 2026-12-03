"""端到端入口：python -m app run --band 5-6 --period 2"""
from __future__ import annotations

import argparse
import sys

from .pipeline import run


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="app", description="田园课程智能体 · 端到端")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("run", help="跑完五个环节：备课→任务卡→组卷→作答→看板")
    p.add_argument("--band", default="5-6", choices=("3-4", "5-6", "7-9"))
    p.add_argument("--period", type=int, default=2)
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--class-id", default="C506-01")
    p.add_argument("--groups", default="G01,G02,G03")
    p.add_argument("--out", default="out/run")
    p.add_argument("--data", default="out/run/store")
    p.add_argument("--no-llm", action="store_true", help="只用规则基线，不调模型")
    p.add_argument("--keep", action="store_true", help="保留上次的作答数据")
    p.add_argument("--scope", default="band", choices=("band", "period"),
                   help="组卷范围：band=整个课题目标（默认），period=只考本课时")
    p.add_argument("--rounds", type=int, default=3,
                   help="组几份卷（模拟跨周多份自测），少于 3 份看板会样本不足")

    a = ap.parse_args(argv)
    if a.cmd != "run":
        ap.print_help()
        return 2

    provider = None
    if not a.no_llm:
        from answer.provider import from_env
        provider = from_env()

    s = run(band=a.band, period=a.period, seed=a.seed, class_id=a.class_id,
            groups=tuple(g.strip() for g in a.groups.split(",") if g.strip()),
            out_dir=a.out, data_dir=a.data, provider=provider, fresh=not a.keep,
            scope=a.scope, rounds=a.rounds)

    print(f"\n{s['band']} 第 {s['period']} 课时 · {s['period_title']}")
    print(f"目标来源 {s['objective_source']}｜目标 {len(s['period_kps'])} 条｜"
          f"卷面 {s['paper_items']} 题｜覆盖 {len(s['paper_covered'])} 个知识点")
    for st in s["steps"]:
        print(f"  {'✅' if st['ok'] else '❌'} {st['code']} {st['name']:<8} {st['seconds']:>5.1f}s")
    if s["not_on_board"]:
        print(f"\n⛔ 组了卷但看板没有：{'、'.join(s['not_on_board'])}")
    print(f"\n{'全链路通过' if s['ok'] else '有环节失败'}　产物在 {a.out}/")
    return 0 if s["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
