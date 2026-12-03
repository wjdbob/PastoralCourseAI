# -*- coding: utf-8 -*-
"""C01b 教师勾选本课时目标。

为什么勾选要单独成一层，而不是在排课时"顺手猜"：

一、目标不能由启发式决定。上一版按「课时标题 × 知识点」算字符重合度挑目标。
    第 2 课时（观察子房）挑得对，第 3 课时（整枝绑蔓）目标卡上根本没有对应条目，
    启发式就悄悄挂了别的目标上去——教师看不出来，学生学到的是另一回事。
    目标错，任务卡和自测全跟着错。

二、勾选结果本身就是一份结构体检。把「课时 × 目标」摆成矩阵，
    能看出单看一节课绝对看不见的两类问题：
      - 某条目标没有任何课时承接 → 教不到，但它在目标卡上，评审会认为教了
      - 某个课时没有目标可承接 → 目标卡缺条目，这是内容问题，要退回教研组
    这两类都不能靠"模型再聪明一点"解决。

三、勾选存 kp_code，不存目标文本。目标卡改措辞，勾选不失效；
    目标被删，勾选会指向一个不存在的编码，体检能当场报出来。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .cards import Course, default_course
from .models import BLOCKER, WARN, Issue, Objective


# ----------------------------------------------------------------------
# 编码解析：教师输入序号比输入编码省事，两种都收
# ----------------------------------------------------------------------
def parse_codes(text: str, course: Course, band: str) -> tuple:
    """把 "1,3" 或 "SCI-5-6-01" 或混写解析成 kp_code 列表。

    返回 (codes, errors)。解析不了的原样带进 errors，由调用方决定报错还是忽略——
    静默丢掉一个编码，教师会以为勾上了。
    """
    objs = course.objectives(band)
    if not objs:
        return [], ["该学段目标卡没有目标，无处可勾"]
    by_no = {i: o.kp_code for i, o in enumerate(objs, 1)}
    valid = {o.kp_code for o in objs}

    codes, errors = [], []
    for raw in re.split(r"[,，、\s]+", (text or "").strip()):
        tok = raw.strip().lstrip("#")
        if not tok:
            continue
        if tok.isdigit():
            code = by_no.get(int(tok))
            if code is None:
                errors.append(f"序号 {tok} 超出范围（1—{len(objs)}）")
            elif code not in codes:
                codes.append(code)
        elif tok in valid:
            if tok not in codes:
                codes.append(tok)
        else:
            errors.append(f"「{tok}」不在本学段目标卡上")
    return codes, errors


# ----------------------------------------------------------------------
# 单条勾选的校验
# ----------------------------------------------------------------------
def validate_selection(course: Course, band: str, period_no: int, kp_codes: list) -> list:
    """校验一个课时的勾选。返回 Issue 列表，不抛异常。"""
    out = []
    card = course.card(band)
    if card is None:
        return [Issue(BLOCKER, "card_missing", f"{band} 学段没有目标卡，不能勾选")]

    if not (1 <= period_no <= card.periods):
        out.append(Issue(BLOCKER, "period_out_of_range",
                         f"第 {period_no} 课时超出该学段课时数（共 {card.periods} 课时）"))

    valid = {o["kp_code"]: o for o in card.objectives}
    if not kp_codes:
        out.append(Issue(WARN, "selection_empty",
                         f"第 {period_no} 课时没有勾选目标，排课时只能走系统推断"))
        return out

    seen = set()
    for code in kp_codes:
        if code in seen:
            out.append(Issue(WARN, "selection_dup", f"第 {period_no} 课时重复勾了 {code}"))
            continue
        seen.add(code)
        kp = course.kp(code)
        if code not in valid:
            if kp and kp["band"] != band:
                out.append(Issue(BLOCKER, "selection_band_mismatch",
                                 f"{code} 属于 {kp['band']} 学段，不能勾进 {band} 的课时"))
            else:
                out.append(Issue(BLOCKER, "selection_not_in_card",
                                 f"{code} 不在 {band} 目标卡上，先补目标再来勾"))
        elif kp is None:
            out.append(Issue(BLOCKER, "selection_kp_missing",
                             f"{code} 在目标卡上但知识点库中不存在"))

    if len(kp_codes) > 3:
        out.append(Issue(WARN, "selection_many",
                         f"第 {period_no} 课时勾了 {len(kp_codes)} 条目标，"
                         f"一节课通常 1—2 条，超过 3 条基本讲不完"))
    return out


# ----------------------------------------------------------------------
# 整学段的「课时 × 目标」矩阵
# ----------------------------------------------------------------------
@dataclass
class ObjectiveBoard:
    band: str
    periods: int
    rows: list = field(default_factory=list)     # [{period, title, objectives, note}]
    never_taught: list = field(default_factory=list)      # list[Objective]
    repeated: dict = field(default_factory=dict)          # kp_code -> [课时号]
    unselected: list = field(default_factory=list)        # [课时号]
    issues: list = field(default_factory=list)

    @property
    def blockers(self) -> list:
        return [i for i in self.issues if i.level == BLOCKER]

    @property
    def complete(self) -> bool:
        """每个课时都勾了、且没有目标被落下。这是发布的前置条件。"""
        return not self.unselected and not self.never_taught and not self.blockers

    def objectives_of(self, period_no: int) -> list:
        for r in self.rows:
            if r["period"] == period_no:
                return r["objectives"]
        return []

    def to_dict(self) -> dict:
        return {
            "band": self.band, "periods": self.periods,
            "rows": [{"period": r["period"], "title": r["title"], "note": r["note"],
                      "objectives": [o.to_dict() for o in r["objectives"]]}
                     for r in self.rows],
            "never_taught": [o.to_dict() for o in self.never_taught],
            "repeated": self.repeated, "unselected": self.unselected,
            "issues": [i.to_dict() for i in self.issues],
        }


PERIOD_TITLE_FALLBACK = "第 {n} 课时"


def build_board(course: Optional[Course] = None, band: str = "5-6",
                titles: Optional[dict] = None) -> ObjectiveBoard:
    """把某学段的课时安排摊成矩阵，并做结构体检。

    titles 用于显示课时主题。不传就从 lesson 设计里取
    （topic.json 的 period_design.<band>.<课时>.title），只影响可读性，不参与判定。
    """
    course = course or default_course()
    card = course.card(band)
    if card is None:
        raise ValueError(f"{band} 学段没有目标卡")
    titles = course.period_titles(band) if titles is None else titles

    sel = course.period_objectives(band)
    by_code = {o.kp_code: o for o in course.objectives(band)}
    b = ObjectiveBoard(band=band, periods=card.periods)

    for no in range(1, card.periods + 1):
        codes = sel.get(no) or []
        objs = [by_code[c] for c in codes if c in by_code]
        b.rows.append({
            "period": no,
            "title": (titles or {}).get(no) or PERIOD_TITLE_FALLBACK.format(n=no),
            "objectives": objs,
            "note": course.period_note(band, no),
        })
        if not codes:
            b.unselected.append(no)
        b.issues.extend(validate_selection(course, band, no, codes))
        for c in codes:
            b.repeated.setdefault(c, []).append(no)

    # 超出课时数的勾选：改小 periods 之后残留的，必须报出来而不是静默忽略
    for no in sorted(sel):
        if no > card.periods:
            b.issues.append(Issue(BLOCKER, "period_out_of_range",
                                  f"第 {no} 课时有勾选，但该学段只有 {card.periods} 课时"))

    # 一条目标被多个课时勾：螺旋式课程里合理，但必须是有意的
    for code, nos in b.repeated.items():
        if len(nos) > 1:
            b.issues.append(Issue(WARN, "objective_repeated",
                                  f"{code} 出现在第 {'、'.join(map(str, nos))} 课时，"
                                  f"确认是有意螺旋而不是顺手复制"))

    # 目标卡上有、但没有任何课时承接
    taught = set(b.repeated)
    for code, o in by_code.items():
        if code not in taught:
            b.never_taught.append(o)
    if b.never_taught:
        b.issues.append(Issue(WARN, "objective_never_taught",
                              "这些目标卡上的目标没有任何课时承接："
                              + "、".join(f"{o.kp_code}" for o in b.never_taught)))

    # 课时安排调整后，老勾选可能还挂在原课时号上。加载时已回落到声明，
    # 但必须说出来：教师会以为第 3 课时还是自己勾的整枝，实际已经换成新安排。
    # 文案与发布闸共用一份，两处说法不一致比不报还糟
    b.issues.extend(course.stale_issues(band))
    return b


def board_all(course: Optional[Course] = None,
              titles: Optional[dict] = None) -> dict:
    """三学段的矩阵。titles 不传就各自从设计里取，避免调用方各传一份。"""
    course = course or default_course()
    return {b: build_board(course, b, (titles or {}).get(b))
            for b in ("3-4", "5-6", "7-9") if course.card(b)}


def publish_issues(board: ObjectiveBoard) -> list:
    """发布前置：矩阵还必须"每节课都有目标"。

    单看一节课时未勾选只是 warn（教师可以先看效果），
    但整份课题要发布，就不能有一节课开着口子上。
    """
    out = list(board.blockers)
    if board.unselected:
        out.append(Issue(BLOCKER, "period_unselected",
                         f"第 {'、'.join(map(str, board.unselected))} 课时未勾选目标，"
                         f"未勾选的课时不允许发布"))
    if board.never_taught:
        out.append(Issue(WARN, "objective_never_taught_publish",
                         "目标卡上有目标没有课时承接，发布后会被认为已教："
                         + "、".join(o.kp_code for o in board.never_taught)))
    return out


# ----------------------------------------------------------------------
def diff(before: list, after: list) -> tuple:
    """勾选变更的增减，用于回显"你这次改了什么"。"""
    b, a = set(before or []), set(after or [])
    return sorted(a - b), sorted(b - a)


def summary_line(board: ObjectiveBoard) -> str:
    """一句话状态，给 CLI 和教案头部用。"""
    done = board.periods - len(board.unselected)
    parts = [f"{done}/{board.periods} 课时已勾"]
    if board.unselected:
        parts.append("未勾：" + "、".join(map(str, board.unselected)))
    if board.never_taught:
        parts.append(f"{len(board.never_taught)} 条目标无课时承接")
    rep = [c for c, nos in board.repeated.items() if len(nos) > 1]
    if rep:
        parts.append(f"{len(rep)} 条目标跨课时重复")
    return "｜".join(parts)
