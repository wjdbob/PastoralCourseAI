# -*- coding: utf-8 -*-
"""自检。每个用例对应一条会真出事的规则，不是覆盖率表演。"""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from .bank import Bank
from .paper import Blueprint, assemble
from . import report as rp
from .store import Store
from . import qalog

RESULTS = []


def chk(name, cond, detail=""):
    RESULTS.append((name, bool(cond), str(detail)[:160]))


# ----------------------------------------------------------------------
def t_bank(bank: Bank):
    rej = [i for i in bank.issues if i["level"] == "reject"]
    chk("题库无拒绝级问题", not rej, rej[:2])
    chk("题库按学段可检索", all(bank.kp_codes(b) for b in ("3-4", "5-6", "7-9")),
        {b: len(bank.kp_codes(b)) for b in ("3-4", "5-6", "7-9")})

    # 坏题必须被挡在组卷之外
    d = json.load(open(bank.path, encoding="utf-8"))
    bad = dict(d["questions"][0])
    bad.update({"id": "Q-BAD-1", "distractor_diag": {}})
    bad2 = dict(d["questions"][0])
    bad2.update({"id": "Q-BAD-2", "answer": ["Z"]})
    d["questions"] += [bad, bad2]
    tmp = os.path.join(tempfile.mkdtemp(), "bad.json")
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    b2 = Bank(tmp)
    ids = {q["id"] for q in b2.approved()}
    chk("缺错项诊断的题被拒", "Q-BAD-1" not in ids)
    chk("答案键不在选项中的题被拒（会导致全班判错）", "Q-BAD-2" not in ids)


def t_paper(bank: Bank):
    for band in ("3-4", "5-6", "7-9"):
        kps = bank.kp_codes(band)
        bp = Blueprint.for_band(band, kps)
        p = assemble(bank, bp, seed=5)
        chk(f"{band} 组卷覆盖全部知识点", p.coverage_ok and set(p.covered) == set(kps),
            f"覆盖 {len(p.covered)}/{len(kps)} gaps={p.gaps}")

    # 可复现：教研组要能复现同一张卷
    bp = Blueprint.for_band("5-6", bank.kp_codes("5-6"))
    a = assemble(bank, bp, seed=7)
    b = assemble(bank, bp, seed=7)
    chk("同 seed 组卷结果一致", a.qids == b.qids, f"{a.qids} vs {b.qids}")

    sets = {tuple(assemble(bank, bp, seed=s).qids) for s in range(1, 7)}
    chk("不同 seed 能出不同的卷", len(sets) >= 2, f"{len(sets)} 种")

    # 题量少于知识点数：覆盖优先，不许静默少题
    bp_few = Blueprint.for_band("3-4", bank.kp_codes("3-4"), items=2)
    p = assemble(bank, bp_few, seed=1)
    chk("题量小于知识点数时仍全覆盖并告警",
        p.coverage_ok and len(p.items) >= len(bank.kp_codes("3-4"))
        and any("少于知识点数" in w for w in p.warnings),
        f"{len(p.items)} 题 / {len(bank.kp_codes('3-4'))} 知识点")

    # 时长预算被压到极低：不删题、不破覆盖
    bp_tight = Blueprint.for_band("5-6", bank.kp_codes("5-6"), budget=120)
    p = assemble(bank, bp_tight, seed=3)
    chk("时长预算过紧时不破坏覆盖", p.coverage_ok,
        f"est={p.est_sec}s warnings={len(p.warnings)}")

    # 曝光控制：已见题让位
    bp = Blueprint.for_band("5-6", bank.kp_codes("5-6"))
    base = assemble(bank, bp, seed=9)
    seen = {q: 1 for q in base.qids}
    p2 = assemble(bank, bp, seed=9, seen=seen)
    chk("已见题优先让位给新题", len(set(p2.qids) & set(seen)) < len(seen),
        f"复用 {len(set(p2.qids) & set(seen))}/{len(seen)}")

    # 锚题必须真的进卷且跨知识点分散
    p = assemble(bank, bp, seed=11)
    anch = [i for i in p.items if i["anchor"]]
    chk("锚题数量符合细目表", len(anch) == bp.anchor_count, len(anch))
    chk("锚题覆盖不同知识点", len({i["kp"] for i in anch}) == len(anch))

    # 挑战题比例
    chk("挑战题比例合理", 0 < p.n_challenge <= max(2, len(p.items) // 2),
        f"{p.n_challenge}/{len(p.items)}")

    # 答案键分布：某一选项占四成以上，卷子就废了（全选它就能及格）
    from collections import Counter
    for band in ("3-4", "5-6", "7-9"):
        qs = [q for q in bank.approved()
              if q["band"] == band and q["type"] in ("single", "multi")]
        c = Counter("".join(q["answer"]) for q in qs)
        top, cnt = c.most_common(1)[0]
        chk(f"{band} 答案键不偏向单一选项", cnt / len(qs) < 0.45,
            f"{top} 占 {cnt}/{len(qs)}")

    # ---- 高阶题补位 --------------------------------------------------
    # 3-4 卷面 6 题、5 个知识点，覆盖阶段先占掉 5 个名额，补量只剩 1 个位；
    # 这个位轮到没有 challenge 层的知识点时，pick() 兜底抽 base，
    # 于是库里明明有 5 道 bloom=3，卷子里一道也进不去。黄瓜 3-4 曾有
    # 24/40 个 seed 高阶为 0，每份卷都报「只测记忆」。
    # 判据不是「警告没了」，而是「卷里真的有高阶题，且别的都没坏」。
    def _bl(q):
        return int(q.get("bloom") or 2)

    cur = bank.approved("T-CUC-01")
    ks34 = sorted({q["kp"] for q in cur if q["band"] == "3-4"})
    bp34 = Blueprint.for_band("3-4", ks34, topic_id="T-CUC-01")
    bp34_off = Blueprint.for_band("3-4", ks34, topic_id="T-CUC-01")
    bp34_off.min_higher_order = 0          # 关掉补位，还原成修之前的样子
    zero, broke, anchor_moved, over = [], [], [], []
    for s in range(1, 21):
        p = assemble(bank, bp34, seed=s)
        p0 = assemble(bank, bp34_off, seed=s)
        if not any(i["bloom"] >= 3 for i in p.items):
            zero.append(s)
        if not p.coverage_ok or len(p.items) != bp34.total_items:
            broke.append((s, p.gaps, len(p.items)))
        if p.est_sec > bp34.time_budget_sec:
            over.append((s, p.est_sec))
        if ({i["qid"] for i in p.items if i["anchor"]}
                != {i["qid"] for i in p0.items if i["anchor"]}):
            anchor_moved.append(s)
    chk("3-4 每份卷都有 bloom>=3（补位生效）", not zero, f"{len(zero)}/20 份没有：{zero[:5]}")
    chk("补位不破覆盖、不减题", not broke, broke[:2])
    chk("补位不动锚题（动了班级间就不可比）", not anchor_moved, anchor_moved[:3])
    chk("补位不超时长预算", not over, over[:2])

    # 换掉的必须是同知识点的低阶题，换进来的必须是高阶题——
    # 只数「够不够 1 道」不够，可能只是抽到了另一道同阶题。
    # 3-4 并入 7-9 后只剩 4 个知识点、补量有 2 个名额，有些 seed 本来就抽得到
    # 高阶题、补位不触发，所以扫全部 seed 找触发的那些，而不是钉死 seed=1。
    idx = {q["id"]: q for q in cur}
    trig, wrong, kp_bad = [], [], []
    for s in range(1, 21):
        p = assemble(bank, bp34, seed=s)
        p0 = assemble(bank, bp34_off, seed=s)
        gone, came = set(p0.qids) - set(p.qids), set(p.qids) - set(p0.qids)
        if not gone and not came:
            continue
        trig.append(s)
        if not (all(_bl(idx[i]) < 3 for i in gone)
                and all(_bl(idx[i]) >= 3 for i in came)):
            wrong.append((s, {i: _bl(idx[i]) for i in gone | came}))
        if {idx[i]["kp"] for i in gone} != {idx[i]["kp"] for i in came}:
            kp_bad.append(s)
    chk("补位换掉低阶、换进高阶", bool(trig) and not wrong,
        f"20 个 seed 里触发 {len(trig)} 个；换错 {wrong[:2]}")
    chk("补位只换同一个知识点（否则覆盖出窟窿）", not kp_bad, kp_bad[:3])

    # 故意弄坏：要求 99 道高阶题时，必须明确报「为什么」，不能挂死也不能装作没事
    bp99 = Blueprint.for_band("3-4", ks34, topic_id="T-CUC-01")
    bp99.min_higher_order = 99
    p99 = assemble(bank, bp99, seed=2)
    chk("高阶要求做不到时说清原因、不挂死、不破覆盖",
        p99.coverage_ok and any("bloom>=3" in w for w in p99.warnings),
        p99.warnings[:1])

    # ---- 答案键补位 --------------------------------------------------
    # 一份 8 题的卷子 4 题答 B，学生不看题全选 B 就能拿一半分。
    # 题库分布已经调平（tools/balance_keys.py），但单卷仍会偏：每题只能从
    # 同一个知识点的几道里挑。所以组卷也要补位，不是只报警告。
    from collections import Counter

    def keys_of(p):
        c, n = Counter(), 0
        for i in p.items:
            q = bank.get(i["qid"])
            if q["type"] in ("single", "multi"):
                n += 1
                for k in q["answer"]:
                    c[k] += 1
        return c, n

    def clustered(p):
        """与 paper.key_bad 同一判据：至少 3 道，且占比 >=40%。"""
        c, n = keys_of(p)
        if n < 5:
            return None
        top, cnt = c.most_common(1)[0]
        return (top, cnt, n) if cnt >= 3 and cnt / n >= 0.4 else None

    bad = []
    for band in ("3-4", "5-6", "7-9"):
        ks = sorted({q["kp"] for q in bank.approved("T-CUC-01") if q["band"] == band})
        bp = Blueprint.for_band(band, ks, topic_id="T-CUC-01")
        for s in range(1, 21):
            p = assemble(bank, bp, seed=s)
            if clustered(p):
                bad.append((band, s, clustered(p)))
            if len(set(p.qids)) != len(p.qids):
                bad.append((band, s, "同一道题出现两次"))
    chk("黄瓜三学段 20 个 seed 都不再答案扎堆", not bad, bad[:4])

    # 小卷里 2 道同答案（6 题里 33%）是鸽笼必然，不该报——否则 3-4 会永久红。
    # 并入 7-9 后 3-4 卷面是 6 题（原 5 题），判据仍是「至少 3 道且 >=40%」。
    bp34c = Blueprint.for_band("3-4", ks34, topic_id="T-CUC-01")
    hole = [s for s in range(1, 41)
            if (lambda p: (lambda c, n: 5 <= n <= 6 and max(c.values()) == 2
                           and clustered(p) is None)(*keys_of(p)))(
                assemble(bank, bp34c, seed=s))]
    chk("小卷里 2 道同答案被判据放过（鸽笼留口子）", bool(hole), f"{len(hole)}/40")

    # 补位不许把锚题换掉，也不许把题量换多换少
    for band in ("3-4", "5-6", "7-9"):
        ks = bank.kp_codes(band)
        bp = Blueprint.for_band(band, ks)
        for s in (3, 7, 11):
            p = assemble(bank, bp, seed=s)
            anch = [i for i in p.items if i["anchor"]]
            # 锚题只能少不能多（题库里这个学段的锚题本来就不够 3 道），
            # 而且卷里每一道锚题都必须真的是题库里标了 anchor 的题——
            # 补位要是不小心把普通题当锚题塞进来，这条就会红。
            chk(f"{band} 答案键补位后锚题没被换掉（seed {s}）",
                len(anch) <= bp.anchor_count
                and all(bank.get(i["qid"]).get("anchor") for i in anch),
                (len(anch), bp.anchor_count))
            chk(f"{band} 答案键补位后题量不变（seed {s}）",
                len(p.items) == bp.total_items, len(p.items))


def t_store(bank: Bank, tmp: str):
    st = Store(os.path.join(tmp, "s1"), bank)
    bp = Blueprint.for_band("5-6", bank.kp_codes("5-6"))
    p = assemble(bank, bp, seed=4)
    iss = st.issue(p, "C1", "G1", sess_id="S1")
    qid = p.items[0]["qid"]
    q = bank.get(qid)

    a1 = st.submit(iss["issue_id"], qid, list(q["answer"]), duration_ms=30000)
    a2 = st.submit(iss["issue_id"], qid, list(q["answer"]), duration_ms=30000)
    chk("重复提交幂等（离线补传前提）",
        a2.get("_dedup") and len(st.attempts()) == 1, f"{len(st.attempts())} 条")
    chk("服务端判卷，不信任客户端", a1["is_correct"] is True)

    # 不在卷内的题不许提交
    other = [x for x in bank.approved() if x["id"] not in p.qids][0]
    try:
        st.submit(iss["issue_id"], other["id"], list(other["answer"]))
        chk("卷外题被拒绝", False, "竟然写进去了")
    except KeyError:
        chk("卷外题被拒绝", True)

    # 主观题未批改不计入正确率
    st2 = Store(os.path.join(tmp, "s2"), bank)
    shorts = [x for x in bank.approved() if x["type"] == "short"]
    bp2 = Blueprint.for_band("5-6", [shorts[0]["kp"]] + bank.kp_codes("5-6"))
    p2 = assemble(bank, bp2, seed=6)
    iss2 = st2.issue(p2, "C1", "G1")
    if shorts[0]["id"] in p2.qids:
        r = st2.submit(iss2["issue_id"], shorts[0]["id"], {"text": "没传粉"})
        chk("主观题未批改标记为 graded=false", r["graded"] is False, r)
        rows = rp.mastery(st2)
        row = [x for x in rows if x["kp"] == shorts[0]["kp"]][0]
        chk("未批改不计入正确率分母", row["graded"] == 0, row)
        st2.grade(iss2["issue_id"], shorts[0]["id"], True)
        rows = rp.mastery(st2)
        row = [x for x in rows if x["kp"] == shorts[0]["kp"]][0]
        chk("批改后进入统计", row["correct"] == 1 and row["graded"] == 1, row)


def t_mastery(bank: Bank, tmp: str):
    # 全对且全做 -> mastery 1.0
    st = Store(os.path.join(tmp, "m1"), bank)
    bp = Blueprint.for_band("5-6", bank.kp_codes("5-6"))
    p = assemble(bank, bp, seed=8)
    iss = st.issue(p, "C1", "G1")
    for it in p.items:
        q = bank.get(it["qid"])
        if q["type"] == "short":
            st.submit(iss["issue_id"], it["qid"], {"text": "没传粉"}, manual_correct=True)
        else:
            st.submit(iss["issue_id"], it["qid"], list(q["answer"]), duration_ms=30000)
    rows = rp.mastery(st)
    chk("全对全做掌握度为 1.0", all(r["mastery"] == 1.0 for r in rows if r["mastery"] is not None),
        [r["mastery"] for r in rows][:3])

    # 答对但不做完 -> 低于 1，作答率项起作用
    st2 = Store(os.path.join(tmp, "m2"), bank)
    p2 = assemble(bank, bp, seed=8)
    iss2 = st2.issue(p2, "C1", "G1")
    # 找一个被出了 2 题的知识点，只答其中 1 题，制造"做了但不完整"
    from collections import Counter
    dual = [k for k, v in Counter(i["kp"] for i in p2.items).items() if v >= 2]
    skip = None
    if dual:
        skip = [i for i in p2.items if i["kp"] == dual[0]][-1]["qid"]
    for it in p2.items:
        if it["qid"] == skip:
            continue
        q = bank.get(it["qid"])
        if q["type"] == "short":
            st2.submit(iss2["issue_id"], it["qid"], {"text": "x"}, manual_correct=True)
        else:
            st2.submit(iss2["issue_id"], it["qid"], list(q["answer"]))
    rows2 = rp.mastery(st2)
    ok = [r for r in rows2 if r["answered"] == r["assigned"]]
    partial = [r for r in rows2 if 0 < r["answered"] < r["assigned"]]
    chk("存在「做了但不完整」的知识点用于验证", bool(partial), dual)
    chk("未做完的知识点掌握度被拉低",
        bool(partial) and all(r["mastery"] < 1.0 for r in partial),
        [(r["kp"], r["mastery"]) for r in partial][:2])
    chk("做完的知识点仍是 1.0", all(r["mastery"] == 1.0 for r in ok),
        [(r["kp"], r["mastery"]) for r in ok][:2])

    # 样本不足不参与薄弱排名
    chk("样本不足不给档位", rp.level_of(1.0, 1) == rp.LEVEL_NA)
    chk("充足样本按正确率给档位",
        rp.level_of(0.9, 3) == rp.LEVEL_OK and rp.level_of(0.6, 3) == rp.LEVEL_MID
        and rp.level_of(0.3, 3) == rp.LEVEL_LOW)


def t_qa(bank: Bank, tmp: str):
    st = Store(os.path.join(tmp, "q1"), bank)
    # 同一知识点：3 次提问，2 次解锁到 L2/L3
    for i, lv in enumerate((3, 2, 1)):
        st.log_qa({"qa_id": f"q{i}", "class_id": "C1", "grp_id": "G1",
                   "raw_q": "花掉了怎么不结果", "question_type": "concept",
                   "confidence": 0.8, "risk_level": "allow", "hint_level": 1,
                   "hint_generated": 3, "transferred": False,
                   "kb_hit": ["SCI-5-6-02"], "kp": "SCI-5-6-02",
                   "reply_excerpt": "先看花谢后剩下什么", "created_at": "t"})
        if lv > 1:
            st.reveal(f"q{i}", lv)

    rows = st.qa_rows()
    lv = {r["qa_id"]: r["hint_level"] for r in rows}
    chk("hint_level 记录学生实际看到的层级", lv["q0"] == 3 and lv["q2"] == 1, lv)

    stat = rp.qa_by_kp(st)["SCI-5-6-02"]
    chk("能算出『要看第二级提示的比例』",
        abs(stat["l2plus_rate"] - 2 / 3) < 1e-3, stat)

    # 概念没讲透：L2+ 比例高 + 正确率低 -> 应触发
    st2 = Store(os.path.join(tmp, "q2"), bank)
    bp = Blueprint.for_band("5-6", bank.kp_codes("5-6"))
    p = assemble(bank, bp, seed=8)
    iss = st2.issue(p, "C1", "G1")
    target = [i for i in p.items if i["kp"] == "SCI-5-6-02"]
    for it in target:
        q = bank.get(it["qid"])
        wrong = [o["key"] for o in q["options"] if o["key"] not in q["answer"]][:1]
        st2.submit(iss["issue_id"], it["qid"], wrong[0], duration_ms=40000)
    for i in range(3):
        st2.log_qa({"qa_id": f"x{i}", "class_id": "C1", "grp_id": "G1",
                    "raw_q": "子房在哪", "question_type": "concept", "confidence": 0.8,
                    "risk_level": "allow", "hint_level": 1, "hint_generated": 3,
                    "transferred": False, "kb_hit": ["SCI-5-6-02"],
                    "kp": "SCI-5-6-02", "reply_excerpt": "", "created_at": "t"})
        st2.reveal(f"x{i}", 3)
    sig = rp.signals(st2, bank, "C1")
    chk("『概念没讲透』信号能触发",
        any(s["kind"] == "概念没讲透" and s["kp"] == "SCI-5-6-02" for s in sig), sig)

    # 题目体检：全错 + 用时极短 -> 疑似题目问题
    st3 = Store(os.path.join(tmp, "q3"), bank)
    p3 = assemble(bank, bp, seed=8)
    iss3 = st3.issue(p3, "C1", "G1")
    it = p3.items[0]
    q = bank.get(it["qid"])
    wrong = [o["key"] for o in q["options"] if o["key"] not in q["answer"]][0]
    for i in range(4):
        uid = f"U{i}"
        # 直接改 issue 的 grp 不行，用不同 issue 模拟多个小组
        issx = st3.issue(p3, "C1", uid)
        st3.submit(issx["issue_id"], it["qid"], wrong, duration_ms=800)
    h = rp.item_health(st3, bank)
    chk("全错且用时过短 -> 标记疑似题目问题",
        any(x["question_id"] == it["qid"] and "疑似" in x["flag"] for x in h), h[:2])


def t_review(tmp: str):
    """C17：审核入口。重点是"没有审核人就不许 approved"，以及改过能被发现。"""
    from . import review as rv

    bank_p = os.path.join(tmp, "rv_bank.json")
    log_p = os.path.join(tmp, "rv_log.jsonl")
    shutil.copy(Bank().path, bank_p)

    # 1) 无审核人不能通过 —— 库里的 CHECK 约束在 JSON 侧要有对应的门
    try:
        rv.run("approve", ["Q34-01"], "", path=bank_p, logfile=log_p)
        chk("approve 缺审核人被拒", False, "没有报错")
    except ValueError as e:
        chk("approve 缺审核人被拒", "审核人" in str(e), e)

    # 2) 驳回不写理由 —— 下周没人知道为什么
    try:
        rv.run("reject", ["Q34-01"], "王老师", path=bank_p, logfile=log_p)
        chk("reject 缺理由被拒", False, "没有报错")
    except ValueError as e:
        chk("reject 缺理由被拒", "理由" in str(e), e)

    # 3) 正常通过：状态、凭据、留痕三样都要落
    rv.run("approve", ["Q34-01"], "王老师", "复核无误", path=bank_p, logfile=log_p)
    q = [x for x in rv.load(bank_p)["questions"] if x["id"] == "Q34-01"][0]
    logs = rv.read_log(log_p)
    chk("approve 写入审核人与时间",
        q["status"] == "approved" and q["reviewed_by"] == "王老师" and q["reviewed_at"], q)
    chk("approve 留下一条留痕",
        len(logs) == 1 and logs[0]["qid"] == "Q34-01" and logs[0]["to"] == "approved", logs)

    # 4) 审核后偷偷改题干 —— 指纹必须对不上
    raw = rv.load(bank_p)
    for x in raw["questions"]:
        if x["id"] == "Q34-01":
            x["stem"] = x["stem"] + "（改过）"
    rv.save(raw, bank_p)
    d = rv.drift(bank_p, log_p)
    chk("审核后被改动能被指纹查出", any(x["qid"] == "Q34-01" for x in d), d)

    # 5) 补签：已实名的不许重复签，迁移标记的可以换实名
    try:
        rv.run("sign", ["Q34-01"], "李老师", path=bank_p, logfile=log_p)
        chk("已实名题不重复补签", False, "没有报错")
    except ValueError as e:
        chk("已实名题不重复补签", "签过" in str(e), e)

    # 6) 存量迁移：已有实名的不动，只给无凭据的打标记
    rv.run("approve", ["Q34-02"], "王老师", "", path=bank_p, logfile=log_p)
    raw = rv.load(bank_p)
    for x in raw["questions"]:
        if x["id"] == "Q34-03":          # 造一道"approved 但无凭据"，模拟迁移前的存量
            x.pop("reviewed_by", None)
            x.pop("reviewed_at", None)
            x.pop("review_note", None)
    rv.save(raw, bank_p)

    n_before = len(rv.missing_credential(rv.load(bank_p)))
    u_before = len(rv.unsigned(rv.load(bank_p)))
    res = rv.adopt(bank_p, log_p)
    after = rv.load(bank_p)
    n_after = len(rv.missing_credential(after))
    u_after = len(rv.unsigned(after))
    chk("存量迁移补上入库凭据", n_before == 1 and n_after == 0,
        f"缺凭据 {n_before} -> {n_after}")
    chk("迁移不等于审核：补完凭据仍算未实名", u_after == u_before,
        f"未实名 {u_before} -> {u_after}")
    chk("存量迁移不覆盖实名审核人",
        [x for x in after["questions"] if x["id"] == "Q34-02"][0]["reviewed_by"] == "王老师",
        "实名审核人被 bootstrap 覆盖")


def t_uncovered(tmp: str):
    """C11：答不了的要能落成清单，且安全拦截不能被当成知识库缺口。"""
    from . import uncovered as uc

    st = Store(os.path.join(tmp, "un"), Bank())
    base = {"class_id": "C1", "topic_id": "T-TOM-01", "question_type": "concept",
            "confidence": 0.5, "hint_level": 0, "hint_generated": 0,
            "reply_excerpt": "", "created_at": "2026-12-03T10:00:00+0800"}
    rows = [
        # 同一问法、标点不同 -> 应聚成一条 n=2
        dict(base, qa_id="u1", grp_id="G1", band="5-6", raw_q="叶子发黄怎么办？",
             risk_level="allow", transferred=True, kb_hit=[], kp="未匹配"),
        dict(base, qa_id="u2", grp_id="G2", band="5-6", raw_q="叶子发黄怎么办",
             risk_level="allow", transferred=True, kb_hit=[], kp="未匹配"),
        # 挂了知识点但转人工 -> 也算答不了
        dict(base, qa_id="u3", grp_id="G1", band="5-6", raw_q="为什么花谢了不结果",
             risk_level="allow", transferred=True, kb_hit=["SCI-5-6-02"],
             kp="SCI-5-6-02"),
        # 正常答上的不进清单
        dict(base, qa_id="u4", grp_id="G1", band="5-6", raw_q="子房在哪里",
             risk_level="allow", transferred=False, kb_hit=["SCI-5-6-02"],
             kp="SCI-5-6-02"),
        # 安全拦截不进清单：那是该拦的
        dict(base, qa_id="u5", grp_id="G2", band="5-6", raw_q="农药兑多少水",
             risk_level="block", transferred=True, kb_hit=[], kp="未匹配"),
    ]
    for r in rows:
        st.log_qa(r)

    got = uc.collect(st)
    qs = [r["raw_q"] for r in got]
    chk("未覆盖清单收录未挂知识点的提问", any("叶子发黄" in x for x in qs), qs)
    chk("未覆盖清单收录转人工的提问", any("花谢了" in x for x in qs), qs)
    chk("正常答上的不进清单", not any("子房" in x for x in qs), qs)
    chk("安全拦截不算知识库缺口", not any("农药" in x for x in qs), qs)
    chk("同一问法按标点归一后合并",
        any(r["n"] == 2 and "叶子发黄" in r["raw_q"] for r in got), got)

    res = uc.build(st, out_dir=os.path.join(tmp, "unout"), src="selftest")
    chk("清单 Markdown 与 CSV 都落盘",
        os.path.exists(res["md"]) and os.path.exists(res["csv"]), res)
    with open(res["csv"], encoding="utf-8-sig") as f:
        head = f.readline().strip().split(",")
    chk("CSV 表头含规格四项（学段/课题/原问题/时间）",
        all(k in head for k in ("学段", "课题", "学生原话", "首次时间")), head)

    empty = uc.render_md([])
    chk("无未覆盖时清单不报错", "没有未覆盖" in empty, empty[:60])


def t_offline(tmp: str):
    """C19：断网后作答零丢失。零丢失的判据是"只有一份"，不是"都传上去了"。"""
    from . import offline

    st = Store(os.path.join(tmp, "off"), Bank())
    bp = Blueprint.for_band("5-6", Bank().kp_codes("5-6"))
    p = assemble(Bank(), bp, seed=4)
    iss = st.issue(p, "C1", "G1", sess_id="S1")
    qids = [i["qid"] for i in p.items[:3]]

    # 1) 预取包必须能离线看到题目，且绝不能带答案
    packed = offline.prefetch(st, "5-6", os.path.join(tmp, "pre.json"))
    raw = open(packed["path"], encoding="utf-8").read()
    pack = json.loads(raw)
    chk("预取包里有题干与选项", pack["n_question"] >= 3
        and pack["papers"][0]["items"][0]["options"], pack["n_question"])
    chk("预取包不下发答案", '"answer"' not in raw and "distractor_diag" not in raw, "")

    # 2) 断网：作答只能落本地，服务端一条都不该有
    ob = offline.Outbox(os.path.join(tmp, "off", "outbox.jsonl"))

    def down():
        raise ConnectionError("网络不可达")

    for i, qid in enumerate(qids):
        ob.enqueue(iss["issue_id"], qid, ["A"], duration_ms=1000 + i)
    res = ob.flush(st, network=down)
    n_att = len(st.attempts("C1"))
    chk("断网时不丢数据：全部留在队列", res["pending"] == 3 and n_att == 0,
        f"pending={res['pending']} attempts={n_att}")

    # 3) 进程重启：换一个实例读同一个文件，队列还在
    ob2 = offline.Outbox(os.path.join(tmp, "off", "outbox.jsonl"))
    chk("队列落盘，重启后不丢", ob2.status()["pending"] == 3, ob2.status())

    # 4) 重复点提交只留一条
    again = ob2.enqueue(iss["issue_id"], qids[0], ["A"])
    chk("重复提交入队去重", again.get("_dedup") and ob2.status()["total"] == 3,
        ob2.status())

    # 5) 恢复网络：补传成功，且服务端恰好 3 条
    res2 = ob2.flush(st)
    chk("恢复后补传完整", res2["pending"] == 0 and len(st.attempts("C1")) == 3,
        f"{res2} attempts={len(st.attempts('C1'))}")

    # 6) 再传一次不能翻倍 —— 幂等是零丢失的另一半
    ob2.flush(st)
    chk("重复补传不产生重复作答", len(st.attempts("C1")) == 3,
        len(st.attempts("C1")))

    # 7) 部分成功：传了一半又断，成功的不能再传，失败的下轮接着传
    ob3 = offline.Outbox(os.path.join(tmp, "off", "outbox2.jsonl"))
    p2 = assemble(Bank(), bp, seed=9)
    iss2 = st.issue(p2, "C2", "G1")
    q2 = [i["qid"] for i in p2.items[:3]]
    for qid in q2:
        ob3.enqueue(iss2["issue_id"], qid, ["A"])

    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] > 1:
            raise TimeoutError("又断了")

    r3 = ob3.flush(st, network=flaky)
    chk("部分成功时，成功的标已传、失败的下轮再传",
        r3["sent"] == 1 and r3["pending"] == 2, r3)
    r4 = ob3.flush(st)
    chk("二次补传补齐剩余", r4["pending"] == 0 and len(st.attempts("C2")) == 3,
        f"{r4} attempts={len(st.attempts('C2'))}")


def t_pii():
    s, n = qalog.scrub("我叫李小明，我们班的番茄花掉了")
    chk("姓名被脱敏", "李小明" not in s and n >= 1, s)
    s2, _ = qalog.scrub("我的电话是 13812345678")
    chk("手机号被脱敏", "13812345678" not in s2, s2)
    s3, _ = qalog.scrub("张老师说花掉了是没结果")
    chk("教师姓名被脱敏", "张" not in s3, s3)
    s4, n4 = qalog.scrub("为什么花掉了")
    chk("正常问题不被误伤", s4 == "为什么花掉了" and n4 == 0, s4)


def main() -> int:
    RESULTS.clear()
    bank = Bank()
    tmp = tempfile.mkdtemp(prefix="assess_")
    try:
        t_bank(bank)
        t_paper(bank)
        t_store(bank, tmp)
        t_mastery(bank, tmp)
        t_qa(bank, tmp)
        t_review(tmp)
        t_uncovered(tmp)
        t_offline(tmp)
        t_pii()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    bad_rows = [r for r in RESULTS if not r[1]]
    for name, ok, detail in RESULTS:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"      {detail}")
    print(f"\n共 {len(RESULTS)} 项，通过 {len(RESULTS) - len(bad_rows)}，"
          f"失败 {len(bad_rows)}")
    return 1 if bad_rows else 0


if __name__ == "__main__":
    raise SystemExit(main())
