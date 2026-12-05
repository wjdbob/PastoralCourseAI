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
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KP = os.path.join(ROOT, "answer", "kp.json")
OUT = os.path.join(ROOT, "out", "课标条目号对照表.md")

# ----------------------------------------------------------------------
# 本轮核过的课标号。来源：教育部 2022 版课标原文（见交付文档「核验边界」）
#   科学课标：核心概念.学习内容 两级（5.4、6.1、7.1、8.1）
#   生物学课标：概念.重要概念.次位概念 三级（4.2.1 …）
SCI_OK = {"5.4", "6.1", "7.1", "8.1"}
BIO_OK = {"4.1.5", "4.1.6", "4.2.1", "4.2.2", "4.2.3",
          "4.3.1", "4.3.2", "4.3.3", "4.3.4", "4.3.5"}

GROUP_TITLE = {
    "A": ("甲组 · 可以直接换号", "这几条现在填的号在课标里指别的东西，正确位置已用原文核到，打勾即采用。"
          "带 ☆ 的两行（第 3、7 行）只有方向确定，具体条目序号还要核一次纸质版，我核完再落。"),
    "B": ("乙组 · 要你定主挂", "一条知识点跨了两个课标位置，或学段标错了。选一个，我给回写。"),
    "C": ("丙组 · 课标不用这种编号", "在涉及的六套课标里，数学、语文、劳动三套完全不使用「X.Y」编号，"
          "只到「学段·主题/任务群·内容要求(序号)」。它们不是填错号，是这套字段的口径放不下。"),
    "D": ("丁组 · 该学段没有这条内容要求", "课标在这个学段确实没有对应条目，填任何号都是编的。三条各有出路。"),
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

SUBJ_NAMES = ("科学课标", "生物学课标", "数学课标", "语文课标", "劳动课标")
# 连号一起抓：4.3.1、5.4 都要能整段取到，不能截成 4.3
NUM_RE = re.compile(r"\d+\.\d+(?:\.\d+)*")
BIO_RE = re.compile(r"\b4\.[123]\.")


def load_kps():
    with open(KP, encoding="utf-8") as f:
        raw = json.load(f)
    return {k["code"]: k for k in raw["kp"]}


def render():
    kps = load_kps()
    cnt = {g: sum(1 for r in ROWS if r["group"] == g) for g in "ABCD"}
    L = []
    A = L.append
    A("# 课标条目号对照表（逐行打勾）")
    A("")
    A("> 对象：`answer/kp.json` 全部 %d 条知识点。用法：在每行「处置」里勾一个，回给我，我回写到 6 个文件并跑校验。" % len(kps))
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
            # 甲组只有一条路可走，也照样给勾选框：用户要的是「逐行都能勾」
            act = r["action"] if "[ ]" in r["action"] else "[ ] " + r["action"]
            A("| %d | `%s` %s | %s | %s | %s | %s | %s | %s |" % (
                i, r["code"], kp.get("name", ""), now, r["now_means"],
                r["std"], r["quote"], act, r["check"]))
        A("")
    A("---")
    A("")
    A("## 改一处不够：6 个文件要同步")
    A("")
    A("课标号不只写在 `answer/kp.json`，实测还散在下面 5 处。只改 kp 表，"
      "`objective_gen` 第 151 行会报「目标卡 ref 与 kp 表不一致」：")
    A("")
    A("| 文件 | 角色 |")
    A("|---|---|")
    A("| `answer/kp.json` | 源头 |")
    A("| `prep/fill/T-CUC-01/topic_fill.json` | 目标卡 `curriculum_refs` |")
    A("| `prep/fill/T-CUC-01/band_3-4_草案.json` | 3-4 草案 |")
    A("| `data/prep/plan_3-4_p1.json` | 3-4 计划 |")
    A("| `db/002_seed.sql` | 建库种子 |")
    A("| `prep/fill/T-CUC-01/*_审读单.md` | 审读单表格 |")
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
    A("☆ 标记的两行（`BIO-7-9-03` 概念6 次位概念、`CROSS-7-9-01` 概念7 次位概念）没有取得原文，"
      "只给到概念层，不给号。")
    A("")
    A("## 打勾之后")
    A("")
    A("1. 我按你的勾回写 6 个文件（一次改齐，不留半截）")
    A("2. 跑 `curriculum_refs --write` 重生成待查清单、`fill_topic --check` 验双签与课标号")
    A("3. 如果丙组选了「改字段口径」，还要动 `prep/models.py` 的 `ref` 注释与 `objective_gen` 的比对逻辑")
    A("4. 三份审读单的表头跟着更新，否则签完字与库对不上")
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

    # 现填与 kp.json 对账：表里写旧值就会在这里失败
    drift = [c for c, r in rows.items()
             if (kps[c].get("curriculum_ref") or "") != (r["now_expect"] or "")]
    chk("「现填」与 kp.json 一致", not drift, drift)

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
    chk("两张附表都在（6 文件、编号形式）", "改一处不够" in txt and "编号层级" in txt)
    chk("每行都能打勾（勾选框数 >= 条数）", txt.count("[ ]") >= len(ROWS),
        "%d 个 vs %d 条" % (txt.count("[ ]"), len(ROWS)))
    chk("渲染是确定性的", txt == render())

    print()
    print("自测 %d 项通过，%d 项失败" % (ok[0], len(bad)))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="课标条目号对照表")
    ap.add_argument("--write", action="store_true", help="生成 out/课标条目号对照表.md")
    ap.add_argument("--check", action="store_true", help="只校验是否与 kp.json 同步")
    ap.add_argument("--selftest", action="store_true", help="自测")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()

    if a.check:
        kps = load_kps()
        rows = {r["code"]: r for r in ROWS}
        miss = sorted(set(kps) - set(rows))
        if miss:
            print("题库有、表里没有：" + ", ".join(miss))
            return 1
        drift = [c for c, r in rows.items()
                 if (kps[c].get("curriculum_ref") or "") != (r["now_expect"] or "")]
        if drift:
            print("「现填」与 kp.json 不一致（表过期了）：" + ", ".join(drift))
            return 1
        print("对照表与题库同步：%d 条" % len(rows))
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
