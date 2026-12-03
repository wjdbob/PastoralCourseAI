# -*- coding: utf-8 -*-
"""C02 教学设计生成。

链路与三级提示一致：模型生成 → 校验 → 修一次 → 仍不合格就降级。
降级不是空模板，而是用目标卡 + 学段环节骨架拼出的"能直接上课"的稿子。
这样没有模型 key 也能把产品跑完整，教师看到的是一个 70 分的起点，不是空白。

最容易出问题的一处，是目标被"顺手改写"：
模型很喜欢把「说明花经过传粉后子房发育成果实」写成「理解果实形成的过程」。
后者看着更顺，但评价就没了落点——"理解"没法观察。
所以校验里对 verb/content 做严格比对，改一个字都算 blocker。
"""
from __future__ import annotations

from typing import Optional

from .cards import Course, default_course
from .models import (BLOCKER, CLASSROOM, FIELD, PERIOD_MINUTES, WARN, Issue,
                     LessonPlan, Objective, Phase)

FIELD_MIN_MINUTES = 10        # 基地时间下限：少于 10 分钟，队伍还没走到地头
# 基地时间上限。田园课一半时间在地里是正常的，所以放到 60%——
# 这个阈值的作用不是"控制下地"，而是防止归纳环节被完全挤掉
FIELD_MAX_RATIO = 0.6

# 时间容差。模型常把环节分钟数算差 1—2 分钟，而校验要求精确相等，
# 于是整节课退回骨架——为 1 分钟废掉一份好稿，代价太大。差在容差内先摊平。
TIME_TOL = 2

# 要点要素里的"具体量词"。只收能被判定的：一朵、两株、三处。
# 不收"条/次/个/张"——"只改一条条件"里的"条"不是数量，收了必误报。
_CN_NUM = {"一": "1", "二": "2", "两": "2", "三": "3", "四": "4",
           "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}
_QTY_RE = None    # 延迟构造，见 _qty()

# 课时的标题、环节、重点难点、材料、安全、板书，连同"这一节最多排几条目标"，
# 全部住在 prep/topic.json 的 period_design 里。这一层只留算法与阈值：
# 时长摊平、通用四段式、目标推断、校验规则。
#
# 移出去是为了不出现半改状态：声明在 json、标题还在 py 时，对调两节课就会印出
# 「标题写整枝、目标却是对照实验」的教案，而且不报错。现在改课时顺序只改一处。
DEFAULT_OBJ_LIMIT = 2     # 一节课排两条目标是常态，个别课时在 json 里写 obj_limit 覆盖


def _bigrams(s: str) -> set:
    """相邻两字做特征，用来判"这段文字跟那条目标像不像"。

    虚词组成的二元组要先丢掉再比。"什么""怎样""可以"每句话都有，
    留着会让任意两段中文都"相关"：3-4 第 2 课时的环节名里有"剩什么"，
    就把劳动目标"绑蔓、浇水……并说出为什么要做"匹配上了——
    一节观察花和果的课被告知要带软绳，只因两边都有一个"什么"。
    """
    import re as _re
    s = _re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", s or "")
    if len(s) < 2:
        return set()
    out = set()
    for i in range(len(s) - 1):
        bg = s[i:i + 2]
        if all(ch in STOP_CHARS for ch in bg):
            continue
        out.add(bg)
    return out


STOP_CHARS = set(
    "的了是吗呢吧啊呀什么怎如何可以应该有还"
    "这那哪其之为把被从对向在上下里外到过着个些点"
    "和与及或就都也又很更最并等由"
)


def _tool_names(tools) -> list:
    """材料清单里能当"工具"判的条目。

    清单混着两种东西：「游标卡尺」是工具，「两个品种的果（教师准备）」
    「报告量规（每组 1 份）」是给教师的说明。说明条目当工具判就会误报——
    上一轮只剔了阿拉伯数字，7-9 p3 的「两个品种的果」带着汉字数字漏了网，
    模型明明写了「摆两个品种的番茄果实」却被判成没写。
    工具名该是"一件东西"：短、无数量、无人称。
    """
    out = []
    for w in tools or ():
        core = str(w or "").split("（")[0].replace(" ", "").strip()
        if not 2 <= len(core) <= 6:
            continue
        if any(ch.isdigit() for ch in core) or any(ch in _CN_NUM for ch in core):
            continue
        if any(k in core for k in ("每组", "每人", "教师", "各")):
            continue
        out.append(core)
    return out


def _dropped_elems(point: str, text: str, tools=()) -> list:
    """要点里有、扩写里没有的具体工具。

    只判"漏"不判"多"。判"多"（跑题、串课）试过两条路都不成：
    要点覆盖率对"换了说法但没跑题"的段落误报（0.17 那条其实是对的）；
    "出现了别的课时的词"用二元组算，'学生''一句'全都命中。

    数量也曾经判，2026-12-03 补测 11 节 48 环节后删掉了：
    8 条命中里 7 条是量词换说法（「两朵」→「一朵…和一朵」、「各 1 果」→
    「各摘 1 个果实」、「三处」→ 逐条写了三件事）。剩下 1 条确实是真错
    （7-9 p2 的「差异最大的两组」被写成「两个果实」），可它命中的理由却是
    "少了个 2"——判据对不上错误的性质，迟早误导人。
    数量漂移交给对照稿人工看（`python -m prep.cli diff`）。
    """
    p, t = (point or "").replace(" ", ""), (text or "").replace(" ", "")
    return sorted(w for w in _tool_names(tools) if w in p and w not in t)


def _forbidden(band: str) -> str:
    """学段越界词。沿用答疑侧的 band_term，避免两处维护。"""
    try:
        from answer.rules import default_rules
        from answer.core import band_at_least
        terms = [t["term"] for t in default_rules().all_terms()
                 if not band_at_least(band, t["min_band"])]
        return "、".join(terms) or "（无）"
    except Exception:
        return "（无）"


def _term_violations(text: str, band: str) -> list:
    try:
        from answer.rules import default_rules
        return default_rules().term_violations(text, band)
    except Exception:
        return []


class LessonValidator:
    """把"这堂课能不能直接上"拆成可判定的条目，不靠人读一遍。"""

    def __init__(self, course: Optional[Course] = None):
        self.course = course or default_course()

    def validate(self, plan: LessonPlan, card) -> list:
        out, b = [], plan.band

        # ---- 1. 目标：只能在卡里选，不得改写 ----
        if not plan.objectives:
            out.append(Issue(BLOCKER, "no_objective", "本课时没有安排任何目标"))
        card_map = {o["kp_code"]: o for o in (card.objectives if card else [])}
        for o in plan.objectives:
            src = card_map.get(o.kp_code)
            if src is None:
                out.append(Issue(BLOCKER, "objective_added",
                                 f"目标 {o.kp_code} 不在目标卡上，属于新增目标"))
                continue
            if o.verb != src["verb"] or o.content != src["content"]:
                out.append(Issue(BLOCKER, "objective_rewritten",
                                 f"目标 {o.kp_code} 被改写：「{o.text()}」原为「{src['verb']}{src['content']}」"))
            if not o.ref:
                out.append(Issue(BLOCKER, "objective_no_ref",
                                 f"目标 {o.kp_code} 无课标条目号"))

        # ---- 1b. 勾选一致性：勾了没排、排了没勾，都是错 ----
        if plan.objective_source == "teacher" and plan.selected_kp:
            got = {o.kp_code for o in plan.objectives}
            for o in plan.objectives:
                if o.kp_code not in plan.selected_kp:
                    out.append(Issue(BLOCKER, "objective_not_selected",
                                     f"目标 {o.kp_code} 不在本课时勾选范围内，"
                                     f"勾选的是：{'、'.join(plan.selected_kp)}"))
            for code in plan.selected_kp:
                if code not in got:
                    out.append(Issue(WARN, "objective_selected_missing",
                                     f"第 {plan.period_no} 课时勾选了 {code}，但教案里没有排进去"))

        if len(plan.objectives) > 3:
            out.append(Issue(WARN, "objectives_many",
                             f"本课时排了 {len(plan.objectives)} 条目标，通常 2—3 条更实"))

        # ---- 2. 时间：加起来必须等于课时，差 1—2 分钟先摊平不再作废 ----
        diff = plan.minutes - plan.total_minutes
        if diff and abs(diff) <= TIME_TOL:
            out.append(Issue(WARN, "time_near",
                             f"环节合计 {plan.total_minutes} 分钟，与课时差 {diff:+d} 分钟，已摊平"))
        elif diff:
            out.append(Issue(BLOCKER, "time_mismatch",
                             f"环节合计 {plan.total_minutes} 分钟，课时是 {plan.minutes} 分钟"))

        # ---- 3. 下地：必须有，且不能太短或太久 ----
        if not any(p.is_field for p in plan.phases):
            out.append(Issue(BLOCKER, "no_field", "没有任何环节安排在基地"))
        elif plan.field_minutes < FIELD_MIN_MINUTES:
            out.append(Issue(BLOCKER, "field_too_short",
                             f"基地时间只有 {plan.field_minutes} 分钟，"
                             f"少于 {FIELD_MIN_MINUTES} 分钟队伍还没走到地头"))
        elif plan.field_ratio > FIELD_MAX_RATIO:
            out.append(Issue(WARN, "field_too_long",
                             f"基地时间占 {plan.field_ratio:.0%}，教室归纳环节可能被挤掉"))

        # ---- 4. 环节完整性 ----
        ids, seen = [], set()
        for p in plan.phases:
            if p.id in seen:
                out.append(Issue(BLOCKER, "phase_dup", f"环节 id 重复：{p.id}"))
            seen.add(p.id)
            ids.append(p.id)
            if not p.activity.strip():
                out.append(Issue(BLOCKER, "phase_empty", f"{p.id}「{p.name}」没写学生做什么"))
            if p.place not in (FIELD, CLASSROOM, "lab"):
                out.append(Issue(WARN, "phase_place", f"{p.id} 场所取值异常：{p.place}"))
            if p.minutes <= 0:
                out.append(Issue(BLOCKER, "phase_minutes", f"{p.id} 分钟数无效"))

        # ---- 5. 板书与安全 ----
        if not plan.board_notes:
            out.append(Issue(WARN, "no_board", "没有板书要点，课堂小结会散"))
        elif len(plan.board_notes) > 3:
            out.append(Issue(WARN, "board_many", f"板书 {len(plan.board_notes)} 条，超过 3 条学生记不住"))
        if not plan.safety.strip():
            out.append(Issue(BLOCKER, "no_safety", "没有安全提示"))
        elif len(plan.safety) > 40:
            out.append(Issue(WARN, "safety_long", f"安全提示 {len(plan.safety)} 字，超过 40 字"))

        # ---- 6. 学段越界术语 ----
        joined = " ".join([p.activity for p in plan.phases] + plan.board_notes + [plan.safety])
        bad = _term_violations(joined, b)
        if bad:
            out.append(Issue(WARN, "term_over_band",
                             f"出现高于 {b} 学段的术语：{'、'.join(bad[:4])}"))
        return out


class LessonPlanner:
    def __init__(self, course: Optional[Course] = None, provider=None):
        self.course = course or default_course()
        self.provider = provider
        self.validator = LessonValidator(self.course)
        self.last_error = None

    # ------------------------------------------------------------------
    def generate(self, band: str, period_no: int = 1, minutes: Optional[int] = None,
                 kp_codes: Optional[list] = None) -> LessonPlan:
        """kp_codes 是教师本次勾选，为空则读课题已存的勾选，再没有才走启发式。

        流程与三级提示一致：模型生成 → 校验 → 修一次 → 仍不合格就降级。
        """
        card = self.course.card(band)
        if card is None:
            raise ValueError(f"{band} 学段没有目标卡，不能备课（先填 C01）")
        mins = minutes or PERIOD_MINUTES[band]

        # 目标来源优先级：本次勾选 > 课题已存勾选 > 课时声明 > 逐层推断。
        # 声明在 _fallback 里落地（它知道本课时环节是按哪几条目标设计的）
        selected, obj_src = self._resolve_objectives(band, card, period_no, kp_codes)
        sel_codes = [o.kp_code for o in selected] if selected else []

        plan, issues, snapped = None, [], 0
        if self.provider is not None:
            plan = self._from_llm(band, period_no, mins, card, selected)
            if plan:
                snapped = self._snap_minutes(plan)
                self._stamp(plan, obj_src, sel_codes)
                issues = self.validator.validate(plan, card)
                if [i for i in issues if i.level == BLOCKER]:
                    fixed = self._repair(plan, issues, band, period_no, mins, card, selected)
                    if fixed:
                        snapped = self._snap_minutes(fixed) or snapped
                        self._stamp(fixed, obj_src, sel_codes)
                        v2 = self.validator.validate(fixed, card)
                        if len([i for i in v2 if i.level == BLOCKER]) < \
                           len([i for i in issues if i.level == BLOCKER]):
                            plan, issues = fixed, v2

        if plan is None or [i for i in issues if i.level == BLOCKER]:
            fb = self._fallback(band, period_no, mins, card, selected)
            self._stamp(fb, obj_src, sel_codes)
            fb.issues = list(fb.issues) + self.validator.validate(fb, card)   # 保留骨架自身的提示
            if self.provider is None:
                reason = "未配置模型（LLM_API_KEY 等为空）"
            else:
                reason = self.last_error or "模型输出未通过校验"
            fb.issues.append(Issue(WARN, "degraded", f"已降级到目标卡骨架：{reason}"))
            fb.source = "fallback"
            return fb

        plan.issues = issues
        if snapped:
            plan.issues.append(Issue(WARN, "time_snapped",
                                     f"模型把环节时间算差了 {snapped:+d} 分钟，"
                                     f"已调到合计 {plan.total_minutes} 分钟"))
        plan.source = "llm" if not issues else "llm_ok"
        # 模型自己挑的目标既不是教师勾的，也不是课时声明的，来源要如实标
        if plan.objective_source == "inferred":
            plan.objective_source = "llm"
        return plan

    @staticmethod
    def _stamp(plan: LessonPlan, obj_src: Optional[str], sel_codes: list) -> None:
        """把目标来源写进教案。教师会拿这份稿子去上课，
        "目标是系统猜的"这件事必须写在纸上，不能只存在日志里。

        obj_src 为空表示"本课时没勾选"，此时保留 _fallback 自己判定的
        declared / inferred，不要覆盖成推断。
        """
        if obj_src:
            plan.objective_source = obj_src
        plan.selected_kp = list(sel_codes)

    def _resolve_objectives(self, band: str, card, period_no: int,
                            kp_codes: Optional[list]) -> tuple:
        """返回 (目标列表 或 None, 来源)。None 表示交给课时声明，再不行才推断。"""
        if not kp_codes and int(period_no) in self.course.stale_periods(band):
            # 这节的勾选在加载时被判为错位，槽里现在是回落的声明值。
            # 不能按 teacher 走：教案首页会印"教师勾选（…）"，
            # 而这几条其实是系统按模板填的，教师根本不知道发生过替换。
            return None, None
        codes = list(kp_codes) if kp_codes else list(
            (self.course.period_objectives(band).get(int(period_no)) or []))
        if not codes:
            return None, None
        by_code = {o.kp_code: o for o in self.course.objectives(band)}
        picked = [by_code[c] for c in codes if c in by_code]
        if len(picked) != len(codes):
            # 勾选里指向了目标卡上不存在的编码：宁可退回声明并告警，
            # 也不要带着半份勾选继续排课
            self.last_error = "勾选中有目标已不在目标卡上：" + "、".join(
                c for c in codes if c not in by_code)
            return None, None
        return picked, "teacher"

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # 课时设计一律从 topic.json 取。这一层不持有任何课时内容，
    # 否则「目标进了 json、标题还在 py」的半改状态迟早印出错版教案。
    # ------------------------------------------------------------------
    def _design(self, band: str, period_no: int) -> dict:
        return self.course.period_design(band, period_no)

    def _title(self, band: str, period_no: int) -> str:
        """课时标题。设计里没写就说破是占位，不要伪装成正常标题。"""
        return self.course.period_title(band, period_no) or f"第 {period_no} 课时（未命名）"

    def _obj_limit(self, band: str, period_no: int) -> int:
        """本课时最多排几条目标。默认 2，个别课时在 json 里写 obj_limit 覆盖。"""
        try:
            return int(self._design(band, period_no).get("obj_limit") or DEFAULT_OBJ_LIMIT)
        except (TypeError, ValueError):
            return DEFAULT_OBJ_LIMIT

    def _period_content(self, band: str, period_no: int, card) -> dict:
        """本课时的重点难点与四样内容：课时专用 > 学段默认 > 目标卡。

        课时没写不等于"这节课没有板书"，而是"这节沿用学段的常规"——
        学段默认值也在 json 里（period_design.<band>._defaults），不在代码里。
        """
        d = self._design(band, period_no)
        df = self.course.band_defaults(band)
        has_pts = bool(d.get("key_points") or d.get("difficult_points"))
        return {
            "key_points": list(d.get("key_points") or (card.key_points if card else [])),
            "difficult_points": list(d.get("difficult_points")
                                     or (card.difficult_points if card else [])),
            "points_scope": "period" if has_pts else "topic",
            "board": list(d.get("board") or df.get("board") or []),
            "materials": list(d.get("materials") or df.get("materials") or []),
            "safety": str(d.get("safety") or df.get("safety") or ""),
        }

    def _phases(self, band: str, period_no: int, mins: int) -> Optional[list]:
        """按 json 里的环节生成 Phase。返回 None 表示这一节还没有环节设计。"""
        tpl = self._design(band, period_no).get("phases") or []
        if not tpl:
            return None
        phases = [Phase(id=f"P{i}", name=str(p.get("name") or f"环节 {i}"),
                        place=p.get("place") if p.get("place") in (FIELD, CLASSROOM, "lab")
                        else CLASSROOM,
                        minutes=int(p.get("minutes") or 0),
                        activity=str(p.get("activity") or ""),
                        teacher=str(p.get("teacher") or ""),
                        student=str(p.get("student") or ""))
                  for i, p in enumerate(tpl, 1)]
        return self._fit_minutes(phases, mins)

    def _tool_words(self, band: str) -> list:
        """本课题出现过的工具名，用来判"要点里的工具被扩写漏掉"。

        词表从 topic.json 的 materials 收集，不在代码里另列一份——
        换个课题、加一样工具，不该改到这里来。
        """
        words = [str(x) for x in (self.course.band_defaults(band).get("materials") or [])]
        for no in range(1, len(self.course.period_titles(band)) + 1):
            for x in (self.course.period_design(band, no).get("materials") or []):
                words.append(str(x))
        return list(dict.fromkeys(words))

    def _obj_block(self, objs: list) -> str:
        """目标清单按字段分行给，不给拼好的整句。

        早先这里给的是「- 按顺序描述番茄从…（SCI-3-4-02）」，
        模型只能看到拼接后的句子，于是把句首动词同时塞进 verb 和 content，
        出来就是 verb="描述"、content="按顺序描述番茄从…"——
        校验判"目标被改写"，整节课降级。字段边界不说清，模型只能猜。
        """
        rows = []
        for o in objs:
            # 目标卡里是 JSON 原样的 dict，勾选里是 Objective 对象，两种都要能出块
            if isinstance(o, dict):
                code, verb, content = o.get("kp_code", ""), o.get("verb", ""), o.get("content", "")
            else:
                code, verb, content = o.kp_code, o.verb, o.content
            rows.append(f"- kp_code：{code}\n  verb：{verb}\n  content：{content}")
        return "\n".join(rows)

    def _lesson_user(self, band, period_no, mins, card, selected=None) -> str:
        """把目标卡与勾选拼成 user 消息。生成与修复共用，避免两处字段不同步。"""
        from .models import SUBJECT_LABEL
        from .prompts import LESSON_USER
        if selected:
            sel = ("本课时教师已勾选（只能排这些，不得增删）；"
                   "verb 与 content 是两个独立字段，分别原样抄回：\n"
                   + self._obj_block(selected))
        else:
            sel = ("教师尚未勾选本课时目标，你可以从上方目标卡里选 1—2 条最贴合的；"
                   "verb 与 content 分别原样抄回，不合并不重复：\n"
                   + self._obj_block(card.objectives))
        kps = "\n".join(f"- {k['code']} {k['name']}：{k['descr']}"
                        for k in self.course.kp_descrs(band))
        return LESSON_USER.format(
            topic=self.course.topic["name"], code=self.course.topic["code"],
            band=band, period_no=period_no, minutes=mins,
            main=SUBJECT_LABEL.get(card.main_subject, card.main_subject),
            aux="、".join(SUBJECT_LABEL.get(s, s) for s in card.aux_subjects) or "无",
            objectives=self._obj_block(card.objectives), selected=sel,
            key_points="、".join(card.key_points),
            difficult_points="、".join(card.difficult_points),
            field_activity=card.field_activity, kps=kps)

    def _from_llm(self, band, period_no, mins, card, selected=None) -> Optional[LessonPlan]:
        try:
            from .prompts import LESSON_SYSTEM
            system = LESSON_SYSTEM.format(band=band, minutes=mins, forbidden=_forbidden(band))
            user = self._lesson_user(band, period_no, mins, card, selected)
            out = self.provider.chat_json(system, user)
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return self._parse(out, band, period_no, mins)

    def generate_fill(self, band: str, period_no: int = 1, minutes: Optional[int] = None,
                      kp_codes: Optional[list] = None) -> LessonPlan:
        """骨架锁定：环节切分沿用 topic.json，模型只填 activity/teacher/student。

        为什么不让模型决定"课上分几步"：真实模型跑过一轮，自由生成时
        它会给出一模一样的四段式，但把「领一朵刚开的花，由外到内剥成三层」
        写成「观察花的结构，引导归纳」—— 结构没跑偏，动作全丢了。
        环节切分本来就是教研组定稿的东西，不该交给模型重新猜。

        模型返回的 name/place/minutes 一律丢弃，只取三段文字。
        这样即使模型擅自增删环节，骨架也不会被改坏。
        """
        card = self.course.card(band)
        if card is None:
            raise ValueError(f"{band} 学段没有目标卡，不能备课（先填 C01）")
        mins = minutes or PERIOD_MINUTES[band]

        skel = self._phases(band, period_no, mins)
        if not skel:
            plan = self.generate(band, period_no, mins, kp_codes)
            plan.issues.append(Issue(WARN, "fill_no_skeleton",
                                     f"第 {period_no} 课时没有环节设计，锁不住骨架，改用自由生成"))
            return plan

        selected, obj_src = self._resolve_objectives(band, card, period_no, kp_codes)
        if not selected:
            objs, _missing = self._declared(band, period_no, card)
            selected, obj_src = objs, ("declared" if objs else "inferred")

        got = None
        if self.provider is not None:
            try:
                from .prompts import FILL_SYSTEM, FILL_USER
                from .models import SUBJECT_LABEL
                system = FILL_SYSTEM.format(band=band, forbidden=_forbidden(band))
                user = FILL_USER.format(
                    topic=self.course.topic["name"], code=self.course.topic["code"],
                    band=band, period_no=period_no, minutes=mins,
                    objectives=self._obj_block(selected or card.objectives),
                    phases="\n".join(
                        f"- {p.id}｜{p.name}｜{p.place}｜{p.minutes} 分钟\n"
                        f"  要点：{p.activity or '（教研组未写要点，按环节名自行把握）'}"
                        for p in skel),
                    key_points="、".join(card.key_points),
                    difficult_points="、".join(card.difficult_points),
                    field_activity=card.field_activity,
                    kps="\n".join(f"- {k['code']} {k['name']}：{k['descr']}"
                                  for k in self.course.kp_descrs(band)))
                got = self.provider.chat_json(system, user)
            except Exception as e:
                self.last_error = f"{type(e).__name__}: {e}"
                got = None

        if got is None:
            fb = self._fallback(band, period_no, mins, card, selected)
            fb.issues.append(Issue(WARN, "degraded",
                                   f"已降级到目标卡骨架：{self.last_error or '模型未返回'}"
                                   if self.provider else "未配置模型"))
            return fb

        rows = [r for r in (got.get("phases") or []) if isinstance(r, dict)]
        phases = []
        for i, p in enumerate(skel):
            r = rows[i] if i < len(rows) else {}
            phases.append(Phase(id=p.id, name=p.name, place=p.place, minutes=p.minutes,
                                activity=str(r.get("activity") or "").strip(),
                                teacher=str(r.get("teacher") or "").strip(),
                                student=str(r.get("student") or "").strip()))

        pc = self._period_content(band, period_no, card)
        plan = LessonPlan(
            topic_code=self.course.topic["code"], topic_name=self.course.topic["name"],
            band=band, period_no=period_no, period_title=self._title(band, period_no),
            minutes=mins, objectives=list(selected),
            key_points=pc["key_points"], difficult_points=pc["difficult_points"],
            points_scope=pc["points_scope"], phases=phases,
            board_notes=pc["board"], materials=pc["materials"], safety=pc["safety"])
        plan.objective_source = obj_src
        plan.selected_kp = [o.kp_code for o in selected]

        if len(rows) != len(skel):
            plan.issues.append(Issue(WARN, "fill_count",
                                     f"模型回了 {len(rows)} 个环节，骨架是 {len(skel)} 个，多出的已丢弃"))
        thin = [p.id for p in phases if len(p.activity) < 30]
        if thin:
            plan.issues.append(Issue(WARN, "fill_thin",
                                     f"{'、'.join(thin)} 的活动描述不足 30 字，动作没写实"))
        # 要点里的"1 朵""2 组""糖度计"有没有被扩写漏掉。
        # 这一条对应本轮实测最实的损失：7-9 第 2 课时丢了"各 1 果"和测糖。
        dropped = []
        tools = self._tool_words(band)
        for sk, p in zip(skel, phases):
            miss = _dropped_elems(sk.activity, p.activity, tools)
            if miss:
                dropped.append(f"{p.id} 少了「{'、'.join(miss)}」")
        if dropped:
            plan.issues.append(Issue(WARN, "fill_dropped",
                                     "要点里的工具没写进活动：" + "；".join(dropped)))
        plan.issues.extend(self.validator.validate(plan, card))
        plan.source = "llm_fill" if not plan.issues else "llm_fill_ok"
        if any(i.level == BLOCKER for i in plan.issues):
            plan.issues.append(Issue(WARN, "fill_blocked",
                                     "骨架稿仍有 blocker，请人工核对后再用"))
        return plan

    def _repair(self, plan, issues, band, period_no, mins, card, selected=None) -> Optional[LessonPlan]:
        try:
            from .prompts import LESSON_SYSTEM, REPAIR_SYSTEM
            import json
            system = LESSON_SYSTEM.format(band=band, minutes=mins, forbidden=_forbidden(band))
            # 修复时也要带上勾选，否则模型会被要求"改目标"却看不到可改的范围
            user = self._lesson_user(band, period_no, mins, card, selected) + "\n\n" + \
                REPAIR_SYSTEM.format(
                    issues="\n".join(f"- {i.msg}" for i in issues),
                    prev=json.dumps(plan.to_dict(), ensure_ascii=False)[:2500])
            out = self.provider.chat_json(system, user)
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None
        return self._parse(out, band, period_no, mins)

    def _parse(self, out: dict, band, period_no, mins) -> Optional[LessonPlan]:
        try:
            phases = []
            for i, p in enumerate(out.get("phases") or [], 1):
                phases.append(Phase(
                    id=str(p.get("id") or f"P{i}"), name=str(p.get("name", "")).strip(),
                    place=p.get("place") if p.get("place") in (FIELD, CLASSROOM, "lab") else CLASSROOM,
                    minutes=int(p.get("minutes") or 0),
                    activity=str(p.get("activity", "")).strip(),
                    teacher=str(p.get("teacher", "")).strip(),
                    student=str(p.get("student", "")).strip()))
            objectives = []
            for o in (out.get("objectives") or []):
                code = str(o.get("kp_code", ""))
                # 课标条目号只从 kp 表带出。模型若自己写条目号，一定是编的
                kp = self.course.kp(code) or {}
                objectives.append(Objective(verb=o.get("verb", ""), content=o.get("content", ""),
                                            kp_code=code,
                                            ref=kp.get("curriculum_ref", "")))
            if not phases:
                return None
            # 模型只负责环节；重点难点仍从课时设计/目标卡取——
            # 让模型写"重点"会得到一句正确的空话，教师拿不到可对照的抓手
            card = self.course.card(band)
            pc = self._period_content(band, period_no, card)
            return LessonPlan(
                topic_code=self.course.topic["code"], topic_name=self.course.topic["name"],
                band=band, period_no=period_no,
                period_title=str(out.get("period_title") or self._title(band, period_no)),
                minutes=mins, objectives=objectives,
                key_points=pc["key_points"],
                difficult_points=pc["difficult_points"],
                points_scope=pc["points_scope"],
                phases=phases,
                board_notes=[str(x) for x in (out.get("board_notes") or [])],
                materials=[str(x) for x in (out.get("materials") or [])],
                safety=str(out.get("safety", "")).strip())
        except Exception as e:
            self.last_error = f"解析失败 {type(e).__name__}: {e}"
            return None

    # ------------------------------------------------------------------
    def _pick_objectives(self, band: str, card, text: str, limit: int = 2) -> list:
        """按"这节课要做什么"挑目标，而不是永远取前两条。

        第 2 课时观察子房，若把「测量并绘制折线图」也排进来，
        教师会以为这节课要带软尺——目标排错，任务卡和自测也会跟着错。
        """
        objs = [o for o in self.course.objectives(band) if o.kp_code in card.kp_codes]
        if not objs:
            return []
        target = _bigrams(text)
        scored = []
        for i, o in enumerate(objs):
            kp = self.course.kp(o.kp_code) or {}
            hit = len(target & _bigrams(kp.get("name", "") + kp.get("descr", "") + o.content))
            scored.append((hit, -i, o))
        scored.sort(reverse=True, key=lambda x: (x[0], x[1]))
        picked = [o for hit, _, o in scored if hit > 0][:limit]
        # 选哪些看分数，排哪一行看目标卡：卡片顺序就是教学顺序，
        # 按分数交织会得到「先画折线图再设计实验」这种倒装的目标表
        order = {o.kp_code: i for i, o in enumerate(objs)}
        return sorted(picked, key=lambda o: order.get(o.kp_code, 999))

    def _fit_minutes(self, phases: list, mins: int) -> list:
        """模板时长按学段固定，课时不同则按比例摊，保证合计正好等于课时。"""
        total = sum(p.minutes for p in phases)
        if total != mins and total > 0:
            scale = mins / total
            for p in phases:
                p.minutes = max(1, round(p.minutes * scale))
            phases[-1].minutes += mins - sum(p.minutes for p in phases)
        return phases

    def _snap_minutes(self, plan) -> int:
        """环节合计与课时差在容差内时摊平，差 1 分钟不该废掉整节课。

        返回改了多少分钟（0 表示没动），调用方要把它写进教案——
        静默改时间，教师不会知道基地从 20 分钟变成了 22。

        不按比例摊：40 分钟差 2 分钟时，比例摊会把 20 分钟的基地改成 19，
        5 分钟的导入还是 5 —— 该吸收的应该是时间最长、最有弹性的那一环。
        """
        diff = plan.minutes - plan.total_minutes
        if not diff or abs(diff) > TIME_TOL:
            return 0
        big = max(plan.phases, key=lambda p: p.minutes)
        if big.minutes + diff >= 1:
            big.minutes += diff
            return diff
        self._fit_minutes(plan.phases, plan.minutes)
        return diff

    def _generic_phases(self, band: str, obj, mins: int) -> list:
        """非观察课时的通用四段式：导入 → 基地活动 → 整理 → 归纳。

        内容取自目标卡原文，所以不会跑题；但它不知道这一节课的具体设计，
        调用方必须同时挂一条 warn，提醒教师替换环节。
        """
        kp = self.course.kp(obj.kp_code) if obj else None
        topic = (obj.content if obj else "本课时任务")[:24]
        name = (kp or {}).get("name", "本课时的知识点")
        head = max(1, round(mins * 0.125))
        tail = max(1, round(mins * 0.125))
        field = max(FIELD_MIN_MINUTES, mins - head - tail - max(1, round(mins * 0.25)))
        tidy = mins - head - tail - field
        return [
            Phase("P1", "导入·明确这节课要解决什么", CLASSROOM, head,
                  f"回看上次记录，说出本课时要做的一件事：{topic}",
                  "用一句话把任务写在黑板左上角", "复述本组今天的任务"),
            Phase("P2", "基地活动", FIELD, field,
                  f"按目标卡完成基地活动，重点围绕「{name}」做观察与记录",
                  "先示范一遍再放手；中途巡一遍看记录是否可读", "完成记录，至少一条可用数据"),
            Phase("P3", "整理与自检", CLASSROOM, tidy,
                  "把记录整理成表或图，标出对不上、看不明白的地方",
                  "挑一份记录投影，让学生找哪里说不清", "交一份组内互查过的记录"),
            Phase("P4", "归纳与布置", CLASSROOM, tail,
                  f"用「{name}」解释今天看到的现象，领下一次任务",
                  "板书一句关系式，不写定义", "说出一个还没想通的问题"),
        ]

    def _fallback(self, band, period_no, mins, card, selected=None) -> LessonPlan:
        """骨架稿：目标卡 + 课时设计 + 学段环节。不是"占位"，是能直接拿去上课的底稿。

        目标来源的处理顺序：
          1. 教师勾选了就照勾选；
          2. 没勾选，用该课时设计里声明的目标（`topic.json` 的 period_design.kp）——
             环节本来就是按这几条设计的，这是设计事实，不是猜；
          3. 设计里也没有（新增课时忘了写），才逐层推断：环节名 → 课时标题 → 课时序号，
             后两种都要在教案上标出来。
        硬套别课的环节，会得到"第 4 课时：找花谢处"这种明显错位的稿子。
        """
        title = self._title(band, period_no)
        limit = self._obj_limit(band, period_no)
        phases = self._phases(band, period_no, mins)
        rich = phases is not None
        guessed = False     # 是否用了"按序号兜底"的目标
        missing_decl = []

        # 勾选 > 设计声明 > 推断。声明里的目标若已从目标卡删掉，那条声明就是失效的，
        # 只取存活的那些，并把消失的编码记下来——不能静默少排一条
        if selected:
            objs, obj_src = list(selected), "teacher"
        else:
            objs, missing_decl = self._declared(band, period_no, card)
            obj_src = "declared" if objs else "inferred"

        if rich:
            if not objs:
                # 只用环节名称做相关度，不用 activity：导入环节常会提到上节课的图表，
                # 用它算相关度会把"折线图"误判成本节课的目标
                objs, guessed = self._infer_objectives(
                    band, card, period_no,
                    [" ".join(p.name for p in phases), title], limit)
        else:
            if not objs:
                # 通用稿没有环节可依据，只能用课时主题去对目标
                objs, guessed = self._infer_objectives(band, card, period_no, [title], 1)
            # 通用四段式只挂一条目标做文本锚点，多条时其余仍在 objectives 里
            phases = self._fit_minutes(
                self._generic_phases(band, objs[0] if objs else None, mins), mins)

        pc = self._period_content(band, period_no, card)
        plan = LessonPlan(
            topic_code=self.course.topic["code"], topic_name=self.course.topic["name"],
            band=band, period_no=period_no,
            period_title=title,
            minutes=mins, objectives=objs,
            key_points=pc["key_points"], difficult_points=pc["difficult_points"],
            points_scope=pc["points_scope"],
            phases=phases, board_notes=pc["board"], materials=pc["materials"],
            safety=pc["safety"])
        plan.objective_source = obj_src
        if missing_decl:
            plan.issues.append(Issue(WARN, "declared_kp_missing",
                                     f"第 {period_no} 课时声明的 {'、'.join(missing_decl)} "
                                     f"已不在目标卡上，本条未排入"))
        if not objs:
            plan.issues.append(Issue(BLOCKER, "no_objective",
                                     f"第 {period_no} 课时既没勾选目标，也推不出可用目标"))
        if guessed:
            # 按序号兜底取的目标基本靠不住，必须说破：教师看到"已推断"会以为系统算过，
            # 实际只是取了下一条
            plan.issues.append(Issue(WARN, "objective_guessed",
                                     f"第 {period_no} 课时未勾选目标，按课时序号兜底取了"
                                     f"「{objs[0].kp_code}」，与课时主题多半不符，请先勾选"))
        if not rich:
            plan.issues.append(Issue(WARN, "skeleton_generic",
                                     f"第 {period_no} 课时是通用四段式骨架，环节需教师按目标卡替换"))
        return plan

    def _declared(self, band: str, period_no: int, card) -> tuple:
        """本课时声明的目标 + 声明里已失效的编码。

        声明读的是 Course（topic.json 的 period_design.kp），不是本模块常量，
        教研组改课时不必再改代码。声明的编码若已从目标卡删掉，那条就不排，
        并把消失的编码返回给调用方挂 warn——不能静默少排一条。
        """
        codes = (self.course.declared_kp(band)).get(int(period_no)) or []
        if not codes:
            return [], []
        by_code = {o.kp_code: o for o in self.course.objectives(band)}
        on_card = set(card.kp_codes) if card else set(by_code)
        picked = [by_code[c] for c in codes if c in by_code and c in on_card]
        missing = [c for c in codes if c not in by_code or c not in on_card]
        return picked, missing

    def _infer_objectives(self, band: str, card, period_no: int,
                          probes: list, limit: int = 2) -> tuple:
        """按顺序试每一段文字，全对不上才按课时序号猜。返回 (目标, 是否猜的)。

        推断是最后一层，只在"课时声明缺失"时才会走到——
        新增课时忘了写声明，会看到 objective_guessed 而不是一份看着正常的教案。
        """
        for text in probes:
            got = self._pick_objectives(band, card, text, limit=limit)
            if got:
                return got, False
        objs_all = [o for o in self.course.objectives(band) if o.kp_code in card.kp_codes]
        obj = objs_all[(period_no - 1) % len(objs_all)] if objs_all else None
        return ([obj] if obj else []), obj is not None
