"""端到端：一个课题、一个学段、一条命令跑完五个环节。

对应验收门槛第 1 条「跑通五个环节，无人工干预断点」。原来三个模块各自有 demo，
但中间要人接：备课选出的目标不会自动成为组卷范围，卷子里的题不会自动进看板。
这里把断点接上，并且每一步都校验"数据真的流过去了"，而不是各自跑通就算。

链路与数据传递：
    C01 目标卡 ─┐
    C02 教学设计 ─┴→ 本课时目标 kp ──→ C12 组卷范围
    C03 任务卡（学生手里那张，决定答疑上下文）
    C12 卷 → C13 作答（3 个小组）→ C14 掌握度 → C15 看板
    C06 答疑（同一批知识点，看板上能看到"卡在哪一级提示"）

跑完写 out/run/ 下的产物与 run_log.md。
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field

from assess import qalog
from assess import uncovered
from assess.bank import Bank
from assess.paper import Blueprint, assemble
from assess.report import render as render_board
from assess.store import Store
from answer.service import AnswerService
from prep.cards import Course
from prep.plan import LessonPlanner
from prep.render import render_card_md, render_plan_md
from prep.tasks import TaskPlanner

# 答疑抽样：四类各一条，覆盖"能答 / 要分级 / 要拦 / 答不了"四种形态。
# 最后一条是故意留的缺口——知识库里没有虫害条目，它应该出现在 C11 未覆盖清单里。
# 端到端如果只跑"都能答"的样例，C11 永远是 0 条，等于没验。
SAMPLE_QA = [
    ("番茄的花为什么是黄色的？", "fact"),
    ("果实为什么长不大？", "concept"),
    ("叶子发黄要打什么药？", "safety"),
    ("番茄叶子背面有白色小虫，怎么办？", "concept"),
]


@dataclass
class Step:
    code: str
    name: str
    ok: bool
    detail: str
    files: list = field(default_factory=list)
    seconds: float = 0.0


def _write(out_dir: str, name: str, text: str) -> str:
    path = os.path.join(out_dir, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def run(band: str = "5-6", period: int = 2, seed: int = 11,
        class_id: str = "C506-01", groups=("G01", "G02", "G03"),
        out_dir: str = "out/run", data_dir: str = "out/run/store",
        provider=None, fresh: bool = True, scope: str = "band",
        rounds: int = 3) -> dict:
    if fresh and os.path.isdir(data_dir):
        shutil.rmtree(data_dir)          # 每次跑都是干净的，不然看板会累积上一次的作答
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(data_dir, exist_ok=True)

    steps: list[Step] = []

    def step(code, name):
        """记一步的耗时、产物与一句话结果。"""
        class _Ctx:
            def __init__(self):
                self.files = []
                self.detail = ""
                self.t = time.time()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, *_):
                steps.append(Step(code, name, exc_type is None,
                                  self.detail if exc_type is None else f"异常：{exc_type.__name__}",
                                  self.files, time.time() - self.t))
                return False        # 异常继续往上抛，让 CLI 报出来
        return _Ctx()

    course = Course()
    card = course.card(band)
    if card is None:
        raise ValueError(f"{band} 学段没有目标卡")

    # ---- C01 目标卡 ----
    with step("C01", "目标卡") as s:
        n_obj = len(card.objectives)
        n_kp = len(course.kp_descrs(band))
        s.files = []

    # ---- C02 教学设计 ----
    with step("C02", "教学设计") as s:
        plan = LessonPlanner(course, provider=provider).generate_fill(band, period)
        s.files = [_write(out_dir, f"plan_{band}_p{period}.md", render_plan_md(plan))]

    period_kps = [o.kp_code for o in plan.objectives]

    # ---- C03 任务卡 ----
    with step("C03", "任务卡") as s:
        tasks = TaskPlanner(course, provider=provider).generate(band)
        md = "\n\n".join(render_card_md(t) for t in tasks)
        s.files = [_write(out_dir, f"cards_{band}.md", md)]

    # ---- C12 组卷：范围跟着备课走，这是原来断掉的那一段 ----
    # scope=period 只考本课时目标；scope=band 覆盖整个课题的目标卡。
    # 默认 band：一个课时常常只声明 1 条目标，按它组卷只能出 2 道题，
    # 看板上全是"样本不足"，等于验证不了 C15。单元自测才是这里的常态。
    bank = Bank()
    if scope == "period":
        paper_kps = period_kps
    else:
        card_kps = [o["kp_code"] for o in card.objectives]
        avail = set(bank.kp_codes(band))
        paper_kps = [k for k in dict.fromkeys(card_kps) if k in avail]
    with step("C12", "组卷") as s:
        bp = Blueprint.for_band(band, paper_kps)
        # 真实单元是跨几周、每周一份卷。只组一份的话，每个知识点每组只摊到 1—2 题，
        # 掌握度全是"样本不足(n<3)"，看板给不出薄弱点——那验的就不是看板了。
        papers, seen = [], {}
        for r in range(rounds):
            p_ = assemble(bank, bp, seed=seed + r, seen=dict(seen))
            papers.append(p_)
            for it in p_.items:
                seen[it["qid"]] = r + 1      # 记"最近一次出现"，下一份卷据此降权
        for p_ in papers:
            bad = [k for k in paper_kps if k not in p_.covered]
            if bad:
                raise RuntimeError(f"第 {p_.seed} 份卷没覆盖目标知识点 {bad}")
        paper = papers[0]
        s.files = []

    # ---- C13/C14/C15：派发 → 作答 → 看板 ----
    store = Store(data_dir, bank=bank)
    with step("C13", "作答") as s:
        issued = []
        for r, p_ in enumerate(papers):
            for gi, g in enumerate(groups):
                issue = store.issue(p_, class_id, g)
                issued.append(issue)
                for it in issue["items"]:
                    q = bank.get(it["qid"])
                    right = q["answer"][0] if isinstance(q["answer"], list) else "A"
                    # 每逢 (序号 + 组序 + 轮次) 能被 4 整除就答错：
                    # 让各组的薄弱点落在不同知识点上，看板才有得看
                    wrong = (it["seq"] + gi + r) % 4 == 0
                    ans = ["B"] if wrong and right != "B" else ([right] if not wrong else ["A"])
                    store.submit(issue["issue_id"], it["qid"], ans, duration_ms=30000)
        s.detail = f"{len(issued)} 份派发"
        s.files = []

    # ---- C06 答疑：写进同一份 store，否则看板上的"答疑行为"永远是空的 ----
    with step("C06", "答疑") as s:
        svc = AnswerService(provider=provider)
        rows = []
        for qi, (q, _kind) in enumerate(SAMPLE_QA):
            a = svc.answer(q, band)
            g = groups[qi % len(groups)]
            rec = qalog.from_answer(a, q, band, class_id=class_id, grp_id=g,
                                    topic_id="T-TOM-01")
            store.log_qa(rec)
            # 模拟学生看完 L1 还是不会，点了"再给一点"——"全班卡在 L2"就靠这个信号
            if a.hints and len(a.hints.hints) >= 2:
                store.reveal(rec["qa_id"], 2)
            rows.append((q, g, a))
        txt = [f"# 答疑样例 · {band}", ""]
        for q, g, a in rows:
            txt.append(f"### {q}\n")
            txt.append(f"- 提问组：{g}　类型：{a.route.type}　"
                       f"置信度：{a.route.confidence:.2f}　风险：{a.route.risk_level}")
            if a.text:
                txt.append(f"- 答案：{a.text}")
            if a.hints:
                txt.append(f"- 知识点：{a.hints.kp_code} {a.hints.kp_name}"
                           + ("（模板降级）" if a.hints.degraded else ""))
                for h in a.hints.hints:
                    txt.append(f"- L{h.level}（{h.focus}）：{h.text}")
            if a.transfer:
                txt.append("- → 转教师")
            txt.append("")
        s.detail = f"{len(rows)} 条已入 qa_log"
        s.files = [_write(out_dir, f"qa_{band}.md", "\n".join(txt))]

    # ---- C14/C15 掌握度与看板：放在答疑之后，看板才能带上答疑行为 ----
    with step("C14", "掌握度") as s:
        board = render_board(store, bank, class_id)
        s.files = [_write(out_dir, f"board_{class_id}.md", board)]

    # ---- C11 未覆盖清单：答不了的落成单子，教研组按单补库 ----
    # 放在最后：它读的是整轮 qa_log，包括上面答疑刚写进去的那几条
    with step("C11", "未覆盖清单") as s:
        res = uncovered.build(store, out_dir=out_dir, class_id=class_id,
                              src="端到端运行")
        s.detail = f"{res['n']} 条问法 / {res['total']} 次提问"
        s.files = [res["md"], res["csv"]]

    # ---- 汇总 ----
    board_kps = {r["kp"] for r in __import__("assess.report", fromlist=["mastery"])
                 .mastery(store, class_id)}
    gap_in_board = [k for k in paper_kps if k not in board_kps]
    summary = {
        "band": band, "period": period, "class_id": class_id, "scope": scope,
        "rounds": rounds,
        "period_title": plan.period_title,
        "objective_source": plan.objective_source,
        "period_kps": period_kps,
        "paper_kps": paper_kps,
        "paper_items": len(paper.items),
        "paper_covered": paper.covered,
        "board_kps": sorted(board_kps),
        "not_on_board": gap_in_board,
        "steps": [{"code": s.code, "name": s.name, "ok": s.ok,
                   "seconds": round(s.seconds, 1), "files": s.files} for s in steps],
    }
    _write(out_dir, "run_log.json", json.dumps(summary, ensure_ascii=False, indent=1))
    _write(out_dir, "run_log.md", render_log(summary, plan, paper, steps))

    ok = all(s.ok for s in steps) and not gap_in_board
    summary["ok"] = ok
    return summary


def render_log(summary: dict, plan, paper, steps: list) -> str:
    L = [f"# 端到端运行记录 · {summary['band']} 第 {summary['period']} 课时", "",
         f"课题：{plan.topic_name}｜课时：{plan.period_title}", "",
         "## 五个环节", "",
         "| 环节 | 结果 | 耗时 | 产物 |", "|---|---|---|---|"]
    for s in steps:
        files = "、".join(f"`{os.path.basename(f)}`" for f in s.files) or "—"
        L.append(f"| {s.code} {s.name} | {'✅' if s.ok else '❌'} | {s.seconds:.1f}s | {files} |")
    L += ["", "## 数据是不是真流过去了", "",
          f"- 本课时目标（来源：{summary['objective_source']}）："
          f"{'、'.join(summary['period_kps'])}",
          f"- 组卷范围（{summary['scope']}）：{'、'.join(summary['paper_kps'])}，"
          f"实际出 {summary['paper_items']} 题",
          f"- 卷面覆盖：{'、'.join(summary['paper_covered'])}",
          f"- 看板里有这些知识点：{'、'.join(summary['board_kps']) or '（无）'}"]
    if summary["not_on_board"]:
        L.append(f"- ⛔ 组了卷但看板上没有：{'、'.join(summary['not_on_board'])}")
    else:
        L.append("- ✅ 组卷范围内的每个知识点在看板上都能看到，没有断点")
    L.append("")
    if paper.gaps:
        L.append(f"- ⚠️ 卷面缺口：{paper.gaps}")
    if paper.warnings:
        for w in paper.warnings:
            L.append(f"- ⚠️ {w}")
    return "\n".join(L)
