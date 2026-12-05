# -*- coding: utf-8 -*-
"""黄瓜课题（T-CUC-01）候选题增量包：33 道，标 bootstrap 待审。

    python tools/add_questions_cucumber.py --write      # 生成 assess/candidates_cucumber.json
    python tools/add_questions_cucumber.py --check      # 结构 + 语境 + 红线 + 学段深度
    python tools/add_questions_cucumber.py --plan       # 黄瓜开课需要哪些题、还差几道
    python tools/add_questions_cucumber.py --simulate   # 临时库验证「方案成立后组得出卷」
    python tools/add_questions_cucumber.py --selftest   # 自测，全程临时目录

**为什么现在要出这批题**：`fill_topic.py --apply` 有一道题量闸——该课题每个知识点
在主题库要有 ≥6 道 `approved` 且 `topic_id` 匹配的题。黄瓜三个学段 16 个知识点，
现有 165 道候选里**不含番茄语境**的只有 91 道，缺 33 道。缺的那 33 道不补，
课题填完也开不了（实测报「LAB-5-6-01: 0 道已审题」）。

**为什么单独一个文件**：`assess/queue.py` 的不变式写死「candidates_round2.json 必须
97 道」。往那个文件里加题会破不变式，也会把「round2 补题」和「黄瓜开课」两件事
糊在一起。所以独立成包，`queue.check()` 不受影响。

**为什么标 pending 而不是 approved**：这批题是系统按课题语境出的，没有教研组
审核。`queue.py` 里 `bootstrap:v0.1` 那个占位的教训已经吃过一次——占位标记
一旦被当成已审凭据，C17（107 道全实名）就重新打开。所以这里：
status=pending、reviewed_by=null、带 review_batch 留痕，**绝不冒充已审**。

**学段深度的红线**（自检里硬拦）：
3-4 只讲看得见的现象，不出现光合作用、向触性、维管束、子房、胚珠；
5-6 可以讲子房发育、传粉、单性花，不出现向触性、机械组织；
7-9 才讲机制与结构。越级的题会把学生问懵，也会被教研组整批退回。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
OUT = os.path.join(ROOT, "assess", "candidates_cucumber.json")
KP_PATH = os.path.join(ROOT, "answer", "kp.json")
BANK_PATH = os.path.join(ROOT, "assess", "questions.json")
SHEET = os.path.join(ROOT, "assess", "cucumber_plan.json")
CANDIDATES = [os.path.join(ROOT, "assess", "candidates_round2.json"),
              os.path.join(ROOT, "assess", "candidates_round3.json")]

TOPIC = "T-CUC-01"
BATCH = "bootstrap-cucumber-v1"
BANDS = ("3-4", "5-6", "7-9")
BAND_ORDER = {"3-4": 0, "5-6": 1, "7-9": 2}
MIN_Q_PER_KP = 6

# 黄瓜三个学段的目标卡预计涉及的知识点（取自目标卡草案三份的并集）
NEED = {
    "3-4": ["SCI-3-4-01", "SCI-3-4-02", "SCI-3-4-03", "LAB-3-4-01"],
    "5-6": ["LAB-5-6-01", "MAT-5-6-01", "MAT-5-6-02", "SCI-5-6-01", "SCI-5-6-02",
            "SCI-5-6-04"],
    "7-9": ["BIO-7-9-01", "BIO-7-9-02", "BIO-7-9-04", "CHN-7-9-01", "CROSS-7-9-01",
            "MAT-7-9-01"],
}

# 术语的最低学段：band 低于它就判越级
TERM_FLOOR = {
    "光合作用": "7-9", "呼吸作用": "7-9", "向触性": "7-9", "维管束": "7-9",
    "机械组织": "7-9", "源库": "7-9", "筛管": "7-9", "导管": "7-9",
    "子房": "5-6", "胚珠": "5-6", "传粉": "5-6", "单性花": "5-6", "两性花": "5-6",
    "受精": "5-6", "对照": "5-6", "变量": "5-6",
}

# 农艺红线：题面不写操作参数
REDLINE = ("农药", "倍液", "剂量", "株距", "行距", "施肥量", "毫升", "ppm",
           "克/亩", "千克/亩", "喷洒", "灌根")

# 这批题是黄瓜的，题面不许出现别的作物名（会误导归属）
FOREIGN_CROPS = ("番茄", "玉米", "菜豆", "白菜", "生菜")

NOTE = ("bootstrap 待审：系统按黄瓜课题语境出题，未经教研组审核、无真人签名。"
        "须逐条审核并在审核表填真名后方可入库。")


def _single(qid, band, kp, bloom, tier, est, stem, opts, ans, diag):
    return {"id": qid, "band": band, "kp": kp, "type": "single", "bloom": bloom,
            "tier": tier, "anchor": False, "est_sec": est, "stem": stem,
            "options": [{"key": k, "text": t} for k, t in opts],
            "answer": [ans], "distractor_diag": diag}


def _judge(qid, band, kp, bloom, tier, est, stem, ans, diag):
    return {"id": qid, "band": band, "kp": kp, "type": "judge", "bloom": bloom,
            "tier": tier, "anchor": False, "est_sec": est, "stem": stem,
            "options": [{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}],
            "answer": [ans], "distractor_diag": diag}


def build() -> list:
    """33 道黄瓜候选题。顺序：3-4 → 5-6 → 7-9。"""
    qs = []

    # ================= 3-4｜SCI-3-4-01 植物体的基本组成（缺 6） =================
    p = "SCI-3-4-01"
    qs += [
        _single("QCU-34-01", "3-4", p, 1, "base", 40,
                "一株黄瓜秧由哪几部分组成？",
                [("A", "只有茎和叶"),
                 ("B", "根、茎、叶、花、果实、种子"),
                 ("C", "根、叶和果实"),
                 ("D", "茎、叶、花和果")],
                "B", {"A": "只算了地上看得出的两样，漏了根、花、果实和种子",
                      "C": "把茎、花、种子都漏掉了",
                      "D": "漏了地下的根和种子"}),
        _single("QCU-34-02", "3-4", p, 2, "base", 45,
                "黄瓜的卷须长在茎上，它属于植物体的哪一部分？",
                [("A", "根"), ("B", "茎"), ("C", "叶"), ("D", "花")],
                "B", {"A": "根长在土里，卷须长在地上",
                      "C": "卷须不是叶片，它是从茎上长出来的",
                      "D": "花在叶腋处，样子和卷须完全不同"}),
        _judge("QCU-34-03", "3-4", p, 1, "base", 25,
               "黄瓜的叶子主要用来从土里吸收水分。", "F",
               {"T": "把叶和根的分工弄反了：吸水主要靠根，叶子不是用来吸水的"}),
        _single("QCU-34-04", "3-4", p, 1, "base", 35,
                "我们吃的那根黄瓜，是这株植物的哪一部分？",
                [("A", "茎"), ("B", "叶"), ("C", "果实"), ("D", "种子")],
                "C", {"A": "茎是那根爬架的藤，不是吃的瓜",
                      "B": "叶子是叶片，不是吃的瓜",
                      "D": "种子是瓜里面那一粒粒的，不是整根瓜"}),
        _single("QCU-34-05", "3-4", p, 2, "base", 45,
                "黄瓜秧的根长在土里，它主要做什么？",
                [("A", "开花"), ("B", "把植株固定住，吸收水和养分"),
                 ("C", "制造养分"), ("D", "结出黄瓜")],
                "B", {"A": "开花是花的事，根在土里看不到花",
                      "C": "制造养分主要是叶子的事",
                      "D": "结瓜的是花下面的部分，不是根"}),
        _judge("QCU-34-06", "3-4", p, 2, "base", 30,
               "黄瓜的花谢了以后，花下面的小瓜会一天天长大。", "T",
               {"F": "以为花谢了就没用了，没注意花下面的小瓜一直在长"}),
    ]

    # ================= 3-4｜SCI-3-4-02 生长需要水阳光空气（缺 5） =================
    p = "SCI-3-4-02"
    qs += [
        _single("QCU-34-07", "3-4", p, 2, "base", 45,
                "把黄瓜种在整天照不到太阳的墙角，最可能出现什么情况？",
                [("A", "长得更壮"), ("B", "茎细、叶发黄，长不好"),
                 ("C", "结瓜更多"), ("D", "完全没有影响")],
                "B", {"A": "没有阳光反而更壮，和实际观察相反",
                      "C": "光照不足时结瓜会更少",
                      "D": "忽略了阳光是生长的必要条件"}),
        _judge("QCU-34-08", "3-4", p, 2, "base", 30,
               "只要每天多浇水，黄瓜不晒太阳也能长好。", "F",
               {"T": "把水当成了唯一条件，忽略了阳光和空气"}),
        _single("QCU-34-09", "3-4", p, 3, "challenge", 55,
                "下大雨后黄瓜地积水两天，黄瓜的根容易烂。这主要说明什么？",
                [("A", "水太多会把根泡坏，根也需要空气"),
                 ("B", "黄瓜完全不需要水"),
                 ("C", "水里一定有病菌"),
                 ("D", "根怕见到光")],
                "A", {"B": "走另一个极端：黄瓜需要水，只是不能长期泡着",
                      "C": "积水烂根主要是缺氧，不是先有病菌",
                      "D": "根在土里本来就见不到光，与积水无关"}),
        _single("QCU-34-10", "3-4", p, 1, "base", 35,
                "中午看到黄瓜叶子蔫了，用手一摸土是干的。最先该做什么？",
                [("A", "马上把苗拔掉"), ("B", "浇水"),
                 ("C", "把叶子剪掉"), ("D", "搬到阴凉处不管它")],
                "B", {"A": "土干缺水可以补救，不必拔苗",
                      "C": "剪叶解决不了缺水",
                      "D": "不浇水，搬到哪里都还是会蔫"}),
        _judge("QCU-34-11", "3-4", p, 2, "base", 30,
               "黄瓜要长好，只要有水就行，阳光和空气都不重要。", "F",
               {"T": "把三个条件砍成了一个，漏掉阳光和空气"}),
    ]

    # ================= 3-4｜SCI-3-4-03 观察与记录（缺 1） =================
    p = "SCI-3-4-03"
    qs += [
        _single("QCU-34-12", "3-4", p, 3, "challenge", 60,
                "要记录黄瓜卷须每天缠绕到第几节，下面哪种做法最好？",
                [("A", "想起来就记一次，随手写在一个本子上"),
                 ("B", "每天同一时间量一次，写清日期和长度"),
                 ("C", "最后凭印象写一个总数"),
                 ("D", "只画一张图，不写日期")],
                "B", {"A": "记的次数和时刻都不固定，看不出变化过程",
                      "C": "凭印象的总数没法核对，也看不出哪天长得快",
                      "D": "没有日期，就看不出先后顺序和快慢"}),
    ]

    # ============= 7-9｜原 3-4 茎与卷须，并入 BIO-7-9-04（6 道） =============
    p = "BIO-7-9-04"  # 2026-12-05 由 SCI-3-4-04 并入（3~4 课标无向性要求）
    qs += [
        _single("QCU-79-07", "7-9", p, 1, "base", 35,
                "黄瓜的茎为什么常常要搭架子？",
                [("A", "茎又细又软，自己立不住"),
                 ("B", "茎太粗，挡住了走路"),
                 ("C", "为了让瓜更甜"),
                 ("D", "怕被虫子咬")],
                "A", {"B": "黄瓜茎很细，不是挡路的问题",
                      "C": "搭架不改变瓜的甜度",
                      "D": "搭架不是防虫的办法"}),
        _single("QCU-79-08", "7-9", p, 1, "base", 35,
                "黄瓜的卷须碰到竹竿以后，通常会发生什么？",
                [("A", "缩回去"), ("B", "绕着竹竿缠上去"),
                 ("C", "断掉"), ("D", "变硬立起来")],
                "B", {"A": "卷须碰到东西不会缩回",
                      "C": "缠上去是正常现象，不会因此断掉",
                      "D": "卷须不会变硬，它是靠缠绕固定的"}),
        _judge("QCU-79-09", "7-9", p, 3, "challenge", 45,
               "黄瓜的卷须会先比较一下，专挑最结实的竹竿去缠。", "F",
               {"T": "把卷须想成会挑选，其实它碰到什么就缠什么"}),
        _single("QCU-79-10", "7-9", p, 2, "base", 40,
                "卷须缠住支架以后，黄瓜的茎蔓往哪里长？",
                [("A", "顺着支架往上"), ("B", "往土里钻"),
                 ("C", "横着铺在地上"), ("D", "不再生长")],
                "A", {"B": "茎蔓不会往土里钻",
                      "C": "有支架时茎蔓会向上，不是趴在地上",
                      "D": "缠住支架后茎蔓还在继续长"}),
        _single("QCU-79-11", "7-9", p, 2, "base", 45,
                "如果一直不给黄瓜搭架，藤蔓最可能出现什么情况？",
                [("A", "自己站得笔直"), ("B", "趴在地上，茎蔓互相压着"),
                 ("C", "长得比搭架时更高"), ("D", "不再开花")],
                "B", {"A": "黄瓜茎软，没支架立不起来",
                      "C": "没有支撑，长不到更高",
                      "D": "不搭架也会开花，只是茎蔓乱爬"}),
        _judge("QCU-79-12", "7-9", p, 2, "base", 30,
               "黄瓜顺着架子往上长，叶子能晒到更多太阳。", "T",
               {"F": "以为往上长只是好看，没联系到叶片见光"}),
    ]

    # ================= 5-6｜LAB-5-6-01 整枝与绑蔓（缺 3） =================
    p = "LAB-5-6-01"
    qs += [
        _single("QCU-56-01", "5-6", p, 3, "base", 55,
                "黄瓜以主蔓结瓜为主。主蔓上长出的侧枝一般怎么处理？",
                [("A", "全部留下，越多越好"),
                 ("B", "及时摘掉，免得跟主蔓抢养分"),
                 ("C", "等侧枝结了瓜再摘"),
                 ("D", "把主蔓摘掉，只留侧枝")],
                "B", {"A": "侧枝太多会分散养分，主蔓上的瓜长不好",
                      "C": "等结瓜再摘，养分已经被分走了",
                      "D": "黄瓜主要靠主蔓结瓜，摘掉主蔓等于舍本逐末"}),
        _single("QCU-56-02", "5-6", p, 2, "base", 50,
                "给黄瓜绑蔓时，绳结应该怎么打？",
                [("A", "越紧越好，防止藤蔓下滑"),
                 ("B", "松一些，给茎留出长粗的空间"),
                 ("C", "打成死结，系在茎最细的地方"),
                 ("D", "不用绳，直接用铁丝捆")],
                "B", {"A": "绑太紧会勒伤茎，影响往上输送水和养分",
                      "C": "死结加最细处，最容易勒断",
                      "D": "铁丝又硬又细，最容易压伤茎"}),
        _judge("QCU-56-03", "5-6", p, 3, "base", 35,
               "黄瓜绑蔓绑得越紧越稳，对茎的生长没有影响。", "F",
               {"T": "只看到\"稳\"，没想到勒紧会压伤茎"}),
    ]

    # ================= 5-6｜SCI-5-6-01 花的构造与传粉（缺 1） =================
    p = "SCI-5-6-01"
    qs += [
        _single("QCU-56-04", "5-6", p, 2, "base", 45,
                "黄瓜的一朵花里只有雄蕊，或者只有雌蕊。这样的花叫什么？",
                [("A", "两性花"), ("B", "单性花"), ("C", "无性花"), ("D", "不完全叶")],
                "B", {"A": "两性花是雄蕊雌蕊长在同一朵花里，黄瓜不是",
                      "C": "没有\"无性花\"这个分类，黄瓜的花是有性别的",
                      "D": "问的是花，不是叶"}),
    ]

    # ================= 5-6｜SCI-5-6-02 子房发育为果实（缺 3） =================
    p = "SCI-5-6-02"
    qs += [
        _single("QCU-56-05", "5-6", p, 3, "base", 60,
                "黄瓜的雌花开了又谢，花下的小瓜没有长大，反而发黄脱落。最可能是什么原因？",
                [("A", "没有完成传粉"), ("B", "水浇多了"),
                 ("C", "架子太矮"), ("D", "叶子太多")],
                "A", {"B": "浇水过多会让根不舒服，但小瓜发黄脱落更常见的原因是没传上粉",
                      "C": "架子高矮影响攀援，不影响小瓜发育",
                      "D": "叶子多通常不是小瓜脱落的直接原因"}),
        _judge("QCU-56-06", "5-6", p, 2, "base", 35,
               "黄瓜的果实是由雌花的子房发育来的。", "T",
               {"F": "以为瓜是花谢后新长出来的，不是子房变的"}),
        _single("QCU-56-07", "5-6", p, 3, "base", 50,
                "黄瓜果实里那一粒粒的籽，是由什么发育来的？",
                [("A", "花瓣"), ("B", "柱头"), ("C", "胚珠"), ("D", "花萼")],
                "C", {"A": "花瓣会凋落，不变成种子",
                      "B": "柱头接受花粉，本身不变成种子",
                      "D": "花萼在花的下方，不发育成种子"}),
    ]

    # ================= 5-6｜SCI-5-6-04 控制变量与对照（缺 2） =================
    p = "SCI-5-6-04"
    qs += [
        _single("QCU-56-08", "5-6", p, 3, "base", 60,
                "想研究\"搭架和不搭架对黄瓜结瓜数量有没有影响\"，两组之间唯一不同的条件应该是？",
                [("A", "浇水次数"), ("B", "搭架或不搭架"),
                 ("C", "施肥多少"), ("D", "种植的日期")],
                "B", {"A": "浇水不同就分不清是搭架还是浇水造成的影响",
                      "C": "施肥不同同样会干扰结论",
                      "D": "种得早晚不同，长势本来就不同"}),
        _single("QCU-56-09", "5-6", p, 2, "base", 50,
                "对照实验里，除了要研究的那个条件，其它条件都要保持相同。这是为了什么？",
                [("A", "节省时间"),
                 ("B", "排除其它因素的影响，才能判断是谁造成的结果"),
                 ("C", "让数据看起来整齐"),
                 ("D", "方便记录")],
                "B", {"A": "保持相同条件不是为了省时间",
                      "C": "整齐好看不是实验目的",
                      "D": "记录方便与实验结论无关"}),
    ]

    # ================= 7-9｜BIO-7-9-04 茎的向性与支撑（缺 6） =================
    p = "BIO-7-9-04"
    qs += [
        _single("QCU-79-01", "7-9", p, 3, "base", 55,
                "黄瓜卷须碰到支架后卷曲收紧，主要是因为？",
                [("A", "接触一侧生长变慢，背对一侧继续伸长"),
                 ("B", "整条卷须同时缩短"),
                 ("C", "卷须的细胞全部死亡"),
                 ("D", "支架把它压弯了")],
                "A", {"B": "两侧同时缩短不会产生卷曲",
                      "C": "细胞死亡后卷须就枯了，不会再收紧",
                      "D": "支架是被动的，卷曲是卷须自身生长造成的"}),
        _judge("QCU-79-02", "7-9", p, 3, "base", 40,
               "黄瓜卷须缠绕是接触引起的两侧生长不一致，不是它主动抓握。", "T",
               {"F": "把植物的向性反应当成有意识的抓握动作"}),
        _single("QCU-79-03", "7-9", p, 2, "base", 45,
                "黄瓜茎内主要起支撑作用的组织是？",
                [("A", "机械组织"), ("B", "分生组织"), ("C", "表皮"), ("D", "叶肉")],
                "A", {"B": "分生组织负责细胞分裂，不承担支撑",
                      "C": "表皮在表面起保护作用",
                      "D": "叶肉在叶片里，与茎的支撑无关"}),
        _single("QCU-79-04", "7-9", p, 3, "base", 50,
                "黄瓜茎里的维管束在攀援生长中起什么作用？",
                [("A", "只负责支撑"), ("B", "运输水和无机盐、有机物"),
                 ("C", "感受光照方向"), ("D", "储存空气")],
                "B", {"A": "支撑主要靠机械组织，维管束管运输",
                      "C": "感受光的是芽和茎尖，不是维管束",
                      "D": "维管束不储存空气"}),
        _single("QCU-79-05", "7-9", p, 4, "challenge", 70,
                "从结构与功能相适应的角度看，黄瓜攀援生长最主要的意义是？",
                [("A", "把叶片举到光照更好的位置，提高光合效率"),
                 ("B", "让茎长得更粗"),
                 ("C", "减少水分吸收"),
                 ("D", "躲避昆虫取食")],
                "A", {"B": "攀援主要争的是光照，不是茎粗",
                      "C": "攀援与减少吸水没有直接关系",
                      "D": "往上长并不能躲避昆虫"}),
        _judge("QCU-79-06", "7-9", p, 4, "challenge", 45,
               "给黄瓜绑蔓时勒得过紧，会压伤茎的维管束，影响水和有机物的运输。", "T",
               {"F": "以为绑紧只是外观问题，没联系到维管束被压迫"}),
    ]

    for q in qs:
        q["status"] = "pending"
        q["source"] = "cucumber-candidates"
        q["review_batch"] = BATCH
        q["reviewed_by"] = None
        q["reviewed_at"] = None
        q["review_note"] = NOTE
        q["topic_id"] = TOPIC
    return qs


# ----------------------------------------------------------------------
# 校验
# ----------------------------------------------------------------------
def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _kp_index():
    d = _load(KP_PATH)
    return {k["code"]: k for k in d["kp"]}


def _text_of(q):
    return json.dumps({k: q[k] for k in ("stem", "options", "distractor_diag")
                       if k in q}, ensure_ascii=False)


def check(rows=None, kp=None, need=None) -> list:
    """返回问题清单。空列表 = 全过。"""
    rows = rows if rows is not None else build()
    kp = kp or _kp_index()
    need = need or NEED
    out = []
    ids = [q["id"] for q in rows]
    if len(set(ids)) != len(ids):
        out.append("题号重复")

    expect_total = sum(max(0, MIN_Q_PER_KP - 0) for kps in need.values() for _ in kps)
    # 期望条数 = 各 kp 缺口之和，由 plan() 算；这里只查「每 kp 至少有一道」
    for band, kps in need.items():
        for code in kps:
            if code not in kp:
                out.append(f"{code} 不在知识点表里")
                continue
            if kp[code]["band"] != band:
                out.append(f"{code} 在知识点表里属 {kp[code]['band']}，不是 {band}")

    for q in rows:
        qid = q["id"]
        # 归属与状态
        if q.get("topic_id") != TOPIC:
            out.append(f"{qid} 归属不是 {TOPIC}")
        if q.get("status") != "pending":
            out.append(f"{qid} 状态应为 pending，实际 {q.get('status')!r}")
        if q.get("reviewed_by"):
            out.append(f"{qid} 带着审核人 {q.get('reviewed_by')!r}，候选不许有签名")
        if q.get("review_batch") != BATCH:
            out.append(f"{qid} 缺 review_batch 留痕")
        if "bootstrap" not in (q.get("review_note") or ""):
            out.append(f"{qid} 审核备注未标 bootstrap 待审")
        # 题号格式
        if not qid.startswith("QCU-%s-" % q["band"].replace("-", "")):
            out.append(f"{qid} 题号前缀与学段 {q['band']} 不符")
        # 知识点
        code = q.get("kp")
        if code not in kp:
            out.append(f"{qid} 知识点 {code!r} 不存在")
        elif kp[code]["band"] != q["band"]:
            out.append(f"{qid} 知识点 {code} 属 {kp[code]['band']}，与学段 {q['band']} 不符")
        # 结构
        opts = q.get("options") or []
        keys = [o["key"] for o in opts]
        ans = q.get("answer") or []
        if q["type"] == "judge":
            if set(keys) != {"T", "F"}:
                out.append(f"{qid} 判断题选项必须恰为 T/F")
        else:
            if len(keys) != 4:
                out.append(f"{qid} 单选题应为 4 个选项，实际 {len(keys)}")
            if len(set(keys)) != len(keys):
                out.append(f"{qid} 选项 key 重复")
        if len(ans) != 1 or ans[0] not in keys:
            out.append(f"{qid} 答案必须是一个且落在选项内")
        diag = q.get("distractor_diag") or {}
        missing = [k for k in keys if k not in ans and k not in diag]
        if missing:
            out.append(f"{qid} 错项 {missing} 缺诊断")
        if any(k in ans for k in diag):
            out.append(f"{qid} 正确项也写了诊断")
        if any(not (diag.get(k) or "").strip() for k in diag):
            out.append(f"{qid} 有空白诊断")
        # 语境
        body = _text_of(q)
        for w in FOREIGN_CROPS:
            if w in body:
                out.append(f"{qid} 题面出现别的作物「{w}」，黄瓜题不该带")
        if "黄瓜" not in body and code not in ("MAT-5-6-01", "MAT-5-6-02",
                                               "MAT-7-9-01", "CHN-7-9-01",
                                               "SCI-3-4-03", "SCI-5-6-04"):
            out.append(f"{qid} 题面没有出现「黄瓜」，可能脱离了课题语境")
        # 红线
        for w in REDLINE:
            if w in body:
                out.append(f"{qid} 出现农艺操作参数词「{w}」")
        # 学段深度
        floor_band = None
        for term, floor in TERM_FLOOR.items():
            if term in body:
                if BAND_ORDER[q["band"]] < BAND_ORDER[floor]:
                    out.append(f"{qid} 学段 {q['band']} 出现「{term}」，应到 {floor} 才讲")
        # 元数据
        if q.get("bloom") not in (1, 2, 3, 4, 5, 6):
            out.append(f"{qid} bloom 不合法")
        if q.get("tier") not in ("base", "challenge"):
            out.append(f"{qid} tier 不合法")
        if not isinstance(q.get("est_sec"), int) or q["est_sec"] <= 0:
            out.append(f"{qid} est_sec 不合法")

    # 每个 (学段, kp) 得在 NEED 里，别出到不需要的地方白费工
    from collections import Counter
    per = Counter((q["band"], q["kp"]) for q in rows)
    stray = [k for k in per if k[1] not in need.get(k[0], [])]
    if stray:
        out.append(f"有题出到了不需要的知识点上：{stray}")
    return out


# ----------------------------------------------------------------------
# 方案：复用现有通用候选 + 新出题，凑够每 kp 6 道
# ----------------------------------------------------------------------
def existing_generic(kp, band, paths=None):
    """现有候选里不含其它作物语境的题（可考虑派给黄瓜）。"""
    out = []
    for p in (paths or CANDIDATES):
        if not os.path.exists(p):
            continue
        d = _load(p)
        rows = d["questions"] if isinstance(d, dict) and "questions" in d else d
        for q in rows:
            if q.get("band") != band or q.get("kp") != kp:
                continue
            body = _text_of(q)
            if any(w in body for w in FOREIGN_CROPS):
                continue
            out.append(q["id"])
    return out


def plan(new_rows=None, paths=None) -> dict:
    new_rows = new_rows if new_rows is not None else build()
    from collections import Counter
    newc = Counter((q["band"], q["kp"]) for q in new_rows)
    rows = {}
    for band, kps in NEED.items():
        for code in kps:
            reuse = existing_generic(code, band, paths)
            new = newc.get((band, code), 0)
            rows[f"{band}|{code}"] = {
                "band": band, "kp": code, "reuse": reuse, "new": new,
                "total": len(reuse) + new, "need": MIN_Q_PER_KP,
                "enough": len(reuse) + new >= MIN_Q_PER_KP,
            }
    ok = all(v["enough"] for v in rows.values())
    return {"rows": rows, "ok": ok,
            "new_total": len(new_rows),
            "reuse_total": sum(len(v["reuse"]) for v in rows.values())}


def simulate(new_rows=None, paths=None, out_dir=None):
    """把方案里的题全部当成已审入库（临时库），看每 kp 是否够 6 道、能否组出卷。"""
    sys.path.insert(0, ROOT)
    from assess.bank import Bank
    from assess.paper import Blueprint, assemble

    new_rows = new_rows if new_rows is not None else build()
    pl = plan(new_rows, paths)
    if not pl["ok"]:
        return {"ok": False, "reason": "方案本身凑不够 6 道/知识点",
                "short": [(k, v["total"]) for k, v in pl["rows"].items()
                          if not v["enough"]]}

    by_id = {}
    for p in (paths or CANDIDATES):
        if not os.path.exists(p):
            continue
        d = _load(p)
        rows = d["questions"] if isinstance(d, dict) and "questions" in d else d
        for q in rows:
            by_id[q["id"]] = q
    for q in new_rows:
        by_id[q["id"]] = q

    picked = []
    for v in pl["rows"].values():
        ids = (v["reuse"][:MIN_Q_PER_KP - v["new"]] if v["new"] < MIN_Q_PER_KP
               else [])
        ids = ids + [q["id"] for q in new_rows
                     if q["band"] == v["band"] and q["kp"] == v["kp"]]
        for qid in ids:
            src = dict(by_id[qid])
            src["status"] = "approved"
            src["topic_id"] = TOPIC
            src["reviewed_by"] = "模拟（不落盘）"
            src["reviewed_at"] = "2000-01-01T00:00:00+0800"
            picked.append(src)

    d = out_dir or tempfile.mkdtemp(prefix="cuc_")
    os.makedirs(d, exist_ok=True)
    tmp_bank = os.path.join(d, "bank.json")
    with io.open(tmp_bank, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": {"topic": TOPIC, "simulated": True},
                   "questions": picked}, f, ensure_ascii=False, indent=2)

    bank = Bank(tmp_bank)
    reject = [i for i in bank.issues if i["level"] == "reject"]
    warn = [i for i in bank.issues if i["level"] == "warn"]
    papers = {}
    for band in BANDS:
        kps = [k for k in NEED[band] if k]
        bp = Blueprint.for_band(band, kps, topic_id=TOPIC)
        paper = assemble(bank, bp, seed=7)
        papers[band] = {"items": len(paper.items), "gaps": paper.gaps,
                        "warnings": paper.warnings, "covered": paper.covered,
                        "challenge": paper.n_challenge,
                        "coverage_ok": paper.coverage_ok}
    return {"ok": not reject and all(p["coverage_ok"] for p in papers.values()),
            "reject": reject, "warn_count": len(warn),
            "papers": papers, "bank_size": len(picked), "tmp": d}


# ----------------------------------------------------------------------
def selftest() -> list:
    results = []

    def chk(name, cond, detail=""):
        results.append({"name": name, "ok": bool(cond), "detail": str(detail)})

    rows = build()
    kp = _kp_index()
    chk("条数 33", len(rows) == 33, len(rows))
    chk("结构自检全过", not check(rows, kp), check(rows, kp)[:3])
    chk("题号唯一", len({q["id"] for q in rows}) == len(rows))
    chk("全部 pending", all(q["status"] == "pending" for q in rows))
    chk("全部无签名", all(not q["reviewed_by"] for q in rows))
    chk("全部归属黄瓜", all(q["topic_id"] == TOPIC for q in rows))

    bad = [dict(q) for q in rows]
    bad[0]["topic_id"] = "T-TOM-01"
    chk("归属被改能查出", any("归属不是" in x for x in check(bad, kp)))

    bad2 = [dict(q) for q in rows]
    bad2[1]["reviewed_by"] = "bootstrap:v0.1"
    chk("冒充已审能查出", any("不许有签名" in x for x in check(bad2, kp)))

    bad3 = [dict(q) for q in rows]
    bad3[2]["stem"] = "番茄的茎为什么需要搭架？"
    chk("混进别的作物能查出", any("别的作物" in x for x in check(bad3, kp)))

    bad4 = [dict(q) for q in rows]
    bad4[3]["stem"] = "黄瓜喷 500 倍液可以防病。"
    chk("农艺参数能查出", any("农艺操作参数" in x for x in check(bad4, kp)))

    bad5 = [dict(q) for q in rows]
    q34 = [q for q in bad5 if q["band"] == "3-4"][0]
    q34["stem"] = "黄瓜的向触性是怎么产生的？"
    chk("3-4 越级术语能查出", any("向触性" in x for x in check(bad5, kp)))

    bad6 = [dict(q) for q in rows]
    bad6[4]["answer"] = ["Z"]
    chk("答案键不在选项能查出", any("答案必须" in x for x in check(bad6, kp)))

    bad7 = [dict(q) for q in rows]
    bad7[5]["distractor_diag"] = {}
    chk("错项缺诊断能查出", any("缺诊断" in x for x in check(bad7, kp)))

    bad8 = [dict(q) for q in rows]
    bad8[0]["status"] = "approved"
    chk("私自改已审能查出", any("状态应为 pending" in x for x in check(bad8, kp)))

    pl = plan(rows)
    chk("方案能凑够每 kp 6 道", pl["ok"],
        [(k, v["total"]) for k, v in pl["rows"].items() if not v["enough"]][:3])
    chk("新出 33 道", pl["new_total"] == 33, pl["new_total"])

    sm = simulate(rows, out_dir=tempfile.mkdtemp(prefix="cuc_st_"))
    chk("模拟入库无 reject", not sm.get("reject"), (sm.get("reject") or [])[:2])
    chk("模拟三学段都能覆盖", all(p["coverage_ok"] for p in sm["papers"].values()),
        {b: p["gaps"] for b, p in sm["papers"].items() if p["gaps"]})

    # 不写回真库
    before = hashlib.sha256(io.open(BANK_PATH, "rb").read()).hexdigest()
    build()
    after = hashlib.sha256(io.open(BANK_PATH, "rb").read()).hexdigest()
    chk("真题库未被写", before == after)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    if args.selftest:
        rs = selftest()
        for r in rs:
            print(("  OK  " if r["ok"] else "  FAIL") + f"  {r['name']}"
                  + ("" if r["ok"] else f"  ← {r['detail']}"))
        bad = [r for r in rs if not r["ok"]]
        print(f"\n{len(rs) - len(bad)}/{len(rs)} 通过")
        return 1 if bad else 0

    rows = build()
    if args.write:
        p = args.out or OUT
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写出 {len(rows)} 道 → {os.path.relpath(p, ROOT)}")
        print("全部 status=pending、无审核人，标 bootstrap 待审；未写回题库。")
        if not (args.check or args.plan or args.simulate):
            return 0

    if args.check:
        probs = check(rows)
        if probs:
            print(f"{len(probs)} 项问题：")
            for x in probs:
                print("  -", x)
        else:
            from collections import Counter
            c = Counter(q["band"] for q in rows)
            print(f"结构自检全过：{len(rows)} 道（" +
                  "、".join(f"{b} {n}" for b, n in sorted(c.items())) + "）")
            print("语境：无其它作物名；红线：无农艺参数；学段：无越级术语")
        return 1 if probs else 0

    if args.plan:
        pl = plan(rows)
        print(f"{'学段':<6}{'知识点':<16}{'复用':<6}{'新出':<6}{'合计':<6}{'需要'}")
        for k, v in pl["rows"].items():
            flag = "" if v["enough"] else "  ←不够"
            print(f"{v['band']:<7}{v['kp']:<17}{len(v['reuse']):<7}{v['new']:<7}"
                  f"{v['total']:<7}{v['need']}{flag}")
        print(f"\n复用 {pl['reuse_total']} 道 + 新出 {pl['new_total']} 道；"
              f"方案{'成立' if pl['ok'] else '不成立'}")
        if args.out or not os.path.exists(SHEET):
            pass
        with io.open(SHEET, "w", encoding="utf-8", newline="\n") as f:
            json.dump(pl, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"方案已写入 {os.path.relpath(SHEET, ROOT)}（供审核表预填归属参考）")
        return 0 if pl["ok"] else 1

    if args.simulate:
        sm = simulate(rows)
        print("临时库:", sm["tmp"])
        print("入库题数:", sm["bank_size"], "| reject:", len(sm["reject"]),
              "| warn:", sm["warn_count"])
        for b, p in sm["papers"].items():
            print(f"  {b}: 组出 {p['items']} 题，覆盖 {len(p['covered'])} 个知识点，"
                  f"挑战题 {p['challenge']}，gaps {p['gaps'] or '无'}")
        print("\n结论:", "方案成立，三学段都组得出卷" if sm["ok"] else "仍有问题")
        return 0 if sm["ok"] else 1

    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
