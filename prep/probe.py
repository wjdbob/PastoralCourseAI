# -*- coding: utf-8 -*-
"""接真实模型跑一轮，量出"模型稿 vs 人写稿"到底差在哪。

要回答的问题只有一个：模型裸跑出来的教案，是把人写的环节补细了，
还是把整节课重排了一遍。这两种结果对产品的含义完全不同——

  补细节：json 里的 phases 是骨架，模型负责长肉。链路应改成"给骨架、填内容"。
  重写  ：json 里的 phases 只是没模型时的兜底，模型一上来就另起一套。

所以这里不评价好坏，只做三件可核对的事：
  1. 环节切分是否对得上（条数、名称相似度、时长分布）；
  2. 内容是否更细（activity/teacher/student 的字数）；
  3. 是否还在同一批目标上（目标集合、校验结果、是否降级）。

判据写死在 classify() 里，方便教研组照着改阈值。
"""
from __future__ import annotations

import re
from typing import Optional

from .plan import _bigrams

# 判定阈值。写在明面上，方便被质疑时直接调
NAME_SAME = 0.50        # 环节名相似度均值达到这个，算"同一个环节"
NAME_NEAR = 0.38        # 半重写的下限
COUNT_TOL = 1           # 环节条数差在这个范围里，算没动切分
COVER_MIN = 0.25        # 人写环节要匹配到这么像，才算"被模型覆盖"

# 可执行性。字数会骗人：模型常把"剥三层摆好、棉签蘸粉点到柱头"写成
# "观察花的结构，引导归纳"，字数还更多。所以另算两个密度：
#   动作词——学生身上真发生的动作；量化词——可判定的数量与规格。
ACTION_CHARS = set("剥撕蘸点量称记画绑摘数剪贴标圈比算测填摆取放舀挖铲撒浇水插拔翻夹抖敲摩扫抹擦堆铺盖固定捆扎系")
QUANT_RE = re.compile(
    r"\d+\s*(?:朵|个|株|次|厘米|cm|毫米|克|g|千克|分钟|处|片|份|组|条|张|支|根|段|圈|层)"
    r"|(?:每|至少|不超过|各|不多于)\s*[\d一二两三四五六七八九十]")


def density(texts) -> dict:
    """动作词与量化词的密度，按百字归一，免得长稿占便宜。"""
    s = "".join(str(t or "") for t in texts)
    n = len(s)
    a = sum(s.count(c) for c in ACTION_CHARS)
    q = len(QUANT_RE.findall(s))
    return {"chars": n, "action": a, "quant": q,
            "action100": a * 100 / n if n else 0.0,
            "quant100": q * 100 / n if n else 0.0}


def _jaccard(a: str, b: str) -> float:
    """环节名相似度。二元组比字面更耐改：'基地活动·看花的结构' 与
    '下地看花的结构' 应当算同一环节，'整理与自检' 与 '归纳与布置' 不该算。"""
    x, y = _bigrams(a), _bigrams(b)
    if not x or not y:
        return 1.0 if a.strip() == b.strip() else 0.0
    return len(x & y) / len(x | y)


def _best_match(name: str, pool: list) -> tuple:
    """在 pool 里找最像的环节，返回 (分数, 下标)。"""
    best, idx = 0.0, -1
    for i, p in enumerate(pool):
        s = _jaccard(name, p)
        if s > best:
            best, idx = s, i
    return best, idx


def _chars(phases) -> int:
    return sum(len(p.activity) + len(p.teacher) + len(p.student) for p in phases)


def compare(course, band: str, period_no: int, plan) -> dict:
    """人写稿（topic.json 的 phases）与模型稿逐项对齐。"""
    design = course.period_design(band, period_no)
    tpl = design.get("phases") or []
    human_names = [str(p.get("name") or "") for p in tpl]
    human_min = [int(p.get("minutes") or 0) for p in tpl]
    human_chars = sum(len(str(p.get("activity") or "")) + len(str(p.get("teacher") or ""))
                      + len(str(p.get("student") or "")) for p in tpl)

    llm_names = [p.name for p in plan.phases]
    llm_min = [p.minutes for p in plan.phases]
    llm_chars = _chars(plan.phases)

    # 每个模型环节找人写稿里最像的那个；反过来再看人写环节有没有被模型漏掉
    fwd = [_best_match(n, human_names)[0] for n in llm_names]
    bwd = [_best_match(n, llm_names)[0] for n in human_names]
    # 只有像到 COVER_MIN 才算"覆盖"。分数只要 >0 就算的话，
    # 只要两边都是中文就能凑出覆盖率 100%，那种指标不说明任何事
    kept = set()
    for n in llm_names:
        s, idx = _best_match(n, human_names)
        if s >= COVER_MIN:
            kept.add(idx)
    human_kept = len(kept) / len(human_names) if human_names else 0.0

    dh = density([f"{p.get('activity') or ''}{p.get('teacher') or ''}{p.get('student') or ''}"
                  for p in tpl])
    dl = density([f"{p.activity}{p.teacher}{p.student}" for p in plan.phases])

    mins = plan.minutes or 1
    # 时长分布差异：按环节序号对齐算 L1，再除以 2 倍课时归一到 0—1
    l1 = sum(abs((human_min[i] if i < len(human_min) else 0) -
                 (llm_min[i] if i < len(llm_min) else 0))
             for i in range(max(len(human_min), len(llm_min))))
    # 基地时长占比是否一致
    h_field = sum(m for k, m in enumerate(human_min)
                  if (tpl[k].get("place") if k < len(tpl) else "") == "field")
    l_field = plan.field_minutes

    return {
        "band": band, "period_no": period_no,
        "title": plan.period_title,
        "n_human": len(human_names), "n_llm": len(llm_names),
        "name_fwd": sum(fwd) / len(fwd) if fwd else 0.0,     # 模型环节能在人写稿里找到对应
        "name_bwd": sum(bwd) / len(bwd) if bwd else 0.0,     # 人写环节被模型覆盖
        "human_kept": human_kept,
        "min_l1": min(1.0, l1 / (2 * mins)),
        "field_delta": (l_field - h_field) / mins,
        "chars_human": human_chars, "chars_llm": llm_chars,
        "act_h": dh["action100"], "act_l": dl["action100"],
        "qnt_h": dh["quant100"], "qnt_l": dl["quant100"],
        "text_human": [f"{p.get('activity') or ''}|{p.get('teacher') or ''}|{p.get('student') or ''}"
                       for p in tpl],
        "text_llm": [f"{p.activity}|{p.teacher}|{p.student}" for p in plan.phases],
        "obj_same": {o.kp_code for o in plan.objectives} == set(design.get("kp") or []),
        "obj_got": [o.kp_code for o in plan.objectives],
        "obj_want": list(design.get("kp") or []),
        "source": plan.source,
        "blockers": [i.code for i in plan.blockers],
        "warns": [i.code for i in plan.issues if i.level == "warn"],
        "llm_names": llm_names, "human_names": human_names,
    }


def classify(row: dict) -> str:
    """三档判定。故意不用加权总分——总分掩盖分歧，分档能直接说"哪几节重写了"。

    先排降级：模型没交稿时用的是人写骨架，环节名当然 100% 相同。
    那种"补细节"是假信号——量到的是 json 自己，不是模型。
    """
    if row["source"] == "fallback":
        return "降级"
    same_count = abs(row["n_llm"] - row["n_human"]) <= COUNT_TOL
    if same_count and row["name_fwd"] >= NAME_SAME and row["human_kept"] >= 0.6:
        return "补细节"
    if row["name_fwd"] >= NAME_NEAR or row["human_kept"] >= 0.5:
        return "半重写"
    return "重写"


def run(provider, bands=None, periods=None) -> list:
    """逐课时跑真实模型，返回对比行。provider 为空时抛错——这里不兜底骨架。"""
    from .cards import Course
    from .models import BANDS
    from .plan import LessonPlanner

    if provider is None:
        raise RuntimeError("没有可用的模型 provider，无法跑真实对比")
    course = Course()
    planner = LessonPlanner(course, provider=provider)
    rows = []
    for band in (bands or BANDS):
        denom = course.band_defaults  # noqa: F841  (仅用于确认 course 已加载)
        n = periods or len(course.period_titles(band))
        for no in range(1, n + 1):
            plan = planner.generate(band, no)
            rows.append(compare(course, band, no, plan))
    return rows


def render_report(rows: list, meta: dict = None) -> str:
    meta = meta or {}
    agg = {}
    for r in rows:
        agg.setdefault(classify(r), []).append(f"{r['band']} 第{r['period_no']}课时")

    L = ["# 真实模型对比跑：模型稿 vs 人写稿", ""]
    if meta:
        L.append(f"模型：`{meta.get('model', '?')}`　温度：{meta.get('temperature', '?')}　"
                 f"耗时：{meta.get('seconds', '?')} 秒")
        L.append("")
    L.append("## 结论")
    L.append("")
    for k in ("补细节", "半重写", "重写", "降级"):
        v = agg.get(k) or []
        if not v and k == "降级":
            continue
        L.append(f"- **{k}**：{len(v)} 节" + (f"（{'、'.join(v)}）" if v else ""))
    L.append("")

    L.append("## 逐课时")
    L.append("")
    L.append("| 课时 | 标题 | 环节 人/模型 | 名称相似 正/反 | 覆盖 | "
             "动作词 人→模型 | 量化词 人→模型 | 目标 | 结果 | 判定 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        obj = "同" if r["obj_same"] else f"异({'/'.join(r['obj_got']) or '空'})"
        res = r["source"]
        if r["blockers"]:
            res += " ⛔" + ",".join(r["blockers"][:2])
        L.append(
            f"| {r['band']} p{r['period_no']} | {r['title'][:14]} | "
            f"{r['n_human']}/{r['n_llm']} | "
            f"{r['name_fwd']:.2f}/{r['name_bwd']:.2f} | {r['human_kept']:.0%} | "
            f"{r['act_h']:.1f}→{r['act_l']:.1f} | {r['qnt_h']:.1f}→{r['qnt_l']:.1f} | "
            f"{obj} | {res} | {classify(r)} |")
    L.append("")

    L.append("## 环节名对照")
    L.append("")
    for r in rows:
        L.append(f"**{r['band']} 第 {r['period_no']} 课时 · {r['title']}**")
        L.append("")
        L.append(f"- 人写：{' ／ '.join(r['human_names'])}")
        L.append(f"- 模型：{' ／ '.join(r['llm_names'])}")
        L.append("")

    n = len(rows)
    if n:
        ch = sum(r["chars_llm"] for r in rows) / max(1, sum(r["chars_human"] for r in rows))
        ah = sum(r["act_h"] for r in rows) / n
        al = sum(r["act_l"] for r in rows) / n
        qh = sum(r["qnt_h"] for r in rows) / n
        ql = sum(r["qnt_l"] for r in rows) / n
        L.append("## 口径")
        L.append("")
        L.append(f"- 名称相似：环节名二元组 Jaccard。正向=模型每个环节能找到多像的人写环节，"
                 f"反向=人写环节被覆盖的程度。")
        L.append(f"- 覆盖率：人写环节里能找到相似度 ≥{COVER_MIN} 的模型环节的比例。")
        L.append(f"- 时长差：按序号对齐的分钟数 L1，除以 2 倍课时归一到 0—100%。")
        L.append(f"- 字数：activity+teacher+student 合计。本轮模型/人写 = {ch:.2f}×。")
        L.append(f"- 动作词/百字：{ah:.1f} → {al:.1f}；量化词/百字：{qh:.1f} → {ql:.1f}。"
                 f"当字数上涨而这两项下降，说明多出来的是套话。")
        L.append(f"- 判定阈值：条数差 ≤{COUNT_TOL}、名称相似 ≥{NAME_SAME}、覆盖 ≥60% → 补细节；"
                 f"名称 ≥{NAME_NEAR} 或覆盖 ≥50% → 半重写；模型没交稿记为降级。")
        L.append("")
    return "\n".join(L)
