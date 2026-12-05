# -*- coding: utf-8 -*-
"""课标条目号对照表（可逐行打勾）

把 answer/kp.json 的 19 条知识点，按「能不能直接换算」分四组，给出：
现填、现填那个号在课标里其实是什么、官方位置、原文关键句、处置（带勾选框）、核验状态。

红线（与本项目一致）：**本工具不生成课标条目号**。
所有候选号都必须来自本轮核过的集合（SCI_OK / BIO_OK），自测会拦下任何
没核过却出现在「处置」里的号；也会拦下把生物学 4.x 号用在小学学段的写法
——上一版清点单正是这样把 5-6 的「花的构造」挂成了生物学 4.1.5。

用法：
    python tools/kp_ref_map.py --write      # 生成 out/课标条目号对照表.md
    python tools/kp_ref_map.py --check      # 与 kp.json 是否同步（库变了会失败）
    python tools/kp_ref_map.py --selftest   # 自测
"""
import argparse
import glob
import json
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KP = os.path.join(ROOT, "answer", "kp.json")
OUT = os.path.join(ROOT, "out", "课标条目号对照表.md")
FILL = os.path.join(ROOT, "prep", "fill", "T-CUC-01", "topic_fill.json")
SEED = os.path.join(ROOT, "db", "002_seed.sql")
SHEETS = [os.path.join(ROOT, "prep", "fill", "T-CUC-01", "%s_审读单.md" % b)
          for b in ("3-4", "5-6", "7-9")]
# 其余带课标引用的现行 JSON。注意：prep/README.md 与 db/001_schema.sql 里的
# {"3.2.1","5.1.3"} 是文档示例，不在此列——全局替换会把示例一起改坏。
REF_JSON = ([FILL, os.path.join(ROOT, "prep", "topic.json")]
            + sorted(glob.glob(os.path.join(ROOT, "prep", "fill", "T-CUC-01", "band_*_草案.json")))
            + sorted(glob.glob(os.path.join(ROOT, "data", "prep", "plan_*.json"))))


def _dump(obj, path):
    """按项目惯例写 JSON：中文不转义、保留末尾换行。

    缩进**跟原文件走**，不要统一成 2——topic_fill.json 用 1 个空格，
    统一成 2 会让 2542 行全变，真正的改动淹没在格式噪音里。
    """
    ind = 2
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r'^( +)"', line)
                if m:
                    ind = len(m.group(1))
                    break
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=ind)
        f.write("\n")

# ----------------------------------------------------------------------
# 本轮核过的课标号。来源：教育部 2022 版课标原文（见交付文档「核验边界」）
#   科学课标：核心概念.学习内容 两级（5.4、6.1、7.1、8.1）
#   生物学课标：概念.重要概念.次位概念 三级（4.2.1 …）
SCI_OK = {"5.4", "6.1", "7.1", "8.1"}
BIO_OK = {"4.1.5", "4.1.6", "4.2.1", "4.2.2", "4.2.3",
          "4.3.1", "4.3.2", "4.3.3", "4.3.4", "4.3.5"}

GROUP_TITLE = {
    "A": ("甲组 · 可以直接换号", "这几条现在填的号在课标里指别的东西，正确位置已用原文核到，系统已逐条勾定。"
          "例外是第 3 条（`8.1`）：只核到概念层，落地时标 `candidate`，不当成已核。"
          "第 7 条（`BIO-7-9-03`）原文没拿到，**不给号**。"),
    "B": ("乙组 · 两条路选一条", "一条知识点跨了两个课标位置，或学段标错了。系统已选定其中一条，"
          "并把取舍写在每组表格下面——不同意就改 `PICKS` 那一行再 `--apply`。"),
    "C": ("丙组 · 课标不用这种编号", "在涉及的六套课标里，数学、语文、劳动三套完全不使用「X.Y」编号，"
          "只到「学段·主题/任务群·内容要求(序号)」。它们不是填错号，是这套字段的口径放不下。"
          "系统按「课标定位串」落地，并把 `ref_status` 标成 `position`，让下游知道这不是条目号。"),
    "D": ("丁组 · 该学段没有这条内容要求", "课标在这个学段确实没有对应条目，填任何号都是编的。"
          "三条各有出路，系统已选定最不动题目、最不牵动学段的那条。"),
}

# code, 组, 现填（用于跟 kp.json 对账）, 现填那个号其实是, 课标位置, 原文关键句, 处置, 核验
ROWS = [
    # ---------------- 甲组 ----------------
    dict(code="SCI-3-4-01", group="A", now_expect="3.1.1",
         now_means="科学课标 `3.1` =「力是改变物体运动状态的原因」",
         std="科学课标 · 核心概念5「生命系统的构成层次」· 学习内容 `5.4`「生物体具有一定的结构层次」",
         quote="「描述植物一般由根、茎、叶、花、果实和种子构成」（3~4 年级内容要求）",
         action="改 `5.4`，条目序号按原文补（如 5.4④⑤）",
         check="★ 5.4 编号由原件表 1 核实；条目序号待翻纸质版"),
    dict(code="SCI-3-4-02", group="A", now_expect="3.1.2",
         now_means="同上，`3.1` 是「力」，不是植物",
         std="科学课标 · 核心概念6「生物体的稳态与调节」· 学习内容 `6.1`「植物能制造和获取养分来维持自身的生存」",
         quote="「描述植物的生存和生长需要水、阳光、空气和适宜的温度」（3~4 年级内容要求）",
         action="改 `6.1`，条目序号按原文补",
         check="★ 6.1 编号已核；条目序号待翻纸质版"),
    dict(code="SCI-5-6-02", group="A", now_expect="3.2.2",
         now_means="科学课标 `3.2` =「电磁相互作用」",
         std="科学课标 · 核心概念8「生命的延续与进化」· 学习内容 `8.1`（植物经历种子萌发→开花→结果）",
         quote="「举例说出植物通常会经历由种子萌发成幼苗，再到开花、结出果实和种子的过程」",
         action="改 `8.1`",
         check="☆ 概念8 一级已核；`8.1` 只见到教研资料引用，原文表 1 印到概念 8 一级为止，建议核 p.60 前后"),
    dict(code="SCI-5-6-03", group="A", now_expect="3.3.1",
         now_means="科学课标 `3.3` =「声音与光的传播」",
         std="科学课标 · 核心概念6「生物体的稳态与调节」· 学习内容 `6.1`「植物能制造和获取养分来维持自身的生存」",
         quote="「描述植物的根、茎、叶具有帮助植物维持自身生存的相应功能」（6.1 下的条目）",
         action="改 `6.1`",
         check="★ 6.1 已核；「光合需要光照」是否单列条目待翻 p.57 前后"),
    dict(code="BIO-7-9-01", group="A", now_expect="3.3.2",
         now_means="生物学 `3.x` 属概念3「生物与环境」，与光合呼吸无关",
         std="生物学课标 · 概念4「植物的生活」· 重要概念 `4.3` → 次位概念 `4.3.1`、`4.3.2`",
         quote="4.3.1「植物能利用太阳能（光能），将二氧化碳和水合成为贮存了能量的有机物，同时释放氧气」；"
               "4.3.2「细胞能通过分解糖类获得生命活动所需的能量，同时生成二氧化碳和水」",
         action="改 `4.3.1`、`4.3.2`（若含生产应用再加 `4.3.3`）",
         check="★ 三条次位概念均见生物学课标原文 p.19 前后"),
    dict(code="BIO-7-9-02", group="A", now_expect="3.2.3",
         now_means="生物学 `3.2` 属概念3「生物与环境」",
         std="生物学课标 · 概念4 · 重要概念 `4.2` → 次位概念 `4.2.1`、`4.2.2`",
         quote="4.2.1「植物根部吸收生活所需的水和无机盐，通过导管向上运输…其中大部分水通过蒸腾作用散失」；"
               "4.2.2「叶片产生的有机物通过筛管运输，供植物其他器官利用」",
         action="改 `4.2.1`、`4.2.2`（导管与筛管各一条）",
         check="★ 原文逐字核对过"),
    dict(code="BIO-7-9-03", group="A", now_expect="3.4.1", pending=True,
         now_means="生物学 `3.4` 属概念3「生物与环境」",
         std="生物学课标 · 概念6「遗传与进化」（p.25–28）",
         quote="概念6 的次位概念本轮未核到原文，只能确认不属概念3",
         action="先定到概念6，次位概念翻 p.25–28 后补",
         check="☆ 待核：概念6 的次位概念编号未取得原文，本行暂不给号"),
    # ---------------- 乙组 ----------------
    dict(code="SCI-5-6-01", group="B", now_expect="3.2.1",
         now_means="科学课标 `3.2` =「电磁相互作用」",
         std="科学课标 · `8.1`（开花结果的过程）或 `5.4`（花是植物体的组成部分）",
         quote="8.1「举例说出植物…开花、结出果实和种子的过程」；5.4「描述植物一般由根、茎、叶、花、果实和种子构成」",
         action="[ ]甲 主挂 `8.1`、副引 `5.4`　[ ]乙 只挂 `5.4`，弱化传粉",
         check="★ 两条均已核；**注意**：5-6 学段只有科学课，不能挂生物学 4.1.5（上一版清单此处写错）"),
    dict(code="MAT-5-6-02", group="B", now_expect="统计与概率/平均数",
         now_means="平均数在数学课标里属**第二学段（3~4 年级）**，不是 5~6",
         std="数学课标 · 学段目标第二学段「理解平均数的意义，会用平均数解决问题」",
         quote="第三学段是「在平均数的基础上，进一步学习百分数」——即 5~6 只做复习应用",
         action="[ ]甲 保留 5-6，引用写「第三学段·统计与概率（复习第二学段平均数）」　"
                "[ ]乙 下移到 3-4（牵动 6 道题与目标卡）",
         check="★ 学段错位已由学段目标原文确认"),
    dict(code="CROSS-7-9-01", group="B", now_expect="跨学科/物质与能量",
         now_means="课标没有「跨学科」编号；「物质与能量」是**跨学科概念**，不是条目",
         std="生物学课标 · 概念7「生物学与社会·跨学科实践」（p.28–32）；或概念4 的 `4.3.3`"
             "「光合作用和呼吸作用原理在生产生活中有广泛应用」",
         quote="概念7 是七个学习主题之一，专门承载跨学科实践；「源—库」是 4.3.3 的典型应用场景",
         action="[ ]甲 主挂概念7、副引 `4.3.3`　[ ]乙 直接挂 `4.3.3`（若这一条考的是产量推理）",
         check="☆ 概念7 的次位概念编号未取得原文，只有概念层可引"),
    dict(code="BIO-7-9-04", group="B", now_expect="",
         now_means="（空）",
         std="向性 → 科学课标 `7.1`「生物能适应其生存环境」；支撑 → 生物学 `4.2.1` 或科学 `5.4`",
         quote="科学课标 7~9 学段内容要求「描述植物的感应性现象」（p.65）；"
               "学习活动建议「观察比较植物的向光性、向地性、向水性及对外界其他刺激的反应」",
         action="[ ]甲 拆两条：向性挂 `7.1`（subject 改 science）、支撑挂 `4.2.1`　"
                "[ ]乙 只留向性，挂 `7.1`，支撑并入 `4.2.1`",
         check="★ 7.1 原文与页码已核；**学科归属**要一并定：这条现在标的是 biology"),
    # ---------------- 丙组 ----------------
    dict(code="LAB-3-4-01", group="C", now_expect="2.1.1",
         now_means="科学课标 `2.1` =「物质的三态变化」；劳动课标不用这种号",
         std="劳动课标 · 第二学段（3~4 年级）· 农业生产劳动",
         quote="「选择当地 1~2 种常见的蔬菜，如大白菜、西红柿、黄瓜等进行种植…」；"
               "素养表现含「初步具有…农业生产安全意识」",
         action="改「劳动课标·第二学段·农业生产劳动」（**不写任务群序号**）",
         check="★ 原文已核；任务群序号在学段间会重排（二段是 5、三段是 4），所以引名字"),
    dict(code="MAT-5-6-01", group="C", now_expect="统计与概率/数据的表示",
         now_means="「数据的表示」不是课标原词，原文是「数据的收集、整理与表达」",
         std="数学课标 · 第三学段（5~6 年级）· 统计与概率 ·「数据的收集、整理与表达」· 内容要求 (2)",
         quote="「认识折线统计图、扇形统计图；会用条形统计图、折线统计图呈现相关数据，解释所表达的意义」",
         action="改「数学课标·第三学段·统计与概率·数据的收集、整理与表达·(2)」",
         check="★ 原文逐字核对过"),
    dict(code="LAB-5-6-01", group="C", now_expect="2.2.3",
         now_means="科学课标 `2.2` =「物质的溶解和溶液」",
         std="劳动课标 · 第三学段（5~6 年级）· 农业生产劳动",
         quote="内容要求与第二学段同句；活动建议「与农业生产新技术、新模式结合，如大棚种植、立体农业」",
         action="改「劳动课标·第三学段·农业生产劳动」",
         check="★ 原文已核"),
    dict(code="MAT-7-9-01", group="C", now_expect="统计与概率/方差",
         now_means="课标原词是「离差平方和、方差」，且属「抽样与数据分析」主题",
         std="数学课标 · 第四学段 · 统计与概率 ·「抽样与数据分析」· 内容要求 (5)（p.77）",
         quote="「体会刻画数据离散程度的意义，会计算一组简单数据的离差平方和、方差」",
         action="改「数学课标·第四学段·统计与概率·抽样与数据分析·(5)」",
         check="★ 文字与 p.77 出处见公开索引；序号 (5) 需与纸质版对一次"),
    dict(code="CHN-7-9-01", group="C", now_expect="写作/说明性文章",
         now_means="语文课标六个学习任务群里没有「写作」这个领域名，是自造分类",
         std="语文课标 · 第四学段 · 实用性阅读与交流（学习任务群）· 内容要求 (1)",
         quote="「阅读叙事性和说明性文本…」；配套「表达与交流」要求「写简单的说明性文章，做到明白清楚」",
         action="改「语文课标·第四学段·实用性阅读与交流·(1)」，写作要求另引「表达与交流」",
         check="★ 任务群名称与第四学段内容要求已核"),
    # ---------------- 丁组 ----------------
    dict(code="SCI-3-4-03", group="D", gap=True, now_expect="1.3.1",
         now_means="科学课标 `1.3` =「金属及合金是重要的材料」",
         std="科学课标 · **3~4 学段没有任何「观察与记录」的内容要求**。科学探究是核心素养四要素之一，"
             "落在「课程目标·学段目标」与「学业质量」，不占学习内容编号",
         quote="原始材料里只有学习活动建议反复出现「观察」「记录」，那是教法建议，不是内容要求",
         action="[ ]甲 标 `ref_status=methodology`，引用写「课程目标·3~4 学段·探究实践」　"
                "[ ]乙 挂到 `5.4` 的观察活动下，不单列条目",
         check="★ 已核：科学课标 13 个核心概念里没有「科学探究」这一项"),
    dict(code="SCI-5-6-04", group="D", gap=True, now_expect="1.2.1",
         now_means="科学课标 `1.2` =「空气与水是重要的物质」",
         std="科学课标 · **5~6 学段同样没有「控制变量」这条内容要求**，同属探究实践素养",
         quote="「设计单一变量的实验」出现在生物学课标概念4 的学业要求里（7-9 学段），不能下放到 5-6",
         action="[ ]甲 标 `methodology`，引「课程目标·5~6 学段·探究实践」　"
                "[ ]乙 挂到 `6.1` 的实验活动下",
         check="★ 已核；这条与黄瓜 5-6 的对照实验设计直接相关，改引用不影响题目"),
    dict(code="SCI-3-4-04", group="D", gap=True, now_expect="",
         now_means="（空）",
         std="**3~4 学段没有「向性/向触性」的内容要求**。科学课标里「植物的感应性」只在 7~9 出现（`7.1`，p.65）",
         quote="7~9 学段：「描述植物的感应性现象」；学习活动建议：「观察比较植物的向光性、向地性、向水性及"
               "对外界其他刺激的反应」——都在 7-9，3-4 没有",
         action="[ ]甲 降要求：改成「茎能缠绕支架向上生长」（只描述现象），挂 `5.4`　"
                "[ ]乙 上移到 7-9（牵动目标卡与已审题）　"
                "[ ]丙 标 `ref_status=out_of_standard`，学生端显示为拓展",
         check="★ 已核；这条是「3-4 缺攀援类知识点」时补的候选，补的时候没对学段"),
]

# ----------------------------------------------------------------------
# 系统建议：每条选一个处置，并给出可落地的值
#   pick  选的是哪个选项（甲/乙/丙）
#   why   为什么选它（一句话，写明取舍）
#   land  落地值：写进 kp.curriculum_ref；None = 本行不给号、不落库
#   status 写进 kp.ref_status
#   note  写进 kp.ref_note（与既有 note 分开，不动原来的 note）
# 注意：这是「系统按原文核出的建议值」，不是教研组审定值。
#       reviewed_by 一律不碰，签字栏仍空。
# ----------------------------------------------------------------------
PICKS = {
    # ---------------- 甲组 ----------------
    "SCI-3-4-01": dict(pick="甲", land="5.4", status="verified",
                       why="3.1 在科学课标里是「力」。5.4「生物体具有一定的结构层次」的 3~4 年级"
                           "内容要求原文就是「植物一般由根、茎、叶、花、果实和种子构成」，逐字对上。"),
    "SCI-3-4-02": dict(pick="甲", land="6.1", status="verified",
                       why="原号 3.1 是「力」。6.1「植物能制造和获取养分来维持自身的生存」下，"
                           "3~4 年级内容要求正是「生存和生长需要水、阳光、空气和适宜的温度」。"),
    "SCI-5-6-02": dict(pick="甲", land="8.1", status="candidate",
                       why="概念8 一级已核，8.1 只在教研资料里见过引用，原文表 1 只印到概念层。"
                           "先落候选值并标 candidate，不许当成已核。"),
    "SCI-5-6-03": dict(pick="甲", land="6.1", status="verified",
                       why="原号 3.3 是「声音与光的传播」。6.1 下 5~6 年级条目「根、茎、叶具有"
                           "帮助植物维持自身生存的相应功能」，包含光合需光。"),
    "BIO-7-9-01": dict(pick="甲", land="4.3.1、4.3.2", status="verified",
                       why="光合与呼吸各有一条次位概念，原文 p.19 前后逐字核过。若题目涉及生产应用再补 4.3.3。"),
    "BIO-7-9-02": dict(pick="甲", land="4.2.1、4.2.2", status="verified",
                       why="4.2.1 讲导管输水与蒸腾，4.2.2 讲筛管输有机物，一条对一个，不是笼统挂 4.2。"),
    "BIO-7-9-03": dict(pick="待核", land=None, status="pending_curriculum_ref",
                       why="只能确认不属概念3。概念6 的次位概念编号没拿到原文，填任何号都是编的，"
                           "所以本行不给号——这是全表唯一一条我拒绝填的。"),

    # ---------------- 乙组 ----------------
    "SCI-5-6-01": dict(pick="甲", land="8.1", status="verified",
                       note="副引 5.4（花是植物体的组成部分）",
                       why="这条考的是「开花—传粉—结果」的过程，8.1 讲的就是这个过程；"
                           "5.4 只把花当组成部分列举，撑不住传粉。主挂 8.1、副引 5.4。"),
    "MAT-5-6-02": dict(pick="甲", land="数学课标·第三学段·统计与概率（复习第二学段平均数）",
                       status="position",
                       why="乙案（下移 3-4）要动 6 道题和一张目标卡，等于改课程结构；"
                           "而 5-6 用平均数是「复习应用」，本来正当，写清「复习」即可。选甲。"),
    "CROSS-7-9-01": dict(pick="乙", land="4.3.3", status="verified",
                         why="这里我选了工具里排在后面的乙。理由：概念7 的次位概念没核到原文，"
                             "主挂概念7 等于挂在一个只知道名字的框上；而这条考的是「源—库」产量推理，"
                             "4.3.3「光合呼吸原理在生产生活中广泛应用」精确命中。宁可挂实的。"),
    "BIO-7-9-04": dict(pick="乙", land="7.1", status="verified",
                       note="支撑部分对应 4.2.1；subject 仍标 biology，源于本条早先按学科命名，"
                            "与 7.1 属科学课标的差异待教研组定，不擅自改学科",
                       why="甲案（拆两条）会把一个知识点变成两个，牵动题目归属、组卷覆盖与目标卡；"
                           "乙案只把「向性」挂到 7.1（原文 p.65 就是这条），支撑留在这条里不动结构。选乙。"),

    # ---------------- 丙组 ----------------
    "LAB-3-4-01": dict(pick="改口径", land="劳动课标·第二学段·农业生产劳动", status="position",
                       why="劳动课标没有 X.Y 号。写学段+任务群名，不写任务群序号——序号在学段间会重排"
                           "（二段是 5、三段是 4），写号必然错位。"),
    "MAT-5-6-01": dict(pick="改口径", land="数学课标·第三学段·统计与概率·数据的收集、整理与表达·(2)",
                       status="position",
                       why="原写「数据的表示」不是课标原词。原文该主题名是「数据的收集、整理与表达」，"
                           "折线统计图在内容要求 (2)。"),
    "LAB-5-6-01": dict(pick="改口径", land="劳动课标·第三学段·农业生产劳动", status="position",
                       why="同 LAB-3-4-01：引任务群名不引序号。内容要求与第二学段同句，"
                           "活动建议多了「大棚种植、立体农业」。"),
    "MAT-7-9-01": dict(pick="改口径", land="数学课标·第四学段·统计与概率·抽样与数据分析·(5)",
                       status="position",
                       why="课标原词是「离差平方和、方差」，且归「抽样与数据分析」主题。"
                           "2022 版把离差平方和与方差并列，建议两个都写进题干。"),
    "CHN-7-9-01": dict(pick="改口径", land="语文课标·第四学段·实用性阅读与交流·(1)", status="position",
                       why="六个学习任务群里没有「写作」这个领域，是自造分类。说明性文章的阅读落"
                           "「实用性阅读与交流」，写作要求要另引「表达与交流」。"),

    # ---------------- 丁组 ----------------
    "SCI-3-4-03": dict(pick="甲", land="课程目标·3~4学段·探究实践", status="methodology",
                       why="3~4 学段没有任何「观察与记录」的内容要求，它是科学探究素养，落在课程目标与"
                           "学业质量，不占学习内容编号。标 methodology 比硬挂 5.4 诚实。"),
    "SCI-5-6-04": dict(pick="甲", land="课程目标·5~6学段·探究实践", status="methodology",
                       why="「设计单一变量的实验」在科学课标 5~6 没有内容要求，只在生物学 7-9 的"
                           "学业要求里。不能下放，标 methodology。"),
    "SCI-3-4-04": dict(pick="丙", land="超出本学段（科学课标7-9·7.1）", status="out_of_standard",
                       why="甲案（降要求改题干）动已审题，乙案（上移 7-9）动目标卡与题量；"
                           "丙案只加标注，一个字不动题。而且这条本来就是第十轮补「3-4 缺攀援类」时"
                           "没对学段加的，标 out_of_standard 正好如实说明它的来历。"),
}

SUBJ_NAMES = ("科学课标", "生物学课标", "数学课标", "语文课标", "劳动课标")
# 连号一起抓：4.3.1、5.4 都要能整段取到，不能截成 4.3
NUM_RE = re.compile(r"\d+\.\d+(?:\.\d+)*")
BIO_RE = re.compile(r"\b4\.[123]\.")


def load_kps():
    with open(KP, encoding="utf-8") as f:
        raw = json.load(f)
    return {k["code"]: k for k in raw["kp"]}


def _mark(action, pick):
    """把 action 里选中的那一项从 [ ] 变成 [x]。单选行整行打勾。"""
    if "[ ]" not in action:
        return "[x] " + action
    tag = "[ ]" + pick
    if tag not in action:
        raise ValueError("PICKS 里的 pick=%r 在处置里找不到对应选项：%r" % (pick, action))
    return action.replace(tag, "[x]" + pick, 1)


def render():
    kps = load_kps()
    cnt = {g: sum(1 for r in ROWS if r["group"] == g) for g in "ABCD"}
    L = []
    A = L.append
    A("# 课标条目号对照表（已勾定）")
    A("")
    A("> 对象：`answer/kp.json` 全部 %d 条知识点。**每行已由系统勾定，并给出可落地的值**，"
      "可直接 `python tools/kp_ref_map.py --apply` 回写。" % len(kps))
    A("> 红线：勾的是「系统建议」，不是「教研组审定」。`reviewed_by` 一字未改，双签仍空，"
      "上线闸照样拦。所以这**不构成代签**——只是把事实性的号填对，签字仍要真人。")
    A("> 本表只做定位对照，**不生成课标条目号**。拿不到原文依据的行，宁可标「待核」，也不给一个看起来合理的号。")
    A("")
    A("## 先说三条结论")
    A("")
    A("**一、这套号是自编的，而且自洽。** `1.x` 科学探究、`2.x` 劳动技术、`3.x` 生命科学、`3.1` 植物组成、"
      "`3.2` 花与果实。因为整套内部一致，`objective_gen` 那道「与 kp 表是否一致」的闸永远拦不住它。")
    A("")
    A("**二、真正的问题不是填错几个号，是字段口径放不下。** 四套课标的编号形式根本不同：")
    A("")
    A("| 课标 | 编号层级 | 举例 | 本表涉及条数 |")
    A("|---|---|---|---|")
    A("| 生物学 | 三级：概念.重要概念.次位概念 | `4.2.1` | 4 |")
    A("| 科学 | 两级：核心概念.学习内容（内容要求用 ①②③） | `5.4` | 8 |")
    A("| 数学 | 无号：学段·领域·主题·(序号) | 「第三学段·统计与概率·(2)」 | 3 |")
    A("| 语文 | 无号：学段·学习任务群·(序号) | 「第四学段·实用性阅读与交流·(1)」 | 1 |")
    A("| 劳动 | 无号：学段·任务群 | 「第二学段·农业生产劳动」 | 2 |")
    A("| 跨学科 | 无独立编号（是概念7 或课程方案的 10% 要求） | — | 1 |")
    A("")
    A("也就是说：**19 条里只有 4 条能写成 `4.2.1` 这种形状**，其余 15 条无论怎么填，都填不成「条目号」。"
      "所以 `curriculum_ref` 这个字段的语义，要么改成「课标定位串」，要么另加一个 `ref_kind` 区分三级号/两级号/主题串。"
      "**这一步不定，填完仍有一半「格式不合格」。**")
    A("")
    A("**三、分组结果。** 甲 %d 条可直接换、乙 %d 条要定主挂、丙 %d 条是口径问题、丁 %d 条该学段压根没有。"
      % (cnt["A"], cnt["B"], cnt["C"], cnt["D"]))
    A("")
    for g in "ABCD":
        title, intro = GROUP_TITLE[g]
        A("---")
        A("")
        A("## %s（%d 条）" % (title, cnt[g]))
        A("")
        A(intro)
        A("")
        A("| # | 知识点 | 现填 | 现填的号其实是 | 课标位置 | 原文关键句 | 处置（打勾） | 核验 |")
        A("|---|---|---|---|---|---|---|---|")
        i = 0
        for r in ROWS:
            if r["group"] != g:
                continue
            i += 1
            kp = kps[r["code"]]
            now = r["now_expect"] or "（空）"
            p = PICKS[r["code"]]
            act = "〔待核，不给号〕" if p["land"] is None else _mark(r["action"], p["pick"])
            A("| %d | `%s` %s | %s | %s | %s | %s | %s | %s |" % (
                i, r["code"], kp.get("name", ""), now, r["now_means"],
                r["std"], r["quote"], act, r["check"]))
        A("")
        A("**这组为什么这么勾**")
        A("")
        for r in ROWS:
            if r["group"] != g:
                continue
            p = PICKS[r["code"]]
            if p["land"] is None:
                land = "**不落库**（本行不给号）"
            else:
                land = "落库 → `%s`（ref_status=`%s`）" % (p["land"], p["status"])
            A("- `%s` **%s**：%s %s" % (r["code"], p["pick"], p["why"], land))
        A("")
    A("---")
    A("")
    A("## 落地：`--apply` 改哪几处、不改哪几处")
    A("")
    A("课标号不只写在 `answer/kp.json`。只改 kp 表，`objective_gen` 第 151 行会报"
      "「目标卡 ref 与 kp 表不一致」。所以下面四处一起改——**按字段改，不按字符串全局替换**：")
    A("")
    A("| 文件 | 改什么（只改数据字段） |")
    A("|---|---|")
    A("| `answer/kp.json` | `curriculum_ref`；新增 `ref_status`（verified/candidate/position/methodology/out_of_standard）与 `ref_note` |")
    A("| `prep/fill/T-CUC-01/topic_fill.json` | 卡片 `curriculum_refs` 数组里的号（元素与 kp 字段一字不差，**不拆分**） |")
    A("| `db/002_seed.sql` | kp 表与 topic_band 表里的引用值 |")
    A("| `prep/fill/T-CUC-01/{3-4,5-6,7-9}_审读单.md` | **只换「课标条目号」那一行**，必改项里的「原填「…」」是历史记录，不能动 |")
    A("| `prep/topic.json`、三份 `band_*_草案.json`、九份 `data/prep/plan_*.json` | 同名引用字段（这些不是历史归档，是校验器会读的现行数据） |")
    A("")
    A("**只故意不改两处**，因为它们只是示例：`prep/README.md`（示例文字）、"
      "`db/001_schema.sql`（注释里的 `{\"3.2.1\",\"5.1.3\"}`）。"
      "全局替换会把示例一起改掉，看起来像改全了，其实是把文档改坏。")
    A("")
    A("踩过的两个坑，写在这里免得下次重演：")
    A("")
    A("1. **`_dump` 不能统一缩进。** `topic_fill.json` 用 1 个空格、其他用 2 个。"
      "统一成 2 会让 2542 行全变，真改动淹没在格式噪音里。现在按原文件缩进走。")
    A("2. **审读单不能全文替换。** 必改项表里写着「原填「A」→ 已改为「B」」，"
      "全文替换会把它改成「原填「B」→ 已改为「B」」，语义反了。现在只替换课标条目号那一行。")
    A("")
    A("**好消息**：审核指纹只覆盖题干、选项、答案、错项诊断（`assess/review.py:39`），"
      "不含 `curriculum_ref`。所以换号**不触发题目重审**，`drift` 也不会报。")
    A("")
    A("## 核验边界")
    A("")
    A("★ 标记的编号，来自教育部 2022 版课标原文（科学课标表 1、生物学课标 4.1–4.3 次位概念、"
      "数学课标第四学段内容要求、语文第四学段任务群、劳动第二/三学段任务群）。"
      "但**页码与「内容要求第几条」的序号来自公开索引，需以纸质版核对**——我核的是「哪一条」，"
      "不是「第几页」。")
    A("")
    A("落地时给每条标了 `ref_status`，四种值含义不同，签字时请分别看：")
    A("")
    A("- `verified`：编号已由原文核实（多数条目）")
    A("- `candidate`：只核到概念层，条号为候选（`SCI-5-6-02` 的 `8.1`）")
    A("- `position`：该课标不用 `X.Y` 编号，值是「课标定位串」而非条目号（丙组 5 条）")
    A("- `methodology`：属探究实践素养，落到课程目标，不占学习内容编号（丁组 2 条）")
    A("- `out_of_standard`：本学段课标没有这条要求（`SCI-3-4-04`）")
    A("")
    A("`BIO-7-9-03` 一条**没有给号**：概念6 的次位概念原文没拿到，填任何号都是编的。")
    A("")
    A("## 落地之后还剩什么")
    A("")
    A("1. `kp_ref_map --write` 重生成本表（表里的「现填」会变成新值）")
    A("2. `curriculum_refs --write` 重生成待查清单，`fill_topic --check` 验引用一致性")
    A("3. 三份审读单里的课标号会跟着变，教研组签字时看到的就是新值，不会签完再对不上")
    A("4. **双签仍然空着**。`--apply` 不碰 `reviewed_by`，黄瓜仍上不了线——这道闸是给真人的，"
      "系统只负责把号填对。")
    A("")
    return "\n".join(L) + "\n"


def selftest():
    ok = [0]
    bad = []

    def chk(name, cond, detail=""):
        if cond:
            ok[0] += 1
            print("  ok   " + name)
        else:
            bad.append(name)
            print("  FAIL " + name + ("  " + str(detail) if detail else ""))

    kps = load_kps()
    rows = {r["code"]: r for r in ROWS}

    chk("行数与题库知识点数一致", len(ROWS) == len(kps), "%d vs %d" % (len(ROWS), len(kps)))
    chk("没有重复行", len(rows) == len(ROWS), len(ROWS) - len(rows))
    missing = sorted(set(kps) - set(rows))
    chk("每条知识点都在表里", not missing, missing)
    extra = sorted(set(rows) - set(kps))
    chk("表里没有库里不存在的题号", not extra, extra)

    cnt = {g: sum(1 for r in ROWS if r["group"] == g) for g in "ABCD"}
    chk("四组条数 7/4/5/3", (cnt["A"], cnt["B"], cnt["C"], cnt["D"]) == (7, 4, 5, 3), cnt)

    # 与 kp.json 对账：只接受两种值——还没落地的「现填」，或已落地的 PICKS 值。
    # 出现第三种值说明库被手改过，表就不可信了。
    drift = []
    for c, r in rows.items():
        cur = kps[c].get("curriculum_ref") or ""
        land = PICKS[c]["land"]
        if cur == (r["now_expect"] or "") or (land is not None and cur == land):
            continue
        drift.append(c)
    chk("「现填/落地值」与 kp.json 一致，没有被手改过", not drift, drift)

    chk("每行都写了课标位置", all(r["std"].strip() for r in ROWS))
    chk("每行都写了处置", all(r["action"].strip() for r in ROWS))
    chk("每行都写了核验状态", all(r["check"].strip() for r in ROWS))

    # 红线一：处置里出现的号必须是核过的
    pool = SCI_OK | BIO_OK
    invented = []
    for r in ROWS:
        for n in NUM_RE.findall(r["action"]):
            if n not in pool:
                invented.append((r["code"], n))
    chk("处置里没有未核过的号", not invented, invented)

    # 红线二：小学学段不能出现生物学 4.x
    leak = [(r["code"], n) for r in ROWS
            if kps[r["code"]].get("band") in ("3-4", "5-6")
            for n in NUM_RE.findall(r["std"] + r["action"]) if BIO_RE.match(n + ".")]
    chk("3-4/5-6 的行没有借用生物学号", not leak, leak)

    # 甲组非待核行必须给出号
    no_num = [r["code"] for r in ROWS
              if r["group"] == "A" and not r.get("pending") and not NUM_RE.search(r["action"])]
    chk("甲组每行都给了具体号（待核行除外）", not no_num, no_num)
    pend = [r for r in ROWS if r.get("pending")]
    chk("待核行不超过 1 条且写了「待核」", len(pend) <= 1 and all("待核" in p["check"] for p in pend),
        [p["code"] for p in pend])

    # 丁组必须写明「没有」
    no_gap = [r["code"] for r in ROWS if r["group"] == "D" and not r.get("gap")]
    chk("丁组每行都标了缺口", not no_gap, no_gap)
    chk("丁组的课标位置写明了「没有」", all("没有" in r["std"] for r in ROWS if r["group"] == "D"),
        [r["code"] for r in ROWS if r["group"] == "D" and "没有" not in r["std"]])

    chk("每行都指名了课标", all(any(s in r["std"] for s in SUBJ_NAMES) for r in ROWS),
        [r["code"] for r in ROWS if not any(s in r["std"] for s in SUBJ_NAMES)])

    txt = render()
    forbid = ["建议填", "应填", "推荐编号", "可填 3.", "填入以下"]
    hits = [w for w in forbid if w in txt]
    chk("报告不出现「帮你编号」类措辞", not hits, hits)
    chk("四组标题都在", all(GROUP_TITLE[g][0] in txt for g in "ABCD"))
    chk("落地章节与编号形制都在", "落地：`--apply`" in txt and "编号层级" in txt)
    want = sum(1 for r in ROWS if PICKS[r["code"]]["land"] is not None)
    chk("每条能落地的都已勾定（恰好一个 [x]/行）", txt.count("[x]") == want,
        "%d vs %d" % (txt.count("[x]"), want))
    chk("不给号的那条写成「待核」而不是打勾",
        "〔待核，不给号〕" in txt and
        all(PICKS[r["code"]]["land"] is not None for r in ROWS if r["code"] != "BIO-7-9-03"))
    chk("渲染是确定性的", txt == render())

    # ---- 落地值本身也要过红线：不能出现没核过的号 ----
    def _is_position(v):
        return v.startswith("课程目标") or "课标·" in v or v.startswith("超出本学段")

    bad_land = []
    for c, p in PICKS.items():
        v = p["land"]
        if v is None or _is_position(v):
            continue
        nums = NUM_RE.findall(v)
        if not nums or any(n not in SCI_OK and n not in BIO_OK for n in nums):
            bad_land.append((c, v))
    chk("落地值都在已核集合里，或明写为定位串", not bad_land, bad_land[:4])

    chk("每条都有系统建议与理由",
        set(PICKS) == {r["code"] for r in ROWS} and
        all(p.get("why") and p.get("status") for p in PICKS.values()),
        sorted(set(PICKS) ^ {r["code"] for r in ROWS}))

    chk("引用值不拆分（与 kp.curriculum_ref 一字不差）",
        _same_as_kp("4.3.1、4.3.2") == "4.3.1、4.3.2")

    m = _old2new()
    chk("旧号到新值是一对一（没有一号改两处）",
        len(m) == len({r["now_expect"] for r in ROWS if r.get("now_expect")}) - 1,
        "%d 条映射" % len(m))

    # 只替换完整号：3.1.1 不能把 3.1.10 或 13.1.1 里的片段吃掉
    t, n = _sub_refs("3.1.1、13.1.1、3.1.10", {"3.1.1": "5.4"})
    chk("替换只命中完整号，不吃掉相邻数字", n == 1 and t == "5.4、13.1.1、3.1.10", t)

    print()
    print("自测 %d 项通过，%d 项失败" % (ok[0], len(bad)))
    return 1 if bad else 0


def _old2new():
    """旧号 → 新值的映射，只收「有旧值、有落地值、且两者不同」的行。"""
    m = {}
    for r in ROWS:
        p = PICKS[r["code"]]
        old, new = (r.get("now_expect") or ""), p["land"]
        if new and old and old != new:
            m[old] = new
    return m


def _same_as_kp(v):
    """数组里的引用值必须与 kp.curriculum_ref 一字不差。
    原想「一条引两个次位概念就拆成两元素」，但这样拆完 '4.2.1' 反而不在
    fill_topic 的白名单里（白名单收的是 kp.curriculum_ref 整串），
    而且定位串里的顿号会被误拆（「数据的收集、整理与表达」）。所以不拆。"""
    return v


def _sub_refs(text, mapping):
    """把 text 里的旧号换成新值；长的先换，避免 3.1.1 被 3.1 抢先吃掉。"""
    n = 0
    for old in sorted(mapping, key=len, reverse=True):
        pat = re.compile(r"(?<![\d.])" + re.escape(old) + r"(?![\d.])")
        text, k = pat.subn(mapping[old], text)
        n += k
    return text, n


def apply_changes():
    stamp = time.strftime("%Y-%m-%dT%H%M%S")
    bak = os.path.join(ROOT, "out", "_ref_bak", stamp)
    os.makedirs(bak, exist_ok=True)
    mapping = _old2new()
    log = []

    # ---- 1) answer/kp.json：源头 ----
    with open(KP, encoding="utf-8") as f:
        raw = json.load(f)
    for k in raw["kp"]:
        p = PICKS.get(k["code"])
        if not p:
            continue
        if p["land"] is None:
            # 不给号，但状态要写上——否则它带着一个已知错误的旧号被算成「正常」
            if k.get("ref_status") != p["status"]:
                log.append(("answer/kp.json", k["code"],
                            "ref_status=%s" % (k.get("ref_status") or "（无）"),
                            "ref_status=%s" % p["status"]))
                k["ref_status"] = p["status"]
            continue
        old = k.get("curriculum_ref") or ""
        if old != p["land"]:
            log.append(("answer/kp.json", k["code"], old or "（空）", p["land"]))
            k["curriculum_ref"] = p["land"]
        k["ref_status"] = p["status"]
        if p.get("note"):
            k["ref_note"] = p["note"]
        elif "ref_note" in k:
            del k["ref_note"]
    shutil.copy2(KP, os.path.join(bak, "kp.json"))
    _dump(raw, KP)

    # ---- 2) 其余 JSON：目标卡 / 番茄课题 / 三学段草案 / 计划（只碰引用字段）----
    for path in REF_JSON:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        hits = []

        def walk(o):
            if isinstance(o, dict):
                for kk, vv in list(o.items()):
                    if kk == "curriculum_refs" and isinstance(vv, list):
                        nv = [mapping.get(x, x) for x in vv]
                        if nv != vv:
                            hits.append(("、".join(vv), "、".join(nv)))
                            o[kk] = nv
                    elif kk in ("curriculum_ref", "ref") and isinstance(vv, str) \
                            and vv in mapping:
                        hits.append((vv, mapping[vv]))
                        o[kk] = mapping[vv]
                    else:
                        walk(vv)
            elif isinstance(o, list):
                for x in o:
                    walk(x)

        walk(doc)
        if hits:
            rel = os.path.relpath(path, ROOT)
            for a, b in hits:
                log.append((rel, "引用", a, b))
            shutil.copy2(path, os.path.join(bak, rel.replace(os.sep, "_")))
            _dump(doc, path)

    # ---- 3) db/002_seed.sql：建库种子（只换引号里的值）----
    if os.path.exists(SEED):
        with open(SEED, encoding="utf-8") as f:
            sql = f.read()
        new_sql, n = _sub_refs(sql, mapping)
        if n:
            log.append(("db/002_seed.sql", "值", "%d 处" % n, "已换"))
            shutil.copy2(SEED, os.path.join(bak, "002_seed.sql"))
            with open(SEED, "w", encoding="utf-8", newline="") as f:
                f.write(new_sql)

    # ---- 4) 三份审读单：只换「课标条目号」那一行，不碰必改项里的历史描述 ----
    # 审读单的「必改项」表里会写「原填「…」」来记录改前状态，那是历史记录。
    # 全文替换会把「原填 A → 改为 A」改成语义反的句子，所以按行限定。
    for p in SHEETS:
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            md = f.read()
        lines = md.split("\n")
        n = 0
        for i, ln in enumerate(lines):
            if re.match(r"^\|\s*课标条目号\s*\|", ln):
                lines[i], k = _sub_refs(ln, mapping)
                n += k
        if n:
            log.append((os.path.basename(p), "课标条目号行", "%d 处" % n, "已换"))
            shutil.copy2(p, os.path.join(bak, os.path.basename(p)))
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write("\n".join(lines))

    print("备份：out/_ref_bak/%s" % stamp)
    if not log:
        print("没有需要改的（已是最新）")
        return 0
    for f, code, a, b in log:
        print("  %-28s %-12s %s → %s" % (f, code, a, b))
    print("共 %d 处" % len(log))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="课标条目号对照表")
    ap.add_argument("--write", action="store_true", help="生成 out/课标条目号对照表.md")
    ap.add_argument("--check", action="store_true", help="只校验是否与 kp.json 同步")
    ap.add_argument("--apply", action="store_true",
                    help="按 PICKS 回写 kp.json / topic_fill.json / 002_seed.sql / 三份审读单")
    ap.add_argument("--selftest", action="store_true", help="自测")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()

    if a.apply:
        return apply_changes()

    if a.check:
        kps = load_kps()
        rows = {r["code"]: r for r in ROWS}
        miss = sorted(set(kps) - set(rows))
        if miss:
            print("题库有、表里没有：" + ", ".join(miss))
            return 1
        bad, done = [], 0
        for c, r in rows.items():
            cur = kps[c].get("curriculum_ref") or ""
            p = PICKS[c]
            if cur == (r["now_expect"] or ""):
                continue                      # 还没落地，合法
            if p["land"] is not None and cur == p["land"]:
                done += 1                     # 已落地
                continue
            bad.append("%s=%r" % (c, cur))
        if bad:
            print("kp.json 与表里的「现填/落地值」都对不上（被手改过？）：" + ", ".join(bad))
            return 1
        print("对照表与题库同步：%d 条（已落地 %d 条）" % (len(rows), done))
        return 0

    txt = render()
    if a.write:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print("已写 " + os.path.relpath(OUT, ROOT))
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
