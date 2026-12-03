# -*- coding: utf-8 -*-
"""C04 课堂融入建议。

验收口径是「每条建议可定位到具体课时环节」。这一条决定了这个功能有没有用：
"建议多安排户外活动"这种话教师读了不会照做，因为它没说是哪个环节、替掉什么。

所以 Advice 必须带 phase_id，校验时对不上环节就是 blocker，不是 warn。
另有一条交叉校验：field_timing 类建议必须挂在 place=field 的环节上。
挂错了，教师按建议准备出发，到了那一节才发现是教室课。
"""
from __future__ import annotations

from typing import Optional

from .cards import Course, default_course
from .models import (BLOCKER, FIELD, KIND_BRING, KIND_CROSS, KIND_FIELD,
                     KIND_LABEL, KIND_PITFALL, SUBJECT_LABEL, WARN, Advice,
                     Issue, LessonPlan)
from .plan import _bigrams

MAX_TEXT = 50

# 跨学科接口按"本课时目标的学科"选，不再按学段写死。
# 原来 5-6 一律给"接数学画折线"，结果整枝课（劳动目标）也被告知去画折线——
# 挂错学科比不给建议更糟：教师会以为这节课要带软尺。
CROSS_HINT = {
    "math": "接数学：把本组数据画成折线，比一比两条线的斜率谁大。",
    "labor": "接劳动：把做法与理由写进劳动记录，下次由学生示范这一步。",
    "chinese": "接语文：把这条解释链写成 200 字说明，先写因、后写果。",
    "science": "接科学：把现象写成「条件—变化」，别只写结果。",
    "biology": "接生物：把这条因果链补上一个可测的指标。",
    "cross": "接跨学科：把这次的数据与结论各写一句，标明证据来自哪一组。",
}

# 课时级覆盖。第 1 课时目标全是科学（主学科），按"目标里非主学科那门"取不到东西，
# 就会退到目标卡的辅学科数学，输出"把本组数据画成折线"——可这节课一朵花、一组数据都没有。
# 它真正能跨的是劳动：剥花、点粉、工具归位。
PERIOD_CROSS = {
    # 3-4 第 2 课时没有劳动动作，只有"画进格子、比大小、说位置"，
    # 按辅学科退到劳动会得到"把做法与理由写进劳动记录"——这节课没有做法
    ("3-4", 2): "接数学：把花和小果画进格子，比大小、说位置——谁在上、谁在下。",
    ("5-6", 1): "接劳动：剥花与点粉都按步骤做，用完把镊子和棉签归位、擦净台面。",
    # 第 2 课时也没有数据可画，它的落点是把因果讲成一句人话
    ("5-6", 2): "接语文：把「粉落到柱头→子房膨大」写成一句因果句，先说条件后说结果。",
}


class AdviceValidator:
    def validate(self, advices: list, plan: LessonPlan) -> list:
        out = []
        ids = {p.id for p in plan.phases}
        field_ids = {p.id for p in plan.phases if p.is_field}
        if not advices:
            return [Issue(BLOCKER, "no_advice", "没有生成任何课堂融入建议")]

        seen = set()
        for a in advices:
            if a.phase_id not in ids:
                out.append(Issue(BLOCKER, "phase_not_found",
                                 f"建议挂在不存在的环节 {a.phase_id}：「{a.text[:20]}」"))
            if a.kind not in KIND_LABEL:
                out.append(Issue(BLOCKER, "kind_invalid", f"未知建议类型 {a.kind}"))
            if a.kind == KIND_FIELD and a.phase_id not in field_ids:
                out.append(Issue(BLOCKER, "field_on_classroom",
                                 f"「何时下地」挂在了教室环节 {a.phase_id}，"
                                 f"教师会按它准备出发却上的是室内课"))
            if (a.phase_id, a.kind) in seen:
                out.append(Issue(WARN, "advice_dup", f"{a.phase_id} 的「{KIND_LABEL.get(a.kind)}」重复"))
            seen.add((a.phase_id, a.kind))
            if len(a.text) > MAX_TEXT:
                out.append(Issue(WARN, "text_long",
                                 f"{a.phase_id} 建议 {len(a.text)} 字，超过 {MAX_TEXT} 字"))
            if not a.text.strip():
                out.append(Issue(BLOCKER, "text_empty", f"{a.phase_id} 建议内容为空"))

        kinds = {a.kind for a in advices}
        for k, label in KIND_LABEL.items():
            if k not in kinds:
                out.append(Issue(WARN, f"missing_{k}", f"缺少「{label}」类建议"))

        # 每个基地环节都该有一条"何时下地"，否则教师不知道这一节要不要带队出门
        got = {a.phase_id for a in advices if a.kind == KIND_FIELD}
        for pid in sorted(field_ids - got):
            out.append(Issue(WARN, "field_no_advice", f"基地环节 {pid} 没有下地建议"))
        return out


class AdviceBuilder:
    def __init__(self, course: Optional[Course] = None, provider=None):
        self.course = course or default_course()
        self.provider = provider
        self.validator = AdviceValidator()
        self.last_error = None

    def generate(self, plan: LessonPlan, tasks: Optional[list] = None) -> list:
        card = self.course.card(plan.band)
        advices, issues = None, []
        if self.provider is not None:
            advices = self._from_llm(plan, card, tasks)
            if advices:
                issues = self.validator.validate(advices, plan)
                if [i for i in issues if i.level == BLOCKER]:
                    fixed = self._repair(advices, issues, plan, card, tasks)
                    if fixed:
                        v2 = self.validator.validate(fixed, plan)
                        if len([i for i in v2 if i.level == BLOCKER]) < \
                           len([i for i in issues if i.level == BLOCKER]):
                            advices, issues = fixed, v2

        if advices is None or [i for i in issues if i.level == BLOCKER]:
            fb = self._fallback(plan, card, tasks)
            fb_issues = self.validator.validate(fb, plan)
            if self.last_error:
                fb_issues.append(Issue(WARN, "degraded", f"已降级到规则生成：{self.last_error}"))
            self.issues = fb_issues
            return fb

        self.issues = issues
        return advices

    # ------------------------------------------------------------------
    def _from_llm(self, plan, card, tasks) -> Optional[list]:
        try:
            from .prompts import ADVICE_SYSTEM, ADVICE_USER
            phases = "\n".join(
                f"- {p.id}｜{p.name}｜{'基地' if p.is_field else '教室'}｜{p.minutes} 分钟｜{p.activity}"
                for p in plan.phases)
            user = ADVICE_USER.format(
                topic=plan.topic_name, band=plan.band, phases=phases,
                difficult_points="、".join(plan.difficult_points),
                main=SUBJECT_LABEL.get(card.main_subject, card.main_subject),
                aux="、".join(SUBJECT_LABEL.get(s, s) for s in card.aux_subjects) or "无",
                materials="、".join(plan.materials),
                tasks="；".join(f"{t.seq}.{t.title}" for t in (tasks or [])) or "未生成")
            out = self.provider.chat_json(ADVICE_SYSTEM, user)
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return self._parse(out)

    def _repair(self, advices, issues, plan, card, tasks) -> Optional[list]:
        try:
            import json
            from .prompts import ADVICE_SYSTEM, REPAIR_SYSTEM
            system = REPAIR_SYSTEM.format(
                issues="\n".join(f"- {i.msg}" for i in issues),
                prev=json.dumps([a.to_dict() for a in advices], ensure_ascii=False)[:2000])
            out = self.provider.chat_json(system, ADVICE_SYSTEM)
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return self._parse(out)

    def _parse(self, out: dict) -> Optional[list]:
        rows = out.get("advices") or []
        if not rows:
            return None
        return [Advice(phase_id=str(r.get("phase_id", "")), kind=str(r.get("kind", "")),
                       text=str(r.get("text", "")).strip()) for r in rows]

    # ------------------------------------------------------------------
    def _fallback(self, plan, card, tasks) -> list:
        fields = [p for p in plan.phases if p.is_field]
        out = []

        if fields:
            p = fields[0]
            out.append(Advice(
                p.id, KIND_FIELD,
                f"{p.name}：出发前清点人数、发记录表，走畦间通道不跨畦。",
                refs=["环节", "材料"]))
            # 第二块地（若有）不重复"出发"，只说转场
            for q in fields[1:]:
                out.append(Advice(q.id, KIND_FIELD,
                                  f"转到{q.name}前，先让学生把上一张记录收好再动。",
                                  refs=["环节"]))

        first = fields[0] if fields else plan.phases[0]
        out.append(Advice(first.id, KIND_BRING, self._bring_text(plan.materials),
                          refs=["材料"]))

        # 易错点挂在难点本身对应的环节，而不是固定挂在"归纳"上。
        # 第 1 课时的坑是"找不到中间那一根"，等到归纳环节才说，花已经剥完了；
        # 整枝课"把主茎的头当侧枝掐掉"同理，必须在动手那一环就提醒。
        target = self._pitfall_phase(plan)
        # 用 plan 的难点，不用 card 的：整枝课的坑是"主茎当侧枝"，
        # 印成"把花瓣掉落误认为花死了"，教师会带着错误的预设去上课
        dps = [x for x in (plan.difficult_points or []) if x.strip()]
        if dps:
            # 不再把环节名拼进正文：卡上已标 [P2/基地]，正文再写一遍环节名
            # 会把这条顶到 50 字以上（第 1 课时 53 字），多出来的字全在重复
            out.append(Advice(target.id, KIND_PITFALL,
                              f"{dps[0]}。当场指出来，让他重做一次。",
                              refs=["教学难点"]))
        else:
            out.append(Advice(target.id, KIND_PITFALL, "这一环节没有录入教学难点，教师需自行标注。",
                              refs=["教学难点"]))

        last = plan.phases[-1]
        forced = PERIOD_CROSS.get((plan.band, int(plan.period_no)))
        text = forced or CROSS_HINT.get(self._cross_subject(plan, card),
                                        CROSS_HINT["science"])
        out.append(Advice(last.id, KIND_CROSS, text, refs=["跨学科"]))
        return out

    @staticmethod
    def _bring_text(materials: list) -> str:
        """材料多时按字数截，整条必须落在 MAX_TEXT 以内。

        第 1 课时有 5 样材料（花、棉签、镊子、放大镜、记录纸），
        全列出来是 51 字，印在卡上正好超一格——超出的部分会被折到第二行，
        而教师只会记住前两样。
        """
        head, tail = "带齐：", "。手上别拿超过两样。"
        budget = MAX_TEXT - len(head) - len(tail)
        picked, used = [], 0
        for m in materials:
            add = len(m) + (1 if picked else 0)
            if picked and used + add > budget:
                break
            picked.append(m)
            used += add
        return head + "、".join(picked or materials[:1] or ["记录表"]) + tail

    @staticmethod
    def _pitfall_phase(plan):
        """难点与哪个环节的词重合最多，就挂哪个环节；对不上才退回归纳类。

        只比环节名会把"找中间那一根"这种动作类难点挂到"整理"上，
        所以活动描述与教师动作一起比。
        """
        dps = [x for x in (plan.difficult_points or []) if x.strip()]
        if dps:
            tgt = _bigrams(dps[0])
            best, best_hit = None, 0
            for p in plan.phases:
                hit = len(tgt & _bigrams(f"{p.name}{p.activity}{p.teacher}"))
                if hit > best_hit:
                    best, best_hit = p, hit
            if best is not None:
                return best
        for p in plan.phases:
            if any(k in p.name for k in ("归纳", "分析", "解释", "说一说", "小结")):
                return p
        return plan.phases[-1]

    def _cross_subject(self, plan, card) -> str:
        """取本课时目标里"非主学科"的那一门；本课时没有，就退到目标卡列的辅学科。

        跨学科接口要挂在真正需要跨的地方。目标只有科学时硬说"接数学"，
        教师会去借软尺，而这节课根本用不上；但反过来说，一律退回主学科，
        这条建议就名不副实了——标题写着"跨学科"，内容却是"接科学"。
        """
        main = card.main_subject if card else ""
        others = set()
        for o in plan.objectives:
            s = (self.course.kp(o.kp_code) or {}).get("subject")
            if s and s != main:
                others.add(s)
        if others:
            return sorted(others)[0]
        aux = list(card.aux_subjects) if card else []
        return aux[0] if aux else (main or "science")
