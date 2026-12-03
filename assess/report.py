# -*- coding: utf-8 -*-
"""聚合与看板。口径与 db/004_paper.sql 的视图一一对应，便于上线后核对数字。

一条重要的口径修正：掌握度按 (班级, 小组, 知识点) 跨多次派发累计，
不是按单次卷子算。一张 8 题的卷覆盖 7 个知识点，每个知识点只有 1 题，
单卷算出来只能是 0.7 或 1.0 两档——那种百分比是假精度。
样本到 3 题才谈档位，之前一律显示「样本不足」并给出 n。
"""
from __future__ import annotations

from collections import defaultdict
from typing import Optional

from .bank import Bank
from .store import Store

W_ACC, W_RATE = 0.7, 0.3      # 与 SQL 视图保持一致，改这里必须同步改 004
MIN_SAMPLE = 3

LEVEL_OK, LEVEL_MID, LEVEL_LOW, LEVEL_NA = "已掌握", "待巩固", "未掌握", "样本不足"


def level_of(acc: Optional[float], n: int) -> str:
    if acc is None or n < MIN_SAMPLE:
        return LEVEL_NA
    if acc >= 0.8:
        return LEVEL_OK
    if acc >= 0.5:
        return LEVEL_MID
    return LEVEL_LOW


# ----------------------------------------------------------------------
def mastery(store: Store, class_id: Optional[str] = None) -> list:
    """(班级, 小组, 知识点) 累计掌握度。"""
    agg = defaultdict(lambda: {"assigned": 0, "answered": 0,
                               "graded": 0, "correct": 0})
    att = {(a["issue_id"], a["question_id"]): a
           for a in store.attempts(class_id)}
    for iss in store.issues(class_id):
        for it in iss["items"]:
            k = (iss["class_id"], iss["grp_id"], it["kp"])
            agg[k]["assigned"] += 1
            a = att.get((iss["issue_id"], it["qid"]))
            if a is None:
                continue
            agg[k]["answered"] += 1
            if a.get("graded"):
                agg[k]["graded"] += 1
                agg[k]["correct"] += 1 if a.get("is_correct") else 0

    rows = []
    for (cid, gid, kp), v in agg.items():
        acc = (v["correct"] / v["graded"]) if v["graded"] else None
        rate = v["answered"] / v["assigned"] if v["assigned"] else 0.0
        m = (W_ACC * acc + W_RATE * rate) if acc is not None else None
        rows.append({"class_id": cid, "grp_id": gid, "kp": kp,
                     "assigned": v["assigned"], "answered": v["answered"],
                     "graded": v["graded"], "correct": v["correct"],
                     "acc": acc, "answer_rate": rate, "mastery": m,
                     "level": level_of(acc, v["graded"]),
                     "enough_sample": v["graded"] >= MIN_SAMPLE})
    rows.sort(key=lambda r: (r["class_id"], r["grp_id"], r["kp"]))
    return rows


def weak_kp(rows: list, top: int = 3) -> list:
    """班级薄弱 Top N。只排样本足够的，样本不足的进「待观察」不进排名。"""
    by_class = defaultdict(list)
    for r in rows:
        if r["enough_sample"]:
            by_class[r["class_id"]].append(r)
    out = []
    for cid, rs in by_class.items():
        rs.sort(key=lambda r: (r["acc"], r["mastery"]))
        for i, r in enumerate(rs[:top], 1):
            out.append(dict(r, rank=i))
    return out


def distractor(store: Store, bank: Bank, class_id: Optional[str] = None) -> list:
    """错项分布。教学价值高于正确率：它指向「错在哪种误解」。"""
    agg = defaultdict(int)
    for a in store.attempts(class_id):
        if not a.get("graded") or a.get("is_correct"):
            continue
        ans = a.get("answer") or []
        chosen = ans[0] if isinstance(ans, list) and ans else str(ans)
        agg[(a["question_id"], chosen)] += 1
    rows = []
    for (qid, chosen), n in agg.items():
        q = bank.get(qid)
        diag = (q.get("distractor_diag") or {}).get(chosen, "")
        rows.append({"question_id": qid, "kp": q["kp"], "chosen": chosen, "n": n,
                     "diag": diag or "（该选项无诊断，无法解释）"})
    rows.sort(key=lambda r: -r["n"])
    return rows


# ----------------------------------------------------------------------
def qa_by_kp(store: Store, class_id: Optional[str] = None) -> dict:
    """按知识点统计答疑行为。hint_level 是学生实际看到的最深层级。"""
    rows = store.qa_rows(class_id)
    agg = defaultdict(lambda: {"n": 0, "l2plus": 0, "transferred": 0,
                               "confirm": 0, "hint_sum": 0, "types": defaultdict(int)})
    for r in rows:
        kp = r.get("kp") or "未匹配"
        a = agg[kp]
        a["n"] += 1
        a["hint_sum"] += r.get("hint_level") or 0
        if (r.get("hint_level") or 0) >= 2:
            a["l2plus"] += 1
        if r.get("transferred"):
            a["transferred"] += 1
        if r.get("confirm_flagged"):
            a["confirm"] += 1
        a["types"][r.get("question_type", "?")] += 1
    out = {}
    for kp, a in agg.items():
        out[kp] = {"n": a["n"], "avg_hint": round(a["hint_sum"] / a["n"], 2),
                   "l2plus_rate": round(a["l2plus"] / a["n"], 3),
                   "transfer_rate": round(a["transferred"] / a["n"], 3),
                   "confirm_rate": round(a["confirm"] / a["n"], 3),
                   "types": dict(a["types"])}
    return out


def qa_by_grp_kp(store: Store, class_id: Optional[str] = None) -> dict:
    """(小组, 知识点) 维度的答疑行为。信号必须落到小组，不能落到班级。

    班级平均会把「某一个组完全没懂」平均掉：G01 在子房上 0/3，
    其余三组全对，班级平均 75%，看着没事，实际有一个组整节课没跟上。
    完全匿名的代价是看不到个人，但小组这一级必须看得到。
    """
    rows = store.qa_rows(class_id)
    agg = defaultdict(lambda: {"n": 0, "l2": 0, "tr": 0, "cf": 0})
    for r in rows:
        k = (r.get("grp_id"), r.get("kp") or "未匹配")
        a = agg[k]
        a["n"] += 1
        if (r.get("hint_level") or 0) >= 2:
            a["l2"] += 1
        if r.get("transferred"):
            a["tr"] += 1
        if r.get("confirm_flagged"):
            a["cf"] += 1
    return {k: {"n": v["n"], "l2plus_rate": v["l2"] / v["n"],
                "transfer_rate": v["tr"] / v["n"],
                "confirm_rate": v["cf"] / v["n"]} for k, v in agg.items()}


def signals(store: Store, bank: Bank, class_id: Optional[str] = None) -> list:
    """把两组埋点合起来看，才能区分「概念没讲透」和「题出坏了」。

    只有 attempt 的时候，正确率低只有一种解释：学生没掌握。
    接上 qa_log 之后能分出第三、第四种：
      - 反复要提示 + 正确率低 -> 概念没讲透，下次备课时要重讲
      - 根本没人问 + 正确率低 -> 更可能是题干或答案键有问题
      - 问了但大量转人工 -> 知识库没覆盖，该补内容
    """
    rows = mastery(store, class_id)
    qk = qa_by_grp_kp(store, class_id)
    out = []

    for r in rows:
        kp, grp = r["kp"], r["grp_id"]
        s = qk.get((grp, kp))
        if s and s["n"] >= 2 and s["l2plus_rate"] >= 0.5 and (
                r["acc"] is None or r["acc"] < 0.6):
            out.append({"kind": "概念没讲透", "kp": kp, "grp": grp,
                        "evidence": f"{s['n']} 次提问中 {s['l2plus_rate']:.0%} 要看第二级提示，"
                                    f"自测 {r['correct']}/{r['graded']}",
                        "action": "下次备课重讲这个概念，只加练习题没用"})
        if s and s["n"] >= 2 and s["transfer_rate"] >= 0.4:
            out.append({"kind": "知识库未覆盖", "kp": kp, "grp": grp,
                        "evidence": f"{s['n']} 次提问中 {s['transfer_rate']:.0%} 转人工",
                        "action": "补该知识点的问答条目与提示语"})

    # 未作答：按组分一条，列举知识点，别一题一行
    miss = defaultdict(list)
    for r in rows:
        if r["assigned"] >= 2 and r["answered"] == 0:
            miss[r["grp_id"]].append(r["kp"])
    for grp, kps in miss.items():
        out.append({"kind": "未完成", "kp": "、".join(kps), "grp": grp,
                    "evidence": f"{len(kps)} 个知识点一题未答（派发 {len(kps)} 次以上）",
                    "action": "先确认是时间不够还是不会，别直接判为未掌握"})

    # 题目问题：全班都没问，且全班正确率都低 —— 这时先怀疑题，别怀疑学生
    cls = defaultdict(lambda: {"graded": 0, "correct": 0, "answered": 0})
    for r in rows:
        c = cls[r["kp"]]
        c["graded"] += r["graded"]
        c["correct"] += r["correct"]
        c["answered"] += r["answered"]
    for kp, c in cls.items():
        if c["graded"] < MIN_SAMPLE:
            continue
        acc = c["correct"] / c["graded"]
        asked = sum(v["n"] for (g, k), v in qk.items() if k == kp)
        if acc < 0.4 and asked == 0:
            out.append({"kind": "疑似题目问题", "kp": kp, "grp": "全班",
                        "evidence": f"班级正确率 {acc:.0%}，且没有任何人就此提问",
                        "action": "先复核题干与答案键，再考虑重讲"})

    # 未命中：连知识点都没挂上的提问，是知识库迭代的输入
    un = [v for (g, k), v in qk.items() if k == "未匹配"]
    if un:
        n = sum(v["n"] for v in un)
        tr = sum(v["transfer_rate"] * v["n"] for v in un) / n
        if n >= 2 and tr >= 0.5:
            out.append({"kind": "提问未命中知识库", "kp": "（无知识点）", "grp": "全班",
                        "evidence": f"{n} 次提问没有任何知识点可挂，{tr:.0%} 只能转人工",
                        "action": "进 uncovered 清单，每周过一遍并补同义词或问答条目"})
    return out


def item_health(store: Store, bank: Bank, class_id: Optional[str] = None) -> list:
    """题目体检。正确率极低且用时极短，先怀疑题；正确率 100%，考虑退役。"""
    agg = defaultdict(lambda: {"n": 0, "correct": 0, "dur": []})
    for a in store.attempts(class_id):
        if not a.get("graded"):
            continue
        k = a["question_id"]
        agg[k]["n"] += 1
        agg[k]["correct"] += 1 if a.get("is_correct") else 0
        agg[k]["dur"].append(a.get("duration_ms") or 0)
    rows = []
    for qid, v in agg.items():
        if v["n"] < MIN_SAMPLE:
            continue
        q = bank.get(qid)
        acc = v["correct"] / v["n"]
        avg = sum(v["dur"]) / max(1, len(v["dur"])) / 1000.0
        est = (q.get("est_sec") or 45)
        flag = ""
        if acc <= 0.2 and avg < est * 0.4:
            flag = "疑似题干歧义或答案键错误"
        elif acc == 1.0 and avg < est * 0.3:
            flag = "过于简单，无区分度"
        if flag or bank.is_correct_key_suspect(q):
            rows.append({"question_id": qid, "kp": q["kp"], "n": v["n"],
                         "acc": round(acc, 2), "avg_sec": round(avg, 1),
                         "flag": flag or "答案键诊断里出现「正确」字样，请复核"})
    rows.sort(key=lambda r: -r["n"])
    return rows


# ----------------------------------------------------------------------
def render(store: Store, bank: Bank, class_id: Optional[str] = None) -> str:
    rows = mastery(store, class_id)
    qs = qa_by_kp(store, class_id)
    L = ["# 自测与答疑看板", ""]

    n_att = len(store.attempts(class_id))
    n_qa = len(store.qa_rows(class_id))
    L.append(f"作答记录 {n_att} 条｜答疑记录 {n_qa} 条｜"
             f"统计粒度：班级 → 小组 → 知识点（不含个人）")
    L.append("")

    L += ["## 一、小组 × 知识点", "",
          "| 小组 | 知识点 | 正确/已批 | 作答率 | 档位 |", "|---|---|---|---|---|"]
    for r in rows:
        if r["acc"] is not None:
            acc = f"{r['acc']:.0%}"
        elif r["answered"] == 0:
            acc = "未作答"
        else:
            acc = "待批改"
        lv = r["level"]
        if lv == LEVEL_NA:
            lv = f"{LEVEL_NA}(n={r['graded']})"
        L.append(f"| {r['grp_id']} | {r['kp']} | {r['correct']}/{r['graded']} | "
                 f"{r['answer_rate']:.0%} | {lv}（{acc}） |")
    L.append("")

    w = weak_kp(rows)
    if w:
        L += ["## 二、班级薄弱 Top3", ""]
        for r in w:
            L.append(f"{r['rank']}. **{r['kp']}**（小组 {r['grp_id']}，"
                     f"正确率 {r['acc']:.0%}，n={r['graded']}）")
        L.append("")

    d = distractor(store, bank, class_id)
    if d:
        L += ["## 三、错项分布（比正确率更能指导下一节课）", ""]
        for r in d[:8]:
            L.append(f"- {r['question_id']} 选 {r['chosen']}：{r['n']} 人 → {r['diag']}")
        L.append("")

    if qs:
        L += ["## 四、答疑行为", "",
              "| 知识点 | 提问数 | 平均提示层级 | 要看 L2+ | 转人工 | 需教师确认 |",
              "|---|---|---|---|---|---|"]
        for kp, s in sorted(qs.items(), key=lambda kv: -kv[1]["n"]):
            L.append(f"| {kp} | {s['n']} | {s['avg_hint']} | "
                     f"{s['l2plus_rate']:.0%} | {s['transfer_rate']:.0%} | "
                     f"{s['confirm_rate']:.0%} |")
        L.append("")
        L.append("> 转人工 = 系统答不了（安全拦截、认不出实物、无知识点）；"
                 "需教师确认 = 已给出可用的引导，但操作参数要教师拍板。两者不能混算。")
        L.append("")

    s = signals(store, bank, class_id)
    if s:
        L += ["## 五、教学信号", ""]
        for x in s:
            L.append(f"- **{x['kind']}**｜{x['grp']} · {x['kp']}：{x['evidence']} → {x['action']}")
        L.append("")

    h = item_health(store, bank, class_id)
    if h:
        L += ["## 六、题目体检", ""]
        for r in h:
            L.append(f"- {r['question_id']}（{r['kp']}）：正确率 {r['acc']:.0%}，"
                     f"平均 {r['avg_sec']}s → {r['flag']}")
        L.append("")
    return "\n".join(L)
