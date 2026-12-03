# -*- coding: utf-8 -*-
"""生成《题库审核补签表_v0.1.xlsx》——请教研组逐题实名补签。

    python tools/make_signoff_review.py

背景（说明页里也写了）：题库里的题现在都是 approved，但审核人是
`bootstrap:v0.1`（v0.1 存量迁移补录），不是人审过。数据库能导进去，
可"C17 题目已审核"这句话是假的。这张表就是让这句话变成真的。
题数与说明里的数字都从 assess/questions.json 实时取，扩容后重跑即更新。
"""
import collections
import json
import os
import sys

from openpyxl import Workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import review_style as st                          # noqa: E402

BANK = os.path.join(ROOT, "assess", "questions.json")
OUT = os.path.join(ROOT, "题库审核补签表_v0.1.xlsx")
VERDICT = '"同意通过,驳回,待定"'

NOTES = [
    ("为什么要填这张表",
     "题库 {n} 道题现在都是「已通过」，但审核人写的是 bootstrap:v0.1——那是 v0.1 存量迁移时"
     "为了让题目能进数据库补的凭据，不是谁审过。数据库约束只查「有没有审核人和时间」，"
     "查不出「是不是真人审的」。请你们逐题看一遍，同意的填真名，不同意的驳回。"),
    ("逐题看什么",
     "① 答案对不对，有没有第二个也能算对的选项；② 错项诊断是否对得上那个错项"
     "（诊断写错，学生看了解释反而更糊涂）；③ 学段用语合不合适（3-4 不出现「库强」「对照」）；"
     "④ 有没有把答案明写在题干里；⑤ 选项长度是否露馅（正确项明显更长）。"),
    ("三种结论",
     "同意通过 → 实名补签，审核人从 bootstrap 换成你的名字，题目继续可用。\n"
     "驳回 → 必须写理由，题目转 rejected，不再进组卷，理由会留痕。\n"
     "待定 → 本次不动，仍是「未实名」，下次再过。"),
    ("审核人一列",
     "填真名（如「王老师」）。勾了「同意通过」或「驳回」却没填审核人，回填工具会整批拒掉——"
     "没有审核人的 approved 正是这次要消灭的东西。"),
    ("勾完之后",
     "把表交回，运行 `python tools/apply_signoff_review.py --dry` 先看变更，"
     "再运行 `python tools/apply_signoff_review.py` 写回。工具会写审核留痕 "
     "`assess/review_log.jsonl`（带题目内容指纹），并出一份变更清单。"),
    ("驳回之后怎么办",
     "驳回的题不会消失，只是状态变 rejected、不再进组卷。"
     "`python -m assess.cli review --list` 能列出待审与驳回的题，改好题干后可以再报审。"),
]


def fmt_options(q):
    opts = q.get("options") or []
    if not opts:
        return "（简答题，无选项）"
    return "\n".join(f"{o['key']}. {o['text']}" for o in opts)


def fmt_answer(q):
    a = q.get("answer")
    if isinstance(a, dict):
        return a.get("text", "—")
    if isinstance(a, list):
        return "/".join(a)
    return str(a or "—")


def ans_key(q):
    """统计页用：只认单选的 A—D，其余归「其他」。"""
    a = q.get("answer")
    if isinstance(a, list) and len(a) == 1 and a[0] in "ABCD":
        return a[0]
    return "其他"


def fmt_diag(q):
    d = q.get("distractor_diag") or {}
    return "\n".join(f"{k}：{v}" for k, v in d.items()) or "—"


def main() -> int:
    raw = json.load(open(BANK, encoding="utf-8"))
    qs = raw["questions"]
    wb = Workbook()

    notes = [(k, v.replace("{n}", str(len(qs)))) for k, v in NOTES]
    st.note_sheet(wb, "0-填写说明", notes)

    ws = wb.create_sheet("1-待补签")
    st.put_note(ws, f"{len(qs)} 道题全部是「迁移补录、未实名」。请逐行看题干/选项/答案/错项诊断，"
                    "在最右三列给结论、填真名、写理由。", 11, height=28)
    st.header(ws, 2, ["编号", "学段", "知识点", "题干", "选项", "答案", "错项诊断",
                      "当前审核人", "结论", "审核人（填真名）", "意见 / 驳回理由"],
              [11, 7, 16, 44, 38, 7, 38, 16, 14, 16, 30])
    for i, q in enumerate(qs):
        row = 3 + i
        cur = q.get("reviewed_by") or ""
        cur = "迁移补录·未实名" if cur.startswith("bootstrap") else cur
        st.fill_row(ws, row,
                    [q["id"], q["band"], q["kp"], q["stem"], fmt_options(q),
                     fmt_answer(q), fmt_diag(q), cur, "", "", ""], 11, height=76)
        st.center(ws, row, (1, 2, 3, 6, 9))
        st.paint(ws, row, 8, st.ORANGE_FILL)
        st.paint(ws, row, 9, st.BLUE_FILL)
    st.dv(ws, VERDICT, "I", 3, 2 + len(qs), title="请选一个结论")
    ws.freeze_panes = "D3"
    ws.auto_filter.ref = f"A2:K{2 + len(qs)}"
    st.page(ws)

    # 统计页：顺带把「答案键分布」摆出来，避免某一键过于集中
    ws = wb.create_sheet("2-分布检查")
    st.put_note(ws, "补签之外顺手看两件事：知识点是否有的只有 2 道题、答案键是否过度集中。"
                    "这两项不影响补签，但影响组卷的公平性。", 6, height=26)
    st.header(ws, 2, ["学段", "知识点", "题数", "答案=A", "答案=B", "答案=C/D/其他"],
              [10, 20, 10, 12, 12, 18])
    by_kp = collections.defaultdict(list)
    for q in qs:
        by_kp[(q["band"], q["kp"])].append(q)
    r = 3
    for (band, kp), group in sorted(by_kp.items()):
        keys = [ans_key(q) for q in group]
        st.fill_row(ws, r, [band, kp, len(group), keys.count("A"), keys.count("B"),
                            len(keys) - keys.count("A") - keys.count("B")], 6)
        st.center(ws, r, (1, 3, 4, 5, 6))
        r += 1
    c = collections.Counter(ans_key(q) for q in qs)
    st.fill_row(ws, r + 1, ["全库", "答案键分布", len(qs),
                            f"A {c['A']}", f"B {c['B']}",
                            f"C {c['C']} / D {c['D']} / 其他 {c['其他']}"], 6)
    st.center(ws, r + 1, (1, 3, 4, 5, 6))
    for col in range(1, 7):
        st.paint(ws, r + 1, col, st.GREEN_FILL)
    st.page(ws)

    wb.save(OUT)
    print(f"已生成 {OUT}｜{len(qs)} 道待补签，3 张表")
    return 0


if __name__ == "__main__":
    sys.exit(main())
