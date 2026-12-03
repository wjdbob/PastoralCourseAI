# -*- coding: utf-8 -*-
"""
生成《目标卡标注模板_v0.1.xlsx》
用法: python tools/make_template.py
输出: 目标卡标注模板_v0.1.xlsx（覆盖同名文件）
"""
import os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "目标卡标注模板_v0.1.xlsx")

GREEN_DARK = "3B6D11"
GREEN_FILL = "EAF3DE"
ORANGE_FILL = "FAEEDA"
GREY_TEXT = "5F5E5A"

thin = Side(style="thin", color="D3D1C7")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

HEAD_FONT = Font(name="微软雅黑", size=10, bold=True, color="27500A")
BODY_FONT = Font(name="微软雅黑", size=10, color="2C2C2A")
NOTE_FONT = Font(name="微软雅黑", size=10, color=GREY_TEXT)
TITLE_FONT = Font(name="微软雅黑", size=14, bold=True, color="27500A")

BAND = '"3-4,5-6,7-9"'
SUBJECT = '"science,biology,labor,chinese,math,cross"'
TIER = '"base,challenge"'
QTYPE = '"single,multi,judge,sort,short,image"'
YN = '"通过,待改"'

wb = Workbook()


def style_header(ws, ncol, height=30):
    for c in range(1, ncol + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = HEAD_FONT
        cell.fill = PatternFill("solid", fgColor=GREEN_FILL)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[1].height = height


def grid(ws, ncol, nrow):
    for r in range(1, nrow + 1):
        for c in range(1, ncol + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = BORDER
            if r > 1:
                cell.font = BODY_FONT
                cell.alignment = Alignment(vertical="top", wrap_text=True)


def make_sheet(name, headers, widths, note=None, blank_rows=40):
    ws = wb.create_sheet(name)
    r = 1
    if note:
        ws.cell(row=1, column=1, value=note).font = NOTE_FONT
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        ws.row_dimensions[1].height = 26
        ws.cell(row=1, column=1).alignment = Alignment(vertical="center", wrap_text=True)
        r = 2
    for i, h in enumerate(headers, start=1):
        ws.cell(row=r, column=i, value=h)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    # 表头样式
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=r, column=c)
        cell.font = HEAD_FONT
        cell.fill = PatternFill("solid", fgColor=GREEN_FILL)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[r].height = 32
    # 数据网格
    for rr in range(r + 1, r + 1 + blank_rows):
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=rr, column=c)
            cell.border = BORDER
            cell.font = BODY_FONT
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = ws.cell(row=r + 1, column=2)
    ws.auto_filter.ref = f"A{r}:{get_column_letter(len(headers))}{r + blank_rows}"
    return ws, r


def add_dv(ws, formula, col, first, last):
    dv = DataValidation(type="list", formula1=formula, allow_blank=True,
                        showErrorMessage=True, errorTitle="取值不合法",
                        error="请从下拉列表中选择，不要手工输入。")
    ws.add_data_validation(dv)
    dv.add(f"{col}{first}:{col}{last}")


# ============================================================
# 0 填写说明
# ============================================================
ws = wb.active
ws.title = "0-填写说明"
ws.column_dimensions["A"].width = 20
ws.column_dimensions["B"].width = 98

ws["A1"] = "田园校本课程智能体 · 目标卡标注模板 v0.1"
ws["A1"].font = TITLE_FONT
ws.merge_cells("A1:B1")
ws.row_dimensions[1].height = 34

rows = [
    ("这份表做什么",
     "把一个课题拆成机器能用的结构：课题 → 三学段目标卡 → 知识点 → 任务卡 → 自测题。"
     "填完这张表，系统才能按学段生成不同深度的备课、答疑和测评。"),
    ("为什么必须三份目标卡",
     "同一个课题，三年级和九年级的学习目标完全不同。只填一个学段，系统就退化成"
     "「一套内容发给所有年级」，这是 v0.1 最需要避免的失败。"),
    ("填写顺序",
     "① 1-课题信息 填课题 → ② 3-知识点 先把知识点编码定下来 → ③ 2-目标卡 三学段各一行"
     "（要引用知识点编码）→ ④ 4-任务卡 → ⑤ 5-自测题 → ⑥ 6-提交前自检。"
     "顺序不能颠倒：知识点编码是后面三张表的引用键。"),
    ("三条硬规则",
     "1）带 * 的列必填，空格会导致导入失败。\n"
     "2）编码一旦提交不可修改（课题编码、知识点编码），改了等于换了一个对象。\n"
     "3）学习目标必须用可观察的行为动词：说出 / 描述 / 测量 / 绘制 / 设计 / 解释 / 撰写。"
     "禁止写「了解」「体会」「培养」。"),
    ("学科代码对照",
     "science=科学　biology=生物　labor=劳动　chinese=语文　math=数学　cross=跨学科\n"
     "（下拉选择，不要填中文）"),
    ("学段代码对照",
     "3-4=三四年级　5-6=五六年级　7-9=七至九年级"),
    ("一个课题要填多少",
     "目标卡 3 行（三学段各一）；任务卡 4—6 行/学段；自测题 6—10 题/学段。"
     "v0.1 只需把一个学段做到可上课，另两个学段填到能看懂即可。"),
    ("常见错误",
     "1）目标写成教师行为（「讲解花的结构」）而不是学生行为（「说出花的结构」）。\n"
     "2）任务卡的完成标准写成「认真完成」「积极参与」——不可观察，无法判断做完没有。\n"
     "3）自测题挂错知识点：一道题只能挂 1 个主知识点，多挂等于这道题作废。\n"
     "4) 安全提示留空。基地场景一律必填。"),
    ("提交与验收",
     "交回后先跑导入校验（编码唯一、引用存在、学段一致、必填非空），"
     "再交教研组复核 30 分钟。校验不过的表不进入开发。"),
    ("参考",
     "「9-示例」页是一份填满的《番茄从开花到结果》，照它的粒度写即可。"),
]
r = 3
for k, v in rows:
    ws.cell(row=r, column=1, value=k).font = Font(name="微软雅黑", size=10, bold=True, color="2C2C2A")
    ws.cell(row=r, column=1).alignment = Alignment(vertical="top", wrap_text=True)
    ws.cell(row=r, column=1).fill = PatternFill("solid", fgColor="F7F6F2")
    c = ws.cell(row=r, column=2, value=v)
    c.font = BODY_FONT
    c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.row_dimensions[r].height = max(30, 16 * (v.count("\n") + 1) + 14)
    r += 1

# ============================================================
# 1 课题信息
# ============================================================
ws, h = make_sheet(
    "1-课题信息",
    ["课题编码*", "课题名称*", "作物", "适宜季节", "学期", "涉及学段*", "一句话说明", "负责人"],
    [14, 24, 10, 12, 14, 18, 40, 12],
    note="一行一个课题。课题编码格式 T-XXX-NN，如 T-TOM-01（番茄第1个课题）。涉及学段可多选，用逗号分隔。",
    blank_rows=20,
)
add_dv(ws, BAND, "F", h + 1, h + 20)

# ============================================================
# 2 目标卡（核心）
# ============================================================
ws, h = make_sheet(
    "2-目标卡",
    ["课题编码*", "学段*", "主学科*", "辅学科", "课时数*", "课标条目号*",
     "目标1 行为动词*", "目标1 内容*", "目标2 行为动词", "目标2 内容",
     "目标3 行为动词", "目标3 内容",
     "目标对应知识点编码*", "教学重点*", "教学难点", "基地活动", "评价方式", "填写人"],
    [14, 9, 11, 12, 9, 20, 13, 34, 13, 34, 13, 34, 30, 26, 26, 30, 26, 10],
    note="一个课题 × 一个学段 = 一行，必须三行。目标对应知识点编码按目标顺序用分号分隔，"
         "如「SCI-5-6-02;MAT-5-6-01;SCI-5-6-04」，个数须与已填目标数一致。",
    blank_rows=30,
)
add_dv(ws, BAND, "B", h + 1, h + 30)
add_dv(ws, SUBJECT, "C", h + 1, h + 30)

# ============================================================
# 3 知识点
# ============================================================
ws, h = make_sheet(
    "3-知识点",
    ["知识点编码*", "学段*", "学科*", "知识点名称*", "课标条目号", "一句话说明",
     "认知层级1-6", "是否本课题新增", "备注"],
    [16, 9, 11, 26, 18, 44, 12, 14, 22],
    note="编码格式 学科-学段-序号，如 SCI-5-6-01。先定编码，后两张表都引用它。"
         "认知层级：1记忆 2理解 3应用 4分析 5评价 6创造。",
    blank_rows=40,
)
add_dv(ws, BAND, "B", h + 1, h + 40)
add_dv(ws, SUBJECT, "C", h + 1, h + 40)
add_dv(ws, '"是,否"', "H", h + 1, h + 40)

# ============================================================
# 4 任务卡
# ============================================================
ws, h = make_sheet(
    "4-任务卡",
    ["课题编码*", "学段*", "序号*", "任务名称*", "层级*", "关联知识点编码*",
     "预计分钟", "工具材料", "安全提示*", "完成标准*", "可在基地完成"],
    [14, 9, 7, 28, 11, 26, 10, 24, 32, 44, 13],
    note="一次下地一张卡。任务名称用动词开头（「给3号畦番茄绑蔓」）。"
         "完成标准必须可观察可判断，能直接照着验收。",
    blank_rows=30,
)
add_dv(ws, BAND, "B", h + 1, h + 30)
add_dv(ws, TIER, "E", h + 1, h + 30)
add_dv(ws, '"是,否"', "K", h + 1, h + 30)

# ============================================================
# 5 自测题
# ============================================================
ws, h = make_sheet(
    "5-自测题",
    ["课题编码*", "学段*", "题号*", "主知识点编码*", "题型*", "题干*",
     "选项A", "选项B", "选项C", "选项D", "正确答案*", "干扰项诊断", "难度1-5", "备注"],
    [14, 9, 7, 16, 9, 46, 20, 20, 20, 20, 12, 34, 9, 18],
    note="一道题只挂 1 个主知识点。主观题留空选项列，答案写入「正确答案」。"
         "干扰项诊断写「选X的人通常误以为…」，这一列决定看板能不能告诉老师该怎么补。",
    blank_rows=60,
)
add_dv(ws, BAND, "B", h + 1, h + 60)
add_dv(ws, QTYPE, "E", h + 1, h + 60)

# ============================================================
# 6 提交前自检
# ============================================================
ws = wb.create_sheet("6-提交前自检")
ws.column_dimensions["A"].width = 34
ws.column_dimensions["B"].width = 66
ws.column_dimensions["C"].width = 12
ws["A1"] = "检查项"
ws["B1"] = "判定标准"
ws["C1"] = "是否通过"
for c in range(1, 4):
    cell = ws.cell(row=1, column=c)
    cell.font = HEAD_FONT
    cell.fill = PatternFill("solid", fgColor=GREEN_FILL)
    cell.border = BORDER
    cell.alignment = Alignment(horizontal="center", vertical="center")

checks = [
    ("三学段目标卡齐全", "2-目标卡 中该课题在 3-4、5-6、7-9 各有一行，且目标数 ≥2"),
    ("目标动词可观察", "全部为 说出/描述/测量/绘制/设计/解释/撰写，无「了解」「体会」"),
    ("知识点编码唯一且被引用", "3-知识点 无重复；2-目标卡 与 4-任务卡 引用的编码都能在 3 中找到"),
    ("学段一致", "同一行内学段一致；知识点编码里的学段与所在行学段相同"),
    ("任务卡挂点完整", "每张任务卡至少 1 个知识点编码"),
    ("完成标准可观察", "每条完成标准能直接照着验收，不出现「认真」「积极」"),
    ("安全提示无空白", "4-任务卡 安全提示列无空值"),
    ("题目挂点唯一", "5-自测题 每题只有 1 个主知识点编码"),
    ("干扰项诊断已填", "客观题均有诊断说明，主观题可空"),
    ("题量达标", "已完整填写的学段，自测题 ≥6 题，覆盖该学段全部目标知识点"),
]
r = 2
for a, b in checks:
    ws.cell(row=r, column=1, value=a).font = BODY_FONT
    ws.cell(row=r, column=2, value=b).font = BODY_FONT
    for c in range(1, 4):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).alignment = Alignment(vertical="top", wrap_text=True)
    ws.row_dimensions[r].height = 28
    r += 1
add_dv(ws, YN, "C", 2, r - 1)

# ============================================================
# 9 示例
# ============================================================
ws = wb.create_sheet("9-示例（番茄·三学段）")
ws.column_dimensions["A"].width = 20
ws.column_dimensions["B"].width = 104
ws["A1"] = "示例：番茄从开花到结果"
ws["A1"].font = TITLE_FONT
ws.merge_cells("A1:B1")

ex = [
    ("课题信息", "T-TOM-01｜番茄从开花到结果｜番茄｜春季｜2026-2027-1｜3-4,5-6,7-9"),
    ("目标卡 3-4",
     "主学科 science，辅 labor，3 课时，课标 3.1.1/3.1.2/1.3.1\n"
     "目标1 说出｜番茄植株由根、茎、叶、花、果实、种子组成｜SCI-3-4-01\n"
     "目标2 按顺序描述｜番茄从开花到结果的变化过程｜SCI-3-4-02\n"
     "目标3 完成｜绑蔓、浇水等简单劳动，并说出为什么要做｜LAB-3-4-01\n"
     "重点：植株六大器官 / 开花到结果的顺序\n"
     "难点：区分花与果实的关系（只要求「花掉了长出果」，不讲子房）"),
    ("目标卡 5-6",
     "主学科 science，辅 math、labor，4 课时，课标 3.2.1/3.2.2/1.2.1/2.2.3\n"
     "目标1 识别｜花的主要结构，并说出传粉发生在哪两个部位之间｜SCI-5-6-01\n"
     "目标2 说明｜花经过传粉后，子房发育成果实｜SCI-5-6-02\n"
     "目标3 测量并绘制｜株高与果径变化的折线图｜MAT-5-6-01\n"
     "目标4 设计｜一个控制变量的支架对照实验｜SCI-5-6-04\n"
     "目标5 规范完成｜整枝与绑蔓，并说出摘除第一花序以下侧枝的理由｜LAB-5-6-01\n"
     "重点：花的结构与传粉、子房→果实、折线图读绘、控制变量、整枝绑蔓\n"
     "难点：把「花瓣掉落」误认为「花死了」；对照实验中同时改变光照与支架\n"
     "说明：5 条目标 / 4 课时，第 4 课时同时承接「对照实验」与「折线图」——\n"
     "　　　结果的呈现方式就是折线图，两条目标互为工具，不是硬塞"),
    ("目标卡 7-9",
     "主学科 biology，辅 chinese、math，4 课时，课标 3.3.2/3.2.3/3.4.1\n"
     "目标1 用光合作用与有机物运输解释｜向阳侧果实更大的原因｜BIO-7-9-01\n"
     "目标2 分析｜不同品种在产量与品质上的差异及其可能原因｜BIO-7-9-03\n"
     "目标3 撰写｜一份不少于 800 字的番茄生长观察报告｜CHN-7-9-01\n"
     "重点：光合与有机物运输、源—库关系、遗传与变异、报告结构\n"
     "难点：把「果实更大」简单归因为「阳光好」，不涉及有机物分配"),
    ("知识点样例",
     "SCI-5-6-01｜5-6｜science｜花的构造与传粉｜3.2.1｜雄蕊、雌蕊、花瓣、萼片；自花与异花传粉｜3\n"
     "SCI-5-6-02｜5-6｜science｜子房发育为果实｜3.2.2｜传粉受精后子房发育成果实｜3\n"
     "SCI-5-6-04｜5-6｜science｜控制变量与对照实验｜1.2.1｜识别自变量、因变量、控制变量｜4"),
    ("任务卡样例",
     "T-TOM-01｜5-6｜3｜番茄整枝与绑蔓｜base｜LAB-5-6-01;SCI-5-6-03｜25｜软绳(教师发放)、竹签\n"
     "安全提示：剪刀由教师操作；不奔跑；绳结不勒茎\n"
     "完成标准：每株主茎在支架上绑 1 处，结扣不勒茎；摘除第一花序以下侧枝"),
    ("自测题样例",
     "T-TOM-01｜5-6｜2｜SCI-5-6-04｜single\n"
     "题干：两组番茄，甲组搭支架、乙组不搭，但甲组在向阳处、乙组在背阴处。"
     "要验证「支架能提高产量」，最需要改进的是？\n"
     "A 增加每组株数｜B 让两组光照条件相同｜C 改测株高而不是产量｜D 延长观察时间｜答案 B\n"
     "干扰项诊断：A 以为样本量是主要问题；C 回避了变量混淆；D 把时间当成了控制手段"),
    ("关键提醒",
     "注意三个学段的难度梯度：3-4 只到「说出与描述」，5-6 到「说明与设计」，"
     "7-9 才出现「源—库关系」「有机物运输」这类术语。"
     "同一块地、同一株番茄，认知要求随学段上升，这才是分层真正生效的样子。"),
]
r = 3
for k, v in ex:
    ws.cell(row=r, column=1, value=k).font = Font(name="微软雅黑", size=10, bold=True, color=GREEN_DARK)
    ws.cell(row=r, column=1).fill = PatternFill("solid", fgColor=ORANGE_FILL)
    ws.cell(row=r, column=1).alignment = Alignment(vertical="top", wrap_text=True)
    ws.cell(row=r, column=1).border = BORDER
    c = ws.cell(row=r, column=2, value=v)
    c.font = BODY_FONT
    c.alignment = Alignment(vertical="top", wrap_text=True)
    c.border = BORDER
    ws.row_dimensions[r].height = max(34, 16 * (v.count("\n") + 1) + 16)
    r += 1

wb.save(OUT)
print("saved:", OUT)
