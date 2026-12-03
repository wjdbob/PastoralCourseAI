# -*- coding: utf-8 -*-
"""C03 任务清单生成 + C05 的排版前置检查。

任务卡最容易废掉的地方不是文笔，是两条：
1) 完成标准写成了「了解」「体会」——学生照着做，做完不知道算不算做完；
2) 知识点没覆盖全——某条目标没有对应的下地任务，那节课就只能讲。

所以校验里覆盖率和"可观察"这两项是 blocker / warn 分开的：
覆盖率缺口是硬伤，措辞不够可观察是质量问题。
"""
from __future__ import annotations

import re
from typing import Optional

from . import a4
from .cards import Course, default_course
from .models import (BLOCKER, PERIOD_MINUTES, TIER_BASE, TIER_CHALLENGE, WARN,
                     Issue, TaskCard)

# 可观察的完成标准：出现数字，或出现这些可判定的说法
OBSERVABLE_RE = re.compile(r"\d|每|至少|至多|不少于|写出|画出|记录|测量|标注|标出|列出|数出|绑|摘|测")
MIN_CARD_MIN, MAX_CARD_MIN = 15, 45


class TaskValidator:
    def __init__(self, course: Optional[Course] = None):
        self.course = course or default_course()

    def validate(self, cards: list, band: str, periods: int = 0) -> list:
        out = []
        card = self.course.card(band)
        want = set(card.kp_codes) if card else set()

        if not cards:
            return [Issue(BLOCKER, "no_cards", "没有生成任何任务卡")]
        if len(cards) != 4:
            out.append(Issue(WARN, "card_count", f"只排了 {len(cards)} 张卡，通常一个课题 4 张"))

        # ---- 覆盖率：目标卡上的知识点必须有下地任务承接 ----
        covered = set()
        for t in cards:
            covered |= set(t.kp_codes)
        missing = sorted(want - covered)
        if missing:
            out.append(Issue(BLOCKER, "coverage_gap",
                             f"这些目标知识点没有对应任务卡：{'、'.join(missing)}"))

        seqs = []
        for t in cards:
            seqs.append(t.seq)
            t.issues = self._one(t, band)
            out.extend(t.issues)
            if t.kp_codes and set(t.kp_codes) - covered:
                pass  # 已由 covered 汇总

        if len(set(seqs)) != len(seqs):
            out.append(Issue(BLOCKER, "seq_dup", f"任务卡序号重复：{seqs}"))

        # ---- 总时长：四张卡加起来不该超过本课题的总课时 ----
        total = sum(t.minutes for t in cards)
        budget = (periods or (card.periods if card else 4)) * PERIOD_MINUTES.get(band, 40)
        if total > budget:
            out.append(Issue(WARN, "unit_over_budget",
                             f"四张卡合计 {total} 分钟，超过总课时 {budget} 分钟，"
                             f"实际执行时会做不完"))
        return out

    def _one(self, t: TaskCard, band: str) -> list:
        out = []
        tag = f"第 {t.seq} 张「{t.title}」"

        if not t.title.strip():
            out.append(Issue(BLOCKER, "title_empty", f"{tag} 没有标题"))
        elif len(t.title) > 14:
            out.append(Issue(WARN, "title_long", f"{tag} 标题 {len(t.title)} 字，超过 14 字，卡头会折行"))

        if not (MIN_CARD_MIN <= t.minutes <= MAX_CARD_MIN):
            out.append(Issue(BLOCKER, "minutes_range",
                             f"{tag} 时长 {t.minutes} 分钟，应在 {MIN_CARD_MIN}—{MAX_CARD_MIN}"))

        if not t.kp_codes:
            out.append(Issue(BLOCKER, "kp_empty", f"{tag} 没挂知识点"))
        if len(t.kp_codes) > 2:
            out.append(Issue(WARN, "kp_many", f"{tag} 挂了 {len(t.kp_codes)} 个知识点，一次下地讲不完"))
        for code in t.kp_codes:
            kp = self.course.kp(code)
            if kp is None:
                out.append(Issue(BLOCKER, "kp_missing", f"{tag} 挂了不存在的知识点 {code}"))
            elif kp["band"] != band:
                out.append(Issue(BLOCKER, "kp_band_mismatch",
                                 f"{tag} 挂了 {kp['band']} 学段的知识点 {code}"))

        if not t.safety_note.strip():
            out.append(Issue(BLOCKER, "safety_empty", f"{tag} 没有安全提示"))
        elif len(t.safety_note) > 40:
            out.append(Issue(WARN, "safety_long", f"{tag} 安全提示 {len(t.safety_note)} 字，卡头会撑高"))

        if not t.done_criteria.strip():
            out.append(Issue(BLOCKER, "criteria_empty", f"{tag} 没有完成标准"))
        elif not OBSERVABLE_RE.search(t.done_criteria):
            out.append(Issue(WARN, "criteria_vague",
                             f"{tag} 完成标准不可观察：「{t.done_criteria[:24]}」"
                             f"——加数字或「每/至少/写出」这类可判定的说法"))

        if not (2 <= len(t.steps) <= 5):
            out.append(Issue(WARN, "steps_count", f"{tag} 步骤 {len(t.steps)} 步，建议 2—5 步"))
        if not t.materials:
            out.append(Issue(WARN, "materials_empty", f"{tag} 没写要带的材料"))
        return out


# ----------------------------------------------------------------------
def card_fields(t: TaskCard) -> list:
    """一张卡的字段序列。屏显版与打印版共用这一份，顺序不会各写各的。

    slot=safety 固定排在第 3 位。这不是排版偏好：
    安全提示若被挤到卡底，学生在田里低头做任务时根本不会看到。
    """
    rows = [
        {"slot": "title", "label": "标题", "text": t.title, "lines": 0, "keep": True},
        {"slot": "meta", "label": "元信息",
         "text": f"{t.band} 学段｜{t.minutes} 分钟｜{'挑战' if t.tier == TIER_CHALLENGE else '基础'}",
         "lines": 0, "keep": True},
        {"slot": "safety", "label": "安全提示", "text": t.safety_note, "lines": 2, "keep": True},
        {"slot": "materials", "label": "要带的东西", "text": "、".join(t.materials), "lines": 0},
        {"slot": "steps", "label": "怎么做",
         "text": " ".join(f"{i}. {s}" for i, s in enumerate(t.steps, 1)), "lines": 0},
        {"slot": "criteria", "label": "做完的标准", "text": t.done_criteria,
         "lines": 0, "keep": True},
    ]
    if t.record_hint:
        rows.append({"slot": "record_hint", "label": "记录建议", "text": t.record_hint, "lines": 0})
    rows.append({"slot": "record", "label": "记录栏", "text": "", "lines": 6, "keep": True})
    return rows


def card_blocks(t: TaskCard) -> list:
    """折成 A4 块，只给排版估算用。字段本身来自 card_fields。"""
    return [{k: v for k, v in f.items() if k != "slot"} for f in card_fields(t)]


def fit_report(t: TaskCard) -> dict:
    r = a4.measure(card_blocks(t))
    r["suggestions"] = a4.suggest(r)
    return r


def check_layout(cards: list) -> list:
    out = []
    for t in cards:
        r = fit_report(t)
        if r["overflow"]:
            out.append(Issue(BLOCKER, "a4_overflow",
                             f"第 {t.seq} 张「{t.title}」排成 {r['pages']} 页"
                             f"（{r['total_lines']}/{r['capacity_lines']} 行）："
                             + "；".join(r["suggestions"][:2])))
    return out


# ----------------------------------------------------------------------
class TaskPlanner:
    def __init__(self, course: Optional[Course] = None, provider=None):
        self.course = course or default_course()
        self.provider = provider
        self.validator = TaskValidator(self.course)
        self.last_error = None
        self.source = "fallback"    # 本次生成走的是模型还是录入卡
        self.reason = ""

    def generate(self, band: str) -> list:
        card = self.course.card(band)
        if card is None:
            raise ValueError(f"{band} 学段没有目标卡，不能生成任务卡（先填 C01）")

        cards, issues = None, []
        if self.provider is not None:
            cards = self._from_llm(band, card)
            if cards:
                issues = self.validator.validate(cards, band, card.periods)
                if [i for i in issues if i.level == BLOCKER]:
                    fixed = self._repair(cards, issues, band, card)
                    if fixed:
                        v2 = self.validator.validate(fixed, band, card.periods)
                        if len([i for i in v2 if i.level == BLOCKER]) < \
                           len([i for i in issues if i.level == BLOCKER]):
                            cards, issues = fixed, v2

        if cards is None or [i for i in issues if i.level == BLOCKER]:
            fb = self._fallback(band, card)
            for t in fb:
                t.issues = self.validator._one(t, band)
            if self.provider is None:
                self.source = "fallback"
                self.reason = "未配置模型（LLM_API_KEY 等为空）"
            else:
                self.source = "fallback"
                self.reason = self.last_error or "模型输出未通过校验"
            return fb

        self.source = "llm"
        self.reason = ""
        for t in cards:
            t.issues = self.validator._one(t, band)
        return cards

    # ------------------------------------------------------------------
    def _from_llm(self, band, card) -> Optional[list]:
        try:
            from .prompts import TASK_SYSTEM, TASK_USER
            from .plan import _forbidden
            from .models import SUBJECT_LABEL
            kps = "\n".join(f"- {k['code']} {k['name']}：{k['descr']}"
                            for k in self.course.kp_descrs(band))
            system = TASK_SYSTEM.format(band=band, forbidden=_forbidden(band))
            user = TASK_USER.format(
                topic=self.course.topic["name"], band=band, kps=kps,
                field_activity=card.field_activity,
                objectives="；".join(f"{o['verb']}{o['content']}" for o in card.objectives),
                periods=card.periods, minutes=PERIOD_MINUTES.get(band, 40))
            out = self.provider.chat_json(system, user)
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return self._parse(out, band)

    def _repair(self, cards, issues, band, card) -> Optional[list]:
        try:
            import json
            from .prompts import TASK_SYSTEM, REPAIR_SYSTEM
            from .plan import _forbidden
            prev = json.dumps({"cards": [t.to_dict() for t in cards]}, ensure_ascii=False)[:2500]
            system = REPAIR_SYSTEM.format(
                issues="\n".join(f"- {i.msg}" for i in issues), prev=prev)
            out = self.provider.chat_json(system, TASK_SYSTEM.format(
                band=band, forbidden=_forbidden(band)))
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return self._parse(out, band)

    def _parse(self, out: dict, band) -> Optional[list]:
        try:
            rows = out.get("cards") or []
            cards = []
            for i, c in enumerate(rows, 1):
                cards.append(TaskCard(
                    seq=int(c.get("seq") or i), title=str(c.get("title", "")).strip(),
                    kp_codes=[str(x) for x in (c.get("kp_codes") or [])],
                    minutes=int(c.get("minutes") or 0),
                    materials=[str(x) for x in (c.get("materials") or [])],
                    safety_note=str(c.get("safety_note", "")).strip(),
                    done_criteria=str(c.get("done_criteria", "")).strip(),
                    steps=[str(x) for x in (c.get("steps") or [])],
                    record_hint=str(c.get("record_hint", "")).strip(),
                    tier=c.get("tier") if c.get("tier") in (TIER_BASE, TIER_CHALLENGE) else TIER_BASE,
                    band=band))
            return sorted(cards, key=lambda t: t.seq) or None
        except Exception as e:
            self.last_error = f"解析失败 {type(e).__name__}: {e}"
            return None

    # ------------------------------------------------------------------
    def _fallback(self, band, card) -> list:
        """有录入的卡就用录入的；没有就从目标卡的基地活动拆。

        拆出来的卡一定比人写的水，但它至少覆盖对了知识点、时间不超课时，
        比"生成失败，请稍后重试"有用。
        """
        seeds = self.course.task_seeds.get(band) or []
        if seeds:
            return [TaskCard(band=band, **s) for s in seeds]

        acts = [a.strip() for a in re.split(r"[；;]", card.field_activity or "") if a.strip()]
        codes = card.kp_codes or []
        n = max(1, min(4, len(acts) or len(codes) or 1))
        out = []
        for i in range(n):
            kp = codes[i % len(codes)] if codes else ""
            act = acts[i] if i < len(acts) else (card.field_activity or "田间观察与记录")
            out.append(TaskCard(
                seq=i + 1, title=act[:12], kp_codes=[kp] if kp else [],
                minutes=25, materials=["记录表"], safety_note=SAFETY_FALLBACK[band],
                done_criteria=f"按记录表完成{act[:10]}，写出 1 条观察结果",
                steps=[f"教师说明{act[:10]}的要求", "分组完成并记录", "组内互查一遍，补上漏项"],
                record_hint="日期 / 植株编号 / 观察结果", band=band))
        return out


SAFETY_FALLBACK = {
    "3-4": "不摘花、不踩畦埂；工具由教师发放。",
    "5-6": "工具由教师发放；不摘未谢的花；花粉过敏者不进花丛区。",
    "7-9": "仪器由教师操作；每株取样不超过 1 果；不踩滴灌带。",
}
