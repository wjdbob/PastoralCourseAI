# -*- coding: utf-8 -*-
"""备课模式命令行。C01—C06 各一条命令，加一条 demo 串完整链路。

    python -m prep.cli audit
    python -m prep.cli objectives --band 5-6        # 看可勾的目标与当前勾选
    python -m prep.cli select   --band 5-6 --period 2 --kp 1,2
    python -m prep.cli matrix                       # 三学段「课时 × 目标」矩阵
    python -m prep.cli plan     --band 5-6 --period 2
    python -m prep.cli tasks    --band 5-6
    python -m prep.cli advice   --band 5-6 --period 2
    python -m prep.cli print    --band 5-6
    python -m prep.cli docx     --band 5-6 --period 2
    python -m prep.cli demo
"""
from __future__ import annotations

import argparse
import os
import sys

from .advice import AdviceBuilder
from .cards import Course
from .docx_export import export_plan_docx, inspect_docx
from .models import BAND_LABEL, BLOCKER, KIND_LABEL, PLACE_LABEL, WARN, Issue
from .plan import LessonPlanner
from .render import (layout_report, render_advice_md, render_cards_html,
                     render_card_md, render_matrix_md, render_plan_md)
from .selection import (board_all, build_board, diff, parse_codes,
                        publish_issues, summary_line, validate_selection)
from .store import PrepStore, blocked, publish_check
from .tasks import TaskPlanner, check_layout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out", "prep")


def _course() -> Course:
    """带教师勾选覆盖的课题。种子在 topic.json，改动落在 data/prep/selections.json。"""
    return Course(selections_path=PrepStore().selections_path)


def _provider():
    """有 key 就走模型，没有就用骨架。骨架不是残缺，是刻意留的可运行基线。"""
    try:
        from answer.provider import from_env
        return from_env()
    except Exception:
        return None


def _write(name: str, text: str) -> str:
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def _print_issues(issues: list, prefix: str = "  "):
    for i in issues:
        mark = "⛔" if i.level == BLOCKER else "⚠️"
        print(f"{prefix}{mark} {i.msg}")


# ----------------------------------------------------------------------
def cmd_audit(args):
    c = _course()
    print(f"课题：{c.topic['name']}（{c.topic['code']}）　状态：{c.topic['status']}")
    s = c.summary()
    print(f"已填学段：{'、'.join(s['bands_filled']) or '无'}")
    print(f"可用学段：{'、'.join(s['bands_ready']) or '无'}　"
          f"blocker {s['blockers']} 条｜warn {s['warns']} 条\n")
    for b in ("3-4", "5-6", "7-9"):
        issues = c.audit(b)
        print(f"[{b} {BAND_LABEL[b]}] 学生端{'可见' if c.student_visible(b) else '不可见'}")
        _print_issues(issues)
        if not issues:
            print("  （无问题）")
    return 0


def cmd_objectives(args):
    """列出本学段目标卡上的全部目标，以及每条被勾在哪些课时。

    教师勾选前必须先看这张表：目标卡上一共几条、哪几条已经有人承接、
    哪几条一直空着。直接给一个输入框让人敲编码，等于让人闭着眼睛勾。
    """
    c = _course()
    band = args.band
    card = c.card(band)
    if card is None:
        print(f"{band} 学段没有目标卡")
        return 1
    objs = c.objectives(band)
    sel = c.period_objectives(band)
    where = {}
    for no, codes in sel.items():
        for code in codes:
            where.setdefault(code, []).append(no)

    print(f"{BAND_LABEL[band]} · 目标卡 {len(objs)} 条｜{card.periods} 课时")
    print()
    for i, o in enumerate(objs, 1):
        kp = c.kp(o.kp_code) or {}
        nos = where.get(o.kp_code)
        mark = ("已勾：第 " + "、".join(map(str, nos)) + " 课时") if nos else "未勾选（无课时承接）"
        print(f"  {i}  {o.kp_code}  {o.text()}")
        print(f"     课标 {o.ref or '（缺）'}｜{mark}")
    print()

    b = build_board(c, band)
    print("课时安排：" + summary_line(b))
    for no in b.unselected:
        print(f"  ⬜ 第 {no} 课时（{c.period_title(band, no)}）尚未勾选")
    if b.never_taught:
        print("  ⚠️ 以下目标没有课时承接：" + "、".join(o.kp_code for o in b.never_taught))
    print()
    print("勾选：python -m prep.cli select --band %s --period N --kp 1,2" % band)
    return 0


def cmd_select(args):
    """给某一课时勾选目标。先校验，有 blocker 就不落盘。"""
    c = _course()
    band, no = args.band, args.period
    card = c.card(band)
    if card is None:
        print(f"{band} 学段没有目标卡，不能勾选")
        return 1

    before = c.period_objectives(band).get(no) or []
    if args.clear:
        codes = []
    elif args.kp:
        codes, errors = parse_codes(args.kp, c, band)
        if errors:
            print("无法解析的输入：")
            for e in errors:
                print(f"  ⛔ {e}")
            return 1
    else:
        print("要么给 --kp，要么给 --clear")
        return 1

    issues = validate_selection(c, band, no, codes)
    blockers = [i for i in issues if i.level == BLOCKER]
    if blockers:
        print(f"第 {no} 课时勾选未通过，未写入：")
        _print_issues(blockers)
        return 1

    if args.dry_run:
        print("（dry-run，不写入）")
    elif args.clear:
        PrepStore().clear_selection(band, no, design_version=c.design_version)
    else:
        PrepStore().save_selection(band, no, codes, args.note or "",
                                   design_version=c.design_version)

    added, removed = diff(before, codes)
    after = codes
    print(f"第 {no} 课时（{c.period_title(band, no)}）")
    print(f"  改为：{'、'.join(after) or '（空）'}")
    if added:
        print(f"  + {'、'.join(added)}")
    if removed:
        print(f"  − {'、'.join(removed)}")
    if not added and not removed:
        print("  勾选未变化")

    # 勾完立刻回显整学段状态：单看一节课永远发现不了"这条目标没人教"
    if args.dry_run:
        c.apply_selection(band, no, codes, args.note or "")
        fresh = c
    else:
        fresh = Course(selections_path=PrepStore().selections_path)
    b = build_board(fresh, band)
    print()
    print("整学段状态：" + summary_line(b))
    warns = [i for i in issues if i.level == WARN]
    _print_issues(warns)
    for i in publish_issues(b):
        if i.code == "period_unselected":
            _print_issues([i])
    return 0


def cmd_matrix(args):
    c = _course()
    boards = board_all(c)
    md = render_matrix_md(boards)
    p = _write("matrix.md", md)
    print(md)
    print(f"已写入 {p}")
    return 0


def cmd_plan(args):
    c = _course()
    kp_codes = None
    if getattr(args, "kp", None):
        kp_codes, errors = parse_codes(args.kp, c, args.band)
        if errors:
            for e in errors:
                print(f"⛔ {e}")
            return 1
        iss = validate_selection(c, args.band, args.period, kp_codes)
        if [i for i in iss if i.level == BLOCKER]:
            _print_issues([i for i in iss if i.level == BLOCKER])
            return 1

    planner = LessonPlanner(c, provider=_provider())
    if getattr(args, "free", False):
        # 自由生成：模型自己排环节。跑真实模型量过——它会重排、会丢动作，
        # 所以只留作对照与"还没有环节设计"的课时
        plan = planner.generate(args.band, args.period, kp_codes=kp_codes)
        name = f"plan_{args.band}_p{args.period}_free.md"
    else:
        # 默认：骨架锁定。环节切分归 topic.json，模型只填三段文字
        plan = planner.generate_fill(args.band, args.period, kp_codes=kp_codes)
        name = f"plan_{args.band}_p{args.period}.md"
    p = _write(name, render_plan_md(plan))
    PrepStore().save_plan(plan)
    print(f"{BAND_LABEL[args.band]} · 第 {args.period} 课时｜{plan.period_title}")
    print(f"环节 {len(plan.phases)} 个，合计 {plan.total_minutes}/{plan.minutes} 分钟，"
          f"基地 {plan.field_minutes} 分钟（{plan.field_ratio:.0%}）")
    print(f"目标 {len(plan.objectives)} 条，来源：{_obj_src_label(plan)}")
    print(f"目标带课标条目号：{all(o.ref for o in plan.objectives)}")
    print(f"生成方式：{plan.source}")
    _print_issues(plan.issues)
    print(f"\n已写入 {p}")
    return 0 if not plan.blockers else 1


def _obj_src_label(plan) -> str:
    if plan.objective_source == "teacher":
        return f"教师勾选（{'、'.join(plan.selected_kp)}）"
    if plan.objective_source == "declared":
        codes = "、".join(o.kp_code for o in plan.objectives)
        return f"课时模板声明（{codes}；本节未勾选）"
    if plan.objective_source == "llm":
        return "模型挑选（本课时未勾选，建议先勾选）"
    return "系统推断（本课时未勾选，建议先勾选）"


def cmd_tasks(args):
    c = _course()
    planner = TaskPlanner(c, provider=_provider())
    cards = planner.generate(args.band)
    layout = check_layout(cards)
    md = "\n\n---\n\n".join(render_card_md(t) for t in sorted(cards, key=lambda x: x.seq))
    p = _write(f"cards_{args.band}.md", md)
    PrepStore().save_tasks(args.band, cards)

    print(f"{BAND_LABEL[args.band]} · {len(cards)} 张任务卡｜"
          f"合计 {sum(t.minutes for t in cards)} 分钟")
    if planner.source == "fallback":
        print(f"  来源：录入的任务卡（{planner.reason}）")
    for t in sorted(cards, key=lambda x: x.seq):
        print(f"  {t.seq}. {t.title}｜{t.minutes} 分钟｜{'/'.join(t.kp_codes)}｜{t.tier}")
        _print_issues(t.issues, "     ")
    if layout:
        print("\nA4 排版：")
        _print_issues(layout, "  ")
    print(f"\n已写入 {p}")
    return 0 if not (layout or [i for t in cards for i in t.issues if i.level == BLOCKER]) else 1


def cmd_advice(args):
    c = _course()
    cards = TaskPlanner(c, provider=None).generate(args.band)
    plan = LessonPlanner(c, provider=None).generate(args.band, args.period)
    builder = AdviceBuilder(c, provider=_provider())
    advices = builder.generate(plan, cards)
    issues = getattr(builder, "issues", [])
    p = _write(f"advice_{args.band}_p{args.period}.md",
               render_advice_md(plan, advices, issues))
    PrepStore().save_advice(args.band, args.period, advices)

    print(f"{BAND_LABEL[args.band]} · 第 {args.period} 课时 · {len(advices)} 条建议")
    for a in advices:
        ph = plan.phase(a.phase_id)
        place = PLACE_LABEL.get(ph.place, "?") if ph else "?"
        print(f"  [{a.phase_id}/{place}] {KIND_LABEL.get(a.kind, a.kind)}：{a.text}")
    _print_issues(issues)
    print(f"\n已写入 {p}")
    return 0 if not [i for i in issues if i.level == BLOCKER] else 1


def cmd_print(args):
    c = _course()
    cards = TaskPlanner(c, provider=None).generate(args.band)
    html = render_cards_html(cards, c.topic["name"])
    p = _write(f"cards_{args.band}.html", html)
    print(f"已生成 A4 打印版：{p}")
    print()
    print(layout_report(cards))
    over = [t for t in cards if check_layout([t])]
    return 0 if not over else 1


def cmd_docx(args):
    """C06 教案导出 Word。只导出、不重排，内容与 md 版同源。"""
    c = _course()
    plan = LessonPlanner(c, provider=None).generate(args.band, args.period)
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"plan_{args.band}_p{args.period}.docx")
    export_plan_docx(plan, p)

    info = inspect_docx(p)
    print(f"{BAND_LABEL[args.band]} · 第 {args.period} 课时｜{plan.period_title}")
    print(f"导出：{p}（{info['size_kb']} KB）")
    print(f"结构：{info['parts']} 个部件｜{info['tables']} 张表｜{info['paragraphs']} 段｜"
          f"{info['chars']} 字")
    if plan.issues:
        _print_issues(plan.issues)
    return 0 if not plan.blockers else 1


def cmd_diff(args):
    """骨架锁定版的并排对照稿：教研组写的要点 vs 模型扩写。

    这不是校验，是阅读材料。数量漂移（「两组」写成「两个果实」）本地判不准：
    2026-12-03 补测 11 节，8 条数量告警里 7 条是量词换说法（「两朵」→
    「一朵…和一朵」），剩 1 条真错却是因为"少了个 2"才命中——理由对不上事实。
    与其发一条教师会忽略的警报，不如把两段并排放给他看。
    """
    from .plan import LessonPlanner

    c = Course()
    planner = LessonPlanner(c, provider=_provider())
    bands = ["3-4", "5-6", "7-9"] if args.band == "all" else [args.band]
    for band in bands:
        L = [f"# 环节要点对照 · {c.topic['name']}（{BAND_LABEL.get(band, band)}）", "",
             "左边是教研组写的要点，右边是模型在骨架锁定下的扩写。",
             "模型只能扩写，不能改环节。逐行读一遍，看它有没有换掉活动的对象或数量。", ""]
        for no in range(1, len(c.period_titles(band)) + 1):
            d = c.period_design(band, no)
            plan = planner.generate_fill(band, no)
            L += [f"## 第 {no} 课时 · {plan.period_title}（{plan.minutes} 分钟）", ""]
            for sk, ph in zip(d["phases"], plan.phases):
                L += [f"### {ph.id} · {ph.name}（{PLACE_LABEL.get(ph.place, ph.place)}｜"
                      f"{ph.minutes} 分钟）", "",
                      f"- **要点**：{sk.get('activity') or '（空）'}",
                      f"- **扩写**：{ph.activity}", ""]
            flags = [i for i in plan.issues if i.code in ("fill_dropped", "fill_thin")]
            if flags:
                L += ["> ⚠️ " + "；".join(i.msg for i in flags), ""]
        path = _write(f"fill_diff_{band}.md", "\n".join(L))
        print(f"{band} → {path}")
    return 0


def cmd_probe(args):
    """接真实模型跑一轮，量出模型稿与人写稿的差距。

    这不是验收命令，是决策命令：它回答"模型该重写还是该补细节"。
    没有 key 就直接说，不退回骨架——退回骨架量到的是 json 自己，没有意义。
    """
    import json
    import time
    from . import probe

    provider = _provider()
    if provider is None:
        print("⛔ 没有可用模型：设 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL，"
              "或在项目根写 .env.local")
        return 2

    bands = None if args.band == "all" else [args.band]
    t = time.time()
    rows = probe.run(provider, bands=bands, periods=(args.period or None))
    sec = time.time() - t
    md = probe.render_report(rows, {"model": provider.model,
                                    "temperature": provider.temperature,
                                    "seconds": f"{sec:.0f}"})
    p_report = _write("probe_report.md", md)
    _write("probe_rows.json", json.dumps(rows, ensure_ascii=False, indent=1))

    print(f"模型 {provider.model}｜{len(rows)} 节｜{sec:.0f} 秒\n")
    for r in rows:
        print(f"  {r['band']} p{r['period_no']} {r['title'][:16]:<18} "
              f"环节 {r['n_human']}/{r['n_llm']}　名似 {r['name_fwd']:.2f}　"
              f"覆盖 {r['human_kept']:.0%}　动作 {r['act_h']:.1f}→{r['act_l']:.1f}　"
              f"量化 {r['qnt_h']:.1f}→{r['qnt_l']:.1f}　{probe.classify(r)}")
    tally = {}
    for r in rows:
        tally[probe.classify(r)] = tally.get(probe.classify(r), 0) + 1
    print("\n判定：" + "　".join(f"{k} {v} 节" for k, v in tally.items()))
    print(f"已写入 {p_report}")
    return 0


def cmd_demo(args):
    c = _course()
    band = args.band
    print("=" * 60)
    print(f"C01 目标卡　{band} · {BAND_LABEL[band]}")
    print("=" * 60)
    cmd_audit(args)

    print("\n" + "=" * 60)
    print(f"C01b 课时目标勾选　{band}")
    print("=" * 60)
    board = build_board(c, band)
    print(summary_line(board))
    for r in board.rows:
        if r["objectives"]:
            got = "；".join(f"{o.kp_code}" for o in r["objectives"])
            print(f"  第 {r['period']} 课时 {r['title']}")
            print(f"      ✅ {got}")
        else:
            print(f"  第 {r['period']} 课时 {r['title']}")
            print(f"      ⬜ 未勾选——目标卡上没有对应条目，排课时会退回系统推断")
    for i in board.issues:
        if i.level == WARN:
            print(f"  ⚠️ [{i.code}] {i.msg}")
    pub = publish_issues(board)
    if pub:
        print(f"  发布前置：{len(pub)} 条未满足")
        for i in pub:
            print(f"     {'⛔' if i.level == BLOCKER else '⚠️'} [{i.code}] {i.msg}")

    print("\n" + "=" * 60)
    print("C02 教学设计")
    print("=" * 60)
    plan = LessonPlanner(c, provider=_provider()).generate_fill(band, args.period)
    print(f"{plan.period_title}｜{plan.total_minutes} 分钟｜基地 {plan.field_minutes} 分钟")
    print(f"  目标来源：{_obj_src_label(plan)}")
    for p in plan.phases:
        print(f"  {p.id} [{PLACE_LABEL.get(p.place)}] {p.name} {p.minutes}′ "
              f"{p.activity[:26]}")
    print(f"  目标：" + "；".join(f"{o.text()}[{o.ref}]" for o in plan.objectives))
    _print_issues(plan.issues)
    _write(f"plan_{band}_p{args.period}.md", render_plan_md(plan))
    PrepStore().save_plan(plan)

    # 逐课时把骨架跑一遍：一是让 p3/p4 的手写环节也落到文件里，
    # 二是"手写/通用"这个差别只有并排看才看得出来
    print("\n" + "=" * 60)
    print("C02b 各课时骨架")
    print("=" * 60)
    for no in range(1, c.card(band).periods + 1):
        p = plan if no == args.period else \
            LessonPlanner(c, provider=_provider()).generate_fill(band, no)
        has_tpl = bool(c.period_design(band, no).get("phases"))
        kind = "手写环节" if has_tpl else "通用四段式"
        print(f"  第 {no} 课时 {p.period_title}｜{p.total_minutes}′｜基地 {p.field_minutes}′"
              f"｜{len(p.phases)} 环节｜{kind}｜目标 {len(p.objectives)} 条")
        if no != args.period:
            _write(f"plan_{band}_p{no}.md", render_plan_md(p))
            PrepStore().save_plan(p)

    print("\n" + "=" * 60)
    print("C03 任务清单")
    print("=" * 60)
    cards = TaskPlanner(c, provider=_provider()).generate(band)
    for t in sorted(cards, key=lambda x: x.seq):
        print(f"  {t.seq}. {t.title}｜{t.minutes}′｜{'/'.join(t.kp_codes)}")
        _print_issues(t.issues, "     ")
    _write(f"cards_{band}.md",
           "\n\n---\n\n".join(render_card_md(t) for t in sorted(cards, key=lambda x: x.seq)))

    print("\n" + "=" * 60)
    print("C04 课堂融入建议")
    print("=" * 60)
    b = AdviceBuilder(c, provider=_provider())
    advices = b.generate(plan, cards)
    for a in advices:
        ph = plan.phase(a.phase_id)
        print(f"  [{a.phase_id}·{KIND_LABEL.get(a.kind)}] {a.text}")
    _print_issues(getattr(b, "issues", []))

    print("\n" + "=" * 60)
    print("C05 打印（A4）")
    print("=" * 60)
    _write(f"cards_{band}.html", render_cards_html(cards, c.topic["name"]))
    print(layout_report(cards))

    print("\n" + "=" * 60)
    print("C06 教案导出 Word")
    print("=" * 60)
    for no in range(1, c.card(band).periods + 1):
        doc = plan if no == args.period else LessonPlanner(c, provider=None).generate(band, no)
        path = os.path.join(OUT, f"plan_{band}_p{no}.docx")
        export_plan_docx(doc, path)
        info = inspect_docx(path)
        print(f"  第 {no} 课时 → {os.path.basename(path)}｜{info['tables']} 张表｜"
              f"{info['chars']} 字｜{info['size_kb']} KB")

    print("\n" + "=" * 60)
    print("C01b 矩阵（三学段）")
    print("=" * 60)
    boards = board_all(c)
    md = render_matrix_md(boards)
    _write("matrix.md", md)
    # 别用 b 当循环变量：上面 b 是 AdviceBuilder，遮蔽掉之后
    # 发布校验会去读矩阵的问题清单（下面 368 行）——这个坑踩过一次
    for bd, brd in boards.items():
        print(f"{BAND_LABEL[bd]}：{summary_line(brd)}")

    print("\n" + "=" * 60)
    print("发布校验")
    print("=" * 60)
    issues = publish_check(c, plan, cards, getattr(b, "issues", []))
    issues += [Issue(i.level, f"board/{i.code}", i.msg) for i in publish_issues(board)]
    blockers = [i for i in issues if i.level == BLOCKER]
    warns = [i for i in issues if i.level == WARN]
    print(f"blocker {len(blockers)} 条｜warn {len(warns)} 条"
          f"　→ {'不允许发布' if blocked(issues) else '可发布（warn 需人工过一眼）'}")
    for i in blockers:
        print(f"  ⛔ [{i.code}] {i.msg}")
    for i in warns[:5]:
        print(f"  ⚠️ [{i.code}] {i.msg}")
    if len(warns) > 5:
        print(f"  ⚠️ 另有 {len(warns) - 5} 条 warn 未列出")

    print(f"\n产物目录：{OUT}")
    # 退出码只表示"链路是否跑通"。课题能不能发布是业务结论，
    # 打印在上面了，不该拿退出码混同——否则 CI 里分不清"代码坏了"和"内容没填完"
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="prep", description="田园课程备课模式（C01—C06）")
    sub = ap.add_subparsers(dest="cmd")

    for name, fn, help_ in (("audit", cmd_audit, "C01 目标卡体检"),
                            ("objectives", cmd_objectives, "C01b 列出目标与勾选状态"),
                            ("select", cmd_select, "C01b 勾选本课时目标"),
                            ("matrix", cmd_matrix, "C01b 课时 × 目标矩阵"),
                            ("plan", cmd_plan, "C02 教学设计"),
                            ("tasks", cmd_tasks, "C03 任务清单"),
                            ("advice", cmd_advice, "C04 课堂融入建议"),
                            ("print", cmd_print, "C05 任务卡打印（A4）"),
                            ("docx", cmd_docx, "C06 教案导出 Word（.docx）"),
                            ("demo", cmd_demo, "全链路演示")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--band", default="5-6", choices=("3-4", "5-6", "7-9"))
        s.add_argument("--period", type=int, default=2)
        s.set_defaults(func=fn)

    kp_help = "目标序号（1,2）或知识点编码（SCI-5-6-01）"
    sub.choices["select"].add_argument("--kp", default="", help=kp_help)
    sub.choices["select"].add_argument("--note", default="", help="勾选备注")
    sub.choices["select"].add_argument("--clear", action="store_true", help="清空本课时勾选")
    sub.choices["select"].add_argument("--dry-run", action="store_true", help="只校验不写入")
    sub.choices["plan"].add_argument("--kp", default="", help="临时指定本课时目标，不落盘")
    sub.choices["plan"].add_argument("--free", action="store_true",
                                     help="自由生成：让模型自己排环节（默认是骨架锁定）")

    # probe 要的是"三学段全跑"，与上面统一的 --band/--period 默认值不同，单独注册
    s = sub.add_parser("probe", help="C02x 接真实模型跑一轮，判模型该重写还是该补细节")
    s.add_argument("--band", default="all", choices=("all", "3-4", "5-6", "7-9"))
    s.add_argument("--period", type=int, default=0, help="只跑某一课时，0 表示全跑")
    s.set_defaults(func=cmd_probe)

    s = sub.add_parser("diff", help="C07 骨架锁定版逐环节对照稿（要点 vs 扩写）")
    s.add_argument("--band", default="all", choices=("all", "3-4", "5-6", "7-9"))
    s.set_defaults(func=cmd_diff)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
