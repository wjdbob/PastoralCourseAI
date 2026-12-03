# -*- coding: utf-8 -*-
"""把 3—4 / 7—9 的题库补到「每个知识点 6 道」，全库 100 道。

    python tools/add_questions_bands.py --dry   # 只看统计
    python tools/add_questions_bands.py         # 写回 assess/questions.json

为什么补到 6：组卷时 `bank.kp_codes(band)` 里的每个知识点都必须覆盖，
每点最多取 2 题（Blueprint.max_per_kp=2）。一个种植周期约 8 次自测，
3—4 每次 6 题、7—9 每次 10 题；每点只有 2—3 道时，第 3 份卷就开始
复用旧题，学生记住的是答案不是知识。6 道是「能轮一轮」的下限。

三条刻意的写法：
  1. **正确项自动轮转 A→B→C→D**，不手填键位；错项诊断跟着错项走，
     不会出现「诊断写在正确项上」这种 _validate 会拒的错。
  2. **错项诊断写「学生为什么会这么想」**，不写「错误/不对」。
  3. **新题同样带 bootstrap 审核凭据**：它们也是系统方出的、未经教研组
     独立审核，不能伪装成已审。补签表会把它们一起列进去。
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q_PATH = os.path.join(ROOT, "assess", "questions.json")
BOOTSTRAP = "bootstrap:v0.1"
NOTE = "新增补题：v0.1 按知识点配平，未经教研组独立审核，待实名补签"

# 每项：id / kp / stem / correct / wrong[(选项文本, 学生为什么会这么选)] /
#       bloom / tier / sec。答案键由脚本按出现顺序轮转，不在这里写。
# 判断题：type=judge / ans(T|F) / misread（选错那一侧的人是怎么想的）。
NEW = [
    # ================= 3-4 · SCI-3-4-01 植株六部分（+4） =================
    dict(id="Q34-10", kp="SCI-3-4-01", bloom=1, tier="base", sec=40,
         stem="下面哪一组全部都是番茄植株的组成部分？",
         correct="根、茎、叶、花",
         wrong=[("根、茎、果实、泥土", "把长在旁边的泥土也算成植株的一部分"),
                ("花、果实、种子、花盆", "花盆是种花的容器，不是植物长出来的"),
                ("叶、花、种子、支架", "支架是人搭的工具，不是植株的器官")]),
    dict(id="Q34-11", kp="SCI-3-4-01", bloom=2, tier="base", sec=40,
         stem="番茄果实里一粒粒小小的东西，将来能长成新植株。它是？",
         correct="种子",
         wrong=[("果皮", "以为包在外面的部分也能发芽"),
                ("花萼", "把花下面那几片小绿片当成了种子"),
                ("叶芽", "知道芽能长，但没分清叶芽长在茎上")]),
    dict(id="Q34-12", kp="SCI-3-4-01", type="judge", ans="F", bloom=2, tier="base", sec=25,
         stem="番茄的花谢了以后，花萼会变成我们吃的果实。",
         misread="以为「花掉了总得有个部分变成果」，其实膨大的是花中间的膨大部分"),
    dict(id="Q34-13", kp="SCI-3-4-01", bloom=3, tier="challenge", sec=60,
         stem="把番茄植株按「营养器官 / 繁殖器官」分成两堆，哪一组分得对？",
         correct="根、茎、叶 ／ 花、果实、种子",
         wrong=[("根、花、叶 ／ 茎、果实、种子", "把花当成营养器官了"),
                ("根、果实 ／ 茎、叶、花、种子", "把果实归到营养器官，结了果就忘了它管繁殖"),
                ("叶、茎、种子 ／ 根、花、果实", "把种子归到营养器官")]),

    # ================= 3-4 · SCI-3-4-02 开花到结果（+3） =================
    dict(id="Q34-14", kp="SCI-3-4-02", bloom=2, tier="base", sec=40,
         stem="番茄开花以后，哪个部分会慢慢膨大，最后变成我们吃的果实？",
         correct="雌蕊下面膨大的部分",
         wrong=[("花瓣", "以为花瓣落下后就地变成果皮"),
                ("花萼", "花萼会留在果蒂上，但不会膨大成整个果实"),
                ("雄蕊顶端的花药", "把产生花粉的地方当成结果的地方")]),
    dict(id="Q34-15", kp="SCI-3-4-02", bloom=2, tier="base", sec=45,
         stem="观察记录里，哪一条最能说明「花谢了，开始结果」？",
         correct="花瓣掉了，花柄上出现一个绿色小球，一天天变大",
         wrong=[("叶子比上周多两片", "这是长叶子，不是结果"),
                ("茎又长高了一截", "这是长高，不是结果"),
                ("土表面变干了", "这是该不该浇水的信号，与结果无关")]),
    dict(id="Q34-16", kp="SCI-3-4-02", type="judge", ans="F", bloom=2, tier="base", sec=25,
         stem="只要番茄开了花，就一定结得出果实。",
         misread="以为「开了花就有果」，忽略传粉、天气和养分都可能让花落掉"),

    # ================= 3-4 · SCI-3-4-03 观察与记录（+4） =================
    dict(id="Q34-17", kp="SCI-3-4-03", bloom=2, tier="base", sec=40,
         stem="要比较两株番茄谁长得快，最该每天记什么？",
         correct="株高，而且每次都从同一位置量到同一位置",
         wrong=[("叶子的味道", "既不安全，也和长得快不快没关系"),
                ("花盆的颜色", "花盆不会随着植株长高而变化"),
                ("当天的心情", "心情是主观感受，量不出高矮")]),
    dict(id="Q34-18", kp="SCI-3-4-03", bloom=2, tier="base", sec=40,
         stem="记录表里写「3 月 5 日，第一朵花开了」，这属于？",
         correct="观察到的事实",
         wrong=[("猜想", "猜想是还没验证的想法，这句是当天亲眼看到的"),
                ("结论", "结论要等很多次记录之后才能下"),
                ("建议", "建议是下一步该做什么，不是已经发生的事")]),
    dict(id="Q34-19", kp="SCI-3-4-03", bloom=3, tier="challenge", sec=55,
         stem="同一株番茄周一量 12 cm、周三量 15 cm，周五忘了量。哪种补记最合适？",
         correct="空着，注明「周五未测」",
         wrong=[("照着周三再写一遍 15 cm", "把没测的写成测过的，数据就假了"),
                ("估一个 18 cm 填上", "估出来的数不能当观察记录"),
                ("把周三改成 13 cm，好让数字连起来", "为了好看去改真实数据，比漏记更糟")]),
    dict(id="Q34-20", kp="SCI-3-4-03", type="judge", ans="T", bloom=2, tier="base", sec=25,
         stem="画观察图除了要画得像，还应该标上日期和量到的数字。",
         misread="把观察图当成美术作业，少了时间和数字就再也没法前后比较"),

    # ================= 3-4 · LAB-3-4-01 简单劳动（+4） =================
    dict(id="Q34-21", kp="LAB-3-4-01", bloom=2, tier="base", sec=40,
         stem="给番茄苗浇水，下面哪种做法最合适？",
         correct="看土表干了再浇，浇到湿润但不积水",
         wrong=[("一次浇很多，让地面积水", "积水会让根闷坏、发褐"),
                ("中午太阳最晒的时候浇", "这时浇蒸发快，还容易伤苗"),
                ("每天固定浇三大杯，不管天气", "不看土干不干，晴天雨天都一个量")]),
    dict(id="Q34-22", kp="LAB-3-4-01", bloom=2, tier="base", sec=40,
         stem="番茄苗长高了歪向一边，绑蔓主要是为了什么？",
         correct="让它站直、叶子都能晒到太阳，也方便采摘",
         wrong=[("让果子快点变红", "转红主要看成熟度和温度，不是绑绳能催的"),
                ("让根扎得更深", "根靠松土和浇水，绑的是茎不是根"),
                ("防止虫子咬叶子", "绑蔓挡不住虫子")]),
    dict(id="Q34-23", kp="LAB-3-4-01", bloom=2, tier="base", sec=40,
         stem="下面哪件事必须请老师来做，不能自己动手？",
         correct="用修枝剪剪掉侧枝",
         wrong=[("数一株上有几朵花", "数数是观察，学生自己就能做"),
                ("给记录本写日期", "写日期是记录，不用别人代劳"),
                ("用尺子量株高", "量株高是本课要练的活儿")]),
    dict(id="Q34-24", kp="LAB-3-4-01", type="judge", ans="T", bloom=1, tier="base", sec=25,
         stem="劳动结束，把用过的小铲子擦干净放回工具架，是应该做的。",
         misread="觉得「反正下次还要用」，没想到随手放会绊倒人、也容易生锈"),

    # ================= 7-9 · BIO-7-9-01 源 / 光合产物（+3） =================
    dict(id="Q79-14", kp="BIO-7-9-01", bloom=3, tier="base", sec=55,
         stem="同一株番茄，向阳侧的果实普遍比背阴侧大。最主要的解释是？",
         correct="向阳侧叶片得到的光多，制造并运到果实的有机物多",
         wrong=[("向阳侧的果子是另一个品种", "同一株上的果实基因相同，不存在品种差异"),
                ("向阳侧的根长得更长", "根不按朝向分工供货"),
                ("背阴侧的果子被虫吃了", "虫害会留下痕迹，解释不了普遍规律")]),
    dict(id="Q79-15", kp="BIO-7-9-01", bloom=4, tier="challenge", sec=70,
         stem="把一片叶用不透光纸包住，一段时间后邻近的果实长得慢。这最能说明？",
         correct="叶片制造的光合产物会运向果实",
         wrong=[("果实自己也能进行很强的光合作用", "本实验遮的是叶，不是果"),
                ("纸挡住了根要吸的水", "包的是叶片，根并没有被挡"),
                ("果实长大不需要有机物", "恰恰相反，长得慢正说明需要")]),
    dict(id="Q79-16", kp="BIO-7-9-01", type="judge", ans="T", bloom=3, tier="base", sec=30,
         stem="向阳侧果实更大，主要应从叶片（源）制造并输出有机物来解释。",
         misread="把「源」（叶）和「库」（果）搞反，以为是果实自己光合更强"),

    # ================= 7-9 · BIO-7-9-02 输导组织（+4） =================
    dict(id="Q79-17", kp="BIO-7-9-02", bloom=2, tier="base", sec=45,
         stem="根吸收的水和无机盐，主要靠什么向上运输？",
         correct="木质部的导管",
         wrong=[("韧皮部的筛管", "筛管运的是叶片制造的有机物，不是水"),
                ("叶片上的气孔", "气孔是气体和水分蒸腾的通道，不负责向上输水"),
                ("果皮", "果实不承担全株的运输")]),
    dict(id="Q79-18", kp="BIO-7-9-02", bloom=3, tier="base", sec=50,
         stem="叶片制造的有机物运到果实，走的是？",
         correct="筛管，由「源」运向「库」",
         wrong=[("导管，由上往下", "导管运水和无机盐，且方向主要由下往上"),
                ("导管，由下往上", "方向和物质都记反了"),
                ("气孔，随水汽带过去", "糖不会跟着水汽从气孔走")]),
    dict(id="Q79-19", kp="BIO-7-9-02", bloom=4, tier="challenge", sec=70,
         stem="环剥去掉一圈树皮后，剥口上方膨大、下方根渐渐挨饿。合理解释是？",
         correct="韧皮部的筛管被切断，有机物运不下去",
         wrong=[("木质部的导管被切断，水运不下去", "环剥去的是树皮，里面木质部的导管还在"),
                ("根从此不能再吸水", "根吸水靠的是没被切到的木质部"),
                ("叶片立刻停止了光合作用", "叶片还在光合，只是产物下不去")]),
    dict(id="Q79-20", kp="BIO-7-9-02", type="judge", ans="T", bloom=3, tier="base", sec=30,
         stem="导管和筛管都在茎里，但运输的物质和方向并不相同。",
         misread="只记住「都在茎里」，没分清木质部与韧皮部各自运什么"),

    # ================= 7-9 · BIO-7-9-03 品种差异（+4） =================
    dict(id="Q79-21", kp="BIO-7-9-03", bloom=3, tier="base", sec=55,
         stem="同一块地、同样管理，甲品种平均单果重 180 g，乙品种 120 g。最稳妥的说法是？",
         correct="在这个地块和这套管理下甲更重，还要再种一季才能下结论",
         wrong=[("甲品种一定更好，可以直接推广", "一季一地说明不了别的地块也这样"),
                ("乙品种的基因有问题", "没有证据，可能只是不适应这块地"),
                ("差 60 g 证明全是品种造成的", "单点比较排除不了天气和偶然误差")]),
    dict(id="Q79-22", kp="BIO-7-9-03", bloom=4, tier="base", sec=60,
         stem="要比较两个品种的产量差异，下面哪种设计最合理？",
         correct="同一块地随机分小区、同一套水肥、设多个重复",
         wrong=[("甲种大棚、乙种露地", "同时改了环境，分不清是品种还是大棚的功劳"),
                ("甲早种两周、乙晚种两周", "播种期也成了变量，没法归因"),
                ("各挑一株最大的果来比", "挑极值加只测一株，两个偏差叠在一起")]),
    dict(id="Q79-23", kp="BIO-7-9-03", bloom=4, tier="challenge", sec=70,
         stem="同一品种内果实有大有小，品种之间也有大有小。判断正确的是？",
         correct="品种内的差异多来自环境，品种间差异才可能有遗传基础",
         wrong=[("所有大小差异都是遗传造成的", "把环境引起的变异也算成基因"),
                ("所有大小差异都是环境造成的", "那选种就没有意义了"),
                ("大小差异不能用来选种", "选种用的正是可遗传的那一部分")]),
    dict(id="Q79-24", kp="BIO-7-9-03", type="judge", ans="T", bloom=3, tier="base", sec=30,
         stem="某品种今年在某地块高产，不能直接推到所有地块都更高产。",
         misread="忽略「品种 × 环境」互作，把一次结果当成普遍规律"),

    # ================= 7-9 · CROSS-7-9-01 源库综合（+4） =================
    dict(id="Q79-25", kp="CROSS-7-9-01", bloom=3, tier="base", sec=55,
         stem="坐果过多的植株，单果往往偏小。用源库关系解释最合理的是？",
         correct="叶（源）制造的有机物总量有限，分到更多果（库），每个分到的就少",
         wrong=[("果子多了，叶子就变少了", "因果反了，是果多竞争，不是叶变少"),
                ("根吸的水不够分", "水不是这里限制单果重的主因"),
                ("果实之间互相遮光", "遮的是叶，且解释不了「平均分少」")]),
    dict(id="Q79-26", kp="CROSS-7-9-01", bloom=4, tier="challenge", sec=70,
         stem="疏掉一部分幼果后，剩下的果长得更大，叶片光合速率却可能下降。原因是？",
         correct="库变少，叶片输出的有机物没了去处，反馈抑制了光合",
         wrong=[("疏果时把叶子也摘了", "疏果动的是果，不是叶"),
                ("根开始衰败", "这不是疏果后的直接变化"),
                ("果实开始自己制造有机物", "果实是库不是源")]),
    dict(id="Q79-27", kp="CROSS-7-9-01", bloom=4, tier="base", sec=60,
         stem="想提高单果重，哪项措施与源库思路一致？",
         correct="保证叶面积和光照（强源），再适度疏果（调库）",
         wrong=[("只增加果数，不动叶片", "源不变库变多，单果只会更小"),
                ("把叶子全摘掉让果子晒太阳", "把源摘没了，果子反而长不大"),
                ("只多浇水", "水不是有机物的来源")]),
    dict(id="Q79-28", kp="CROSS-7-9-01", type="judge", ans="F", bloom=3, tier="base", sec=30,
         stem="只要叶子够多，果实就一定能长得又多又大。",
         misread="只看了「源」，忽略库的分配、运输以及温度水肥的限制"),

    # ================= 7-9 · MAT-7-9-01 数据统计（+4） =================
    dict(id="Q79-29", kp="MAT-7-9-01", bloom=3, tier="base", sec=55,
         stem="两组各测 30 个果，甲平均 150 g、乙平均 145 g。仅凭这两个平均数能说「甲更好」吗？",
         correct="不能，还要看数据波动和重复实验",
         wrong=[("能，平均数大就是好", "忽略了两组的离散程度"),
                ("能，因为样本已有 30 个", "样本量不能替代对波动的判断"),
                ("不能，平均数永远没用", "从「不够」跳到「全盘否定」")]),
    dict(id="Q79-30", kp="MAT-7-9-01", bloom=3, tier="base", sec=50,
         stem="下面哪个量最能反映一组果实「大小齐不齐」？",
         correct="方差或标准差",
         wrong=[("平均数", "只说中心在哪，不说散不散"),
                ("最大值", "只看最极端的一个"),
                ("中位数", "同样不反映离散程度")]),
    dict(id="Q79-31", kp="MAT-7-9-01", bloom=4, tier="challenge", sec=70,
         stem="某处理只测 1 株得 200 g，另一处理测 20 株平均 170 g。合理的判断是？",
         correct="前者样本太少，不能据此比较，应补足重复",
         wrong=[("200 g 更大，说明前者更好", "把单株当成了整个处理的表现"),
                ("后者测得太多，数据反而不可信", "重复多恰恰更可信"),
                ("两组数据都没用", "后一组是可以用的")]),
    dict(id="Q79-32", kp="MAT-7-9-01", type="judge", ans="F", bloom=3, tier="base", sec=30,
         stem="折线图上两组曲线有交叉，就说明两组一定没有差异。",
         misread="只盯图上某一次交叉，没看整体趋势、误差和重复"),

    # ================= 7-9 · CHN-7-9-01 观察报告（+4） =================
    dict(id="Q79-33", kp="CHN-7-9-01", bloom=3, tier="base", sec=55,
         stem="一份番茄观察报告里，「材料与方法」部分最该写清什么？",
         correct="观察对象、时间、测量工具和记录方式",
         wrong=[("自己对番茄有多喜爱", "感受不能让别人复现这次观察"),
                ("结论有多重要", "重要性不是方法信息"),
                ("明年打算种什么", "这是计划，不是本次怎么做的")]),
    dict(id="Q79-34", kp="CHN-7-9-01", bloom=3, tier="base", sec=50,
         stem="报告里写「本周株高明显长高了很多」，问题在于？",
         correct="没有数据、没有比较标准，「明显 / 很多」无法核查",
         wrong=[("字数不够 800 字", "问题在可核查性，不在篇幅"),
                ("没写个人感想", "报告要的是证据，不是感想"),
                ("应该多用比喻", "比喻不能代替测量值")]),
    dict(id="Q79-35", kp="CHN-7-9-01", bloom=4, tier="challenge", sec=70,
         stem="数据显示第 3 周株高几乎没变，和预期不符。报告里最该怎么写？",
         correct="如实写出，并讨论可能原因（如连续阴雨、测量误差）",
         wrong=[("删掉这一周的数据", "删掉不合预期的数据就是修饰结果"),
                ("改成符合预期的数字", "这是编数据"),
                ("只写结论，不写这段数据", "读者没法判断结论站不站得住")]),
    dict(id="Q79-36", kp="CHN-7-9-01", type="judge", ans="F", bloom=3, tier="base", sec=30,
         stem="观察报告的「结论」可以写得比数据支持的范围更大一些，这样更有分量。",
         misread="把「有分量」当成「有证据」，结论一旦超出数据就没有支撑"),

    # ============ 5-6 补短：MAT-5-6-02 数据波动（+4） / SCI-5-6-03 光照（+3） ============
    # 这两个知识点原有 2 / 3 道，组卷轮两轮就开始复用旧题。
    dict(id="Q56-41", kp="MAT-5-6-02", bloom=3, tier="base", sec=55,
         stem="两组各测 10 株，甲组株高 38—44 cm，乙组 20—60 cm，平均都是 42 cm。哪组长得更整齐？",
         correct="甲组，数据波动小",
         wrong=[("乙组，因为它有更高的植株", "把「出现过最大值」当成「整体更整齐」"),
                ("两组一样整齐，因为平均数相同", "只盯平均数，没看数据散不散"),
                ("看不出来，必须把两组都重测一遍", "现有数据已经能看出波动差别")]),
    dict(id="Q56-42", kp="MAT-5-6-02", bloom=3, tier="base", sec=50,
         stem="记录表里有一行株高写成 420 cm，明显不合理。第一步该做什么？",
         correct="回去核对原始记录和尺子，确认是不是写错了",
         wrong=[("直接把这一行删掉", "没查清就删，可能把真实信息也丢了"),
                ("改成 42 cm，让数据好看些", "这是编数据，不是改错"),
                ("当作没看见，报告里不提", "异常值不说明，结论就站不住")]),
    dict(id="Q56-43", kp="MAT-5-6-02", bloom=4, tier="challenge", sec=65,
         stem="比较两组果实大小时，哪个量最能帮你看清这一组「稳不稳」？",
         correct="最大值与最小值的差（或标准差）",
         wrong=[("平均数", "平均数只说中心，不反映波动"),
                ("测量的日期", "日期和果实大小齐不齐无关"),
                ("果子的颜色", "颜色说明的是成熟度，不是整齐度")]),
    dict(id="Q56-44", kp="MAT-5-6-02", type="judge", ans="F", bloom=3, tier="base", sec=30,
         stem="两组平均数一样，就说明两组长得一样齐。",
         misread="只盯平均数，没看两组数据各自分散到什么程度"),
    dict(id="Q56-45", kp="SCI-5-6-03", bloom=3, tier="base", sec=50,
         stem="把盆栽番茄放进完全黑暗的房间几天，最可能发生什么？",
         correct="叶片不能再制造有机物，植株逐渐变弱",
         wrong=[("照样制造有机物，只是慢一点", "没有光，光合作用就停了，不是变慢"),
                ("开始制造更多有机物来补偿", "植物不会因为缺光而加倍生产"),
                ("果子会立刻变红", "转红是成熟过程，和这几天有没有光不是一回事")]),
    dict(id="Q56-46", kp="SCI-5-6-03", bloom=4, tier="challenge", sec=70,
         stem="同一株上，一片叶套透明袋、一片叶套黑纸袋，几天后比较邻近果实。这个实验主要改变的是？",
         correct="这一片叶能不能见到光",
         wrong=[("根能吸到多少水", "根和浇水两组都没动"),
                ("果实的品种", "同一株上的果实品种相同"),
                ("土壤里的肥料多少", "施肥条件两组完全一致")]),
    dict(id="Q56-47", kp="SCI-5-6-03", type="judge", ans="T", bloom=3, tier="base", sec=30,
         stem="夜里叶片不进行光合作用，但植株仍在消耗有机物。",
         misread="把「夜里不光合」误解成「夜里什么都不消耗」，忘了呼吸作用一直在进行"),
]

KEYS = ("A", "B", "C", "D")


def build(rows: list) -> list:
    """按出现顺序给单选题轮转答案键，判断题按指定 T/F 生成错项诊断。"""
    out, ki = [], 0
    band_of = {"Q34": "3-4", "Q56": "5-6", "Q79": "7-9"}
    for r in rows:
        band = band_of[r["id"][:3]]
        stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
        common = {
            "id": r["id"], "band": band, "kp": r["kp"], "type": r.get("type", "single"),
            "bloom": r["bloom"], "tier": r["tier"], "anchor": False, "est_sec": r["sec"],
            "status": "approved", "source": "manual", "stem": r["stem"],
            "reviewed_by": BOOTSTRAP, "reviewed_at": stamp, "review_note": NOTE,
        }
        if r.get("type") == "judge":
            ans = r["ans"]
            wrong = "F" if ans == "T" else "T"
            common.update({"options": [{"key": "T", "text": "正确"},
                                       {"key": "F", "text": "错误"}],
                           "answer": [ans], "distractor_diag": {wrong: r["misread"]}})
        else:
            key = KEYS[ki % len(KEYS)]
            ki += 1
            others = list(r["wrong"])
            assert len(others) == 3, f"{r['id']} 需要恰好 3 个错项"
            opts, diag, oi = [], {}, 0
            for k in KEYS:
                if k == key:
                    opts.append({"key": k, "text": r["correct"]})
                else:
                    text, why = others[oi]
                    oi += 1
                    opts.append({"key": k, "text": text})
                    diag[k] = why
            common.update({"options": opts, "answer": [key], "distractor_diag": diag})
        out.append(common)
    return out


def main(dry: bool = False) -> int:
    raw = json.load(io.open(Q_PATH, encoding="utf-8"))
    have = {q["id"] for q in raw["questions"]}
    fresh = build([r for r in NEW if r["id"] not in have])
    print(f"待补 {len(fresh)} 道（已存在 {len(NEW) - len(fresh)} 道，跳过）")

    keys = collections.Counter(q["answer"][0] for q in fresh if q["type"] == "single")
    jkeys = collections.Counter(q["answer"][0] for q in fresh if q["type"] == "judge")
    print("新增单选题答案键：", dict(sorted(keys.items())), "｜判断题：", dict(jkeys))
    assert max(keys.values()) - min(keys.values()) <= 1, "单选键位没轮匀"

    merged = {q["id"]: q for q in raw["questions"]}
    merged.update({q["id"]: q for q in fresh})
    per = collections.Counter((q["band"], q["kp"]) for q in merged.values())
    low = sorted(f"{b}/{k}={n}" for (b, k), n in per.items() if n < 6)
    print(f"补后共 {len(merged)} 道｜未达每知识点 6 道的：{low or '无'}")
    assert not low, "仍有知识点不足 6 道"

    if dry:
        print("--dry：不写回")
        return 0
    raw["questions"] += fresh
    with io.open(Q_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
        f.write("\n")

    qs = raw["questions"]
    print(f"\n题库共 {len(qs)} 道")
    for band in ("3-4", "5-6", "7-9"):
        sub = [q for q in qs if q["band"] == band]
        per = collections.Counter(q["kp"] for q in sub)
        print(f"  {band}: {len(sub)} 道｜每知识点 {min(per.values())}—{max(per.values())} 道"
              f"｜挑战题 {sum(1 for q in sub if q['tier'] == 'challenge')}")
    allkeys = collections.Counter(
        q["answer"][0] for q in qs if q["type"] in ("single", "judge")
        and isinstance(q["answer"], list))
    print("  全库答案键：", dict(sorted(allkeys.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
