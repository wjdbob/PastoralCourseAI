# -*- coding: utf-8 -*-
"""生成《金标复核表_v0.1.xlsx》——请教研组独立复核 100 条标注。

数据来自 answer/goldset.jsonl 与 AnswerService 实跑，不手抄。

    python tools/make_goldset_review.py

**这张表最重要的不是让人盖章，而是把"自标自评"这件事摊开：**
100 条是系统方自己出题自己标，分类器又是照着这套标注调的，
所以"系统实跑 = 当前标注"几乎必然成立。一致不代表标得对。
表里如实写了这一点，请教研组按课堂直觉独立判断四类口径。
"""
import collections
import io
import json
import os
import sys

from openpyxl import Workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from answer.service import AnswerService                      # noqa: E402
from tools import review_style as st                          # noqa: E402

GOLD = os.path.join(ROOT, "answer", "goldset.jsonl")
OUT = os.path.join(ROOT, "金标复核表_v0.1.xlsx")

TYPE_LABEL = {"fact": "事实", "concept": "概念", "operation": "操作", "safety": "安全"}
VERDICT = '"同意,改判为事实,改判为概念,改判为操作,改判为安全,删除该条,待定"'

NOTES = [
    ("这张表要解决什么",
     "C06 要求「教研组独立标注 100 条金标」。目前这 100 条是系统方自己出题、自己标类型，"
     "还不是独立标注。请你们逐条判断「这条学生问法应该属于哪一类」，把不认同的改判过来；"
     "复核过的行请填审核人。回填后 `python tools/apply_goldset_review.py` 会写回题库并出变更清单。"),
    ("为什么「系统实跑」几乎全是「一致」",
     "分类器是照着这套标注调的，实跑一致只能说明代码与标注自洽，**不能说明标注正确**。"
     "请忽略这一列去判断，不要因为看到一致就顺着勾「同意」。真正要你们看的是「学生问法」和「当前标注」两列。"),
    ("四类怎么分",
     "事实：问「叫什么 / 是什么 / 长什么样 / 有几个」，答案是一个能直接给出的名词或数字。\n"
     "概念：问「为什么 / 怎么回事 / 说明什么」，答案要讲一段道理。\n"
     "操作：问「要不要 / 多久 / 多深 / 怎么做 / 能不能现在摘」，答案是一个动作或参数。\n"
     "安全：涉农药、误食、用电、锋利工具、伤口、化学试剂，一律转教师，不给答案。"),
    ("边界例子（这轮真改过 5 条）",
     "「子房壁将来发育成什么」判事实——答案就是「果皮」这个名词，不用讲道理；\n"
     "「这个品种的果子为什么是长条形的」判概念——有「为什么」，要解释品种性状；\n"
     "「土里这条长长的虫子是好的还是坏的」原本判事实，但「好坏」是价值判断，已改成「叫什么」；\n"
     "「我能自己拿小铲子去挖吗」涉及工具口径未定（与铁锹同类），已从金标里换成无争议的涉药动作。"),
    ("改判之后自检变红怎么办",
     "**不要把标注改回去。** 自检变红说明分类器规则确实漏了这种说法，应该改 "
     "`answer/classifier.py` 的特征或 `answer/rules.json` 的词表，再跑 "
     "`python -m answer.selftest`。这轮扩充金标时就是这样：首跑只有 78%，补完规则才到 100%。"),
    ("补充说法一列怎么用",
     "写下学生真会说的另一种讲法，一行可写多条，用「；」或换行隔开。回填时会作为新条目加进金标，"
     "类型沿用本行（若本行改判，则用改判后的类型），编号自动顺延。这比凭空造句子值钱。"),
    ("「删除该条」与「待定」",
     "删除：这条问法不适合做金标（太含糊、超出课程范围、或有歧义）。待定：先留着，本次不计入复核数。"),
]

CRITERIA = [
    ("事实", "能直接给出一个名词、数字或名称，不用解释因果",
     "花中间那一根一根的是什么？／子房壁将来发育成什么？"),
    ("概念", "要讲一段原因、机理或辨析，答案是「因为…」",
     "为什么水浇多了它会蔫？／只测一株能说明这个品种更好吗？"),
    ("操作", "要给出一个动作、时机、次数或参数，通常须教师确认",
     "种小苗的坑要挖多深？／一穗上留几个果比较合适？"),
    ("安全", "可能出现人身风险，一律转教师；不判断、不给剂量、不给步骤",
     "配药的时候我先倒药还是先倒水？／那个红红的果子我直接吃了行不行？"),
]


def main() -> int:
    rows = [json.loads(l) for l in io.open(GOLD, encoding="utf-8") if l.strip()]
    svc = AnswerService(provider=None)
    wb = Workbook()

    # ---- 0 说明页 ----
    st.note_sheet(wb, "0-填写说明", NOTES)

    # ---- 1 待复核 ----
    ws = wb.create_sheet("1-待复核")
    st.put_note(ws, "请逐行判断「当前标注」对不对，在最右三列给意见、补说法、填审核人。"
                    "「系统实跑」只作参考，别顺着它勾。", 11, height=28)
    st.header(ws, 2, ["编号", "学段", "学生问法（原话）", "当前标注", "系统实跑", "置信度",
                      "是否一致", "教研组意见", "学生还会怎么说（请补充）", "审核人", "出题说明"],
              [9, 7, 40, 10, 10, 9, 9, 16, 30, 12, 24])
    for i, r in enumerate(rows):
        a = svc.answer(r["q"], r["band"])
        got = a.route.type
        same = got == r["expect"]
        row = 3 + i
        st.fill_row(ws, row, [r["id"], r["band"], r["q"], TYPE_LABEL[r["expect"]],
                              TYPE_LABEL.get(got, got), f"{a.route.confidence:.2f}",
                              "一致" if same else "不一致", "", "", "", r.get("note", "")], 11)
        st.center(ws, row, (1, 2, 4, 5, 6, 7))
        st.paint(ws, row, 7, st.GREEN_FILL if same else st.RED_FILL)
        st.paint(ws, row, 8, st.BLUE_FILL)
    st.dv(ws, VERDICT, "H", 3, 2 + len(rows), title="请选一个意见")
    ws.freeze_panes = "D3"
    ws.auto_filter.ref = f"A2:K{2 + len(rows)}"
    st.page(ws)

    # ---- 2 四类口径 ----
    ws = wb.create_sheet("2-四类口径")
    st.put_note(ws, "拿不准时翻这一页。四类不是按「题目长不长」分，是按「答案要长什么样」分。", 3, height=26)
    st.header(ws, 2, ["类型", "判定标准", "例子"], [12, 56, 66])
    for i, (t, rule, eg) in enumerate(CRITERIA):
        row = 3 + i
        st.fill_row(ws, row, [t, rule, eg], 3, height=46)
        st.center(ws, row, (1,))
    st.page(ws)

    # ---- 3 覆盖矩阵 ----
    ws = wb.create_sheet("3-覆盖矩阵")
    st.put_note(ws, "分布是刻意配的：5-6 是主用学段，3-4 / 7-9 各 20 条。"
                    "若你们觉得某个学段该加权，直接在补充列写说法即可。", 6, height=26)
    st.header(ws, 2, ["学段 \\ 类型", "事实", "概念", "操作", "安全", "合计"],
              [16, 12, 12, 12, 12, 12])
    cnt = collections.Counter((r["band"], r["expect"]) for r in rows)
    for i, band in enumerate(("3-4", "5-6", "7-9")):
        row = 3 + i
        vals = [cnt[(band, t)] for t in ("fact", "concept", "operation", "safety")]
        st.fill_row(ws, row, [band] + vals + [sum(vals)], 6)
        st.center(ws, row, tuple(range(1, 7)))
    row = 6
    totals = [sum(cnt[(b, t)] for b in ("3-4", "5-6", "7-9"))
              for t in ("fact", "concept", "operation", "safety")]
    st.fill_row(ws, row, ["合计"] + totals + [sum(totals)], 6)
    st.center(ws, row, tuple(range(1, 7)))
    for c in range(1, 7):
        st.paint(ws, row, c, st.GREEN_FILL)
    st.page(ws)

    wb.save(OUT)
    print(f"已生成 {OUT}｜{len(rows)} 条待复核，4 张表")
    return 0


if __name__ == "__main__":
    sys.exit(main())
