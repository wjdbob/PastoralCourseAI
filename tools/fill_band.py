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
    "card": {
        "band": "5-6",
        "main_subject": "science",
        "aux_subjects": ["math", "labor"],
        "periods": 4,
        "curriculum_refs": ["3.2.1", "3.2.2", "1.2.1", "2.2.3",
                            "统计与概率/数据的表示"],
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
        "assessment_note": "双线折线图 1 份 + 对照实验方案 1 份 + 绑蔓操作过关（能塞进一根手指）+ 自测",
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
            "kp": ["SCI-5-6-04", "MAT-5-6-01"],
            "obj_limit": 2,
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
        "4": {"kp_codes": ["SCI-5-6-04", "MAT-5-6-01"],
              "note": "对照实验与折线图同课：结果的呈现方式就是折线图，两条目标互为工具"},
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
# 组装与校验
# ----------------------------------------------------------------------
def _tomato() -> dict:
    return ft._load(TOM)


def build_doc(band: str = "5-6", draft: dict = None) -> dict:
    """整份文档：本学段用草案，其余两学段借番茄的已批准内容当底座。

    借来的内容**只用于校验**，不进入任何落盘文件；它保证 `validate_doc()`
    不会因为「另外两个学段是空的」把本学段的问题淹掉。
    """
    src = _tomato()
    d = draft or _DRAFT_56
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

    d = draft or _DRAFT_56
    # 语境闸：黄瓜的学段草案里出现番茄，说明是从番茄那份直接改的，容易留下串味
    blob = json.dumps(d, ensure_ascii=False)
    for word in ("番茄", "子房发育成果实（番茄）"):
        if word in blob:
            infos.append(f"草案里出现「{word}」，黄瓜学段不该有这处语境")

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

    doc["cards"][i] = copy.deepcopy(_DRAFT_56["card"])
    doc["period_design"][band] = copy.deepcopy(_DRAFT_56["period_design"])
    doc["period_objectives"][band] = copy.deepcopy(_DRAFT_56["period_objectives"])
    doc["task_cards"][band] = copy.deepcopy(_DRAFT_56["task_cards"])
    doc["meta"]["note"] = (f"{band} 学段为系统起草的草案，未经教研组审读；"
                           "另两学段仍空。双签位空着，不代签。")
    with io.open(FILL, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return FILL, bak


def dump_draft(band: str = "5-6") -> str:
    """把草案写成独立文件，供教研组逐条改定。"""
    d = _DRAFT_56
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


def sheet(band: str = "5-6") -> str:
    """出审读单：每个字段一行，右边留「教研组改定」，末尾留双签位。"""
    d = _DRAFT_56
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
        L.append(f"| 目标 {i} | {o['verb']}　{o['content']}（{o['kp_code']}） |  |")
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

    L += ["## 三、任务卡（每学段 ≥4 张，这是校验器的硬要求）", "",
          "> 校验器 `fill_topic.py` 要求每学段至少 4 张，3 张会被整份拒收。",
          "> 所以第 4 张做成了拓展层（challenge）：3 张核心 + 1 张选做。",
          "> 不想用第 4 张，可以只发给部分小组，但不能从文件里删掉。", ""]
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

    L += ["## 四、教研组改定记录", "",
          "| 必改项 | 说明 | 改定后 |", "|---|---|---|",
          "| 课标条目号 | 「统计与概率/数据的表示」不是条目号，要换成真实条目号 |  |",
          "| 课时数 | 4 课时是否与校历对得上 |  |",
          "| 任务卡 4 | 拓展层（challenge），是否留给学有余力的小组 |  |",
          "", "两位审核人（不同真名）：", "",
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
        return copy.deepcopy(_DRAFT_56)

    r = check_band("5-6")
    chk("草案 5-6 过学段闸", not r["problems"], r["problems"][:3])
    chk("草案 5-6 无题量缺口", not r["short"], r["short"])
    chk("5-6 用了 5 个知识点", len(r["kps"]) == 5, r["kps"])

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

    # 3. 任务卡 3 张（这是用户原本的想法，必须被拦）
    d = clone()
    d["task_cards"] = d["task_cards"][:3]
    r3 = check_band("5-6", d)
    chk("任务卡 3 张被拒（硬要求 ≥4）",
        any("任务卡至少 4 张" in p for p in r3["problems"]), r3["problems"][:2])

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
    d["period_design"]["1"]["kp"] = ["MAT-5-6-02"]
    r8 = check_band("5-6", d)
    chk("课时挂卡外 kp 被抓", any("MAT-5-6-02" in p for p in r8["problems"]),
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

    # 18. 落盘的那份（topic_fill.json 的 5-6 段）本身也要过闸：
    #     仓库里存着的内容，每次 CI 都得重新量一遍。
    if os.path.exists(FILL):
        live = ft._load(FILL)
        live56 = {"card": [c for c in live["cards"] if c["band"] == "5-6"][0],
                  "period_design": live["period_design"]["5-6"],
                  "period_objectives": live["period_objectives"]["5-6"],
                  "task_cards": live["task_cards"]["5-6"]}
        r18 = check_band("5-6", live56)
        chk("落盘的 5-6 段过学段闸", not r18["problems"], r18["problems"][:3])
        chk("落盘的 5-6 段无题量缺口", not r18["short"], r18["short"])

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
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()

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
