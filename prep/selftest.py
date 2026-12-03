# -*- coding: utf-8 -*-
"""备课模式自检。跑法：python -m prep.selftest

检查分两类：
- 正向：产物满足验收口径（时间等于课时、覆盖 100%、A4 不溢出）
- 反向：故意构造坏输入，确认校验能抓到
反向检查比正向重要。一个只会说"通过"的校验，等于没有校验。
"""
from __future__ import annotations

import re
import sys

from . import a4
from .advice import AdviceBuilder, AdviceValidator
from .cards import Course, default_course
from .models import (BAND_LABEL, BLOCKER, FIELD, CLASSROOM, KIND_BRING,
                     KIND_CROSS, KIND_FIELD, KIND_PITFALL, PERIOD_MINUTES,
                     Objective, Phase, TaskCard, WARN)
from .plan import LessonPlanner, LessonValidator
from .render import (render_card_html, render_card_md, render_cards_html,
                     render_plan_md)
from .selection import (build_board, parse_codes, publish_issues,
                        validate_selection)
from .store import PrepStore, blocked, publish_check
from .tasks import TaskPlanner, TaskValidator, card_fields, check_layout, fit_report

RESULTS = []


def chk(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))


# ----------------------------------------------------------------------
def t_cards():
    c = default_course()
    chk("C01 三个学段的目标卡齐备",
        all(c.card(b) for b in ("3-4", "5-6", "7-9")),
        [b for b in ("3-4", "5-6", "7-9") if not c.card(b)])

    chk("C01 三个学段体检无 blocker",
        not [i for i in c.audit() if i.level == BLOCKER],
        [i.msg for i in c.audit() if i.level == BLOCKER])

    chk("C01 三个学段学生端可见",
        all(c.student_visible(b) for b in ("3-4", "5-6", "7-9")))

    objs = c.objectives("5-6")
    chk("C01 目标自动带上课标条目号", all(o.ref for o in objs),
        [(o.kp_code, o.ref) for o in objs])

    # 反向：5-6 卡里挂 7-9 的知识点 —— 分层会被绕过
    bad = default_course()
    bad.cards["5-6"].objectives[0]["kp_code"] = "BIO-7-9-01"
    msgs = [i.code for i in bad.audit("5-6")]
    chk("C01 抓出跨学段挂知识点", "kp_band_mismatch" in msgs, msgs)
    chk("C01 有此错误时该学段学生端不可见", not bad.student_visible("5-6"))

    # 反向：学段未填
    miss = default_course()
    del miss.cards["3-4"]
    msgs = [i.code for i in miss.audit("3-4")]
    chk("C01 未填学段报 card_missing", "card_missing" in msgs, msgs)
    chk("C01 未填学段不可见，但其他学段不受影响",
        (not miss.student_visible("3-4")) and miss.student_visible("5-6"))

    # 反向：目标挂不存在的知识点
    ghost = default_course()
    ghost.cards["5-6"].objectives[0]["kp_code"] = "SCI-9-9-99"
    chk("C01 抓出不存在的知识点",
        "kp_missing" in [i.code for i in ghost.audit("5-6")])


def t_plan():
    c = default_course()
    for band, mins in (("3-4", 40), ("5-6", 40), ("7-9", 45)):
        plan = LessonPlanner(c).generate(band, 1)
        chk(f"C02 {band} 骨架课时合计等于 {mins} 分钟",
            plan.total_minutes == plan.minutes == mins, plan.total_minutes)
        chk(f"C02 {band} 有基地环节且不少于 10 分钟",
            plan.field_minutes >= 10, plan.field_minutes)
        chk(f"C02 {band} 目标全部来自目标卡",
            all(o.kp_code in c.card(band).kp_codes for o in plan.objectives),
            [o.kp_code for o in plan.objectives])
        chk(f"C02 {band} 目标带课标条目号",
            bool(plan.objectives) and all(o.ref for o in plan.objectives))
        chk(f"C02 {band} 骨架稿自身无 blocker",
            not plan.blockers, [i.msg for i in plan.blockers])

    v = LessonValidator(c)
    card = c.card("5-6")
    base = LessonPlanner(c).generate("5-6", 1)

    # 反向：模型顺手改写目标
    bad = LessonPlanner(c).generate("5-6", 1)
    bad.objectives = [Objective("理解", "果实形成的过程", "SCI-5-6-02", "3.2.2")]
    chk("C02 抓出被改写的行为动词",
        "objective_rewritten" in [i.code for i in v.validate(bad, card)])

    # 反向：新增目标卡上没有的目标（SCI-5-6-03 是 5-6 的知识点，但不在目标卡上）
    bad2 = LessonPlanner(c).generate("5-6", 1)
    bad2.objectives = [Objective("说明", "叶片在光照下制造养分", "SCI-5-6-03", "3.3.1")]
    chk("C02 抓出目标卡之外的新增目标",
        "objective_added" in [i.code for i in v.validate(bad2, card)])

    # 反向：时间加起来不等于课时
    bad3 = LessonPlanner(c).generate("5-6", 1)
    bad3.phases[0].minutes += 5
    chk("C02 抓出环节时间不守恒",
        "time_mismatch" in [i.code for i in v.validate(bad3, card)])

    # 反向：全程在教室
    bad4 = LessonPlanner(c).generate("5-6", 1)
    bad4.phases = [Phase("P1", "讲", CLASSROOM, 40, "讲", "", "")]
    chk("C02 抓出没有下地环节",
        "no_field" in [i.code for i in v.validate(bad4, card)])

    # 反向：下地 5 分钟
    bad5 = LessonPlanner(c).generate("5-6", 1)
    bad5.phases = [Phase("P1", "讲", CLASSROOM, 35, "讲", "", ""),
                   Phase("P2", "看", FIELD, 5, "看", "", "")]
    chk("C02 抓出下地时间过短",
        "field_too_short" in [i.code for i in v.validate(bad5, card)])

    # 反向：没写安全提示
    bad6 = LessonPlanner(c).generate("5-6", 1)
    bad6.safety = ""
    chk("C02 抓出缺安全提示",
        "no_safety" in [i.code for i in v.validate(bad6, card)])


def t_plan_llm():
    """模型链路：合格直通 / 不合格修复 / 修不好降级 / 编造环节被拦。"""
    from answer.provider import ReplayProvider

    good = {
        "period_title": "花谢之后",
        "objectives": [
            {"verb": "说明", "content": "花经过传粉后，子房发育成果实", "kp_code": "SCI-5-6-02"},
        ],
        "phases": [
            {"id": "P1", "name": "导入", "place": "classroom", "minutes": 5,
             "activity": "看折线图找拐点", "teacher": "投影两条线", "student": "指出拐点"},
            {"id": "P2", "name": "田间观察", "place": "field", "minutes": 20,
             "activity": "找花谢处与幼果", "teacher": "示范用放大镜", "student": "记录位置"},
            {"id": "P3", "name": "归纳", "place": "classroom", "minutes": 15,
             "activity": "连因果链", "teacher": "追问没传粉会怎样", "student": "写出因果链"},
        ],
        "board_notes": ["子房 → 果实"],
        "materials": ["放大镜", "记录表"],
        "safety": "不摘未谢的花，花粉过敏者不进花丛区。",
    }

    c = default_course()
    prov = ReplayProvider([good])
    plan = LessonPlanner(c, provider=prov).generate("5-6", 2)
    chk("C02 模型合格输出直接采用", plan.source == "llm" and not plan.blockers,
        f"{plan.source} {[i.msg for i in plan.blockers]}")

    wrong = dict(good)
    wrong["objectives"] = [{"verb": "理解", "content": "果实形成的过程", "kp_code": "SCI-5-6-02"}]
    prov = ReplayProvider([wrong, good])
    plan = LessonPlanner(c, provider=prov).generate("5-6", 2)
    chk("C02 目标被改写时触发修复并修好",
        plan.source == "llm" and len(prov.calls) == 2,
        f"{plan.source} calls={len(prov.calls)}")

    prov = ReplayProvider([wrong, wrong])
    plan = LessonPlanner(c, provider=prov).generate("5-6", 2)
    chk("C02 修复仍不合格则降级为骨架",
        plan.source == "fallback" and any(i.code == "degraded" for i in plan.issues),
        plan.source)

    ghost = dict(good)
    ghost["phases"] = good["phases"][:2]
    prov = ReplayProvider([ghost, ghost])
    plan = LessonPlanner(c, provider=prov).generate("5-6", 2)
    chk("C02 模型漏算时间（20≠40）被拦下并降级",
        plan.source == "fallback" and plan.total_minutes == 40,
        f"{plan.source} {plan.total_minutes}")


    # 差 2 分钟不再整节作废：摊到最长的那一环
    near = dict(good)
    near["phases"] = [
        {"id": "P1", "name": "导入", "place": "classroom", "minutes": 5,
         "activity": "看记录找问题", "teacher": "投影", "student": "圈出差异"},
        {"id": "P2", "name": "田间观察", "place": "field", "minutes": 20,
         "activity": "找花谢处与幼果", "teacher": "示范用放大镜", "student": "记录位置"},
        {"id": "P3", "name": "归纳", "place": "classroom", "minutes": 13,
         "activity": "连因果链", "teacher": "追问", "student": "写出链"},
    ]
    prov = ReplayProvider([near])
    plan = LessonPlanner(c, provider=prov).generate("5-6", 2)
    chk("C02 环节时间差 2 分钟内摊平，不整节降级",
        plan.source in ("llm", "llm_ok") and plan.total_minutes == 40
        and any(i.code == "time_snapped" for i in plan.issues),
        f"{plan.source} {plan.total_minutes} {[i.code for i in plan.issues]}")

    far = dict(near)
    far["phases"] = [dict(p) for p in near["phases"]]
    far["phases"][2]["minutes"] = 10          # 差 5 分钟，超出容差
    prov = ReplayProvider([far, far])
    plan = LessonPlanner(c, provider=prov).generate("5-6", 2)
    chk("C02 时间差超容差仍当 blocker 降级",
        plan.source == "fallback" and plan.total_minutes == 40,
        f"{plan.source} {plan.total_minutes}")


def t_fill():
    """骨架锁定模式：环节切分归设计，模型只填三段文字。

    最要紧的一条是"模型改不动骨架"。所以故意让它改名、改场所、改时长、
    多给一个环节，看最终教案是不是仍与 topic.json 一致。
    """
    from answer.provider import ReplayProvider

    c = default_course()
    d = c.period_design("5-6", 1)
    n = len(d["phases"])
    want = LessonPlanner(c)._phases("5-6", 1, PERIOD_MINUTES["5-6"])

    def body(i, long=False):
        act = "用镊子夹住花瓣基部轻轻向外拉，剥成三层摆好，数一数每层有几片并填进记录单"
        if not long:
            act = "观察"
        return {"id": f"P{i}", "name": "模型自己起的名字", "place": "classroom",
                "minutes": 1, "activity": act + str(i),
                "teacher": "引导学生观察并组织小组交流讨论", "student": "说出自己的发现"}

    rows = [body(i, long=True) for i in range(1, n + 1)]
    rows.append({"id": "P9", "name": "多余的环节", "place": "field", "minutes": 99,
                 "activity": "这是模型多加的一环", "teacher": "无", "student": "无"})
    prov = ReplayProvider([{"phases": rows}])
    plan = LessonPlanner(c, provider=prov).generate_fill("5-6", 1)

    chk("C02f 骨架锁定：环节名沿用设计，不采信模型命名",
        [p.name for p in plan.phases] == [p.name for p in want],
        [p.name for p in plan.phases])
    chk("C02f 骨架锁定：场所与分钟数沿用设计",
        [(p.place, p.minutes) for p in plan.phases] == [(p.place, p.minutes) for p in want],
        [(p.place, p.minutes) for p in plan.phases])
    chk("C02f 模型多给的环节被丢弃并告警",
        len(plan.phases) == n and any(i.code == "fill_count" for i in plan.issues),
        f"{len(plan.phases)} {[i.code for i in plan.issues]}")
    chk("C02f 时间仍正好等于课时", plan.total_minutes == plan.minutes,
        f"{plan.total_minutes}/{plan.minutes}")
    chk("C02f 目标沿用课时声明，模型无权改写",
        [o.kp_code for o in plan.objectives] == list(d.get("kp") or []),
        [o.kp_code for o in plan.objectives])

    # 内容写不实要被抓出来，不能只靠人读
    prov = ReplayProvider([{"phases": [body(i) for i in range(1, n + 1)]}])
    plan = LessonPlanner(c, provider=prov).generate_fill("5-6", 1)
    chk("C02f 活动描述过薄时告警", any(i.code == "fill_thin" for i in plan.issues),
        [i.code for i in plan.issues])

    # 要点写着"用棉签蘸粉"，扩写成了"用手指抹"：工具被换掉，活动就走了样。
    # 数量不判——2026-12-03 补测 11 节，8 条数量告警 7 条是量词换说法。
    drift = [body(i, long=True) for i in range(1, n + 1)]
    drift[1]["activity"] = ("学生每人领一朵番茄花，从外到内剥成三层摆在白纸上，"
                            "找出最中间那一根，用手指蘸一点小棍顶端的粉抹到柱头上，"
                            "数一数每层有几片并填进记录单")
    prov = ReplayProvider([{"phases": drift}])
    plan = LessonPlanner(c, provider=prov).generate_fill("5-6", 1)
    chk("C02f 要点里的工具被换掉时告警",
        any(i.code == "fill_dropped" and "棉签" in i.msg for i in plan.issues),
        [i.msg for i in plan.issues if i.code == "fill_dropped"])

    # 量词换说法不算缺：「两朵」写成「一朵…和一朵」、「各 1 果」写成「各 1 个果实」
    same = [body(i, long=True) for i in range(1, n + 1)]
    same[0]["activity"] = ("学生两人一组，领取一朵刚开的花和一朵将谢的花，"
                           "用放大镜从外到内数一数、指一指各有哪些不一样的东西，"
                           "把数量记在便签上")
    prov = ReplayProvider([{"phases": same}])
    plan = LessonPlanner(c, provider=prov).generate_fill("5-6", 1)
    chk("C02f 同一件事换量词说，不报缺失",
        not any("P1 少了" in i.msg for i in plan.issues if i.code == "fill_dropped"),
        [i.msg for i in plan.issues if i.code == "fill_dropped"])

    # 材料清单里"两个品种的果（教师准备）"是说明不是工具，不能当工具判
    from .plan import _tool_names
    names = _tool_names(["两个品种的果（教师准备）", "报告量规（每组 1 份）",
                         "棉签（一人一根）", "游标卡尺", "前三节课的数据与记录表"])
    chk("C02f 材料清单里的说明条目不当工具名",
        names == ["报告量规", "棉签", "游标卡尺"], names)

    # 模型没交稿：退回人写骨架，不能留空
    prov = ReplayProvider([])
    plan = LessonPlanner(c, provider=prov).generate_fill("5-6", 1)
    chk("C02f 模型没返回时降级为人写骨架",
        plan.source == "fallback" and any(i.code == "degraded" for i in plan.issues),
        plan.source)
    chk("C02f 降级后仍是能上课的稿子（环节齐、时间对）",
        len(plan.phases) == n and plan.total_minutes == plan.minutes,
        f"{len(plan.phases)} {plan.total_minutes}")

    # 没有环节设计的课时，锁不住骨架，要明说而不是假装锁了
    c2 = default_course()
    c2._design["3-4"][1]["phases"] = []
    prov = ReplayProvider([{"period_title": "临时", "objectives": [], "phases": [
        {"id": "P1", "name": "导入", "place": "classroom", "minutes": 5,
         "activity": "看记录", "teacher": "投影", "student": "回答"}]}])
    plan = LessonPlanner(c2, provider=prov).generate_fill("3-4", 1)
    chk("C02f 无环节设计时退回自由生成并说破",
        any(i.code == "fill_no_skeleton" for i in plan.issues),
        [i.code for i in plan.issues])


def t_period_templates():
    """课时级模板：第 3 课时（劳动）与第 4 课时（对照实验）。

    这两节课以前走通用四段式，环节与课时主题错位。加了手写模板后，
    要盯的是：时间仍守恒、基地时间仍达标、重点难点换成本课时专用、
    以及安全提示跟着换了（整枝课的提示不能还是"镊子"）。
    """
    c = default_course()

    # 标题与环节必须成对，且标题覆盖每个课时——两者现在都在 topic.json 里，
    # 一并盯着。漏一处不会报错：有环节没标题，教案首页落成"第 N 课时（未命名）"；
    # 有标题没环节，则悄悄退回通用四段式，教师看到"目标对、环节泛"却说不出原因。
    for band in ("3-4", "5-6", "7-9"):
        n = c.card(band).periods
        design = {no: c.period_design(band, no) for no in range(1, n + 1)}
        chk(f"C02b {band} 每个课时都有标题",
            all(d.get("title") for d in design.values()),
            {no: d.get("title") for no, d in design.items() if not d.get("title")})
        titles = {no for no, d in design.items() if d.get("title")}
        tpls = {no for no, d in design.items() if d.get("phases")}
        chk(f"C02b {band} 有环节的课时都有标题", tpls <= titles,
            f"环节 {sorted(tpls)}｜标题 {sorted(titles)}")
        # 环节缺省是显式状态（走通用四段式并挂 warn），但设计里写了就必须成形：
        # 少于 3 段基本是漏写，多于 6 段一节课上不完
        bad = {no: len(d["phases"]) for no, d in design.items()
               if d.get("phases") and not 3 <= len(d["phases"]) <= 6}
        chk(f"C02b {band} 环节段数在 3—6 之间", not bad, bad)
        broken = {no for no, d in design.items() for p in (d.get("phases") or [])
                  if not p.get("name") or not p.get("activity") or int(p.get("minutes") or 0) <= 0}
        chk(f"C02b {band} 环节都有名称、学生做什么、正时长", not broken, broken)

    p1 = LessonPlanner(c).generate("5-6", 1)
    chk("C02b 第 1 课时（花的结构）改为手写四段式，不再走通用骨架",
        "skeleton_generic" not in [i.code for i in p1.issues], [i.code for i in p1.issues])
    chk("C02b 第 1 课时仍是四段，时间守恒且基地达标",
        len(p1.phases) == 4 and p1.total_minutes == 40 and p1.field_minutes >= 10,
        f"{len(p1.phases)} 段 / {p1.total_minutes} 分 / 基地 {p1.field_minutes} 分")
    chk("C02b 第 1 课时板书落在传粉，不是第 2 课时的子房变果",
        any("传粉" in x for x in p1.board_notes)
        and not any("果实" in x for x in p1.board_notes), p1.board_notes)
    chk("C02b 第 1 课时安全提示用棉签而不是软绳",
        "棉签" in p1.safety and "软绳" not in p1.safety, p1.safety)
    chk("C02b 第 1 课时重点难点换成本课时专用",
        p1.points_scope == "period" and any("雄蕊" in x for x in p1.difficult_points),
        p1.difficult_points)

    # 第 2 课时（子房）以前落回课题级配置，教案上印着"整枝绑蔓""折线图读绘"
    # 和整枝课才用的软绳、竹签——内容对不上，教师会按错的准备材料
    p2 = LessonPlanner(c).generate("5-6", 2)
    chk("C02b 第 2 课时重点难点换成本课时专用，不再印整枝与折线图",
        p2.points_scope == "period"
        and not any("整枝" in x or "折线" in x for x in p2.key_points + p2.difficult_points),
        p2.key_points)
    chk("C02b 第 2 课时材料不带整枝课的软绳与竹签",
        not any("软绳" in x or "竹签" in x for x in p2.materials), p2.materials)
    chk("C02b 第 2 课时板书落在子房膨大，不重复第 1 课时的传粉结构",
        any("子房" in x for x in p2.board_notes), p2.board_notes)

    # 未勾选时靠环节名推目标。第 1 课时若推成折线图或整枝，
    # 任务卡、自测、建议会一路错下去
    g1 = default_course()
    g1.apply_selection("5-6", 1, [])
    p1i = LessonPlanner(g1).generate("5-6", 1)
    chk("C02b 第 1 课时未勾选也按环节名推出 SCI-5-6-01",
        [o.kp_code for o in p1i.objectives] == ["SCI-5-6-01"],
        [o.kp_code for o in p1i.objectives])

    # 3-4 第 2 课时：只讲"花没了、同一个位置鼓起小果"，不讲花里面的结构。
    # 这一节原来是五段（田间观察 + 比一比分开），改成与其余课时同构的四段
    b2 = LessonPlanner(c).generate("3-4", 2)
    chk("C02b 3-4 第 2 课时是四段式，时间守恒且基地达标",
        len(b2.phases) == 4 and b2.total_minutes == 40 and b2.field_minutes >= 10,
        f"{len(b2.phases)} 段 / {b2.total_minutes} 分 / 基地 {b2.field_minutes} 分")
    chk("C02b 3-4 第 2 课时重点难点是本课时的，不是课题级那五条",
        b2.points_scope == "period" and any("花死了" in x for x in b2.difficult_points),
        b2.difficult_points)
    chk("C02b 3-4 第 2 课时不带软尺软绳（那是第 3 课时绑蔓用的）",
        not any("软绳" in m or "软尺" in m for m in b2.materials), b2.materials)
    _joined = " ".join(p.activity for p in b2.phases) + " ".join(b2.board_notes)
    chk("C02b 3-4 第 2 课时不越界讲子房与传粉",
        "子房" not in _joined and "传粉" not in _joined, _joined)

    # 清空勾选后的推断：环节名里"剩什么"曾把劳动目标匹配进来（虚词二元组），
    # 结果一节看花看果的课被告知带软绳
    g2 = default_course()
    g2.apply_selection("3-4", 2, [])
    # 清空勾选后按课时声明兜住：不再靠词面匹配，也就不会再被"剩什么"带偏
    g2 = default_course()
    g2.apply_selection("3-4", 2, [])
    b2i = LessonPlanner(g2).generate("3-4", 2)
    chk("C02b 3-4 第 2 课时未勾选按声明兜住 SCI-3-4-02，不推成绑蔓",
        [o.kp_code for o in b2i.objectives] == ["SCI-3-4-02"]
        and b2i.objective_source == "declared",
        f"{b2i.objective_source} {[o.kp_code for o in b2i.objectives]}")
    chk("C02b 3-4 第 2 课时走声明时不再报「按序号猜」",
        "objective_guessed" not in [i.code for i in b2i.issues],
        [i.code for i in b2i.issues])

    p3 = LessonPlanner(c).generate("5-6", 3)
    chk("C02b 整枝课有手写环节，不再走通用骨架",
        "skeleton_generic" not in [i.code for i in p3.issues],
        [i.code for i in p3.issues])
    chk("C02b 整枝课时间守恒且基地时间达标",
        p3.total_minutes == 40 and p3.field_minutes >= 10, p3.total_minutes)
    chk("C02b 整枝课目标落在劳动条目",
        [o.kp_code for o in p3.objectives] == ["LAB-5-6-01"],
        [o.kp_code for o in p3.objectives])
    chk("C02b 整枝课安全提示换成手工操作相关",
        "剪刀" in p3.safety and "镊子" not in p3.safety, p3.safety)
    chk("C02b 整枝课重点难点换成本课时专用",
        p3.points_scope == "period" and any("主茎" in x for x in p3.difficult_points),
        p3.difficult_points)
    chk("C02b 整枝课板书含 8 字绑这一条关键动作",
        any("8 字" in x for x in p3.board_notes), p3.board_notes)
    chk("C02b 教案标题随 points_scope 改成「本课时」",
        "重点与难点（本课时）" in render_plan_md(p3))

    p4 = LessonPlanner(c).generate("5-6", 4)
    chk("C02b 对照实验课有手写环节", "skeleton_generic" not in [i.code for i in p4.issues],
        [i.code for i in p4.issues])
    chk("C02b 对照实验课承接两条目标（设计 + 折线图）",
        [o.kp_code for o in p4.objectives] == ["SCI-5-6-04", "MAT-5-6-01"],
        [o.kp_code for o in p4.objectives])
    chk("C02b 对照实验课有画两组曲线的环节",
        any("曲线" in p.name for p in p4.phases), [p.name for p in p4.phases])
    chk("C02b 对照实验课时间守恒且基地时间达标",
        p4.total_minutes == 40 and p4.field_minutes >= 10, p4.total_minutes)
    chk("C02b 对照实验课难点指向「多改了一条」而不是花瓣",
        any("多改" in x for x in p4.difficult_points), p4.difficult_points)

    # 未勾选时，手写环节仍要能把目标推对（按环节名，不读标题）
    g = default_course()
    g.apply_selection("5-6", 3, [])
    pi = LessonPlanner(g).generate("5-6", 3)
    chk("C02b 整枝课未勾选时按课时声明兜住劳动目标",
        [o.kp_code for o in pi.objectives] == ["LAB-5-6-01"]
        and pi.objective_source == "declared",
        f"{pi.objective_source} {[o.kp_code for o in pi.objectives]}")

    # 原有三节观察课不能被改坏
    for band, period in (("3-4", 2), ("5-6", 2), ("7-9", 2)):
        p = LessonPlanner(c).generate(band, period)
        chk(f"C02b {band} 第 {period} 课时观察课模板仍在",
            "skeleton_generic" not in [i.code for i in p.issues] and p.total_minutes > 0)

    # 补完剩余五节后，三个学段 11 个课时应当全部有手写环节。
    # 这条是总闸：只补了一半时它会直接说出还剩哪几节是通用稿。
    left = []
    for band, n in (("3-4", 3), ("5-6", 4), ("7-9", 4)):
        for period in range(1, n + 1):
            p = LessonPlanner(c).generate(band, period)
            if "skeleton_generic" in [i.code for i in p.issues]:
                left.append(f"{band} p{period}")
    chk("C02b 三个学段所有课时都有手写环节，不再有通用四段式", not left, left)

    # ---- 3-4 第 1 课时：认六个部分 ----
    b1 = LessonPlanner(c).generate("3-4", 1)
    chk("C02b 3-4 第 1 课时四段、时间守恒且基地达标",
        len(b1.phases) == 4 and b1.total_minutes == 40 and b1.field_minutes >= 10,
        f"{len(b1.phases)} 段 / {b1.total_minutes} 分 / 基地 {b1.field_minutes} 分")
    chk("C02b 3-4 第 1 课时板书落在六样，不漏种子",
        any("种子" in x for x in b1.board_notes) and any("根" in x for x in b1.board_notes),
        b1.board_notes)
    chk("C02b 3-4 第 1 课时不带第 3 课时才用的软绳",
        not any("软绳" in m for m in b1.materials), b1.materials)
    _b1 = " ".join(p.activity for p in b1.phases) + " ".join(b1.board_notes)
    chk("C02b 3-4 第 1 课时不越界讲子房与传粉",
        "子房" not in _b1 and "传粉" not in _b1, _b1)

    # ---- 3-4 第 3 课时：绑蔓与浇水 ----
    b3 = LessonPlanner(c).generate("3-4", 3)
    chk("C02b 3-4 第 3 课时四段、时间守恒且基地达标",
        len(b3.phases) == 4 and b3.total_minutes == 40 and b3.field_minutes >= 10,
        f"{len(b3.phases)} 段 / {b3.total_minutes} 分 / 基地 {b3.field_minutes} 分")
    chk("C02b 3-4 第 3 课时安全提示把剪刀收到教师手上",
        "剪刀" in b3.safety and "教师" in b3.safety, b3.safety)
    chk("C02b 3-4 第 3 课时难点指向绑太紧，不是花瓣掉落",
        b3.points_scope == "period" and any("紧" in x or "勒" in x for x in b3.difficult_points),
        b3.difficult_points)
    chk("C02b 3-4 第 3 课时板书含「留一指」这一关键动作",
        any("一指" in x for x in b3.board_notes), b3.board_notes)

    # ---- 7-9 第 1 课时：源与库 ----
    s1 = LessonPlanner(c).generate("7-9", 1)
    chk("C02b 7-9 第 1 课时四段、时间守恒（45 分钟）且基地达标",
        len(s1.phases) == 4 and s1.total_minutes == 45 and s1.field_minutes >= 10,
        f"{len(s1.phases)} 段 / {s1.total_minutes} 分 / 基地 {s1.field_minutes} 分")
    chk("C02b 7-9 第 1 课时板书建立源—库关系，并把两个方向分开",
        any("源" in x and "库" in x for x in s1.board_notes)
        and any("导管" in x for x in s1.board_notes), s1.board_notes)
    chk("C02b 7-9 第 1 课时难点指向「有机物来自土壤」这类错误归因",
        any("土壤" in x for x in s1.difficult_points), s1.difficult_points)

    # ---- 7-9 第 3 课时：品种差异 ----
    s3 = LessonPlanner(c).generate("7-9", 3)
    chk("C02b 7-9 第 3 课时四段、时间守恒（45 分钟）且基地达标",
        len(s3.phases) == 4 and s3.total_minutes == 45 and s3.field_minutes >= 10,
        f"{len(s3.phases)} 段 / {s3.total_minutes} 分 / 基地 {s3.field_minutes} 分")
    chk("C02b 7-9 第 3 课时板书区分「品种间」与「品种内／位置」",
        any("品种间" in x for x in s3.board_notes)
        and any("环境" in x for x in s3.board_notes), s3.board_notes)
    chk("C02b 7-9 第 3 课时材料含卡尺，且标明仪器由教师操作",
        any("卡尺" in m for m in s3.materials) and "教师" in s3.safety, (s3.materials, s3.safety))

    # ---- 7-9 第 4 课时：观察报告（写作课也得下地） ----
    s4 = LessonPlanner(c).generate("7-9", 4)
    chk("C02b 7-9 第 4 课时是写作课，但仍安排了基地核对环节",
        len(s4.phases) == 5 and s4.field_minutes >= 10
        and any(p.is_field for p in s4.phases),
        f"{len(s4.phases)} 段 / 基地 {s4.field_minutes} 分")
    chk("C02b 7-9 第 4 课时时间守恒（45 分钟）",
        s4.total_minutes == 45, s4.total_minutes)
    chk("C02b 7-9 第 4 课时板书是「现象—证据—原因」三段，不是写作技巧清单",
        any("现象" in x and "证据" in x and "原因" in x for x in s4.board_notes),
        s4.board_notes)
    chk("C02b 7-9 第 4 课时难点指向流水账与结论超出数据",
        any("流水账" in x for x in s4.difficult_points), s4.difficult_points)


def t_tasks():
    c = default_course()
    cards = TaskPlanner(c).generate("5-6")
    chk("C03 生成 4 张任务卡", len(cards) == 4, len(cards))

    covered = {k for t in cards for k in t.kp_codes}
    want = set(c.card("5-6").kp_codes)
    chk("C03 覆盖目标卡全部知识点", not (want - covered), sorted(want - covered))

    vague = [i.msg for t in cards for i in t.issues if i.code == "criteria_vague"]
    chk("C03 完成标准全部可观察", not vague, vague)

    over = [t.title for t in cards if fit_report(t)["overflow"]]
    chk("C03 四张卡均 A4 单页可容", not over, over)

    # 反向：抽掉一张 -> 覆盖缺口
    v = TaskValidator(c)
    issues = v.validate(cards[:3], "5-6", 4)
    chk("C03 抽掉一张卡即报覆盖缺口",
        "coverage_gap" in [i.code for i in issues],
        [i.msg for i in issues if i.code == "coverage_gap"])

    # 反向：完成标准写成"了解"
    bad = TaskCard(seq=1, title="整枝", kp_codes=["LAB-5-6-01"], minutes=25,
                   materials=["软绳"], safety_note="绳结不勒茎",
                   done_criteria="了解整枝的重要性", steps=["看", "做"],
                   tier="base", band="5-6")
    msgs = [i.code for i in TaskValidator(c)._one(bad, "5-6")]
    chk("C03 抓出不可观察的完成标准", "criteria_vague" in msgs, msgs)

    # 反向：挂 7-9 的知识点
    bad2 = TaskCard(seq=1, title="整枝", kp_codes=["BIO-7-9-01"], minutes=25,
                    materials=["软绳"], safety_note="绳结不勒茎",
                    done_criteria="每株绑 1 处", steps=["看", "做"], tier="base", band="5-6")
    msgs = [i.code for i in TaskValidator(c)._one(bad2, "5-6")]
    chk("C03 抓出跨学段挂知识点", "kp_band_mismatch" in msgs, msgs)

    # 反向：整张卡超长 -> A4 溢出
    fat = TaskCard(seq=9, title="超长卡", kp_codes=["SCI-5-6-02"], minutes=40,
                   materials=["软尺"], safety_note="注意安全",
                   done_criteria="每株测 3 次" * 40,
                   steps=["步骤" * 200] * 6,
                   record_hint="记录" * 100, tier="base", band="5-6")
    r = fit_report(fat)
    chk("C05 超长卡被判溢出并给出精简建议",
        r["overflow"] and r["suggestions"], r["total_lines"])

    # ---- 3-4 / 7-9 补了录入卡后，不再走"从基地活动拆"的降级稿 ----
    # 降级稿的特征是三步、首步固定写「教师说明……的要求」，且标题是活动名前 12 字。
    # 只比张数看不出这个区别——四个活动也能拆出四张看着像样的卡。
    for band in ("3-4", "7-9"):
        cards = TaskPlanner(c).generate(band)
        n = c.card(band).periods
        chk(f"C03 {band} 生成 4 张任务卡", len(cards) == 4, len(cards))
        seeds = {s["title"] for s in (c.task_seeds.get(band) or [])}
        chk(f"C03 {band} 四张卡都是录入的，不是从基地活动拆的降级稿",
            all(t.title in seeds for t in cards)
            and not any(t.steps and t.steps[0].startswith("教师说明") for t in cards),
            [t.title for t in cards if t.title not in seeds])
        covered = {k for t in cards for k in t.kp_codes}
        want = set(c.card(band).kp_codes)
        chk(f"C03 {band} 任务卡覆盖目标卡全部知识点", not (want - covered),
            sorted(want - covered))
        issues = TaskValidator(c).validate(cards, band, n) + check_layout(cards)
        chk(f"C03 {band} 任务卡质检与 A4 排版均通过", not issues,
            [(i.level, i.code, i.msg) for i in issues])
        budget = n * PERIOD_MINUTES.get(band, 40)
        chk(f"C03 {band} 四张卡合计不超总课时",
            sum(t.minutes for t in cards) <= budget,
            (sum(t.minutes for t in cards), budget))

    # 3-4 的任务卡不能提前用高学段概念：这一学段只要求「花掉了长出果」
    low = " ".join(s for t in TaskPlanner(c).generate("3-4") for s in [t.title] + t.steps
                   + [t.done_criteria, t.record_hint])
    chk("C03 3-4 任务卡不出现子房、传粉、筛管",
        not any(w in low for w in ("子房", "传粉", "筛管")), low[:60])

    # 7-9 的四张卡要能撑起观察报告：至少一张落到「源—库」，至少一张落到报告结构
    hi = TaskPlanner(c).generate("7-9")
    hi_text = " ".join(s for t in hi for s in [t.title] + t.steps + [t.done_criteria])
    chk("C03 7-9 任务卡含源—库与报告结构两类任务",
        ("源" in hi_text and "库" in hi_text) and ("提纲" in hi_text or "现象" in hi_text),
        hi_text[:80])


def t_advice():
    c = default_course()
    plan = LessonPlanner(c).generate("5-6", 2)
    cards = TaskPlanner(c).generate("5-6")
    b = AdviceBuilder(c)
    advices = b.generate(plan, cards)

    kinds = {a.kind for a in advices}
    chk("C04 四类建议齐全",
        kinds >= {KIND_FIELD, KIND_BRING, KIND_PITFALL, KIND_CROSS}, sorted(kinds))
    chk("C04 每条建议都能定位到环节",
        all(plan.phase(a.phase_id) for a in advices),
        [a.phase_id for a in advices if not plan.phase(a.phase_id)])
    field_ids = {p.id for p in plan.phases if p.is_field}
    chk("C04 何时下地挂在基地环节",
        all(a.phase_id in field_ids for a in advices if a.kind == KIND_FIELD),
        [a.phase_id for a in advices if a.kind == KIND_FIELD])
    chk("C04 规则生成的建议无 blocker",
        not [i for i in b.issues if i.level == BLOCKER],
        [i.msg for i in b.issues if i.level == BLOCKER])

    v = AdviceValidator()
    from .models import Advice
    bad = [Advice("P9", KIND_FIELD, "出发前清点人数"), Advice("P1", KIND_CROSS, "接数学")]
    codes = [i.code for i in v.validate(bad, plan)]
    chk("C04 抓出挂在不存在的环节上", "phase_not_found" in codes, codes)

    # 反向：把"何时下地"挂到教室环节
    classroom = [p.id for p in plan.phases if not p.is_field][0]
    bad2 = [Advice(classroom, KIND_FIELD, "出发前清点人数")]
    codes = [i.code for i in v.validate(bad2, plan)]
    chk("C04 抓出「何时下地」挂到教室环节", "field_on_classroom" in codes, codes)

    # 建议要跟着课时走：整枝课给"接数学画折线"、易错点照抄"花瓣掉落"，都是挂错
    p3 = LessonPlanner(c).generate("5-6", 3)
    a3 = AdviceBuilder(c).generate(p3)
    cross3 = [a.text for a in a3 if a.kind == KIND_CROSS]
    pit3 = [a.text for a in a3 if a.kind == KIND_PITFALL]
    chk("C04 整枝课的跨学科接口指向劳动而不是数学",
        cross3 and "劳动" in cross3[0] and "折线" not in cross3[0], cross3)
    chk("C04 整枝课的易错点用本课时难点（主茎/侧枝）",
        pit3 and ("主茎" in pit3[0] or "侧枝" in pit3[0]) and "花瓣" not in pit3[0], pit3)
    chk("C04 规则生成的建议不超过 50 字",
        all(len(a.text) <= 50 for a in a3), [(a.text, len(a.text)) for a in a3 if len(a.text) > 50])

    p4 = LessonPlanner(c).generate("5-6", 4)
    cross4 = [a.text for a in AdviceBuilder(c).generate(p4) if a.kind == KIND_CROSS]
    chk("C04 对照实验课的跨学科接口指向数学",
        cross4 and "数学" in cross4[0], cross4)

    # 第 1 课时目标全是科学，"非主学科"取不到东西就会退到辅学科数学，
    # 输出"把本组数据画成折线"——可这节一朵花、一组数据都没有
    p1 = LessonPlanner(c).generate("5-6", 1)
    a1 = AdviceBuilder(c).generate(p1)
    cross1 = [a.text for a in a1 if a.kind == KIND_CROSS]
    pit1 = [a for a in a1 if a.kind == KIND_PITFALL]
    chk("C04 第 1 课时跨学科接劳动，不给「画折线」",
        bool(cross1) and "劳动" in cross1[0] and "折线" not in cross1[0], cross1)
    chk("C04 第 1 课时的易错点挂在剥花环节，不挂在归纳",
        bool(pit1) and p1.phase(pit1[0].phase_id).is_field,
        [a.phase_id for a in pit1])
    chk("C04 第 1 课时建议全部不超过 50 字",
        all(len(a.text) <= 50 for a in a1),
        [(a.text, len(a.text)) for a in a1 if len(a.text) > 50])


def t_print():
    c = default_course()
    cards = TaskPlanner(c).generate("5-6")
    t = sorted(cards, key=lambda x: x.seq)[0]

    order = [f["slot"] for f in card_fields(t) if f["slot"] not in ("title", "meta")]
    html_order = re.findall(r'data-slot="(\w+)"', render_card_html(t))
    chk("C05 屏显与打印字段顺序一致（由同一份字段序列生成）",
        html_order == order, f"{html_order} vs {order}")
    chk("C05 安全提示排在材料与步骤之前",
        order.index("safety") < order.index("materials") < order.index("steps"), order)

    md = render_card_md(t)
    pos = [md.find(lbl) for lbl in ("安全提示", "要带的东西", "怎么做", "做完的标准")]
    chk("C05 屏显版字段顺序与打印版一致且无缺项",
        all(p >= 0 for p in pos) and pos == sorted(pos), pos)

    chk("C05 所有卡都有安全提示", all(t.safety_note.strip() for t in cards))
    chk("C05 打印文件含 A4 页面设置", "@page" in render_cards_html(cards, "番茄"))


def t_publish():
    c = default_course()
    plan = LessonPlanner(c).generate("5-6", 2)
    cards = TaskPlanner(c).generate("5-6")
    issues = publish_check(c, plan, cards, [])
    chk("发布校验能汇总三处结果",
        not blocked(issues) and len(issues) >= 0, len(issues))

    # 反向：卡里有 blocker 时必须拦住发布
    broken = TaskPlanner(c).generate("5-6")
    broken[0].issues = [i for i in broken[0].issues]
    from .models import Issue
    broken[0].issues.append(Issue(BLOCKER, "manual", "人为注入的阻断项"))
    chk("有 blocker 时禁止发布", blocked(publish_check(c, plan, broken, [])))


def t_selection():
    """C01b 勾选：种子干净、矩阵能报缺口、勾选优先于推断、落盘不串味。"""
    c = default_course()

    for band in ("3-4", "5-6", "7-9"):
        board = build_board(c, band)
        bad = board.blockers
        chk(f"C01b {band} 种子勾选无 blocker", not bad, [i.msg for i in bad])

    # 3-4 是完整态：每节课都有目标，目标卡上的目标全部落地
    b34 = build_board(c, "3-4")
    chk("C01b 3-4 矩阵完整", b34.complete,
        f"unselected={b34.unselected} never={[o.kp_code for o in b34.never_taught]}")

    # 5-6 补齐劳动目标后应当完整：5 条目标 / 4 课时，第 4 课时承接两条
    b56 = build_board(c, "5-6")
    chk("C01b 5-6 矩阵完整（劳动目标补齐后无缺口）",
        b56.complete,
        f"unselected={b56.unselected} never={[o.kp_code for o in b56.never_taught]}")
    chk("C01b 5-6 第 4 课时承接两条目标",
        [o.kp_code for o in b56.objectives_of(4)] == ["SCI-5-6-04", "MAT-5-6-01"],
        [o.kp_code for o in b56.objectives_of(4)])

    # 反向：挖空一个课时，矩阵必须报未勾选、并在发布时升级为 blocker。
    # 这里用内存改，不动种子——种子是教研组初稿，测试不该改它
    gap = default_course()
    gap.apply_selection("5-6", 3, [])
    bg = build_board(gap, "5-6")
    chk("C01b 空课时在矩阵里报未勾选", bg.unselected == [3], bg.unselected)
    chk("C01b 未勾选的课时在发布时升级为 blocker",
        "period_unselected" in [i.code for i in publish_issues(bg) if i.level == BLOCKER])
    chk("C01b 空课时同时暴露该目标无人承接",
        [o.kp_code for o in bg.never_taught] == ["LAB-5-6-01"],
        [o.kp_code for o in bg.never_taught])

    # 7-9 的重复是刻意的螺旋，应报 warn 而非 blocker
    b79 = build_board(c, "7-9")
    chk("C01b 跨课时重复报 warn 不报 blocker",
        "objective_repeated" in [i.code for i in b79.issues] and not b79.blockers,
        [i.code for i in b79.issues])

    # ---- 解析：教师输序号比输编码省事，两种都要收 ----
    got, errs = parse_codes("1,2", c, "5-6")
    chk("C01b 按序号勾选", got == ["SCI-5-6-01", "SCI-5-6-02"] and not errs, (got, errs))
    got, errs = parse_codes("SCI-5-6-01, SCI-5-6-04", c, "5-6")
    chk("C01b 按编码勾选", got == ["SCI-5-6-01", "SCI-5-6-04"] and not errs, (got, errs))
    chk("C01b 重复输入去重", parse_codes("1,1", c, "5-6")[0] == ["SCI-5-6-01"])
    got, errs = parse_codes("9", c, "5-6")
    chk("C01b 序号越界进 errors 而不是静默丢弃", not got and errs, (got, errs))
    got, errs = parse_codes("BIO-7-9-01", c, "5-6")
    chk("C01b 跨学段编码进 errors", not got and errs, (got, errs))

    # ---- 单课时校验 ----
    chk("C01b 抓出跨学段勾选",
        "selection_band_mismatch" in
        [i.code for i in validate_selection(c, "5-6", 1, ["BIO-7-9-01"])])
    chk("C01b 抓出课时号越界",
        "period_out_of_range" in
        [i.code for i in validate_selection(c, "5-6", 9, ["SCI-5-6-01"])])
    chk("C01b 空勾选只报 warn（允许先看效果）",
        [i.level for i in validate_selection(c, "5-6", 3, [])] == [WARN])

    # ---- 备课侧：勾选优先于启发式 ----
    p2 = LessonPlanner(c).generate("5-6", 2)
    chk("C01b 有勾选的课时按勾选排目标",
        p2.objective_source == "teacher"
        and [o.kp_code for o in p2.objectives] == ["SCI-5-6-02"],
        f"{p2.objective_source} {[o.kp_code for o in p2.objectives]}")

    p3 = LessonPlanner(c).generate("5-6", 3)
    chk("C01b 补上的劳动目标直接落到第 3 课时",
        p3.objective_source == "teacher"
        and [o.kp_code for o in p3.objectives] == ["LAB-5-6-01"],
        f"{p3.objective_source} {[o.kp_code for o in p3.objectives]}")

    # 未勾选 -> 用课时声明兜住。声明是设计事实（环节就是按这几条设计的），
    # 不是字面猜的，所以来源要标 declared，而不是 inferred
    g_inf = default_course()
    g_inf.apply_selection("5-6", 1, [])
    p1i = LessonPlanner(g_inf).generate("5-6", 1)
    chk("C01b 未勾选的课时按课时声明兜住并标注来源",
        p1i.objective_source == "declared"
        and [o.kp_code for o in p1i.objectives] == ["SCI-5-6-01"],
        f"{p1i.objective_source} {[o.kp_code for o in p1i.objectives]}")

    # 声明缺失（新增课时忘了写）才轮到推断，而推断的最后一层必须说破。
    # 设计现在整块住在 Course 里（topic.json 的 period_design），所以临时从
    # 这节的内存设计里摘掉目标与环节、并把标题改成对不上任何目标的一句话。
    # 环节必须一起摘：3-4 第 1 课时补了手写环节后，"从根摸到种子""把六样排成一排"
    # 能直接对上 SCI-3-4-01，推断就成功了，测不到"按序号猜"那一层。
    g_gen = default_course()
    g_gen.apply_selection("3-4", 1, [])
    _saved = dict(g_gen._design["3-4"][1])
    for k in ("kp", "phases"):
        g_gen._design["3-4"][1].pop(k, None)
    g_gen._design["3-4"][1]["title"] = "续上一次的活动"
    try:
        p1g = LessonPlanner(g_gen).generate("3-4", 1)
    finally:
        g_gen._design["3-4"][1].clear()
        g_gen._design["3-4"][1].update(_saved)
    chk("C01b 声明缺失时推断兜底，且按序号猜的必须说破",
        p1g.objective_source == "inferred"
        and "objective_guessed" in [i.code for i in p1g.issues],
        f"{p1g.objective_source} {[i.code for i in p1g.issues]}")

    p4 = LessonPlanner(c).generate("5-6", 4, kp_codes=["SCI-5-6-04"])
    chk("C01b 临时勾选覆盖已存勾选",
        [o.kp_code for o in p4.objectives] == ["SCI-5-6-04"],
        [o.kp_code for o in p4.objectives])

    # ---- 反向：模型/骨架排了勾选外的目标 ----
    v = LessonValidator(c)
    card = c.card("5-6")
    bad = LessonPlanner(c).generate("5-6", 2)
    bad.objectives = [Objective("识别", "花的主要结构，并说出传粉发生在哪两个部位之间",
                                "SCI-5-6-01", "3.2.1")]
    chk("C01b 抓出勾选之外的目标",
        "objective_not_selected" in [i.code for i in v.validate(bad, card)])

    miss = LessonPlanner(c).generate("5-6", 2)
    miss.objectives = []
    chk("C01b 勾了却没排进教案报 warn",
        "objective_selected_missing" in [i.code for i in v.validate(miss, card)])

    # ---- 勾选指向已删目标：退回课时声明，不带着半份勾选排课 ----
    g = default_course()
    g.apply_selection("5-6", 1, ["SCI-5-6-01", "SCI-9-9-99"])
    planner = LessonPlanner(g)
    plan = planner.generate("5-6", 1)
    chk("C01b 勾选指向已删目标时退回课时声明并留错误",
        plan.objective_source == "declared" and bool(planner.last_error),
        f"{plan.objective_source}｜{planner.last_error}")

    # ---- 落盘往返 ----
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        st = PrepStore(root=tmp)
        st.save_selection("5-6", 3, ["SCI-5-6-04"], "补一条")
        c2 = Course(selections_path=st.selections_path)
        chk("C01b 勾选能落盘并被读回",
            c2.period_objectives("5-6").get(3) == ["SCI-5-6-04"]
            and c2.period_note("5-6", 3) == "补一条", c2.period_objectives("5-6"))
        chk("C01b 落盘只覆盖指定课时，不清空其余",
            c2.period_objectives("5-6").get(2) == ["SCI-5-6-02"],
            c2.period_objectives("5-6"))

        st.clear_selection("5-6", 2)
        c3 = Course(selections_path=st.selections_path)
        chk("C01b 清空后该课时为未勾选，不回落到种子",
            c3.period_objectives("5-6").get(2) == [],
            c3.period_objectives("5-6"))

    # ---- 教案纸面必须标来源：教师会直接拿去上课 ----
    md_sel = render_plan_md(LessonPlanner(c).generate("5-6", 2))
    md_dec = render_plan_md(LessonPlanner(g_inf).generate("5-6", 1))
    md_inf = render_plan_md(p1g)
    chk("C01b 教案写明目标来自教师勾选", "教师勾选" in md_sel, md_sel[:60])
    chk("C01b 未勾选时教案写明按课时模板声明，并提示可改勾",
        "课时模板声明" in md_dec and "如需调整" in md_dec, md_dec[:80])
    chk("C01b 推断目标在教案上有醒目提示", "由系统推断" in md_inf, md_inf[:60])


def t_docx():
    """C06 导出 Word。没装 Word 的环境里，只能靠结构断言兜住"打不开"这类错。

    打不开的 docx 通常不是内容问题，是少一个 rels、Content_Types 漏一个 override，
    或者某处 & 没转义——这三种在字节层面都看不出来，只能解包去查。
    """
    import io
    import zipfile
    from xml.dom import minidom

    from .docx_export import _texts, inspect_docx, render_plan_docx

    c = default_course()
    plan = LessonPlanner(c).generate("5-6", 3)
    data = render_plan_docx(plan)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    need = {"[Content_Types].xml", "_rels/.rels", "word/document.xml",
            "word/styles.xml", "word/footer1.xml",
            "word/_rels/document.xml.rels", "docProps/core.xml"}
    chk("C06 docx 是完整 zip，关键部件齐全", need <= names and z.testzip() is None,
        sorted(need - names))

    for n in names:
        if n.endswith((".xml", ".rels")):
            minidom.parseString(z.read(n))
    chk("C06 所有 XML 部件都能解析", True, "")

    doc = z.read("word/document.xml").decode("utf-8")
    chk("C06 三张表：基本信息 / 教学目标 / 教学流程",
        doc.count("<w:tbl>") == 3, doc.count("<w:tbl>"))

    txt = "".join(_texts(doc))
    miss = [p.name for p in plan.phases if p.name not in txt]
    chk("C06 正文含全部环节名", not miss, miss)
    chk("C06 正文含目标编码、课标条目与知识点",
        all(o.kp_code in txt for o in plan.objectives)
        and all((o.ref or "") in txt for o in plan.objectives),
        [o.kp_code for o in plan.objectives])
    chk("C06 安全提示与板书都在，不是只导了流程表",
        plan.safety in txt and all(b in txt for b in plan.board_notes),
        (plan.safety, plan.board_notes))
    chk("C06 目标来源写在纸面上（教师会拿这份去评审）",
        "目标来源" in txt and "教师勾选" in txt, txt[:80])

    # emoji 在 Word 的中文字体里常年显示成方块，教案上不能出现
    chk("C06 不含 emoji 记号", not any(x in txt for x in ("⛔", "⚠️", "✅", "⬜")),
        [x for x in ("⛔", "⚠️", "✅", "⬜") if x in txt])

    footer = z.read("word/footer1.xml").decode("utf-8")
    chk("C06 页脚带课时号与页码域",
        f"第 {plan.period_no} 课时" in footer and "PAGE" in footer, footer[:80])
    chk("C06 页面是 A4、15mm 边距",
        'w:w="11906"' in doc and 'w:top="850"' in doc, doc[doc.find("<w:sectPr"):][:120])

    # 转义：材料里出现 & 与尖括号时不能把 XML 打坏
    plan.materials = ["软绳 & 竹签 <甲>", "记录纸"]
    data2 = render_plan_docx(plan)
    doc2 = zipfile.ZipFile(io.BytesIO(data2)).read("word/document.xml").decode("utf-8")
    minidom.parseString(doc2)
    chk("C06 含 & 与尖括号的内容不会打坏 XML",
        "软绳 &amp; 竹签 &lt;甲&gt;" in doc2, doc2[doc2.find("软绳"):][:60])

    # 文件落盘 + 复核函数可用
    import tempfile
    import os as _os
    tmp = _os.path.join(tempfile.mkdtemp(), "plan.docx")
    from .docx_export import export_plan_docx
    export_plan_docx(plan, tmp)
    info = inspect_docx(tmp)
    chk("C06 落盘后复核：部件数、表数、字数都对得上",
        info["parts"] == 8 and info["tables"] == 3 and info["chars"] > 300, info)


def t_layout():
    # 估算器自身：全角与半角宽度不同，不能按字符数算
    chk("排版估算：全角字宽大于半角",
        a4.em_width("中") > a4.em_width("A") > 0, (a4.em_width("中"), a4.em_width("A")))
    chk("排版估算：一行 48 字",
        a4.CHARS_PER_LINE == 48, a4.CHARS_PER_LINE)
    long_text = "字" * 49
    chk("排版估算：49 个字折成 2 行", a4.wrap_lines(long_text) == 2, a4.wrap_lines(long_text))


# ----------------------------------------------------------------------
def t_declared():
    """课时 → 目标的声明住在 topic.json 的 period_design，要盯三件事：
    声明本身别写错、别和目标卡对不上、别和勾选种子漂移。

    声明是设计事实。一旦它漂了，教师看到的默认勾选与系统兜底的目标
    就不是同一批，而两边都"看着正常"，没人会发现。
    """
    c = default_course()
    for band in ("3-4", "5-6", "7-9"):
        card = c.card(band)
        declared = c.declared_kp(band)
        chk(f"C01c {band} 每个课时都有声明的目标",
            sorted(declared) == list(range(1, card.periods + 1)), sorted(declared))
        bad = [code for codes in declared.values() for code in codes
               if code not in card.kp_codes]
        chk(f"C01c {band} 声明的目标都在目标卡上", not bad, bad)
        drift = [(pno, c.period_objectives(band).get(int(pno)) or [], codes)
                 for pno, codes in declared.items()
                 if list(c.period_objectives(band).get(int(pno)) or []) != list(codes)]
        chk(f"C01c {band} 声明与种子勾选一致", not drift, drift)

    # 勾选优先于声明：第 4 课时默认两条，临时只勾一条要以勾选为准
    p4 = LessonPlanner(c).generate("5-6", 4, kp_codes=["MAT-5-6-01"])
    chk("C01c 教师勾选优先于课时声明",
        p4.objective_source == "teacher"
        and [o.kp_code for o in p4.objectives] == ["MAT-5-6-01"],
        f"{p4.objective_source} {[o.kp_code for o in p4.objectives]}")

    # 声明里的编码失效时不能静默少排一条。声明现在挂在 Course 实例上，
    # 改这一份不会波及其他用例，也不必事后回滚全局常量
    g = default_course()
    g.apply_selection("5-6", 4, [])
    saved = list(g._design["5-6"][4]["kp"])
    g._design["5-6"][4]["kp"] = [saved[0], "SCI-9-9-99"]
    try:
        p4b = LessonPlanner(g).generate("5-6", 4)
    finally:
        g._design["5-6"][4]["kp"] = saved
    chk("C01c 声明里有失效编码时只排存活的，并留 warn",
        [o.kp_code for o in p4b.objectives] == [saved[0]]
        and "declared_kp_missing" in [i.code for i in p4b.issues],
        f"{[o.kp_code for o in p4b.objectives]} {[i.code for i in p4b.issues]}")


# ----------------------------------------------------------------------
def t_declared_version():
    """课时对调后，老勾选有两条完全不同的命运，必须分清楚。

    漂来的（整条落在别的课时声明里）→ 作废、回落声明、报出来；
    教师刻意改的（与本节声明有交集、或版本一致）→ 原样保留。
    判据一旦放宽成"与本节不同就作废"，等于默默删掉老师一下午的工作，
    比漂移本身更糟。
    """
    import json as _json
    import os as _os
    import tempfile

    here = _os.path.dirname(_os.path.abspath(__file__))
    with open(_os.path.join(here, "topic.json"), encoding="utf-8") as f:
        base = _json.load(f)

    def _course(tmp, decl_patch=None, ver=1, sel=None):
        d = _json.loads(_json.dumps(base))
        d["period_design"]["_version"] = ver
        # 只改目标：标题、环节、四样内容都保留，模拟"对调课时"而不是"清空设计"
        for band, m in (decl_patch or {}).items():
            for k, v in m.items():
                d["period_design"][band][str(k)]["kp"] = list(v)
        tp = _os.path.join(tmp, "topic.json")
        with open(tp, "w", encoding="utf-8") as f:
            _json.dump(d, f, ensure_ascii=False)
        sp = _os.path.join(tmp, "sel.json")
        with open(sp, "w", encoding="utf-8") as f:
            _json.dump(sel or {}, f, ensure_ascii=False)
        return Course(path=tp, selections_path=sp)

    # 5-6 第 3、4 课时对调：整枝从第 3 挪到第 4，版本 1 → 2
    swap = {3: ["SCI-5-6-04", "MAT-5-6-01"], 4: ["LAB-5-6-01"]}

    with tempfile.TemporaryDirectory() as tmp:
        old = {"_design_version": 1,
               "5-6": {"3": {"kp_codes": ["LAB-5-6-01"], "note": "整枝"}}}
        c = _course(tmp, {"5-6": swap}, ver=2, sel=old)
        stale = c.stale_selections()
        chk("C01c 课时对调后，漂到新课时号上的老勾选被判错位",
            len(stale) == 1 and stale[0]["period"] == 3, stale)
        chk("C01c 错位的勾选回落到本节声明，不静默采用",
            c.period_objectives("5-6").get(3) == ["SCI-5-6-04", "MAT-5-6-01"],
            c.period_objectives("5-6").get(3))
        chk("C01c 错位时矩阵报 selection_stale，教师要知道勾选被换掉了",
            "selection_stale" in [i.code for i in build_board(c, "5-6").issues],
            [i.code for i in build_board(c, "5-6").issues])
        chk("C01c 错位也要进发布闸，不能只在矩阵里露面",
            "selection_stale" in [i.code for i in c.audit("5-6")],
            [i.code for i in c.audit("5-6")])
        chk("C01c 错位课时的教案来源标 declared，不能写成教师勾选",
            LessonPlanner(c).generate("5-6", 3).objective_source == "declared",
            LessonPlanner(c).generate("5-6", 3).objective_source)

        # 版本相符：教师刻意勾成另一条也是他的决定，照用
        same = {"_design_version": 2, "5-6": {"3": {"kp_codes": ["LAB-5-6-01"]}}}
        c2 = _course(tmp, {"5-6": swap}, ver=2, sel=same)
        chk("C01c 版本相符时教师刻意调整的勾选被保留",
            c2.period_objectives("5-6").get(3) == ["LAB-5-6-01"]
            and not c2.stale_selections(), c2.stale_selections())

        # 版本不符但含本节声明：就地调整，不是漂移
        near = {"_design_version": 1,
                "5-6": {"3": {"kp_codes": ["SCI-5-6-04", "SCI-5-6-02"]}}}
        c3 = _course(tmp, {"5-6": swap}, ver=2, sel=near)
        chk("C01c 与本节声明有交集的老勾选按就地调整保留",
            not c3.stale_selections()
            and c3.period_objectives("5-6").get(3) == ["SCI-5-6-04", "SCI-5-6-02"],
            c3.stale_selections())

        # 教师主动清空：空不是漂移，不能给他"恢复"回来
        empty = {"_design_version": 1, "5-6": {"3": {"kp_codes": []}}}
        c4 = _course(tmp, {"5-6": swap}, ver=2, sel=empty)
        chk("C01c 教师主动清空的课时不判漂移",
            not c4.stale_selections()
            and c4.period_objectives("5-6").get(3) == [], c4.stale_selections())

        # 落盘必须带版本，否则下次加载会被当成"版本未知"复核。
        # 比的是"当前设计版本"，不写死数字：升一次 _version 就误报一次，
        # 会让人以为落盘坏了，实际只是测试跟不上数据。
        st = PrepStore(root=tmp)
        st.save_selection("5-6", 3, ["SCI-5-6-04"])
        with open(st.selections_path, encoding="utf-8") as f:
            raw = _json.load(f)
        chk("C01c 落盘默认记下声明版本，漏传也不至于让勾选被判错位",
            raw.get("_design_version") == default_course().design_version,
            (raw.get("_design_version"), default_course().design_version))


# ----------------------------------------------------------------------
def t_design():
    """课时设计整块搬进 topic.json 后，要盯的是"代码里真的没有内容了"。

    半改状态最难查：目标在 json、标题还在 py，对调两节课就印出
    「标题写整枝、目标是支架实验」的教案，而且不报错、看着正常。
    """
    import os as _os
    c = default_course()

    here = _os.path.dirname(_os.path.abspath(__file__))
    with open(_os.path.join(here, "plan.py"), encoding="utf-8") as f:
        src = f.read()
    leftovers = [n for n in ("PERIOD_TEMPLATES", "PERIOD_TITLES", "PERIOD_POINTS",
                             "PERIOD_BOARD", "PERIOD_MATERIALS", "PERIOD_SAFETY",
                             "PERIOD_OBJ_LIMIT", "BOARD_NOTES") if n in src]
    chk("C02c 课时内容常量已从 plan.py 清干净", not leftovers, leftovers)

    for band in ("3-4", "5-6", "7-9"):
        n = c.card(band).periods
        miss = [no for no in range(1, n + 1) if not c.period_design(band, no)]
        chk(f"C02c {band} 每个课时都有设计条目", not miss, miss)
        df = c.band_defaults(band)
        chk(f"C02c {band} 学段默认值齐全（板书/材料/安全）",
            all(df.get(k) for k in ("board", "materials", "safety")), df)

    # 默认值是兜底而不是摆设：7-9 第 2 课时（取样课）没有课时板书，改学段默认值必须
    # 当场生效，否则说明运行时读的还是别处。这里刻意用没写 board 的课时——
    # 第 1 课时补了专用板书后，再拿它测就变成"课时板书覆盖默认值"，测不到兜底那一路。
    g = default_course()
    base = LessonPlanner(g).generate("7-9", 2).board_notes
    g._defaults["7-9"]["board"] = ["哨兵板书"]
    got = LessonPlanner(g).generate("7-9", 2).board_notes
    chk("C02c 课时没写板书时落学段默认值，改默认值立刻生效",
        got == ["哨兵板书"] and base != got, (base, got))

    g2 = default_course()
    g2._defaults["5-6"]["board"] = ["哨兵板书"]
    chk("C02c 课时自己写了板书时不被学段默认值覆盖",
        "哨兵板书" not in LessonPlanner(g2).generate("5-6", 2).board_notes,
        LessonPlanner(g2).generate("5-6", 2).board_notes)

    # 目标条数上限也在设计里：5-6 第 1 课时只排 1 条，
    # 多排一条会把"子房变果"的悬念变成当堂目标
    chk("C02c 目标条数上限读 json（5-6 第 1 课时 = 1）",
        c.period_design("5-6", 1).get("obj_limit") == 1,
        c.period_design("5-6", 1).get("obj_limit"))
    g3 = default_course()
    g3.apply_selection("5-6", 1, [])
    chk("C02c 未勾选时按上限只排 1 条目标",
        len(LessonPlanner(g3).generate("5-6", 1).objectives) == 1,
        [o.kp_code for o in LessonPlanner(g3).generate("5-6", 1).objectives])

    g4 = default_course()
    g4._design["5-6"][3]["title"] = "哨兵标题"
    chk("C02c 课时标题读 json，改一处教案首页就变",
        LessonPlanner(g4).generate("5-6", 3).period_title == "哨兵标题",
        LessonPlanner(g4).generate("5-6", 3).period_title)

    # 新增课时忘了写设计：标题要说破是占位，不能伪装成正常标题，
    # 否则教师看到"第 4 课时"以为是设计好的
    g5 = default_course()
    g5._design["5-6"].pop(4)
    p4 = LessonPlanner(g5).generate("5-6", 4)
    chk("C02c 设计缺失时标题说破是未命名", "未命名" in p4.period_title, p4.period_title)

    # 版本戳改名（_declared_version → _design_version）后，旧文件必须仍然认：
    # 否则升级后第一次加载，教师所有勾选都会被当成"版本未知"重判一遍
    import json as _json
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        sp = _os.path.join(tmp, "sel.json")
        with open(sp, "w", encoding="utf-8") as f:
            _json.dump({"_declared_version": c.design_version,
                        "5-6": {"3": {"kp_codes": ["SCI-5-6-04"], "note": "旧格式"}}},
                       f, ensure_ascii=False)
        c_old = Course(selections_path=sp)
        chk("C02c 旧版本戳 _declared_version 仍被认，不误判成错位",
            c_old.period_objectives("5-6").get(3) == ["SCI-5-6-04"]
            and not c_old.stale_selections(), c_old.stale_selections())


# ----------------------------------------------------------------------
def main():
    for fn in (t_cards, t_selection, t_declared, t_declared_version, t_design, t_plan,
               t_period_templates, t_plan_llm, t_fill, t_tasks, t_advice, t_print,
               t_publish, t_layout, t_docx):
        try:
            fn()
        except Exception as e:
            RESULTS.append((f"{fn.__name__} 抛异常", False, f"{type(e).__name__}: {e}"))

    bad = [r for r in RESULTS if not r[1]]
    for name, ok, detail in RESULTS:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"      {detail}")
    print(f"\n共 {len(RESULTS)} 项，通过 {len(RESULTS) - len(bad)}，失败 {len(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
