# -*- coding: utf-8 -*-
"""按学段填 T-CUC-01 的内容草案，并只校验这一个学段。

为什么要有这个工具
------------------
`tools/fill_topic.py` 的 `validate_doc()` 要求三学段同时填满才给结论：
目标卡必须恰好覆盖 3-4/5-6/7-9，任一学段缺内容就整份不过。教研组的实际做
法是「先打通一个学段」，所以需要一把只看一个学段的尺子，否则永远看不到
「这一个学段其实已经够了」。

做法：拿番茄那份**已批准**的三学段内容当底座，把要校验的学段整块换掉，
再调官方 `validate_doc()`，最后只收本学段的问题。判据仍然是官方那套，
不在这里另写一套规则，避免两把尺子量出两个结果。

三条边界
--------
1. 本工具产出的都是**草案**：`topic.reviewed_by` 一律留空，不代签。
2. 不写 `prep/topics/T-CUC-01.json`。草案落在 `out/课题填充作业包/`，
   教研组改定后由 `fill_topic.py --apply` 走正式流程。
3. 学段通过 ≠ 课题可开。整份文档仍缺另外两个学段，`--plan` 会照实说。
"""

import argparse
import copy
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.fill_topic as ft  # noqa: E402

BANDS = ft.BANDS
BAND_IDX = {b: i for i, b in enumerate(BANDS)}
TOM = os.path.join(ROOT, "prep", "topic.json")
# 放 prep/fill/ 而不是 out/：out/ 在 .gitignore 里，教研组从版本库拿不到。
FILL = os.path.join(ROOT, "prep", "fill", "T-CUC-01", "topic_fill.json")
OUT_DIR = os.path.dirname(FILL)
# 备份留在 out/（生成产物，不必进库），免得版本库里堆时间戳文件。
BAK_DIR = os.path.join(ROOT, "out", "课题填充作业包", "T-CUC-01", "_bak")
CODE = "T-CUC-01"
MINUTES_PER_PERIOD = 40


# ----------------------------------------------------------------------
# 5-6 学段草案
# ----------------------------------------------------------------------
# 内容口径：黄瓜是单性花，雌花下面带着小黄瓜，雄花一簇多朵；
# 上午开花、当天有效；授粉不到位的雌花会化瓜；卷须攀援靠搭架，
# 绑蔓用 8 字扣留一指空隙，下午绑（早晨茎脆）。
# 只挂题量已够的知识点：SCI-5-6-01/02/04、MAT-5-6-01、LAB-5-6-01。
# 不挂 SCI-5-6-03（光合作用）：该 kp 黄瓜名下 0 道已审题，挂了过不了题量闸。
_DRAFT_56 = {
    "change_note": "2026-12-05 新增第 6 条目标：MAT-5-6-02「平均数与数据比较」作为"
                   "第 4 课时的复习目标（review=True，课时数仍为 4）。原 6 道平均数题"
                   "挂在本课题却无对应目标，等于有题无课；基地测量那一步本就要求"
                   "「每株量 3 次取平均」，目标补上后与活动对齐。",
    "card": {
        "band": "5-6",
        "main_subject": "science",
        "aux_subjects": ["math", "labor"],
        "periods": 4,
        "curriculum_refs": ["8.1", "8.1", "课程目标·5~6学段·探究实践",
                            "劳动课标·第三学段·农业生产劳动",
                            "数学课标·第三学段·统计与概率·数据的收集、整理与表达·(2)",
                            "数学课标·第三学段·统计与概率（复习第二学段平均数）"],
        "objectives": [
            {"verb": "辨认",
             "content": "黄瓜的雄花和雌花，说出「雌花下面带着一条小黄瓜」这条区分依据",
             "kp_code": "SCI-5-6-01"},
            {"verb": "说明",
             "content": "雌花柱头接到花粉以后，子房一天天长大成可以吃的瓜",
             "kp_code": "SCI-5-6-02"},
            {"verb": "测量并绘制",
             "content": "一株黄瓜四周的株高与结瓜数折线图",
             "kp_code": "MAT-5-6-01"},
            {"verb": "设计",
             "content": "一个「搭架与不搭架」只改一个条件的对照实验",
             "kp_code": "SCI-5-6-04"},
            {"verb": "规范完成",
             "content": "8 字扣绑蔓，并说出留出一指空隙、不把茎勒出印子的理由",
             "kp_code": "LAB-5-6-01"},
            # 第二学段已学平均数，这里只作复习工具：两块地要比出差异，
            # 只比最大的那一个不够，得比平均。不新增课时，挂在第 4 课时。
            # review=True 是给 fill_topic 的负荷闸看的：复习目标不计入
            # 「目标数 ≤ 课时 + 1」，但它必须显式标出来，不能靠语气蒙。
            {"verb": "计算并比较",
             "content": "两块地四周株高的平均数，用平均数说出搭架与不搭架差多少"
                        "（复习第二学段的平均数，注意个别特别高或特别矮的植株）",
             "kp_code": "MAT-5-6-02",
             "review": True},
        ],
        "key_points": [
            "雌花与雄花的区分：雌花下面带小黄瓜，雄花一簇好几朵",
            "授粉后子房膨大；没授上粉的雌花会化瓜",
            "折线图与平均数：横轴日期、纵轴量出来的数",
            "对照实验只改一个条件",
            "8 字扣：交叉点落在竿与茎之间，留一指空隙",
        ],
        "difficult_points": [
            "把雄花当雌花：雄花一簇多朵、下面没有小瓜",
            "对照实验里同时换了架高与绑蔓方式，比不出是谁的作用",
            "折线图横轴写成「第几次」而不是日期，两条线对不上",
        ],
        "field_activity": "一垄数雌花雄花；给雌花授粉挂牌；8 字扣绑蔓上架；搭架与不搭架两块地每周量株高、数结瓜数",
        "assessment_note": "双线折线图 1 份 + 对照实验方案 1 份 + 两块地平均数比较一栏"
                           "（写出两块地的平均数与差值）+ 绑蔓操作过关（能塞进一根手指）+ 自测",
    },
    "period_design": {
        "_defaults": {
            "board": [
                "雌花：下面带一条小黄瓜　　雄花：一簇好几朵，只有花蕊",
                "粉 → 柱头 → 子房长大 → 可以吃的瓜（没接上粉 = 化瓜）",
            ],
            "materials": ["记录表", "铅笔", "组号牌", "软尺", "麻绳（教师剪好）", "竹竿"],
            "safety": "只在田埂与畦面走，不踩畦埂、不跨畦沟；竹竿尖端朝下插；"
                      "绳不绕颈，麻绳由教师剪；花粉过敏者戴口罩；上午操作避开正午高温。",
        },
        "1": {
            "title": "一朵花下面有没有小黄瓜",
            "kp": ["SCI-5-6-01"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·两朵花摆在一起",
                 "place": "classroom", "minutes": 6,
                 "activity": "教师各拿一朵雄花、一朵雌花放在投影上，先不报名字，让学生找不同",
                 "teacher": "只说「这两朵是从同一株上摘的」；学生说到「底下有个小黄瓜」就照原话写在黑板左边",
                 "student": "在记录纸写 2 条不同，用「像什么」说，先不写名称"},
                {"name": "基地活动·一垄数花",
                 "place": "field", "minutes": 18,
                 "activity": "每组在自己那一垄上数 10 朵刚开的花：几朵下面带小黄瓜、几朵不带",
                 "teacher": "示范只数不摘；提醒雄花一簇好几朵，雌花多是单独一朵",
                 "student": "数完填「带小瓜 __ 朵 / 不带 __ 朵」，两数相加核对等于 10"},
                {"name": "对照观察·剥一朵雄花",
                 "place": "classroom", "minutes": 10,
                 "activity": "教师从多余雄花里发 2 朵，学生剥开看里面到底有没有小黄瓜",
                 "teacher": "明确这是雄花，摘的是多余的花；不摘雌花、不摘将谢的花",
                 "student": "画一朵雄花、一朵雌花，标出小黄瓜长在花的哪个位置"},
                {"name": "归纳与布置·一句话区分",
                 "place": "classroom", "minutes": 6,
                 "activity": "补成一句话「下面带＿＿的是雌花，一簇好几朵、只有花蕊的是雄花」",
                 "teacher": "板书两条区别；把「小黄瓜是不是已经长成的瓜」留在黑板右下角，下节课回来对",
                 "student": "说一句完整的话，写下一个猜想"},
            ],
            "key_points": ["雌花下面带小黄瓜", "雄花一簇多朵、只有花蕊", "数花时只数不摘"],
            "difficult_points": ["把雄花当成还没长大的雌花", "以为小黄瓜是已经长成的瓜"],
            "materials": ["每组 1 朵雄花、1 朵雌花（教师指定）", "记录纸", "铅笔", "放大镜"],
            "safety": "每组只摘 2 朵多余雄花；不摘雌花；花粉过敏者戴口罩。",
            "board": ["雌花（下面带小黄瓜）· 雄花（一簇多朵）", "小黄瓜 = ？（下节课）"],
        },
        "2": {
            "title": "授粉：小黄瓜怎么就坐住了",
            "kp": ["SCI-5-6-02"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·回看上节课的猜想",
                 "place": "classroom", "minutes": 5,
                 "activity": "看黑板右下角的猜想，再问「同一株上有没有见过带小瓜却黄了掉下来的」",
                 "teacher": "不急着判对错，先让学生说见过的样子",
                 "student": "举手说自己见过或没见过，说一句在哪儿见的"},
                {"name": "田间观察·找化瓜",
                 "place": "field", "minutes": 12,
                 "activity": "在垄上找 3 处「小瓜发黄、摸上去软了」的位置，记下在第几节",
                 "teacher": "区分化瓜与被虫咬：化瓜是整条发黄，虫咬有洞或缺口；不摘不扔",
                 "student": "记位置与样子，画一张小图"},
                {"name": "授粉操作·上午给雌花送粉",
                 "place": "field", "minutes": 14,
                 "activity": "取当天开的雄花，去掉花瓣，把花药轻轻抹在雌花柱头上；做完在花柄挂纸牌写日期与组号",
                 "teacher": "示范「抹」不是「戳」；强调上午开花当天有效，午后花瓣就闭合了",
                 "student": "每人授 2 朵，挂 2 个牌"},
                {"name": "归纳·从柱头到瓜",
                 "place": "classroom", "minutes": 9,
                 "activity": "把「粉→柱头→子房长大→可以吃的瓜」连成一条箭头链",
                 "teacher": "板书箭头链；补一句没接上粉的雌花会化瓜，瓜条直不直与授粉是否均匀有关",
                 "student": "画箭头链，写一句「化瓜的原因是＿＿」"},
            ],
            "key_points": ["粉落到柱头才开始长瓜", "上午开花当天有效", "化瓜的样子：整条发黄、发软"],
            "difficult_points": ["以为小黄瓜自己就会长大，与授粉无关", "把虫咬的瓜当成化瓜"],
            "materials": ["当天开的雄花（每组 3 朵）", "纸牌", "铅笔", "细绳（教师发放）"],
            "safety": "只摘多余雄花；抹粉后不揉眼睛；花粉过敏者戴口罩。",
            "board": ["粉 → 柱头 → 子房长大 → 可以吃的瓜", "没接上粉 ＝ 化瓜"],
        },
        "3": {
            "title": "上架：8 字扣怎么绑",
            "kp": ["LAB-5-6-01"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·趴着长的蔓",
                 "place": "classroom", "minutes": 5,
                 "activity": "看一张没搭架的黄瓜：蔓趴在地上，卷须缠着杂草",
                 "teacher": "问「趴着长会碰到什么麻烦」，把学生说的写在黑板上",
                 "student": "说出 2 条麻烦，如瓜贴地烂、叶子叠在一起"},
                {"name": "示范·8 字扣",
                 "place": "classroom", "minutes": 10,
                 "activity": "教师在竹竿上示范：绳绕竿一圈、绕茎一圈，交叉点落在竿与茎之间，两圈之间留一指空隙",
                 "teacher": "强调绳不贴茎、不勒紧；勒出印子会挡住往上送的水和养分",
                 "student": "空手跟做 2 遍，边做边说顺序"},
                {"name": "基地操作·绑 4 处",
                 "place": "field", "minutes": 18,
                 "activity": "每组 2 根竹竿、1 株黄瓜，从下往上每 3—4 节绑一处，共绑 4 处",
                 "teacher": "只在下午绑（早晨茎脆容易折）；绳头留 10 cm，方便下周松绑",
                 "student": "绑完自查：每个扣都能塞进一根手指才算合格"},
                {"name": "整理·互查与记录",
                 "place": "classroom", "minutes": 7,
                 "activity": "两人一组互查 4 个绑点：有没有勒痕、有没有绑到卷须上",
                 "teacher": "挑一处绑在卷须上的让大家看，问下周卷须长长了会怎样",
                 "student": "填自查表，写一条下次要改的"},
            ],
            "key_points": ["8 字扣：两圈交叉在竿与茎之间", "留一指空隙，不勒出印子", "每 3—4 节绑一处"],
            "difficult_points": ["直接把茎和竿一起缠紧", "把卷须当茎绑上去"],
            "materials": ["竹竿（每组 2 根）", "麻绳（教师剪成 40 cm）", "软尺"],
            "safety": "竹竿尖端朝下插；绳不绕颈；麻绳由教师剪，学生不用剪刀。",
            "board": ["8 字扣：绕竿一圈 + 绕茎一圈，交叉在两圈之间", "能塞进一根手指 ＝ 合格"],
        },
        "4": {
            "title": "搭架与不搭架：只改一个条件",
            "kp": ["SCI-5-6-04", "MAT-5-6-01", "MAT-5-6-02"],
            # 3：本课时原有两条，加一条「用平均数比两块地」的复习目标。
            # 这条不是新内容——基地测量那一步本来就要「每株量 3 次取平均」，
            # 只是过去算完没落到目标上，于是 6 道平均数题挂在本课题却没人教。
            "obj_limit": 3,
            "phases": [
                {"name": "导入·同一天的两块地",
                 "place": "classroom", "minutes": 6,
                 "activity": "看同一天拍的两块地：一块上了架，一块还趴着",
                 "teacher": "问「要比什么，才算比出搭架的作用」",
                 "student": "说出要比的量：株高、结瓜数、叶子多少"},
                {"name": "设计·只改一个条件",
                 "place": "classroom", "minutes": 12,
                 "activity": "四人一组写方案：改什么、不变什么、每周量什么、每株量几次",
                 "teacher": "追问「土、水、苗龄一样吗」，把学生漏掉的不变量补进表里",
                 "student": "填方案表 4 栏，组间交换挑错"},
                {"name": "基地测量·第一周数据",
                 "place": "field", "minutes": 14,
                 "activity": "两块地各选 5 株，量株高、数结瓜数，每株量 3 次取平均",
                 "teacher": "示范从土面量到最高点；提醒不拉扯植株，量完把蔓放回原处",
                 "student": "算出平均数，填进小组表"},
                {"name": "绘图与归纳",
                 "place": "classroom", "minutes": 8,
                 "activity": "把两组数据画在同一张折线图上，横轴日期、纵轴株高",
                 "teacher": "强调两条线要一眼分得开，图例必须写；折线比柱子更能看出「一周一周怎么变」",
                 "student": "交一张双线折线图，写一句结论"},
            ],
            "key_points": ["只改「搭架」这一个条件", "每株量 3 次取平均", "一图两线，图例写清"],
            "difficult_points": ["同时换了架高与绑蔓方式", "横轴写成「第几次」而不是日期"],
            "materials": ["软尺", "记录表", "方格纸", "彩笔"],
            "safety": "两块地来回走沿田埂；不跨畦沟；量完把蔓放回原处。",
            "board": ["改：搭架 / 不搭架　　不变：土、水、苗龄、株数", "一图两线：横轴日期，纵轴株高（cm）"],
        },
    },
    "period_objectives": {
        "1": {"kp_codes": ["SCI-5-6-01"], "note": "一节课只解决「怎么认出雌花」这一条"},
        "2": {"kp_codes": ["SCI-5-6-02"], "note": "接上一课时的授粉，落到「子房长大」"},
        "3": {"kp_codes": ["LAB-5-6-01"], "note": "劳动目标：8 字扣，手上过关"},
        "4": {"kp_codes": ["SCI-5-6-04", "MAT-5-6-01", "MAT-5-6-02"],
              "note": "对照实验、折线图与平均数同课：折线图看趋势、平均数给出一个可比的数，"
                      "两条数学目标都是「说清两块地差多少」的工具"},
    },
    "task_cards": [
        {
            "seq": 1,
            "title": "数花：一垄上雌花雄花各几朵",
            "kp_codes": ["SCI-5-6-01"],
            "minutes": 25,
            "materials": ["记录表", "铅笔", "组号牌"],
            "safety_note": "只数不摘；不踩畦埂；进地前教师点名，出地再点一次",
            "done_criteria": "数满 10 朵刚开的花，分别记下带小瓜与不带小瓜的朵数，两数相加等于 10",
            "steps": [
                "认领本组 3 株，记下从第几节数到第几节",
                "找刚开的花：花瓣张开、颜色鲜黄",
                "看花下面有没有小黄瓜，有记「雌」，没有记「雄」",
                "数满 10 朵，把两个数相加核对是否等于 10",
            ],
            "record_hint": "两列表：带小瓜／不带小瓜；备注写清雄花是不是一簇好几朵",
            "tier": "base",
        },
        {
            "seq": 2,
            "title": "给雌花授粉，挂上写了日期的牌",
            "kp_codes": ["SCI-5-6-01", "SCI-5-6-02"],
            "minutes": 30,
            "materials": ["当天开的雄花", "纸牌", "铅笔", "细绳（教师发放）"],
            "safety_note": "只摘多余雄花；抹粉后不揉眼睛；花粉过敏者戴口罩",
            "done_criteria": "给 2 朵雌花完成授粉，每朵挂 1 个写有日期与组号的纸牌",
            "steps": [
                "挑当天刚开的雄花，去掉花瓣，露出花药",
                "找到雌花柱头：花朵中间那一点，比雄花粗",
                "把花药轻轻抹在柱头上，抹 2 下，不戳",
                "在雌花花柄上挂纸牌，写日期与组号",
                "记下这 2 朵在植株上的节位，下周回来看",
            ],
            "record_hint": "记「节位—日期—是否坐住」三列，下一课时补第三列",
            "tier": "base",
        },
        {
            "seq": 3,
            "title": "8 字扣绑蔓，绑 4 处",
            "kp_codes": ["LAB-5-6-01"],
            "minutes": 30,
            "materials": ["竹竿（每组 2 根）", "麻绳（教师剪成 40 cm）", "软尺"],
            "safety_note": "竹竿尖端朝下插；绳不绕颈；麻绳由教师剪，学生不用剪刀",
            "done_criteria": "绑 4 处，每处都能塞进一根手指，茎上没有勒痕",
            "steps": [
                "把竹竿插在离茎 10 cm 处，插深到不晃",
                "绳头先绕竿一圈，再绕茎一圈",
                "让两圈的交叉点落在竿与茎之间，轻轻抽紧",
                "打一个活结，绳头留 10 cm",
                "四个绑点绑完，用一根手指逐个试松紧",
            ],
            "record_hint": "画 4 个点，标上第几节；勒痕那一处画叉，写下次怎么改",
            "tier": "base",
        },
        {
            "seq": 4,
            "title": "搭架对照：两块地、一张双线折线图",
            "kp_codes": ["SCI-5-6-04", "MAT-5-6-01"],
            "minutes": 40,
            "materials": ["软尺", "记录表", "方格纸", "彩笔"],
            "safety_note": "两块地来回走沿田埂；不跨畦沟；量完把蔓放回原处",
            "done_criteria": "两组各 5 株、每株量 3 次取平均；一张图上两条折线，图例与横纵轴标注齐全",
            "steps": [
                "确定两块地：一块已上架、一块仍趴着，其余条件写下来核对",
                "每块地选 5 株，挂组号牌",
                "每周量株高：从土面量到最高点，每株 3 次",
                "算出每株平均数，再算 5 株的平均",
                "把两组平均数画进同一张折线图，横轴日期、纵轴株高（cm）",
                "在图下写一句结论，说明哪条线长得快",
            ],
            "record_hint": "竖轴 0—150 cm，每 10 cm 一格；两条线用两种颜色，图例写「上架／未上架」",
            "tier": "challenge",
        },
    ],
}


# ----------------------------------------------------------------------
# 3-4 学段草案
# ----------------------------------------------------------------------
# 3-4 只做「看见—说出—记下来」，不讲机制（向触性、导管筛管一律不出现）。
# 挂 4 个知识点；`SCI-3-4-02`（水、阳光、空气）与「搭架」关系不直接，没进目标卡。
# 2026-12-05：原第 2 课时「卷须：它自己找竿子」连同 6 道题整块并入 7-9 的
# `BIO-7-9-04`（3~4 学段课标无「向性/缠绕」要求，只在 7-9 的 7.1）。3-4 因此
# 从 3 课时 4 个目标变为 2 课时 3 个目标。
_DRAFT_34 = {
    "change_note": "原第 2 课时「卷须：它自己找竿子」与 6 道题已整块并入 7-9 的 "
                   "BIO-7-9-04（3~4 学段课标无「向性/缠绕」要求，只在 7-9 的 7.1）",
    "card": {
        "band": "3-4",
        "main_subject": "science",
        "aux_subjects": ["labor"],
        "periods": 2,
        "curriculum_refs": ["5.4", "课程目标·3~4学段·探究实践",
                            "劳动课标·第二学段·农业生产劳动"],
        "objectives": [
            {"verb": "指认",
             "content": "黄瓜的根、茎、叶、花、果，说出它们各长在植株的什么位置",
             "kp_code": "SCI-3-4-01"},
            {"verb": "记录",
             "content": "用图画和符号记下三天里茎长到第几节、展开的叶子多了几片",
             "kp_code": "SCI-3-4-03"},
            {"verb": "辨认",
             "content": "竹竿和麻绳两样农具，说出拿、插、放时要注意什么",
             "kp_code": "LAB-3-4-01"},
        ],
        "key_points": [
            "根在土里、茎立着、叶长在茎上、花在叶边、果在花后面",
            "卷须会缠住竿子，它不是叶子——只看到会缠，不问为什么",
            "图画加符号的记录方式：到第几节、展开的叶子几片",
            "竹竿尖端朝下插，绳子不绕脖子",
        ],
        "difficult_points": [
            "把卷须当成一片叶子，分不清它和叶",
            "记录只画不看：画的和地里那株对不上",
        ],
        "field_activity": "指认一株黄瓜的五个部分；数这株长到第几节、展开的叶子有几片；插竹竿拴麻绳；连记三天",
        "assessment_note": "植株五个部分的标注图 1 张 + 三天记录表 1 份 + 插竿操作过关（竿不晃、绳不松）",
    },
    "period_design": {
        "_defaults": {
            "board": [
                "根（土里）· 茎（立着）· 叶（在茎上）· 花（在叶边）· 果（在花后面）",
                "卷须 = 会缠住竿子的小手，不是叶子",
            ],
            "materials": ["记录纸", "铅笔", "蜡笔", "放大镜", "竹竿", "麻绳（教师剪好）"],
            "safety": "只在田埂与畦面走，不踩畦埂；竹竿尖端朝下插，不举高；"
                      "麻绳由教师剪，不绕颈、不甩绳；摸茎上的小刺要轻。",
        },
        "1": {
            "title": "一株黄瓜上有哪五样东西",
            "kp": ["SCI-3-4-01"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·整株端上来",
                 "place": "classroom", "minutes": 5,
                 "activity": "教师端一株连根带土的黄瓜放在桌上，先不说名称，请学生指「你认识哪些部分」",
                 "teacher": "把学生说的词照原话写在黑板左边：胡子、小棍、黄花花",
                 "student": "指一指、说一说，能说几个说几个"},
                {"name": "基地活动·在真的黄瓜上找",
                 "place": "field", "minutes": 18,
                 "activity": "每组认领 1 株，从上往下找：叶、花、果、茎，最后扒开土看根",
                 "teacher": "示范轻摸茎上的小刺；提醒根不要拔出来，只扒开一侧的土看",
                 "student": "每找到一样就在记录纸上打一个勾，并写下它长在哪儿"},
                {"name": "整理·贴上名称",
                 "place": "classroom", "minutes": 10,
                 "activity": "把五样东西画在记录纸的植株图上，贴上名称卡",
                 "teacher": "只纠位置不纠画法：果长在花的后面（花谢的地方）",
                 "student": "贴完名称，同桌互相指一遍"},
                {"name": "归纳·一句话说清位置",
                 "place": "classroom", "minutes": 7,
                 "activity": "补成一句话「根在＿＿，茎在＿＿，叶长在＿＿，花在＿＿，果在＿＿」",
                 "teacher": "板书五个位置；把「卷须算不算叶子」留在黑板右下角",
                 "student": "说一句完整的话，猜一猜卷须是什么"},
            ],
            "key_points": ["五个部分的名称", "五个部分各长在哪儿"],
            "difficult_points": ["把卷须当成叶子", "以为果长在根上（土里）"],
            "materials": ["每组 1 株黄瓜（不拔出根）", "记录纸", "名称卡", "放大镜"],
            "safety": "只扒开一侧的土看根，不拔株；摸茎要轻，小刺会扎手。",
            "board": ["根·茎·叶·花·果", "果长在花谢的位置"],
        },
        "2": {
            "title": "插一根竿，连记三天",
            "kp": ["LAB-3-4-01", "SCI-3-4-03"],
            "obj_limit": 2,
            "phases": [
                {"name": "导入·怎么才记得住",
                 "place": "classroom", "minutes": 5,
                 "activity": "看两张不同日期的照片，问「不拍照的话，怎么才记得住它变了」",
                 "teacher": "引出记录表：要记什么、记在哪一列",
                 "student": "说出要记的：长到第几节了、叶子多了几片"},
                {"name": "基地操作·插竿与拴绳",
                 "place": "field", "minutes": 18,
                 "activity": "每组插 1 根竹竿（离茎 10 cm），用麻绳在竿上系一个活结，把茎轻轻靠上去",
                 "teacher": "示范插竿：尖端朝下、插到不晃；绳由教师剪好发放，学生只系不解",
                 "student": "两人合作：一人扶竿一人系绳，系完摇一摇竿，不晃才算好"},
                {"name": "整理·画好记录表",
                 "place": "classroom", "minutes": 12,
                 "activity": "画三列记录表：日期 / 茎到第几节 / 展开的叶片数，填上今天这一行",
                 "teacher": "示范用符号：○ 表示没有，● 表示 1；卷须绕住的就在备注格画个圈，没有就写 ○",
                 "student": "画表、填第一行，写上三天后要记的日期"},
                {"name": "约定·三天后再来",
                 "place": "classroom", "minutes": 5,
                 "activity": "全班对表：三天后同一时间在同一株上再记一次",
                 "teacher": "把日期写在黑板角上；提醒中间不要动竿、不要揪卷须",
                 "student": "在记录表上写下下次的日期"},
            ],
            "key_points": ["竹竿插在离茎 10 cm 处，插到不晃", "用符号记录，比写字快", "三天同一时间再记"],
            "difficult_points": ["竿插得离茎太近，伤到根", "记录表列数不够，三天后没地方写"],
            "materials": ["竹竿（每组 1 根）", "麻绳（教师剪成 30 cm）", "记录纸", "蜡笔"],
            "safety": "竹竿尖端朝下插，不举高、不对人；麻绳不绕颈；系绳时手指离活结远一点。",
            "board": ["插竿：离茎 10 cm，插到不晃", "记录三列：日期 / 到第几节 / 叶片数"],
        },
    },
    "period_objectives": {
        "1": {"kp_codes": ["SCI-3-4-01"], "note": "只要求指认与说位置，不要求说作用"},
        "2": {"kp_codes": ["LAB-3-4-01", "SCI-3-4-03"],
              "note": "插竿与记录同课：竿插好了才有东西可记"},
    },
    "task_cards": [
        {
            "seq": 1,
            "title": "认五样：根茎叶花果",
            "kp_codes": ["SCI-3-4-01"],
            "minutes": 25,
            "materials": ["记录纸", "名称卡", "放大镜"],
            "safety_note": "只扒开一侧的土看根，不拔株；摸茎要轻",
            "done_criteria": "五样全部找到并贴上名称卡，位置指对（果在花谢处）",
            "steps": [
                "从上往下看：先找叶，再找花和果",
                "顺茎往下摸，摸到小刺就说明这是茎",
                "扒开一侧的土，看白色的根",
                "把五张名称卡贴到记录纸的植株图上",
                "同桌互相指一遍，指错就换回来",
            ],
            "record_hint": "植株图画大一点，五样都留出贴卡片的位置",
            "tier": "base",
        },
        {
            "seq": 2,
            "title": "插一根竿，系一个活结",
            "kp_codes": ["LAB-3-4-01"],
            "minutes": 30,
            "materials": ["竹竿（每组 1 根）", "麻绳（教师剪成 30 cm）"],
            "safety_note": "竹竿尖端朝下插，不举高、不对人；麻绳不绕颈；绳由教师剪",
            "done_criteria": "竿插在离茎 10 cm 处、摇一摇不晃；活结系好，茎能靠上去不掉",
            "steps": [
                "量一量：竿离茎大约一拃（10 cm）",
                "尖端朝下，双手扶着往下插，插到不晃",
                "拿教师发的麻绳，在竿上系一个活结",
                "把茎轻轻靠到竿边，绳绕一圈，不勒紧",
                "摇一摇竿，晃就再插深一点",
            ],
            "record_hint": "在记录纸上画竿与茎的位置，标上 10 cm",
            "tier": "base",
        },
        {
            "seq": 3,
            "title": "连记三天：茎到第几节、叶子多了几片",
            "kp_codes": ["SCI-3-4-03"],
            "minutes": 20,
            "materials": ["记录表", "蜡笔"],
            "safety_note": "不踩畦埂；不揪卷须、不动竹竿",
            "done_criteria": "三天各记一行，共三行；每行都有日期、茎到第几节、展开的叶片数；"
                             "已抽卷须的组在备注格加记圈数，没有的写 ○",
            "steps": [
                "第一天：记下日期，数茎长到第几节",
                "数一数展开的叶子有几片（只数完全展开的，卷着的芽不算）",
                "已经抽出卷须的，看它缠住了什么、绕了几圈，写在备注格；没有就不写",
                "第二、三天同一时间再来，重复上面三步",
                "三天记完，比一比哪一天长得最多",
            ],
            "record_hint": "三行表：日期 / 到第几节 / 叶片数（卷须圈数记在备注，有则记）",
            "tier": "base",
        },
    ],
}


# ----------------------------------------------------------------------
# 7-9 学段草案
# ----------------------------------------------------------------------
# 7-9 进机制：向触性、导管与筛管、源库、方差。目标 5 条 / 4 课时（上限是课时 +1）。
# `BIO-7-9-04`（茎的向性与支撑结构）同样是候选知识点、条目号为空，
# 向触性这条目标因此被闸拦下——这是本轮最实的一处阻塞，不绕开。
_DRAFT_79 = {
    "change_note": "2026-12-05 接收原 3-4 的 6 道卷须题（BIO-7-9-04 现共 12 道），"
                   "课时与目标不变：第 1 课时「卷须为什么会绕」原本就覆盖此主题",
    "card": {
        "band": "7-9",
        "main_subject": "biology",
        "aux_subjects": ["math", "chinese"],
        "periods": 4,
        "curriculum_refs": ["4.2.1、4.2.2", "4.3.3",
                            "数学课标·第四学段·统计与概率·抽样与数据分析·(5)",
                            "语文课标·第四学段·实用性阅读与交流·(1)"],
        "objectives": [
            {"verb": "解释",
             "content": "卷须接触支架后，接触侧细胞伸长变慢、对侧变快，所以卷须弯向支架缠绕",
             "kp_code": "BIO-7-9-04"},
            {"verb": "说明",
             "content": "绑蔓过紧会压扁导管与筛管，水和有机物运不动，上部叶片与幼瓜先受影响",
             "kp_code": "BIO-7-9-02"},
            {"verb": "分析",
             "content": "搭架后受光面积变大、源到库的运输距离变化，对单株产量意味着什么",
             "kp_code": "CROSS-7-9-01"},
            {"verb": "计算并比较",
             "content": "两组株高的平均数与方差，用离散程度判断长势是否整齐",
             "kp_code": "MAT-7-9-01"},
            {"verb": "撰写",
             "content": "一份含原始数据、图表与结论的搭架对照观察报告",
             "kp_code": "CHN-7-9-01"},
        ],
        "key_points": [
            "向触性：接触侧伸长受抑、对侧伸长，卷须因此缠绕",
            "导管运水和无机盐（向上），筛管运有机物（上下双向）",
            "勒紧 = 压扁输导组织，先伤幼瓜与上部叶",
            "源（叶）—库（瓜）关系：受光变好，源变强",
            "方差衡量长势整齐度，平均数只说明高低",
        ],
        "difficult_points": [
            "把卷须缠绕说成「有意识地去抓」",
            "以为绑得越紧越稳，看不出勒痕是伤害",
            "只用平均数比较两块地，忽略离散程度",
        ],
        "field_activity": "标记卷须 10 分钟内弯曲角度；红墨水染茎看导管；8 字扣与勒紧对照观察 3 天；摘叶与留叶对比测单株产量；两组株高求平均与方差",
        "assessment_note": "观察报告 1 份（含方差计算与图表）+ 卷须弯曲记录表 1 份 + 绑蔓操作过关",
    },
    "period_design": {
        "_defaults": {
            "board": [
                "向触性：接触侧伸长↓、对侧伸长↑ → 卷须缠绕",
                "导管（水、无机盐，向上）／筛管（有机物，双向）",
                "勒紧 = 压扁输导组织 → 上部叶与幼瓜先黄",
            ],
            "materials": ["刻度尺", "量角器", "记号笔", "红墨水", "刀片（教师用）",
                          "显微镜", "载玻片", "方格纸"],
            "safety": "刀片只由教师使用，学生不碰；红墨水不入口、不甩；"
                      "显微镜搬运双手托底；田间操作沿田埂走，不跨畦沟。",
        },
        "1": {
            "title": "卷须为什么会绕",
            "kp": ["BIO-7-9-04"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·先看现象再解释",
                 "place": "classroom", "minutes": 6,
                 "activity": "看一段卷须 30 秒内绕上竹竿的延时视频，先描述看到的顺序",
                 "teacher": "只让学生描述「先碰到、再弯、再绕」，不急着给名词",
                 "student": "按顺序说出三步"},
                {"name": "基地观察·标记与计时",
                 "place": "field", "minutes": 18,
                 "activity": "选 5 根刚碰到竹竿的卷须，用记号笔在接触点做标记，每 2 分钟记一次弯曲角度",
                 "teacher": "示范用量角器贴着卷须量；提醒不硬掰，等它自己弯",
                 "student": "填表：时间 / 角度 / 弯向哪一侧"},
                {"name": "分析·哪一侧长得快",
                 "place": "classroom", "minutes": 12,
                 "activity": "把角度数据画成折线，讨论「弯的一侧是伸长快还是慢」",
                 "teacher": "追问：如果两侧一样快，会弯吗？引出接触侧伸长受抑",
                 "student": "画折线，写一句「弯向＿＿侧，说明＿＿侧伸长慢」"},
                {"name": "归纳·给机制一个名字",
                 "place": "classroom", "minutes": 4,
                 "activity": "给出术语「向触性」，与向光性对比",
                 "teacher": "板书定义；强调这是反应，不是「有意识去抓」",
                 "student": "用自己的话复述一遍，纠正「它想抓住」的说法"},
            ],
            "key_points": ["接触侧伸长慢、对侧快", "向触性 ≠ 有意识", "用角度数据说话"],
            "difficult_points": ["凭感觉说「它抓住竿子」，讲不出细胞层面的差异"],
            "materials": ["量角器", "记号笔", "记录表", "秒表"],
            "safety": "不硬掰卷须；蹲下操作注意身后；工具用完归还。",
            "board": ["接触 → 接触侧伸长↓ → 弯向支架", "向触性（thigmotropism）"],
        },
        "2": {
            "title": "勒紧一圈会怎样：导管与筛管",
            "kp": ["BIO-7-9-02"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·两道勒痕",
                 "place": "classroom", "minutes": 6,
                 "activity": "看两张照片：一处 8 字扣、一处勒出深印，问「哪一处上面先黄」",
                 "teacher": "把学生判断写在黑板上，作为待验证的预测",
                 "student": "做出预测并说理由"},
                {"name": "实验·红墨水染茎",
                 "place": "classroom", "minutes": 18,
                 "activity": "教师把带叶的黄瓜茎下端插入红墨水 20 分钟，学生横切、纵切，用放大镜与显微镜找染红的位置",
                 "teacher": "刀片由教师切；示范横切要薄；提示红色在木质部（导管）",
                 "student": "画横切面，标出染红的圈在哪一层"},
                {"name": "基地验证·松紧对照",
                 "place": "field", "minutes": 10,
                 "activity": "同一株上两处：一处 8 字扣、一处故意勒紧（课后观察 3 天）",
                 "teacher": "说明这是短时对照，3 天后必须松绑；不在主茎上做",
                 "student": "挂两个牌，记下位置与日期"},
                {"name": "归纳·把机制说圆",
                 "place": "classroom", "minutes": 6,
                 "activity": "用「导管／筛管／压扁／运不动」四个词连成一句因果链",
                 "teacher": "补一句：先黄的是上部叶与幼瓜，因为它们在运输的末端",
                 "student": "写出一条完整因果链"},
            ],
            "key_points": ["导管在木质部、运水和无机盐", "筛管在韧皮部、运有机物", "勒紧压扁输导组织"],
            "difficult_points": ["把导管与筛管的位置记反", "以为勒紧只是「不好看」"],
            "materials": ["红墨水", "刀片（教师用）", "显微镜", "载玻片", "放大镜"],
            "safety": "刀片只由教师使用；红墨水不入口、不甩；显微镜双手托底搬运。",
            "board": ["木质部 → 导管 → 水与无机盐（向上）", "韧皮部 → 筛管 → 有机物（双向）"],
        },
        "3": {
            "title": "搭架、受光与源库",
            "kp": ["CROSS-7-9-01"],
            "obj_limit": 1,
            "phases": [
                {"name": "导入·两株的叶片",
                 "place": "field", "minutes": 8,
                 "activity": "在上架与趴地两株上各取 3 片同位叶，比较叶面积与受光姿态",
                 "teacher": "提醒摘叶要挑老叶、每株不超过 2 片；量叶长宽算面积",
                 "student": "记下 6 片叶的长与宽，算出近似面积"},
                {"name": "分析·源与库",
                 "place": "classroom", "minutes": 14,
                 "activity": "画一张「叶（源）→ 茎 → 瓜（库）」的运输示意图，标出搭架改变了哪一段",
                 "teacher": "追问：叶子被遮住一半，源变强还是变弱？瓜多了，库会不会不够？",
                 "student": "补全示意图，写出两处变化"},
                {"name": "定量·摘叶对照",
                 "place": "field", "minutes": 12,
                 "activity": "设 3 组：不摘叶、摘 1/3 老叶、摘 2/3 老叶，各 2 株，记坐瓜数与单瓜重",
                 "teacher": "强调只摘老叶、保留功能叶；一组只改一个量",
                 "student": "挂牌、记录初始坐瓜数"},
                {"name": "归纳·产量怎么来的",
                 "place": "classroom", "minutes": 6,
                 "activity": "把「受光→源强→运输→库」写成一条链，讨论搭架在哪一环起作用",
                 "teacher": "点明：搭架不是直接让瓜变大，是让源变强、病害变少",
                 "student": "写一句结论，指出证据是哪几个数"},
            ],
            "key_points": ["源是叶、库是瓜", "搭架改善受光，源变强", "摘叶过度会削弱源"],
            "difficult_points": ["以为「搭架 = 直接增产」，说不出中间环节"],
            "materials": ["刻度尺", "记录表", "挂牌"],
            "safety": "只摘老叶、每株不超过 2 片；不跨畦沟；挂牌不系在生长点。",
            "board": ["源（叶）→ 运输 → 库（瓜）", "搭架改的是「源」这一端"],
        },
        "4": {
            "title": "方差与观察报告",
            "kp": ["MAT-7-9-01", "CHN-7-9-01"],
            "obj_limit": 2,
            "phases": [
                {"name": "导入·两块地谁更整齐",
                 "place": "classroom", "minutes": 8,
                 "activity": "给两组株高数据（平均数相同、离散不同），问「哪块地长势更整齐」",
                 "teacher": "先让学生凭感觉判断，再引出需要一个数来量「散不散」",
                 "student": "说出判断与理由"},
                {"name": "计算·平均数与方差",
                 "place": "classroom", "minutes": 14,
                 "activity": "用自己组的数据算平均数与方差，两组对比",
                 "teacher": "示范一遍离差平方和的算法；强调方差单位是 cm²，不好直接说「差几厘米」",
                 "student": "算出两个方差，填进对比表"},
                {"name": "写作·报告的骨架",
                 "place": "classroom", "minutes": 12,
                 "activity": "按「问题—方法—数据—结论—误差」五段搭骨架，先写小标题与图表位置",
                 "teacher": "发一份写坏的报告（只有结论、没有数据）；让学生指出缺什么",
                 "student": "搭好五段骨架，把图表贴到指定位置"},
                {"name": "互评·交换挑错",
                 "place": "classroom", "minutes": 6,
                 "activity": "两人交换骨架，按「结论有没有数据支撑」互评一条",
                 "teacher": "收集典型问题投影：结论写了「明显增产」却无数字",
                 "student": "写一条互评意见，回去补数据"},
            ],
            "key_points": ["方差衡量离散程度", "结论必须有数据支撑", "报告五段：问题—方法—数据—结论—误差"],
            "difficult_points": ["平均数相同就断定「一样好」", "结论写成感受而不是数据"],
            "materials": ["计算器", "方格纸", "报告纸"],
            "safety": "计算器不抛掷；报告纸与田间记录分开保管，避免沾水。",
            "board": ["方差 = 离差平方的平均（cm²）", "报告五段：问题·方法·数据·结论·误差"],
        },
    },
    "period_objectives": {
        "1": {"kp_codes": ["BIO-7-9-04"], "note": "机制课：先有角度数据，再给术语"},
        "2": {"kp_codes": ["BIO-7-9-02"], "note": "从勒痕到输导组织，落到绑蔓的操作规范"},
        "3": {"kp_codes": ["CROSS-7-9-01"], "note": "源库关系：搭架不直接增产，改的是源"},
        "4": {"kp_codes": ["MAT-7-9-01", "CHN-7-9-01"],
              "note": "方差与报告同课：算出来的数就是报告里要用的证据"},
    },
    "task_cards": [
        {
            "seq": 1,
            "title": "卷须弯曲计时：10 分钟 5 个角度",
            "kp_codes": ["BIO-7-9-04"],
            "minutes": 35,
            "materials": ["量角器", "记号笔", "记录表", "秒表"],
            "safety_note": "不硬掰卷须；蹲下操作注意身后；工具用完归还",
            "done_criteria": "5 根卷须各记 5 个时间点的角度，折线画出来能看出弯向哪一侧",
            "steps": [
                "选 5 根刚碰到竹竿的卷须，在接触点做记号",
                "每 2 分钟量一次卷须与竿的夹角",
                "记下弯的方向（顺时针 / 逆时针）",
                "把 5 组数据画成折线",
                "写一句：弯向哪一侧、说明哪一侧伸长慢",
            ],
            "record_hint": "横轴时间 0—10 分钟，纵轴角度 0—90°；5 根用 5 种颜色",
            "tier": "base",
        },
        {
            "seq": 2,
            "title": "红墨水染茎：找到导管",
            "kp_codes": ["BIO-7-9-02"],
            "minutes": 35,
            "materials": ["红墨水", "刀片（教师用）", "显微镜", "载玻片", "放大镜"],
            "safety_note": "刀片只由教师使用，学生不碰；红墨水不入口、不甩",
            "done_criteria": "横切面图上标出染红那一圈的层位，并能说出它运什么",
            "steps": [
                "把带叶茎下端插入红墨水 20 分钟",
                "教师切薄片，学生取片放到载玻片上",
                "先放大镜看，再显微镜看，找染红的管",
                "画横切面：外层、染红的一圈、中心",
                "标注：染红的一圈是木质部里的导管",
            ],
            "record_hint": "画三个同心区域，用红色铅笔涂染红的那一圈",
            "tier": "base",
        },
        {
            "seq": 3,
            "title": "松紧对照：8 字扣 vs 勒紧",
            "kp_codes": ["BIO-7-9-02"],
            "minutes": 30,
            "materials": ["麻绳（教师剪好）", "挂牌", "刻度尺"],
            "safety_note": "勒紧只做在侧枝上，3 天后必须松绑；不在主茎做",
            "done_criteria": "两处各挂一牌，记下位置、日期与初始茎粗；3 天后能量出差异",
            "steps": [
                "在同一株上选两处高度相近的侧枝",
                "一处 8 字扣（能塞进一指），一处系紧",
                "各挂一牌写明「松 / 紧」与日期",
                "量两处茎粗作为初始值",
                "3 天后复测，记录叶片颜色与茎粗变化",
            ],
            "record_hint": "表：位置 / 处理 / 初始茎粗 / 3 天后茎粗 / 叶片颜色",
            "tier": "base",
        },
        {
            "seq": 4,
            "title": "源库对照与方差：一份能被人挑错的报告",
            "kp_codes": ["CROSS-7-9-01", "MAT-7-9-01", "CHN-7-9-01"],
            "minutes": 40,
            "materials": ["计算器", "方格纸", "报告纸", "挂牌"],
            "safety_note": "只摘老叶、每株不超过 2 片；不跨畦沟；挂牌不系在生长点",
            "done_criteria": "三组各 2 株的数据齐全；两个方差算对；报告五段齐全且结论有数字",
            "steps": [
                "设三组：不摘叶、摘 1/3 老叶、摘 2/3 老叶",
                "每组 2 株挂牌，记初始坐瓜数与单瓜重",
                "一周后复测，算各组平均数与方差",
                "画一张柱形图对比三组单瓜重，图注写清样本数",
                "按五段写报告，结论里必须出现具体数字",
                "与邻组交换，按「结论有无数据支撑」互评一条",
            ],
            "record_hint": "方差保留两位小数；样本只有 2 株，报告里要写明「样本小，结论仅供参考」",
            "tier": "challenge",
        },
    ],
}


# ----------------------------------------------------------------------
# 组装与校验
# ----------------------------------------------------------------------
_DRAFTS = {"3-4": _DRAFT_34, "5-6": _DRAFT_56, "7-9": _DRAFT_79}


def _draft(band: str, draft: dict = None) -> dict:
    if draft is not None:
        return draft
    if band not in _DRAFTS:
        raise SystemExit(f"没有 {band} 的草案；现有 {sorted(_DRAFTS)}")
    return _DRAFTS[band]
def _tomato() -> dict:
    return ft._load(TOM)


def build_doc(band: str = "5-6", draft: dict = None) -> dict:
    """整份文档：本学段用草案，其余两学段借番茄的已批准内容当底座。

    借来的内容**只用于校验**，不进入任何落盘文件；它保证 `validate_doc()`
    不会因为「另外两个学段是空的」把本学段的问题淹掉。
    """
    src = _tomato()
    d = _draft(band, draft)
    doc = {
        "meta": {"version": "v0.5-fill", "content_status": "filled",
                 "filled_by": "", "filled_at": "",
                 "note": "学段草案校验用的临时文档，不落盘"},
        "topic": {"code": CODE, "name": "黄瓜搭架与攀援生长",
                  "name_status": "confirmed", "crop": "黄瓜",
                  "reviewed_by": [], "reviewed_at": ""},
        "cards": copy.deepcopy(src["cards"]),
        "period_design": copy.deepcopy(src["period_design"]),
        "period_objectives": copy.deepcopy(src["period_objectives"]),
        "task_cards": copy.deepcopy(src["task_cards"]),
        "kp_additions": [],
        "kp_map_additions": [],
    }
    i = BAND_IDX[band]
    doc["cards"][i] = copy.deepcopy(d["card"])
    doc["period_design"][band] = copy.deepcopy(d["period_design"])
    doc["period_objectives"][band] = copy.deepcopy(d["period_objectives"])
    doc["task_cards"][band] = copy.deepcopy(d["task_cards"])
    return doc


def _split(problems: list, band: str) -> tuple:
    """把官方结论拆成「本学段」与「全课题级」。

    `cards[i]` 这种按序号走的占位扫描也要归到本学段，否则本学段留了占位
    却记到「全课题级」名下，看起来像与己无关。
    """
    i = BAND_IDX[band]
    mine, other = [], []
    for p in problems:
        s = str(p)
        if s.startswith(band):
            mine.append(s)
        elif s.startswith(f"cards[{i}]") or f".{band}[" in s or f".{band}." in s:
            mine.append(s.replace(f"cards[{i}]", f"{band} 目标卡"))
        else:
            other.append(s)
    return mine, other


def check_band(band: str = "5-6", draft: dict = None,
               bank: list = None) -> dict:
    """只看一个学段。返回 problems（硬拦）/ infos（提醒）/ short（题量不足）。"""
    doc = build_doc(band, draft)
    kp = ft.kp_index()
    raw = ft.validate_doc(doc, CODE, kp=kp,
                          bank=bank if bank is not None else ft._load(ft.BANK_PATH)["questions"])
    mine, other = _split(raw, band)
    infos = []

    # 「引用的知识点还没标课标条目号」不是内容写错，是等人补 kp 表。
    # 混在硬拦里会让人以为草案要重写；单列出来，指向那一个动作。
    blocked = [p for p in mine if "尚未标注课标条目号" in p]
    mine = [p for p in mine if "尚未标注课标条目号" not in p]

    d = _draft(band, draft)
    # 语境闸：黄瓜的学段草案里出现番茄，说明是从番茄那份直接改的，容易留下串味
    blob = json.dumps(d, ensure_ascii=False)
    for word in ("番茄", "子房发育成果实（番茄）"):
        if word in blob:
            infos.append(f"草案里出现「{word}」，黄瓜学段不该有这处语境")

    # 课标条目号的两种欠账：空的（阻塞）与非数字的（领域名，要换真条目号）
    ref_blank, ref_soft = [], []
    for k in [o.get("kp_code") for o in (d.get("card") or {}).get("objectives") or []]:
        row = kp.get(k) or {}
        ref = str(row.get("curriculum_ref") or "")
        if not ref:
            ref_blank.append(f"{k}（{row.get('name','')}）")
        elif not __import__("re").match(r"^\d+(\.\d+)*$", ref):
            ref_soft.append(f"{k}（{row.get('name','')}）→ 现填「{ref}」")
    ref_blank = list(dict.fromkeys(ref_blank))
    ref_soft = list(dict.fromkeys(ref_soft))

    # 课时分钟核对：一课时 40 分钟，多了就是压堂
    pd = d.get("period_design") or {}
    entries = {k: v for k, v in pd.items() if not str(k).startswith("_")}
    periods = (d.get("card") or {}).get("periods")
    for no, e in entries.items():
        total = sum(int(ph.get("minutes") or 0) for ph in (e.get("phases") or []))
        if total != MINUTES_PER_PERIOD:
            infos.append(f"{band} 第 {no} 课时环节合计 {total} 分钟，不是 {MINUTES_PER_PERIOD}")
    if isinstance(periods, int) and periods != len(entries):
        infos.append(f"目标卡写了 {periods} 课时，课时设计有 {len(entries)} 节")

    cov = ft.coverage(CODE, bank) if bank is not None else ft.coverage(CODE)
    used = []
    for c in (d.get("card") or {}).get("objectives") or []:
        k = c.get("kp_code")
        if k and k not in used:
            used.append(k)
    short = {k: cov.get(k, 0) for k in used if cov.get(k, 0) < ft.MIN_Q_PER_KP}

    return {"band": band, "problems": mine, "other": other,
            "infos": infos, "short": short, "kps": used,
            "blocked": blocked, "ref_blank": ref_blank, "ref_soft": ref_soft,
            "coverage": {k: cov.get(k, 0) for k in used}}


def merge_into_fill(band: str = "5-6", force: bool = False) -> tuple:
    """把本学段草案并进 topic_fill.json，另外两学段一根手指都不碰。

    上一轮的教训：把成果另存成一个文件，最后还是要人手工合并。所以这里直接
    并进教研组要交的那份，并在合并前备份。已有内容默认不覆盖。
    """
    if os.path.exists(FILL):
        doc = ft._load(FILL)
    else:
        # 包被误删时能从模板重建，不至于只剩一份草案对不上号。
        try:
            doc = ft.template(CODE)
        except SystemExit as e:
            raise SystemExit(f"{FILL} 不存在，且无法从模板重建：{e}")
        os.makedirs(OUT_DIR, exist_ok=True)
    i = BAND_IDX[band]
    cur = doc["cards"][i]
    if (cur.get("main_subject") or (cur.get("objectives") or [{}])[0].get("content")) \
            and not force:
        raise SystemExit(f"{os.path.relpath(FILL, ROOT)} 的 {band} 已有内容；"
                         "确认要覆盖请加 --force")

    os.makedirs(BAK_DIR, exist_ok=True)
    stamp = __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = os.path.join(BAK_DIR, f"topic_fill_{stamp}.json")
    with io.open(bak, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    d = _draft(band)
    doc["cards"][i] = copy.deepcopy(d["card"])
    doc["period_design"][band] = copy.deepcopy(d["period_design"])
    doc["period_objectives"][band] = copy.deepcopy(d["period_objectives"])
    doc["task_cards"][band] = copy.deepcopy(d["task_cards"])
    doc["meta"]["note"] = (f"{band} 学段为系统起草的草案，未经教研组审读；"
                           "另两学段仍空。双签位空着，不代签。")
    with io.open(FILL, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return FILL, bak


def dump_draft(band: str = "5-6") -> str:
    """把草案写成独立文件，供教研组逐条改定。"""
    d = _draft(band)
    doc = {
        "meta": {
            "version": "v0.5-band-draft",
            "band": band,
            "topic": CODE,
            "status": "draft",
            "note": "系统起草，未经教研组审读。reviewed_by 留空，不代签；"
                    "改定后合并进 topic_fill.json 再走 fill_topic.py --apply。",
            "generated_by": "tools/fill_band.py",
            "source_kps": "answer/kp.json（只用黄瓜名下已有 ≥6 道已审题的 5-6 知识点）",
        },
        "topic": {"code": CODE, "name": "黄瓜搭架与攀援生长"},
        "card": copy.deepcopy(d["card"]),
        "period_design": copy.deepcopy(d["period_design"]),
        "period_objectives": copy.deepcopy(d["period_objectives"]),
        "task_cards": copy.deepcopy(d["task_cards"]),
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"band_{band}_草案.json")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return path


def _resolutions(band: str) -> dict:
    """读该学段的改定结论（若已起草）。没有就返回空表，行为与旧版一致。"""
    p = os.path.join(OUT_DIR, f"{band}_改定结论.json")
    if not os.path.exists(p):
        return {"items": {}}
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


_STATE_TAG = {"confirm": "【已核原文】", "draft": "【AI 拟·待追认】",
              "needs_school": "【待本校填】",
              "settled": "【已定】", "replaced": "【已替换·请核对】"}


def _res_cell(res: dict, key: str) -> str:
    """第 3 列的一格。带状态标签，谁也一眼看不出这是签字。"""
    it = (res.get("items") or {}).get(key)
    if not it:
        return ""
    text = (it.get("text") or "").replace("|", "／").replace("\n", " ")
    return _STATE_TAG.get(it.get("state"), "") + text


def _res_basis(res: dict, only=None) -> list:
    """把有依据的几条收成表下方的脚注，免得表格撑爆。

    only 给了就只列这些 key——存档备用、表上没有对应行的条目不能出现在依据里，
    否则教研组会去表里找一个不存在的行。
    """
    out = []
    for k, it in (res.get("items") or {}).items():
        if only is not None and k not in only:
            continue
        if it.get("basis"):
            out.append(f"- `{k}`：{it['basis']}")
    return out


def _row_key(cells: list):
    """从审读单表格一行推 key。先判首列，再提 kp 号。

    顺序不能反：7-9 的「变更记录」行说明里也提到 BIO-7-9-04（现共 12 道），
    先提号会把知识点结论填进变更记录那一格。
    """
    first = cells[0]
    if first == "课时数":
        return "periods"
    m = re.match(r"任务卡\s*(\d+)", first)
    if m:
        return "task_card_%s" % m.group(1)
    if first == "安全提示":
        return "safety"
    if first == "变更记录":
        return "change"
    desc = cells[1] if len(cells) > 1 else ""
    m = re.search(r"([A-Z]+-\d+-\d+-\d+)", desc)
    return m.group(1) if m else None


def inject(band: str):
    """只填「改定后」那一列，不重排行、不动草案列。

    为什么不能靠 --sheet 重生成：5-6 / 7-9 的审读单是多次 `--apply` 增量修订的，
    与模板当前输出对不上——重生成会丢「已定」两条、又多冒出三条已被认可的
    methodology / position 口径。行结构必须保住，只补空格。
    """
    p = os.path.join(OUT_DIR, f"{band}_审读单.md")
    res = _resolutions(band)
    if not (res.get("items") or {}):
        raise SystemExit(f"{band} 没有改定结论文件：{band}_改定结论.json")
    lines = io.open(p, encoding="utf-8").read().splitlines()
    out, filled, used = [], 0, set()
    in_sec = False
    for ln in lines:
        if ln.startswith("##"):
            in_sec = "改定记录" in ln
            out.append(ln)
            continue
        if in_sec and ln.strip().startswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            header = "必改项" in cells[0]
            sep = bool(cells) and all(set(c) <= set("-: ") and c for c in cells)
            if len(cells) >= 2 and not header and not sep:
                key = _row_key(cells)
                if key and key in res["items"]:
                    out.append(f"| {cells[0]} | {cells[1]} | {_res_cell(res, key)} |")
                    filled += 1
                    used.add(key)
                    continue
        out.append(ln)
    io.open(p, "w", encoding="utf-8", newline="\n").write(
        _with_footnotes("\n".join(out) + "\n", res, only=used))
    return p, filled, sorted(set(res["items"]) - used)


_MARK_BASIS = "**结论依据**"
_MARK_CHECK = "**待本校核对**"


def _with_footnotes(text: str, res: dict, only=None) -> str:
    """在签字栏之前补「结论依据」与「待本校核对」两段。

    幂等：先把旧的这两段连同其间的空白切掉再重建，跑几次结果一样。
    切到「两位审核人」为止，不碰签字栏本身。only 限定只列表上真有的条目。
    """
    cut = [text.find(m) for m in (_MARK_BASIS, _MARK_CHECK) if m in text]
    if cut:
        start = min(cut)
        i = text.find("两位审核人", start)
        if i > 0:
            text = text[:start] + text[i:]
    basis = _res_basis(res, only)
    cl = []
    for k, it in (res.get("items") or {}).items():
        if only is not None and k not in only:
            continue
        for c in it.get("checklist") or []:
            cl.append("- " + c)
    block = ""
    if basis:
        block += (_MARK_BASIS + "（这几条有原文或提交记录可查，出处如下）：\n\n"
                  + "\n".join(basis) + "\n\n")
    if cl:
        block += (_MARK_CHECK + "（只有本校教师能答，AI 没有这些数据）：\n\n"
                  + "\n".join(cl) + "\n\n")
    if block:
        i = text.find("两位审核人")
        if i < 0:                      # 没有签字栏就接在末尾，不吞掉最后一行
            text = text.rstrip() + "\n\n" + block
        else:
            text = text[:i] + block + text[i:]
    return text


def sheet(band: str = "5-6") -> str:
    """出审读单：每个字段一行，右边留「教研组改定」，末尾留双签位。"""
    d = _draft(band)
    res = _resolutions(band)
    L = [f"# {CODE} {band} 学段内容草案（待审读）", "",
         "> 系统起草，未代签。左边是草案，右边留空给教研组改。",
         "> 改完把结论填回 `topic_fill.json`，再走 `fill_topic.py --apply`。", "",
         "## 一、目标卡", "",
         "| 字段 | 草案 | 教研组改定 |", "|---|---|---|"]
    c = d["card"]
    L.append(f"| 主学科 / 辅学科 | {c['main_subject']} / {'、'.join(c['aux_subjects'])} |  |")
    L.append(f"| 课时数 | {c['periods']} |  |")
    L.append(f"| 课标条目号 | {'、'.join(c['curriculum_refs'])} |  |")
    for i, o in enumerate(c["objectives"], 1):
        _mark = "【复习】" if o.get("review") is True else ""
        L.append(f"| 目标 {i} | {_mark}{o['verb']}　{o['content']}（{o['kp_code']}） |  |")
    L.append(f"| 教学重点 | {'；'.join(c['key_points'])} |  |")
    L.append(f"| 教学难点 | {'；'.join(c['difficult_points'])} |  |")
    L.append(f"| 基地活动 | {c['field_activity']} |  |")
    L.append(f"| 评价方式 | {c['assessment_note']} |  |")

    L += ["", "## 二、课时设计（每课时 40 分钟）", ""]
    for no, e in [(k, v) for k, v in d["period_design"].items() if not str(k).startswith("_")]:
        L.append(f"### 第 {no} 课时　{e['title']}（{'、'.join(e['kp'])}）")
        L.append("")
        L.append("| 环节 | 场所 | 分钟 | 学生做什么 | 教师做什么 |")
        L.append("|---|---|---|---|---|")
        for ph in e["phases"]:
            where = {"classroom": "教室", "field": "基地"}.get(ph["place"], ph["place"])
            L.append(f"| {ph['name']} | {where} | {ph['minutes']} | "
                     f"{ph['student']} | {ph['teacher']} |")
        L.append("")
        L.append(f"板书：{'；'.join(e['board'])}")
        L.append("")
        L.append(f"安全：{e['safety']}")
        L.append("")

    L += ["## 三、任务卡（张数不少于课时数，这是校验器的硬要求）", "",
          "> 校验器 `fill_topic.py` 要求任务卡张数不少于该学段课时数，少一张会被整份拒收。",
          "> 3-4 现为 2 课时 3 张（含 1 张选做），5-6 / 7-9 为 4 课时 4 张。",
          "> 不想用选做那张，可以只发给部分小组，但不能从文件里删掉。", ""]
    for t in d["task_cards"]:
        L.append(f"### 任务卡 {t['seq']}　{t['title']}"
                 f"（{'、'.join(t['kp_codes'])}，{t['minutes']} 分钟，{t['tier']}）")
        L.append("")
        L.append(f"- 材料：{'、'.join(t['materials'])}")
        L.append(f"- 安全：{t['safety_note']}")
        L.append(f"- 完成标准：{t['done_criteria']}")
        L.append("- 步骤：")
        for i, s in enumerate(t["steps"], 1):
            L.append(f"  {i}. {s}")
        L.append(f"- 记录提示：{t['record_hint']}")
        L.append("")

    r = check_band(band, d)
    L += ["## 四、教研组改定记录", "", "| 必改项 | 说明 | 改定后 |", "|---|---|---|"]
    for k in r["ref_blank"]:
        L.append(f"| 补课标条目号 | {k} 的 curriculum_ref 还是空的，"
                 f"目标卡引用了它，闸会拦下 | {_res_cell(res, k)} |")
    for k in r["ref_soft"]:
        m = re.match(r"([A-Z]+-\d+-\d+-\d+)", k)
        L.append(f"| 课标条目号 | {k} | {_res_cell(res, m.group(1) if m else k)} |")
    periods = (d.get("card") or {}).get("periods")
    L.append(f"| 课时数 | {periods} 课时是否与校历、基地那一周的花期对得上 | "
             f"{_res_cell(res, 'periods')} |")
    last = [t for t in d["task_cards"] if t.get("tier") == "challenge"]
    tk = last[-1] if last else d["task_cards"][-1]
    key = f"task_card_{tk['seq']}"
    if last:
        L.append(f"| 任务卡 {tk['seq']} | 拓展层（challenge），"
                 f"是否只发给学有余力的小组 | {_res_cell(res, key)} |")
    else:
        L.append(f"| 任务卡 {tk['seq']} | 最后一张是加练项（{tk['title']}），"
                 f"是否作为课后作业 | {_res_cell(res, key)} |")
    # 按学段给器材：5-6 没有刀片和显微镜，那是 7-9 的；写成一样的会让人去核不存在的东西
    unsafe = {"3-4": "田间/农具几条",
              "5-6": "田间/竹竿/麻绳/花粉几条",
              "7-9": "田间/刀片/红墨水/显微镜几条"}.get(band, "各条")
    L.append(f"| 安全提示 | {unsafe}是否与本校实际相符 | {_res_cell(res, 'safety')} |")
    L.append(f"| 变更记录 | {d.get('change_note') or '本版无结构调整'} | "
             f"{_res_cell(res, 'change')} |")
    basis = _res_basis(res)
    if basis:
        L += ["", "**结论依据**（上表带`【已核原文】`的几条，原文出处如下）：", ""]
        L += basis
    cl = []
    for it in (res.get("items") or {}).values():
        for c in it.get("checklist") or []:
            cl.append("- " + c)
    if cl:
        L += ["", "**待本校核对**（只有本校教师能答，AI 没有这些数据）：", ""]
        L += cl
    if res.get("note"):
        L += ["", f"> {res['note']}"]
    L += ["", "两位审核人（不同真名）：", "",
          "1. ＿＿＿＿＿＿　日期：＿＿＿＿＿＿", "2. ＿＿＿＿＿＿　日期：＿＿＿＿＿＿", ""]
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"{band}_审读单.md")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    return path


# ----------------------------------------------------------------------
# 自测
# ----------------------------------------------------------------------
def selftest() -> int:
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), str(detail)))

    def clone():
        return copy.deepcopy(_DRAFTS["5-6"])

    r = check_band("5-6")
    chk("草案 5-6 过学段闸", not r["problems"], r["problems"][:3])
    chk("草案 5-6 无题量缺口", not r["short"], r["short"])
    chk("5-6 用了 6 个知识点（含 1 条复习目标）", len(r["kps"]) == 6, r["kps"])

    # 1. 模糊动词
    d = clone()
    d["card"]["objectives"][0]["verb"] = "了解"
    r1 = check_band("5-6", d)
    chk("模糊动词被抓", any("模糊动词" in p for p in r1["problems"]), r1["problems"][:2])

    # 2. 挂到别的学段的知识点
    d = clone()
    d["card"]["objectives"][0]["kp_code"] = "SCI-3-4-01"
    r2 = check_band("5-6", d)
    chk("跨学段挂 kp 被抓", any("SCI-3-4-01" in p for p in r2["problems"]),
        r2["problems"][:2])

    # 3. 任务卡少于课时数（5-6 是 4 课时，砍到 3 张必须被拦）
    d = clone()
    d["task_cards"] = d["task_cards"][:3]
    r3 = check_band("5-6", d)
    chk("任务卡少于课时数被拒",
        any("少于课时数" in p for p in r3["problems"]), r3["problems"][:2])

    # 4. seq 重号
    d = clone()
    d["task_cards"][1]["seq"] = 1
    r4 = check_band("5-6", d)
    chk("任务卡 seq 重号被抓", any("seq 重复" in p for p in r4["problems"]), r4["problems"][:2])

    # 5. 完成标准空缺
    d = clone()
    d["task_cards"][0]["done_criteria"] = ""
    r5 = check_band("5-6", d)
    chk("缺完成标准被抓", any("完成标准" in p for p in r5["problems"]), r5["problems"][:2])

    # 6. 安全提示空缺
    d = clone()
    d["period_design"]["_defaults"]["safety"] = ""
    r6 = check_band("5-6", d)
    chk("缺安全提示被抓", any("safety" in p for p in r6["problems"]), r6["problems"][:2])

    # 7. 编造的课标条目号
    d = clone()
    d["card"]["curriculum_refs"] = ["9.9.9"]
    r7 = check_band("5-6", d)
    chk("自编课标号被抓", any("9.9.9" in p for p in r7["problems"]), r7["problems"][:2])

    # 8. 课时挂了目标卡以外的知识点
    d = clone()
    # MAT-5-6-02 已于 2026-12-05 进卡（复习目标），改用真正在卡外的 SCI-5-6-03
    d["period_design"]["1"]["kp"] = ["SCI-5-6-03"]
    r8 = check_band("5-6", d)
    chk("课时挂卡外 kp 被抓", any("SCI-5-6-03" in p for p in r8["problems"]),
        r8["problems"][:2])

    # 9. 只挂一个知识点
    d = clone()
    for o in d["card"]["objectives"]:
        o["kp_code"] = "SCI-5-6-01"
    r9 = check_band("5-6", d)
    chk("只挂 1 个 kp 被抓", any("至少覆盖 2 个" in p for p in r9["problems"]),
        r9["problems"][:2])

    # 10. 目标多于课时 + 1
    d = clone()
    d["card"]["periods"] = 2
    r10 = check_band("5-6", d)
    chk("目标数超过课时 +1 被抓", any("单课时承接太多" in p for p in r10["problems"]),
        r10["problems"][:2])

    # 11. 番茄串味
    d = clone()
    d["card"]["field_activity"] = "番茄整枝与绑蔓，量株高做折线图"
    r11 = check_band("5-6", d)
    chk("番茄串味被提醒", any("番茄" in x for x in r11["infos"]), r11["infos"][:2])

    # 12. 环节分钟不等 40
    d = clone()
    d["period_design"]["1"]["phases"][0]["minutes"] = 60
    r12 = check_band("5-6", d)
    chk("课时分钟超出被提醒", any("不是 40" in x for x in r12["infos"]), r12["infos"][:2])

    # 13. 引用 0 题的知识点要报缺口而不是放过
    d = clone()
    d["card"]["objectives"][0]["kp_code"] = "SCI-5-6-03"
    r13 = check_band("5-6", d)
    chk("0 题知识点报题量缺口", "SCI-5-6-03" in r13["short"], r13["short"])

    # 14. 别的学段的空档不能算在本学段头上
    raw = ft.validate_doc(build_doc("5-6"), CODE)
    mine, other = _split(raw, "5-6")
    chk("全课题级问题与学段问题分开", not mine and isinstance(other, list),
        (mine[:2], other[:2]))

    # 15. 底座确实换掉了本学段：番茄 5-6 目标卡不应出现在文档里
    doc = build_doc("5-6")
    chk("本学段已整块替换",
        doc["cards"][1]["band"] == "5-6"
        and any("小黄瓜" in (o.get("content") or "") for o in doc["cards"][1]["objectives"]),
        doc["cards"][1]["objectives"][:1])

    # 16. 空学段必须被大量拦下：否则「通过」可能只是没检查
    #     空样板自己搭，不去读 topic_fill.json——那份合并后已经填了 5-6。
    blank_card = {"band": "5-6", "main_subject": "", "aux_subjects": [],
                  "periods": 0, "curriculum_refs": [],
                  "objectives": [{"verb": "", "content": "", "kp_code": ""}],
                  "key_points": [""], "difficult_points": [""],
                  "field_activity": "", "assessment_note": ""}
    blank_ph = {"name": "", "place": "classroom", "minutes": 0,
                "activity": "", "teacher": "", "student": ""}
    blank_tc = {"seq": 1, "title": "", "kp_codes": [], "minutes": 0,
                "materials": [""], "safety_note": "", "done_criteria": "",
                "steps": [""], "record_hint": "", "tier": "base"}
    empty = {"card": blank_card,
             "period_design": {"_defaults": {"board": [], "materials": [],
                                             "safety": ""}, "1": dict(blank_ph)},
             "period_objectives": {"1": {"kp_codes": [], "note": ""}},
             "task_cards": [copy.deepcopy(blank_tc) for _ in range(4)]}
    r16 = check_band("5-6", empty)
    chk("空学段被拦下（防假通过）", len(r16["problems"]) >= 30, len(r16["problems"]))

    # 17. 学段闸的分母是「本学段」：草案 0 条，空模板 30+ 条，差值必须真实存在
    chk("草案与空模板结论确实不同",
        len(r["problems"]) == 0 and len(r16["problems"]) > len(r["problems"]),
        (len(r["problems"]), len(r16["problems"])))

    # 17b. 3-4：内容齐、课标条目号已补齐（2026-12-05 卷须课并入 7-9 后只剩 3 个目标）
    r34 = check_band("3-4")
    chk("3-4 草案硬拦 0 条", not r34["problems"], r34["problems"][:3])
    chk("3-4 的课标条目号已补齐", not r34["ref_blank"], r34["ref_blank"])
    chk("3-4 的条目号欠账不混进硬拦", not any("尚未标注" in p for p in r34["problems"]),
        r34["problems"][:2])
    chk("3-4 题量全够", not r34["short"], r34["short"])
    chk("3-4 不讲机制（不出现向触性/导管）",
        "向触性" not in json.dumps(_DRAFTS["3-4"], ensure_ascii=False)
        and "导管" not in json.dumps(_DRAFTS["3-4"], ensure_ascii=False))

    # 17b2. 改定结论的注入：能填的要填，不能填的必须显形，且绝不能变成签字
    res34 = _resolutions("3-4")
    chk("3-4 结论表 6 条齐", len(res34.get("items") or {}) == 6,
        list((res34.get("items") or {}).keys()))
    chk("无结论文件的学段不编结论", not _resolutions("9-9").get("items"))
    chk("有原文依据的带【已核原文】",
        _res_cell(res34, "SCI-3-4-03").startswith("【已核原文】"))
    chk("本校事实必须显形为【待本校填】",
        _res_cell(res34, "periods").startswith("【待本校填】")
        and _res_cell(res34, "safety").startswith("【待本校填】"))
    chk("AI 方案与定论分开标",
        _res_cell(res34, "task_card_3").startswith("【AI 拟·待追认】"))
    _sheet_md = io.open(os.path.join(OUT_DIR, "3-4_审读单.md"), encoding="utf-8").read()
    _sec4 = _sheet_md.split("## 四、教研组改定记录")[-1]
    _row2 = [l for l in _sec4.splitlines()
             if l.startswith(("| 课时数", "| 安全提示"))]
    chk("审读单里两条本校事实仍是待填",
        len(_row2) == 2 and all("【待本校填】" in l for l in _row2), _row2)
    # 签字行形如「1. 张三　日期：2026-12-05」。不能只找「日期」两字就认——
    # 任务卡步骤里有「1. 第一天：记下日期，数茎长到第几节」，会被一起抓进来。
    # 区别在冒号：签字的日期后面跟的是全角冒号。
    def _is_sign(l):
        return bool(re.match(r"^\s*[12][.、]\s*\S.*?日期[：:]", l))

    _sign = [l for l in _sheet_md.splitlines() if _is_sign(l)]
    chk("签字位是两行，且工具没往里写东西",
        "reviewed_by" not in _sheet_md and len(_sign) == 2, _sign)

    # 17b3. inject 这条支路：5-6 / 7-9 的表是增量修订的，行结构不能重排
    chk("表格行 key：变更记录不被说明里的 kp 号带偏",
        _row_key(["变更记录", "2026-12-05 接收原 3-4 的 6 道卷须题（BIO-7-9-04 现共 12 道）", ""])
        == "change")
    chk("表格行 key：课时 / 任务卡 / 安全都认得出",
        _row_key(["课时数", "4 课时是否与校历…", ""]) == "periods"
        and _row_key(["任务卡 4", "拓展层（challenge）…", ""]) == "task_card_4"
        and _row_key(["安全提示", "田间/刀片几条…", ""]) == "safety")
    r56 = _resolutions("5-6")
    _base_md = "表\n\n两位审核人（不同真名）：\n\n1. ＿＿＿＿＿＿\n"
    _once = _with_footnotes(_base_md, r56, only=set(r56["items"]))
    chk("脚注幂等（跑两次不会叠一份）",
        _once == _with_footnotes(_once, r56, only=set(r56["items"])))
    chk("存档条目不出现在依据里",
        "BIO-7-9-02" not in _with_footnotes(_base_md, _resolutions("7-9"),
                                            only={"BIO-7-9-04"}))
    # 签没签是人的事，工具只管结构：两个签字位必须在，且不被注入的内容污染。
    # 旧断言要求「签字栏永远是空的」——谁一签字它就红，3-4 / 5-6 / 7-9 填过之后
    # 已经误报三次。错的是断言，不是签字：inject 只走「改定记录」章节的行，
    # 签字栏在该章节之外，结构上就碰不到。
    _sig = {}
    for b in ("5-6", "7-9"):
        _t = io.open(os.path.join(OUT_DIR, f"{b}_审读单.md"), encoding="utf-8").read()
        _sig[b] = [l for l in _t.splitlines() if _is_sign(l)]
    chk("inject 后签字位仍是两行",
        all(len(v) == 2 for v in _sig.values()), _sig)
    chk("签字位里没有工具写的内容",
        all("reviewed_by" not in l and "【" not in l
            for v in _sig.values() for l in v), _sig)

    # 17c. 7-9：进机制，课标条目号已补齐（原缺 BIO-7-9-04，现挂 7.1）
    r79 = check_band("7-9")
    chk("7-9 草案硬拦 0 条", not r79["problems"], r79["problems"][:3])
    chk("7-9 的课标条目号已补齐（原缺 BIO-7-9-04）", not r79["ref_blank"], r79["ref_blank"])
    chk("7-9 题量全够", not r79["short"], r79["short"])
    chk("7-9 讲了向触性机制",
        "向触性" in json.dumps(_DRAFTS["7-9"], ensure_ascii=False))

    # 17d. 学段之间不能串：3-4 草案塞一条 7-9 的目标
    d34 = copy.deepcopy(_DRAFTS["3-4"])
    d34["card"]["objectives"][1]["kp_code"] = "BIO-7-9-04"
    chk("3-4 挂 7-9 知识点被抓",
        any("BIO-7-9-04" in p for p in check_band("3-4", d34)["problems"]),
        check_band("3-4", d34)["problems"][:2])

    # 17e. 7-9 五条目标压到 3 课时 → 承接太多
    d79 = copy.deepcopy(_DRAFTS["7-9"])
    d79["card"]["periods"] = 3
    chk("7-9 目标 5 条压 3 课时被抓",
        any("单课时承接太多" in p for p in check_band("7-9", d79)["problems"]),
        check_band("7-9", d79)["problems"][:2])

    # 17f. 7-9 课时挂目标卡外的知识点
    d79b = copy.deepcopy(_DRAFTS["7-9"])
    d79b["period_design"]["1"]["kp"] = ["BIO-7-9-03"]
    chk("7-9 课时挂卡外 kp 被抓",
        any("BIO-7-9-03" in p for p in check_band("7-9", d79b)["problems"]),
        check_band("7-9", d79b)["problems"][:2])

    # 18. 落盘的那份（topic_fill.json 的 5-6 段）本身也要过闸：
    #     仓库里存着的内容，每次 CI 都得重新量一遍。
    if os.path.exists(FILL):
        live = ft._load(FILL)
        for b in BANDS:
            sl = {"card": [c for c in live["cards"] if c["band"] == b][0],
                  "period_design": live["period_design"][b],
                  "period_objectives": live["period_objectives"][b],
                  "task_cards": live["task_cards"][b]}
            rl = check_band(b, sl)
            chk(f"落盘的 {b} 段过学段闸", not rl["problems"], rl["problems"][:3])
            chk(f"落盘的 {b} 段无题量缺口", not rl["short"], rl["short"])
        # 不是「签字必须为空」——签好了就该有名字。要拦的是「工具替人签」：
        # 要么空着，要么恰好两位不同真名。占位名 / 单人 / 同名都算异常。
        _rv = (live.get("topic") or {}).get("reviewed_by") or []
        _ok_rv = (len(_rv) in (0, 2)
                  and (not _rv or (len(set(_rv)) == 2
                                   and all(len(x.strip()) >= 2 for x in _rv))))
        chk("落盘的正本没有代签（空，或恰好两位不同真名）", _ok_rv, _rv)

    bad = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else f"  -> {detail}"))
    print(f"\n{len(checks) - len(bad)}/{len(checks)} 通过")
    return 0 if not bad else 1


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def _report(r: dict) -> None:
    print(f"== {r['band']} 学段 ==")
    print(f"知识点：{'、'.join(r['kps'])}")
    print("题量：" + "　".join(f"{k}={v}" for k, v in r["coverage"].items()))
    if r["short"]:
        print("题量不足：" + "、".join(f"{k}={v}" for k, v in r["short"].items()))
    if r["problems"]:
        print(f"\n硬拦 {len(r['problems'])} 条：")
        for p in r["problems"]:
            print("  -", p)
    else:
        print("\n硬拦：0 条")
    if r["blocked"]:
        print(f"\n待人工补课标条目号（{len(r['blocked'])} 条，内容不用改）：")
        for p in r["blocked"]:
            print("  -", p)
        for k in r["ref_blank"]:
            print(f"    {k}：answer/kp.json 的 curriculum_ref 还是空串")
    if r.get("ref_soft"):
        print("\n课标条目号是领域名，要换成真条目号（不挡校验，但挡住了「可申报」）：")
        for k in r["ref_soft"]:
            print("  -", k)
    if r["infos"]:
        print(f"提醒 {len(r['infos'])} 条：")
        for p in r["infos"]:
            print("  -", p)
    if r["other"]:
        print(f"\n（另有全课题级 {len(r['other'])} 条，与本学段无关，见 --plan）")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--band", default="5-6")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--merge-all", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--inject", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()

    if a.all:
        for b in BANDS:
            _report(check_band(b))
            print()
        p = ft.plan(ft._load(FILL), CODE)
        print("== 整份文档（fill_topic --plan）==")
        print(f"可启用：{p['ready']}｜问题 {len(p['problems'])} 条")
        for x in p["problems"][:6]:
            print("  -", x)
        return 0

    if a.merge_all:
        # 已填的学段跳过而不是中断：批量合并时，三段里常有一段是上一轮做的。
        for b in BANDS:
            try:
                p, _bak = merge_into_fill(b, force=a.force)
                print(f"已并入 {b}：", os.path.relpath(p, ROOT))
            except SystemExit:
                print(f"{b} 已有内容，跳过（要重写加 --force）")
        print("提示：双签位仍空，未代签。")
        return 0

    if a.merge:
        p, bak = merge_into_fill(a.band, force=a.force)
        print("已并入：", os.path.relpath(p, ROOT), f"（只动 {a.band} 段）")
        print("备份：", os.path.relpath(bak, ROOT))
        print("提示：另两学段仍空；双签位空着，不代签。")
        return 0

    if a.write:
        p = dump_draft(a.band)
        print("草案已写入：", os.path.relpath(p, ROOT))
        print("提示：这只是草案，reviewed_by 为空，未代签。")
        return 0

    if a.inject:
        p, n, miss = inject(a.band)
        print(f"已填 {n} 格：", os.path.relpath(p, ROOT))
        if miss:
            print("结论文件里这几条在这份审读单上没有对应行（存档备用）：",
                  "、".join(miss))
        print("行结构与草案列未动；签字栏未动。")
        return 0

    if a.sheet:
        p = sheet(a.band)
        print("审读单已写入：", os.path.relpath(p, ROOT))
        return 0

    if a.check:
        _report(check_band(a.band))
        return 0

    if a.plan:
        _report(check_band(a.band))
        p = ft.plan(ft._load(FILL), CODE)
        print("\n== 整份文档（fill_topic --plan）==")
        print(f"可启用：{p['ready']}")
        if p["problems"]:
            print(f"问题 {len(p['problems'])} 条，前 5 条：")
            for x in p["problems"][:5]:
                print("  -", x)
            if any("3-4" in x for x in p["problems"]):
                print("  （含 3-4 / 7-9 未填的内容，属正常：本次只做 5-6）")
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
