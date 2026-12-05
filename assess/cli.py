# -*- coding: utf-8 -*-
"""命令行入口。

    python -m assess.cli check                       # 题库质检
    python -m assess.cli review --list               # 题目审核清单（C17）
    python -m assess.cli paper --band 5-6 --seed 7   # 组卷并输出两个版本
    python -m assess.cli ask "为什么花谢了不结果" --band 5-6   # 答疑并落 qa_log
    python -m assess.cli uncovered                   # 未覆盖清单（C11）
    python -m assess.cli report                      # 看板
    python -m assess.cli demo                        # 端到端演一遍
"""
from __future__ import annotations

import argparse
import os
import random
import sys

from .bank import Bank
from .paper import Blueprint, assemble, render_student, render_teacher
from . import report as rp
from .store import Store

def _card_kp_codes(topic: str, band: str) -> list:
    """目标卡上的知识点。读的是同一份卡片数据，不另立口径。"""
    from prep.cards import Course
    from prep.store import PrepStore
    course = Course(selections_path=PrepStore().selections_path, topic_id=topic)
    card = course.card(band)
    return list(card.kp_codes) if card else []


def _bp(bank: Bank, band: str, items=None, seed=0, topic=None) -> Blueprint:
    """不传 topic 时沿用旧行为（按题库全集），v0.1 调用方零改动。

    传了 topic 就按目标卡出卷——与 API 的 h_quiz 同一口径。这个差别只在
    题库留着卡外题时才显现：API 不抽，命令行也不该抽，否则教研组看到的
    预览卷和学生拿到的卷不是同一张。
    """
    kw = {}
    if items:
        kw["items"] = items
    if not topic:
        return Blueprint.for_band(band, bank.kp_codes(band), **kw)
    kps = _card_kp_codes(topic, band) or bank.kp_codes(band, topic_id=topic)
    return Blueprint.for_band(band, kps, topic_id=topic, **kw)


# ----------------------------------------------------------------------
def cmd_check(args):
    bank = Bank()
    if not bank.issues:
        print("题库质检通过：没有发现问题。")
        return 0
    rej = [i for i in bank.issues if i["level"] == "reject"]
    warn = [i for i in bank.issues if i["level"] == "warn"]
    print(f"题目 {len(bank.questions)} 道｜可参与组卷 {len(bank.approved())} 道"
          f"｜拒绝 {len(rej)}｜提醒 {len(warn)}\n")
    for i in rej:
        print(f"  [拒绝] {i['id']}: {i['msg']}")
    for i in warn:
        print(f"  [提醒] {i['id']}: {i['msg']}")
    return 1 if rej else 0


def cmd_paper(args):
    bank = Bank()
    bp = _bp(bank, args.band, args.items, args.seed, args.topic)
    seen = {}
    if args.seen:
        seen = {q.strip(): 1 for q in args.seen.split(",") if q.strip()}
    paper = assemble(bank, bp, seed=args.seed, seen=seen)

    print(f"学段 {paper.band}｜{len(paper.items)} 题｜预计 {paper.est_sec // 60} 分 "
          f"{paper.est_sec % 60} 秒｜锚题 {sum(1 for i in paper.items if i['anchor'])} 道")
    print(f"覆盖 {len(paper.covered)}/{len(bp.kp_codes)}｜挑战题 {paper.n_challenge} 道"
          f"｜认知分布 {paper.bloom_dist()}")
    for i in paper.items:
        q = bank.get(i["qid"])
        print(f"  {i['seq']}. [{i['tier'][0].upper()}] {i['kp']:13s} {q['stem'][:34]}")
    for g in paper.gaps:
        print(f"  ! 未覆盖 {g['kp']}：{g['reason']}")
    for w in paper.warnings:
        print(f"  ! {w}")

    if args.out:
        os.makedirs(args.out, exist_ok=True)
        base = os.path.join(args.out, f"paper_{paper.band}_{args.seed}")
        open(base + "_学生版.md", "w", encoding="utf-8").write(render_student(bank, paper))
        open(base + "_教师版.md", "w", encoding="utf-8").write(render_teacher(bank, paper))
        print(f"\n已写出：{base}_学生版.md / _教师版.md")
    return 0 if paper.coverage_ok else 2


def cmd_ask(args):
    from answer.service import AnswerService
    from . import qalog
    store = Store(args.data, Bank())
    ans = AnswerService().answer(args.question, args.band)
    rec = qalog.from_answer(ans, args.question, args.band,
                            class_id=args.class_id, grp_id=args.grp_id,
                            topic_id="T-TOM-01")
    store.log_qa(rec)
    print(f"类型 {ans.route.type}（置信 {ans.route.confidence}, 来源 {ans.route.source}）")
    print(f"回复：{ans.text[:80]}")
    if ans.hints:
        print(f"提示：{len(ans.hints.hints)} 级（当前展示 L1）")
    print(f"\n已写入 qa_log：qa_id={rec['qa_id']} kp={rec['kp']} "
          f"transferred={rec['transferred']} pii_hit={rec['pii_hit']}")
    if rec["pii_hit"]:
        print(f"脱敏后原文：{rec['raw_q']}")
    return 0


def cmd_offline(args):
    """C19：预取 / 队列状态 / 补传。断网时学生仍能作答，恢复后自动补。"""
    from . import offline
    store = Store(args.data, Bank())
    ob = offline.Outbox(args.outbox)

    if args.prefetch:
        r = offline.prefetch(store, args.prefetch, args.pack)
        print(f"已预取 {args.prefetch}：{r['n_question']} 道题 / {r['n_paper']} 份卷")
        print(f"离线包：{r['path']}（不含答案与错项诊断）")

    if args.enqueue:
        if len(args.enqueue) != 2:
            print("--enqueue 要两个值：issue_id qid")
            return 2
        rec = ob.enqueue(args.enqueue[0], args.enqueue[1], [args.answer or "A"])
        print(f"已入队 {rec['uid']}" + ("（重复，未新增）" if rec.get("_dedup") else ""))

    if args.flush:
        r = ob.flush(store)
        print(f"补传：新增 {r['sent']}｜服务端已有 {r['dedup']}｜失败 {r['failed']}"
              f"｜仍待传 {r['pending']}")

    s = ob.status()
    print(f"\n队列 {ob.path}：共 {s['total']}｜已传 {s['synced']}｜"
          f"待传 {s['pending']}｜失败过 {s['failed']}")
    for r in ob.rows()[:args.show]:
        flag = "✓" if r.get("synced") else ("!" if r.get("error") else "…")
        print(f"  {flag} {r['qid']:8s} {r['issue_id'][:10]} "
              f"{(r.get('error') or '')[:40]}")
    return 0 if s["pending"] == 0 else 1


def cmd_report(args):
    bank = Bank()
    store = Store(args.data, bank)
    text = rp.render(store, bank, args.class_id)
    print(text)
    return 0


def cmd_uncovered(args):
    """C11：把 qa_log 里答不了的提问落成清单，教研组逐条过。"""
    from . import uncovered as uc
    store = Store(args.data, Bank())
    res = uc.build(store, out_dir=args.out, class_id=args.class_id,
                   min_n=args.min_n, include_blocked=args.include_blocked)
    print(f"未覆盖问法 {res['n']} 条，合计 {res['total']} 次提问")
    print(f"已写出：{res['md']}")
    print(f"        {res['csv']}（Excel 可直接打开）")
    for r in res["rows"][:args.show]:
        print(f"  [{r['band']}] {r['n']}× 「{r['raw_q'][:40]}」 {r['reason']}")
    if res["n"] > args.show:
        print(f"  …… 其余 {res['n'] - args.show} 条见清单")
    return 0


def _review_lines(rows, empty: str) -> list:
    if not rows:
        return [f"  （无：{empty}）"]
    out = []
    for q in rows:
        out.append(f"  {q['id']:8s} {q['band']:5s} {q['type']:6s} "
                   f"{q.get('status'):9s} {q.get('reviewed_by') or '—':16s} "
                   f"{(q.get('stem') or '')[:26]}")
    return out


def cmd_review(args):
    """C17：题目审核。列表 / 通过 / 驳回 / 补签 / 存量迁移，每次动作留痕。"""
    from . import review as rv
    try:
        if args.adopt:
            res = rv.adopt(dry=args.dry)
            verb = "将" if args.dry else "已"
            print(f"{verb}为 {res['n']} 道存量题补迁移标记"
                  f"（reviewed_by={rv.BOOTSTRAP}，时间取题库文件修改时间 {res['at']}）")
            print("注意：迁移不等于审核。这 62 道仍列在 --unsigned 里，等教研组实名补签。")
            return 0

        qids = [s.strip() for s in (args.approve or args.reject or args.sign or "").split(",")
                if s.strip()]
        if qids:
            action = "approve" if args.approve else "reject" if args.reject else "sign"
            recs = rv.run(action, qids, args.by or "", args.note or "", dry=args.dry)
            verb = {"approve": "通过", "reject": "驳回", "sign": "补签"}[action]
            print(f"{'[dry-run] 将' if args.dry else '已'}{verb} {len(recs)} 道：")
            for r in recs:
                print(f"  {r['qid']:8s} {r['from']} -> {r['to']}  by {r['by']}")
            if action == "reject":
                bank = Bank()
                rej = [q["id"] for q in bank.questions if q["status"] == "rejected"]
                print(f"\n题库现有 rejected {len(rej)} 道，不参与组卷。")
            return 0
    except (ValueError, KeyError, OSError) as e:
        print(f"未执行：{e}")
        return 1

    # 默认：列清单
    raw = rv.load()
    todo = rv.pending(raw)
    miss = rv.missing_credential(raw)
    uns = rv.unsigned(raw)
    logs = rv.read_log()
    print(f"题库 {len(raw['questions'])} 道｜approved "
          f"{sum(1 for q in raw['questions'] if q.get('status') == 'approved')}"
          f"｜待审 {len(todo)}｜缺入库凭据 {len(miss)}｜未实名 {len(uns)}"
          f"｜留痕 {len(logs)} 条\n")

    if args.drift:
        rows = rv.drift()
        print(f"审核后被改过的题：{len(rows)} 道")
        for r in rows:
            print(f"  {r['qid']:8s} {r['at']} by {r['by']}  "
                  f"{r['fp_log']} -> {r['fp_now']}  {r['stem']}")
        return 1 if rows else 0

    only = args.unsigned_only or args.pending_only
    if args.pending_only or not only:
        print("待审（draft / rejected）：")
        for line in _review_lines(todo, "全部题目均已 approved"):
            print(line)
    if args.unsigned_only or not only:
        print("\n未实名（approved 但没有实名审核人，含迁移标记，需教研组逐条补签）：")
        for line in _review_lines(uns, "全部审核人均为实名"):
            print(line)

    print("\n命令：")
    print("  python -m assess.cli review --approve Q34-01 --by 王老师 --note 复核无误")
    print("  python -m assess.cli review --reject  Q34-02 --by 王老师 --note 答案键标错")
    print("  python -m assess.cli review --sign Q34-01 --by 王老师        # 补签实名")
    print("  python -m assess.cli review --drift                         # 审核后被改过？")
    if args.strict:
        return 1 if (todo or uns) else 0
    return 0


# ----------------------------------------------------------------------
SKILL = {
    # 小组: {知识点: 答对概率}。未列出的知识点用默认值
    "G01": {"default": 0.8, "SCI-5-6-02": 0.15},
    "G02": {"default": 0.8, "MAT-5-6-01": 0.1},
    "G03": {"default": 0.9},
    "G04": {"default": 0.65},
}

QA_SCRIPT = [
    # (小组, 问题, 解锁到第几级, 轮次之后)
    ("G01", "花谢了可是没长果子，这是怎么回事？", 3),
    ("G01", "为什么有的花开完就掉了", 2),
    ("G01", "子房是什么东西，在花的哪里", 2),
    ("G03", "向阳的果子真的更大吗", 1),
    ("G04", "叶子发黄是不是缺阳光", 2),
    ("G02", "这个图怎么画", 1),
]


def cmd_demo(args):
    """端到端：组卷 → 派发 → 作答 → 答疑埋点 → 看板。

    模拟一个班 4 个小组、连续 3 周各做一份卷，第 2 周穿插答疑。
    每组刻意留一个不同的问题，用来看信号能不能分开。
    """
    data = os.path.join(args.data, "demo")
    os.makedirs(data, exist_ok=True)
    for f in ("issue.jsonl", "attempt.jsonl", "qa.jsonl"):
        p = os.path.join(data, f)
        if os.path.exists(p):
            os.remove(p)

    bank = Bank()
    store = Store(data, bank)
    band = "5-6"
    kps = bank.kp_codes(band)
    rng = random.Random(2026)
    class_id = "C506-01"
    groups = ["G01", "G02", "G03", "G04"]

    from answer.service import AnswerService
    from . import qalog
    svc = AnswerService()

    print(f"班级 {class_id}｜学段 {band}｜知识点 {len(kps)} 个｜小组 {len(groups)} 个\n")

    issues = []
    for week, seed in enumerate((11, 22, 33), 1):
        bp = _bp(bank, band, None, seed)
        paper = assemble(bank, bp, seed=seed)
        print(f"第 {week} 周组卷：{len(paper.items)} 题，覆盖 {len(paper.covered)}/"
              f"{len(bp.kp_codes)}，预计 {paper.est_sec // 60} 分钟，"
              f"挑战题 {paper.n_challenge} 道")
        for g in groups:
            iss = store.issue(paper, class_id, g, sess_id=f"{g}-W{week}")
            issues.append((week, paper, iss, g))

        # 作答：按小组能力模拟，G04 每周只做前 4 题（时间不够）
        for week2, p, iss, g in [x for x in issues if x[0] == week]:
            skill = SKILL[g]
            limit = 4 if g == "G04" else 99
            for it in p.items:
                if it["seq"] > limit:
                    continue
                q = bank.get(it["qid"])
                if q["type"] == "short":
                    continue          # 主观题留待批改
                p_correct = skill.get(it["kp"], skill["default"])
                if rng.random() < p_correct:
                    ans = list(q["answer"])
                else:
                    wrong = [o["key"] for o in q["options"] if o["key"] not in q["answer"]]
                    ans = [rng.choice(wrong)]
                dur = int(it["est_sec"] * 1000 * rng.uniform(0.5, 1.3))
                store.submit(iss["issue_id"], it["qid"], ans, duration_ms=dur,
                             client_ts=f"2026-11-{10 + week:02d}T15:40:00+08:00")
        print(f"  已派发 {len(groups)} 份并回收作答")

    # 第 2 周之后穿插答疑
    print("\n答疑埋点：")
    for g, q, level in QA_SCRIPT:
        ans = svc.answer(q, band)
        rec = qalog.from_answer(ans, q, band, class_id=class_id, grp_id=g,
                                sess_id=f"{g}-W2", topic_id="T-TOM-01")
        store.log_qa(rec)
        if level > 1 and ans.hints:
            store.reveal(rec["qa_id"], level)
        act = ("安全拦截" if rec["risk_level"] == "block"
               else "转人工" if rec["transferred"]
               else "需教师确认" if rec["confirm_flagged"]
               else f"提示 L{level}" if ans.hints else "直答")
        print(f"  {g} 「{q[:16]}」→ {ans.route.type:8s} {act:10s} kp={rec['kp']}")

    # 三类边界与未覆盖，验证埋点能记下来
    for q, g in [("打什么药能治叶子上的虫", "G02"),
                 ("番茄叶子背面有白色小虫，怎么办", "G04"),
                 ("我叫李小明，我是五班的，我们的番茄花掉了", "G01")]:
        ans = svc.answer(q, band)
        rec = qalog.from_answer(ans, q, band, class_id=class_id, grp_id=g,
                                topic_id="T-TOM-01")
        store.log_qa(rec)
        act = ("安全拦截" if rec["risk_level"] == "block"
               else "转人工" if rec["transferred"]
               else "需教师确认" if rec["confirm_flagged"] else "已答")
        print(f"  {g} 「{q[:18]}」→ {ans.route.type:8s} {act:10s} "
              f"kp={rec['kp']} PII={rec['pii_hit']}")

    print("\n" + "=" * 62 + "\n")
    text = rp.render(store, bank, class_id)
    print(text)
    out = os.path.join(args.data, "demo_report.md")
    open(out, "w", encoding="utf-8").write(text)
    print(f"\n看板已写出：{out}")
    return 0


def cmd_selftest(args):
    from . import selftest
    return selftest.main()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="assess", description="自测组卷与埋点")
    ap.add_argument("--data", default="data", help="数据目录")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="题库质检")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("paper", help="组卷")
    p.add_argument("--band", default="5-6", choices=["3-4", "5-6", "7-9"])
    p.add_argument("--items", type=int, default=None)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="out")
    p.add_argument("--seen", default="", help="近期已见题 id，逗号分隔")
    p.add_argument("--topic", default=None,
                   help="课题号；给了就按目标卡出卷，与 API 同一口径")
    p.set_defaults(func=cmd_paper)

    p = sub.add_parser("review", help="题目审核（C17）：列表 / 通过 / 驳回 / 补签")
    p.add_argument("--list", action="store_true", help="列出待审与未实名（默认行为）")
    p.add_argument("--pending-only", action="store_true", help="只看待审")
    p.add_argument("--unsigned-only", action="store_true", help="只看未实名")
    p.add_argument("--approve", default="", help="题目 id，逗号分隔")
    p.add_argument("--reject", default="", help="题目 id，逗号分隔")
    p.add_argument("--sign", default="", help="给 approved 但无审核凭据的题补签实名")
    p.add_argument("--by", default="", help="审核人")
    p.add_argument("--note", default="", help="理由；驳回必填")
    p.add_argument("--adopt", action="store_true", help="存量迁移：为无凭据的 approved 打标记")
    p.add_argument("--drift", action="store_true", help="列出审核后被改过的题")
    p.add_argument("--dry", action="store_true", help="只演算不落盘")
    p.add_argument("--strict", action="store_true", help="仍有待审或未实名则退出码 1")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("uncovered", help="未覆盖问题清单（C11）")
    p.add_argument("--out", default="out", help="输出目录")
    p.add_argument("--class-id", default=None)
    p.add_argument("--min-n", type=int, default=1, help="至少出现几次才进清单")
    p.add_argument("--include-blocked", action="store_true",
                   help="把安全拦截也算进来（默认不算：那是该拦的）")
    p.add_argument("--show", type=int, default=8, help="终端预览条数")
    p.set_defaults(func=cmd_uncovered)

    p = sub.add_parser("offline", help="弱网与离线（C19）：预取 / 队列 / 补传")
    p.add_argument("--prefetch", default="", metavar="BAND", help="预取该学段题目")
    p.add_argument("--pack", default=None, help="离线包路径，默认 prefetch_<band>.json")
    p.add_argument("--outbox", default="data/outbox.jsonl", help="本地队列文件")
    p.add_argument("--enqueue", nargs=2, metavar=("ISSUE", "QID"), default=None,
                   help="本地作答入队，模拟断网")
    p.add_argument("--answer", default="", help="配合 --enqueue 的选项，默认 A")
    p.add_argument("--flush", action="store_true", help="补传队列")
    p.add_argument("--show", type=int, default=10)
    p.set_defaults(func=cmd_offline)

    p = sub.add_parser("ask", help="答疑并落 qa_log")
    p.add_argument("question")
    p.add_argument("--band", default="5-6", choices=["3-4", "5-6", "7-9"])
    p.add_argument("--class-id", default="C506-01")
    p.add_argument("--grp-id", default="G01")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("report", help="看板")
    p.add_argument("--class-id", default=None)
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("demo", help="端到端演示")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("selftest", help="自检")
    p.set_defaults(func=cmd_selftest)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
