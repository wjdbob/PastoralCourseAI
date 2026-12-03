# -*- coding: utf-8 -*-
"""渲染层。C05 的「屏显同版」在这里兑现。

做法很简单，但必须写死：屏显版和打印版读同一份 card_fields，只是外壳不同。
如果两边各写一套排版，一周之后一定不一致——屏显加了"记录建议"，打印版没有。
"""
from __future__ import annotations

from typing import Optional

from .models import BAND_LABEL, KIND_LABEL, PLACE_LABEL, LessonPlan, TaskCard
from .tasks import card_fields, fit_report


# ----------------------------------------------------------------------
# C02 教学设计
# ----------------------------------------------------------------------
def render_plan_md(plan: LessonPlan) -> str:
    L = [f"# {plan.topic_name} · 教学设计（{BAND_LABEL.get(plan.band, plan.band)}）", "",
         f"第 {plan.period_no} 课时｜{plan.period_title}｜{plan.minutes} 分钟｜"
         f"基地 {plan.field_minutes} 分钟（{plan.field_ratio:.0%}）", ""]

    # 目标来源必须写在纸面上。教师会直接拿这份稿子去上课，
    # 「这几条是系统猜的」只存进日志等于没说。
    if plan.objective_source == "teacher":
        sel = "、".join(plan.selected_kp) if plan.selected_kp else "—"
        L += [f"**目标来源**：教师勾选（{sel}）", ""]
    elif plan.objective_source == "declared":
        # 声明不是猜，是设计事实；但也要说清"本节没勾选"，教师才知道可以改
        codes = "、".join(o.kp_code for o in plan.objectives)
        L += [f"**目标来源**：课时模板声明（{codes}；本节未勾选，按模板默认承接）",
              "", "> 如需调整，请先在教师端勾选本课时目标。", ""]
    elif plan.objective_source == "llm":
        L += ["> ⚠️ **本课时未勾选目标，以下目标由模型挑选，上课前请核对或改勾。**", ""]
    else:
        L += ["> ⚠️ **本课时未勾选目标，以下目标由系统推断，上课前请核对或改勾。**", ""]

    L += ["## 一、教学目标", "", "| 目标 | 知识点 | 课标条目 |", "|---|---|---|"]
    for o in plan.objectives:
        L.append(f"| {o.text()} | {o.kp_code} | {o.ref or '（缺）'} |")
    L.append("")

    # 重点难点通常是目标卡上的课题级内容，跨课时共用；少数课时（如整枝绑蔓）
    # 有自己的坑，标题必须跟着改，否则教师会拿课题级难点去套这一节课
    head = "## 二、重点与难点（本课时）" if plan.points_scope == "period" \
        else "## 二、重点与难点（本课题，跨课时）"
    L += [head, ""]
    L.append("- 重点：" + ("；".join(plan.key_points) or "（未填）"))
    L.append("- 难点：" + ("；".join(plan.difficult_points) or "（未填）"))
    L.append("")

    L += ["## 三、教学流程", "",
          "| 环节 | 名称 | 场所 | 分钟 | 学生做什么 | 教师怎么带 |",
          "|---|---|---|---|---|---|"]
    for p in plan.phases:
        L.append(f"| {p.id} | {p.name} | {PLACE_LABEL.get(p.place, p.place)} | {p.minutes} | "
                 f"{p.activity} | {p.teacher} |")
    L.append(f"| | **合计** | | **{plan.total_minutes}** | | |")
    L.append("")

    L += ["## 四、板书要点", ""]
    for b in plan.board_notes:
        L.append(f"- `{b}`")
    L.append("")

    L += ["## 五、材料与安全", "",
          "- 材料：" + ("、".join(plan.materials) or "（未填）"),
          f"- 安全：{plan.safety}", ""]

    if plan.issues:
        L += ["## 六、生成自检", ""]
        for i in plan.issues:
            L.append(f"- {'⛔' if i.level == 'blocker' else '⚠️'} {i.msg}")
        L.append("")
    L.append(f"> 生成方式：{SOURCE_LABEL.get(plan.source, plan.source)}")
    return "\n".join(L)


# ----------------------------------------------------------------------
# C04 融入建议
# ----------------------------------------------------------------------
def render_advice_md(plan: LessonPlan, advices: list, issues: Optional[list] = None) -> str:
    L = [f"# 课堂融入建议 · {plan.topic_name}（{BAND_LABEL.get(plan.band, plan.band)}）", "",
         f"第 {plan.period_no} 课时｜{plan.period_title}", ""]
    by_phase = {}
    for a in advices:
        by_phase.setdefault(a.phase_id, []).append(a)

    for p in plan.phases:
        rows = by_phase.get(p.id)
        if not rows:
            continue
        L.append(f"## {p.id} · {p.name}（{PLACE_LABEL.get(p.place, p.place)}｜{p.minutes} 分钟）")
        L.append("")
        for a in rows:
            L.append(f"- **{KIND_LABEL.get(a.kind, a.kind)}**：{a.text}"
                     + (f"　`{'、'.join(a.refs)}`" if a.refs else ""))
        L.append("")

    if issues:
        L += ["## 自检", ""]
        for i in issues:
            L.append(f"- {'⛔' if i.level == 'blocker' else '⚠️'} {i.msg}")
        L.append("")
    return "\n".join(L)


# ----------------------------------------------------------------------
# C03 / C05 任务卡
# ----------------------------------------------------------------------
LABEL_RENDER = {
    "title": "", "meta": "", "safety": "安全提示",
    "materials": "要带的东西", "steps": "怎么做",
    "criteria": "做完的标准", "record_hint": "记录建议", "record": "我的记录",
}

SOURCE_LABEL = {"llm": "模型生成", "llm_ok": "模型生成（含提示）",
                "fallback": "目标卡骨架（模型未参与）"}

OBJ_SOURCE_LABEL = {
    "teacher": "教师勾选",
    "declared": "课时模板声明（本节未勾选）",
    "inferred": "系统推断（本课时未勾选目标）",
    "llm": "模型挑选",
}


def render_matrix_md(boards: dict) -> str:
    """课时 × 目标矩阵。这是勾选功能真正的产出物，不是副产品。"""
    L = ["# 课时 × 目标矩阵", ""]
    for band, b in boards.items():
        L += [f"## {BAND_LABEL.get(band, band)}（{b.periods} 课时）", ""]
        L += ["| 课时 | 主题 | 勾选目标 | 课标 | 状态 |", "|---|---|---|---|---|"]
        for r in b.rows:
            if r["objectives"]:
                objs = "<br>".join(o.text() for o in r["objectives"])
                refs = "、".join(o.ref or "（缺）" for o in r["objectives"])
                state = f"已勾 {len(r['objectives'])} 条"
            else:
                objs, refs, state = "（未勾选）", "—", "⬜ 无目标可依"
            L.append(f"| {r['period']} | {r['title']} | {objs} | {refs} | {state} |")
        L.append("")

        notes = [(r["period"], r["note"]) for r in b.rows if r["note"]]
        if notes:
            L.append("备注：")
            for no, n in notes:
                L.append(f"- 第 {no} 课时：{n}")
            L.append("")

        gaps = []
        if b.unselected:
            gaps.append(f"- 未勾选目标的课时：{'、'.join(map(str, b.unselected))}")
        if b.never_taught:
            gaps.append("- 目标卡上有、但没有任何课时承接："
                        + "；".join(f"{o.kp_code} {o.text()}" for o in b.never_taught))
        rep = {c: n for c, n in b.repeated.items() if len(n) > 1}
        if rep:
            gaps.append("- 跨课时重复：" + "；".join(
                f"{c}（第 {'、'.join(map(str, n))} 课时）" for c, n in rep.items()))
        if gaps:
            L += ["结构体检：", ""] + gaps + [""]
        else:
            L += ["结构体检：每节课都有目标承接，目标卡上的目标全部落地。", ""]
    L.append("> 未勾选的课时不参与备课推断；系统推断出来的目标会在教案上标为「系统推断」。")
    return "\n".join(L)


def render_card_md(t: TaskCard) -> str:
    """屏显版。手机上单手看，所以每段之间空一行，步骤逐条列出。

    与打印版共用 card_fields，字段顺序由构造保证一致。
    """
    fields = card_fields(t)
    L = [f"# {t.seq}. {t.title}", ""]
    for f in fields:
        slot = f["slot"]
        if slot == "title":
            continue
        if slot == "meta":
            L += [f"{f['text']}", "", "---", ""]
        elif slot == "safety":
            L += [f"> ⚠️ **{LABEL_RENDER[slot]}**：{f['text']}", ""]
        elif slot == "steps":
            L += [f"**{LABEL_RENDER[slot]}**", ""]
            L += [f"{i}. {s}" for i, s in enumerate(t.steps, 1)]
            L.append("")
        elif slot == "record":
            L += [f"**{LABEL_RENDER[slot]}**", ""]
            L += ["| " + "　" * 9 + " |"] * 4
            L.append("")
        else:
            L += [f"**{LABEL_RENDER[slot]}**：{f['text']}", ""]
    return "\n".join(L)


CARD_CSS = """
@page { size: A4; margin: 15mm; }
* { box-sizing: border-box; }
body { font-family: "Source Han Sans SC", "Microsoft YaHei", sans-serif;
       font-size: 10.5pt; line-height: 1.5; color: #111; margin: 0; }
.sheet { width: 180mm; min-height: 267mm; display: flex; flex-direction: column;
         page-break-after: always; padding: 0; }
.sheet:last-child { page-break-after: auto; }
.head { border-bottom: 1.5pt solid #111; padding-bottom: 2mm; margin-bottom: 3mm; }
.head .seq { font-size: 9pt; color: #555; }
.head h1 { font-size: 15pt; margin: 1mm 0 0; }
.head .meta { font-size: 9pt; color: #333; margin-top: 1mm; }
.safety { border: 1.2pt solid #111; padding: 2mm 3mm; margin-bottom: 3mm;
          font-weight: 700; }
.safety .tag { font-size: 9pt; letter-spacing: .05em; }
.field { margin-bottom: 2.5mm; }
.field .label { font-size: 8.5pt; color: #555; letter-spacing: .05em; }
.field .body { white-space: pre-wrap; word-break: break-word; }
.steps { margin: 0; padding-left: 5mm; }
.steps li { margin-bottom: .8mm; }
.record { border: .6pt dashed #888; height: 34mm; margin-top: 2mm;
          background: repeating-linear-gradient(to bottom, transparent 0 7mm,
          #eee 7mm 7.4mm); }
.foot { margin-top: auto; font-size: 8pt; color: #777; border-top: .5pt solid #ccc;
        padding-top: 1.5mm; }
"""


def render_card_html(t: TaskCard, topic_name: str = "") -> str:
    """A4 打印版。安全提示固定在 .head 之后第一块，不是排在末尾。"""
    fields = {f["slot"]: f for f in card_fields(t)}
    steps = "".join(f"<li>{s}</li>" for s in t.steps)
    foot = "　·　".join(x for x in (topic_name, f"{t.band} 学段",
                                    "田园校本课程", f"{t.minutes} 分钟") if x)
    parts = [
        '<section class="sheet">',
        '<div class="head">',
        f'<div class="seq">任务卡 {t.seq}</div>',
        f'<h1>{t.title}</h1>',
        f'<div class="meta">{fields["meta"]["text"]}</div>',
        "</div>",
        # 固定位置：卡头正下方，任何字段变动都不会把它挤走
        f'<div class="safety" data-slot="safety">'
        f'<span class="tag">安全提示</span>　{fields["safety"]["text"]}</div>',
        f'<div class="field" data-slot="materials"><div class="label">要带的东西</div>'
        f'<div class="body">{fields["materials"]["text"]}</div></div>',
        f'<div class="field" data-slot="steps"><div class="label">怎么做</div>'
        f'<ol class="steps">{steps}</ol></div>',
        f'<div class="field" data-slot="criteria"><div class="label">做完的标准</div>'
        f'<div class="body">{fields["criteria"]["text"]}</div></div>',
    ]
    if "record_hint" in fields:
        parts.append(f'<div class="field" data-slot="record_hint">'
                     f'<div class="label">记录建议</div>'
                     f'<div class="body">{fields["record_hint"]["text"]}</div></div>')
    parts += ['<div class="field" data-slot="record"><div class="label">我的记录</div>'
              '<div class="record"></div></div>',
              f'<div class="foot">{foot}</div>',
              "</section>"]
    return "\n".join(parts)


def render_cards_html(cards: list, topic_name: str) -> str:
    body = "\n".join(render_card_html(t, topic_name)
                     for t in sorted(cards, key=lambda x: x.seq))
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{topic_name} · 任务卡（A4 打印版）</title>
<style>{CARD_CSS}</style></head>
<body>{body}</body></html>"""


def layout_report(cards: list) -> str:
    L = ["| 卡 | 标题 | 行数 | 容量 | 页数 | 结论 |", "|---|---|---|---|---|---|"]
    for t in sorted(cards, key=lambda x: x.seq):
        r = fit_report(t)
        L.append(f"| {t.seq} | {t.title} | {r['total_lines']} | {r['capacity_lines']} | "
                 f"{r['pages']} | {'溢出' if r['overflow'] else '单页可容'} |")
    overflow = [t for t in cards if fit_report(t)["overflow"]]
    if overflow:
        L.append("")
        for t in overflow:
            L.append(f"- 第 {t.seq} 张：" + "；".join(fit_report(t)["suggestions"][:2]))
    return "\n".join(L)
