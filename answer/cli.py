# -*- coding: utf-8 -*-
"""命令行入口。

python -m answer.cli "为什么果实长不大？" --band 5-6
python -m answer.cli --demo
python -m answer.cli --eval
"""
from __future__ import annotations

import argparse
import json
import sys

from .core import BANDS, TYPE_LABEL, Answer
from .provider import from_env
from .service import AnswerService

DEMO = [
    ("这个红红的小果子叫什么？", "5-6", None),
    ("为什么向阳那边的果子更大？", "5-6", "SCI-5-6-03"),
    ("什么时候打杈比较好？", "5-6", "LAB-5-6-01"),
    ("农药兑多少水？", "5-6", None),
    ("为什么果实长不大？", "3-4", None),
]


def render(a: Answer, q: str = "") -> str:
    r = a.route
    out = []
    if q:
        out.append(f"问：{q}")
    out.append(f"[{TYPE_LABEL.get(r.type, r.type)}]  置信度 {r.confidence:.2f}  来源 {r.source}  风险 {r.risk_level}")
    out.append(f"  依据：{r.reason}")
    out.append("")
    if a.hints:
        out.append(f"  {a.hints.kp_name}" + (f"（{'手写兜底' if a.hints.curated else '通用模板'}）" if a.hints.degraded else ""))
        focus = {1: "看什么", 2: "用到什么概念", 3: "结论是什么"}
        for h in a.hints.hints:
            out.append(f"  L{h.level}｜{h.focus or focus[h.level]}")
            out.append(f"     {h.text}")
    else:
        out.append(f"  {a.text}")
    if a.transfer:
        out.append("")
        out.append("  → 已标记转教师")
    if a.logs:
        out.append("")
        out.append("  日志：" + " | ".join(a.logs))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="answer", description="田园课程答疑路由与三级提示")
    ap.add_argument("question", nargs="?", help="学生的问题")
    ap.add_argument("--band", default="5-6", choices=BANDS)
    ap.add_argument("--kp", default=None, help="指定知识点编码，如 SCI-5-6-02")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--demo", action="store_true", help="跑一组演示样例")
    ap.add_argument("--eval", action="store_true", help="跑金标集评测")
    ap.add_argument("--no-llm", action="store_true", help="强制只用规则基线")
    args = ap.parse_args(argv)

    if args.eval:
        from . import selftest
        return 0 if selftest.run(verbose=True) else 1

    provider = None if args.no_llm else from_env()
    svc = AnswerService(provider=provider)

    if args.demo:
        for q, band, kp in DEMO:
            print("=" * 72)
            a = svc.answer(q, band, kp)
            print(render(a, q))
        print("=" * 72)
        print(f"模型：{'已接入 ' + provider.model if provider else '未配置，使用规则基线'}")
        return 0

    if not args.question:
        ap.print_help()
        return 2

    a = svc.answer(args.question, args.band, args.kp)
    if args.json:
        print(json.dumps(a.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(render(a, args.question))
        if provider is None:
            print("\n（未配置模型，本次由规则基线完成路由）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
