# -*- coding: utf-8 -*-
"""组卷：细目表驱动的约束满足，不是随机抽题。

三条硬规则，顺序不能换：

1) 覆盖优先。每个知识点至少 1 题。抽不满就报 gap，绝不静默少题——
   少了题的那个知识点，看板上会显示"未掌握"，教师会去补课，补的是不存在的窟窿。
2) 锚题固定。每份卷子里有 2—3 道跨班相同的锚题，班级之间才有可比性。
   全是动态题的话，"1 班 72 分、2 班 68 分"这种比较毫无意义。
3) 时长封顶。课后自测超过 10 分钟，弃答率会陡增，而弃答会被算进掌握度的
   作答率项。宁可少一题，不要把卷子做长。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional

from .bank import Bank

TIER_BASE, TIER_CHALLENGE = "base", "challenge"

# 各题型默认用时(秒)。只用于没有 est_sec 时兜底
DEFAULT_SEC = {"single": 45, "multi": 60, "judge": 25, "sort": 60, "short": 120, "image": 90}

# 学段默认卷面。题量随学段上升，但都压在 10 分钟内
BAND_PRESET = {
    "3-4": {"items": 6, "anchors": 2, "budget": 360},
    "5-6": {"items": 8, "anchors": 3, "budget": 480},
    "7-9": {"items": 10, "anchors": 3, "budget": 600},
}


@dataclass
class Blueprint:
    """双向细目表。kp_codes 来自目标卡 objectives 上的 kp_code，不是手填。"""
    band: str
    kp_codes: list
    topic: str = "T-TOM-01"
    total_items: int = 8
    anchor_count: int = 3
    base_ratio: float = 0.7
    max_per_kp: int = 2
    time_budget_sec: int = 480
    min_higher_order: int = 1          # bloom>=3 的题至少几道
    weights: dict = field(default_factory=dict)
    topic_id: Optional[str] = None     # v0.5：None 时不过滤，v0.1 调用零改动

    @classmethod
    def for_band(cls, band: str, kp_codes: list, **kw) -> "Blueprint":
        p = dict(BAND_PRESET.get(band, BAND_PRESET["5-6"]))
        p.update({k: v for k, v in kw.items() if v is not None})
        return cls(band=band, kp_codes=list(kp_codes),
                   total_items=p["items"], anchor_count=p["anchors"],
                   time_budget_sec=p["budget"],
                   topic_id=kw.get("topic_id"))

    def weight(self, kp: str) -> int:
        return int(self.weights.get(kp, 1))


@dataclass
class Paper:
    band: str
    topic: str
    items: list                 # [{"seq","qid","kp","tier","anchor","est_sec","bloom"}]
    blueprint: Blueprint
    seed: int
    est_sec: int = 0
    gaps: list = field(default_factory=list)       # [{"kp","reason"}]
    warnings: list = field(default_factory=list)
    reused: list = field(default_factory=list)     # 因覆盖需要而复用的已见题

    @property
    def qids(self) -> list:
        return [i["qid"] for i in self.items]

    @property
    def covered(self) -> list:
        return sorted({i["kp"] for i in self.items})

    @property
    def coverage_ok(self) -> bool:
        return not self.gaps

    @property
    def n_challenge(self) -> int:
        return sum(1 for i in self.items if i["tier"] == TIER_CHALLENGE)

    def bloom_dist(self) -> dict:
        d = {}
        for i in self.items:
            d[i["bloom"]] = d.get(i["bloom"], 0) + 1
        return dict(sorted(d.items()))

    def to_dict(self) -> dict:
        return {"band": self.band, "topic": self.topic, "seed": self.seed,
                "est_sec": self.est_sec, "items": self.items,
                "gaps": self.gaps, "warnings": self.warnings,
                "reused": self.reused,
                "coverage": {"required": self.blueprint.kp_codes,
                             "covered": self.covered}}


# ----------------------------------------------------------------------
def _sec(q: dict) -> int:
    return int(q.get("est_sec") or DEFAULT_SEC.get(q["type"], 60))


def _tier(q: dict) -> str:
    return q.get("tier") or TIER_BASE


def _bloom(q: dict) -> int:
    return int(q.get("bloom") or 2)


def _candidates(bank: Bank, bp: Blueprint, seen: dict, kp: Optional[str] = None) -> list:
    # v0.5：按课题隔离候选池，避免把番茄题组进别的课题卷子。
    # bp.topic_id 为 None 时 bank.pool 不过滤，v0.1 行为逐字不变。
    pool = bank.pool(bp.band, bp.kp_codes if kp is None else [kp],
                     topic_id=bp.topic_id)
    # 排序键: 先未见过，再难度贴近目标，最后随机数(由调用方注入)负责破平
    return pool


def assemble(bank: Bank, bp: Blueprint, seed: int = 0,
             seen: Optional[dict] = None) -> Paper:
    """seen: {qid: 最近一次出现的时间戳/序号}。组内近期做过的题降权。

    覆盖 > 新鲜度：某个知识点只剩已见题时，仍然用它，但记入 reused，
    让教研组知道"这次复用了旧题"，而不是悄悄换成一个覆盖不到的窟窿。
    """
    seen = seen or {}
    rng = random.Random(seed)
    warnings, gaps, reused = [], [], []
    chosen = []            # list[dict] 原始题目
    per_kp = {kp: 0 for kp in bp.kp_codes}

    def freshness(q):
        return 0 if q["id"] not in seen else 1

    def pick(kp: str, tier: Optional[str], target_bloom: int,
             exclude: set) -> Optional[dict]:
        cands = [q for q in _candidates(bank, bp, seen, kp) if q["id"] not in exclude]
        if tier:
            t = [q for q in cands if _tier(q) == tier]
            cands = t or cands          # 该层没有就用另一层，别让覆盖失败
        if not cands:
            return None
        cands.sort(key=lambda q: (freshness(q),
                                  abs(_bloom(q) - target_bloom),
                                  abs(_sec(q) - 50),
                                  rng.random()))
        return cands[0]

    used = set()

    def add(q: dict, is_anchor: bool):
        chosen.append({"q": q, "anchor": is_anchor})
        used.add(q["id"])
        per_kp[q["kp"]] = per_kp.get(q["kp"], 0) + 1
        if q["id"] in seen:
            reused.append(q["id"])

    # ---- 1. 锚题：跨班同题，保证班级间可比 -------------------------------
    anchors = [q for q in _candidates(bank, bp, seen) if q.get("anchor")]
    rng.shuffle(anchors)
    anchors.sort(key=freshness)
    for q in anchors:
        if len([c for c in chosen if c["anchor"]]) >= bp.anchor_count:
            break
        if q["kp"] in {c["q"]["kp"] for c in chosen if c["anchor"]}:
            continue
        if per_kp.get(q["kp"], 0) >= bp.max_per_kp:
            continue
        add(q, True)

    # ---- 2. 覆盖：每个知识点补到至少 1 题 -------------------------------
    order = sorted(bp.kp_codes, key=lambda k: (-bp.weight(k), k))
    for kp in order:
        if per_kp.get(kp, 0) > 0:
            continue
        q = pick(kp, TIER_BASE, 2, used)
        if q is None:
            gaps.append({"kp": kp, "reason": "该知识点在本题库内无可用题"})
            continue
        add(q, False)

    if len(bp.kp_codes) > bp.total_items:
        warnings.append(
            f"题量 {bp.total_items} 少于知识点数 {len(bp.kp_codes)}，必然有知识点测不到；"
            f"建议题量 >= 知识点数")

    # ---- 3. 补量：按权重轮转，控制 base/challenge 比例与每知识点上限 -----
    want_challenge = max(0, round(bp.total_items * (1 - bp.base_ratio)))
    guard = 0
    while len(chosen) < bp.total_items and guard < bp.total_items * 8:
        guard += 1
        open_kps = [k for k in order if per_kp.get(k, 0) < bp.max_per_kp]
        if not open_kps:
            break
        # 每次选当前题数最少(且权重高)的知识点，避免同一知识点连出
        open_kps.sort(key=lambda k: (per_kp.get(k, 0), -bp.weight(k), rng.random()))
        kp = open_kps[0]
        have_ch = sum(1 for c in chosen if _tier(c["q"]) == TIER_CHALLENGE)
        need_ch = have_ch < want_challenge
        q = pick(kp, TIER_CHALLENGE if need_ch else TIER_BASE, 4 if need_ch else 2, used)
        if q is None:
            per_kp[kp] = bp.max_per_kp      # 该知识点无题可补，封顶后继续轮转
            continue
        add(q, False)

    if len(chosen) < bp.total_items:
        warnings.append(f"题库不足，实际出卷 {len(chosen)} 题（目标 {bp.total_items}）")

    # ---- 4. 时长：超预算时换成同知识点的短题，不删题 ---------------------
    def total_sec() -> int:
        return sum(_sec(c["q"]) for c in chosen)

    if total_sec() > bp.time_budget_sec:
        for c in sorted(chosen, key=lambda c: -_sec(c["q"])):
            if total_sec() <= bp.time_budget_sec:
                break
            if c["anchor"]:
                continue                     # 锚题不动，动了班级间就不可比
            kp = c["q"]["kp"]
            alts = [q for q in _candidates(bank, bp, seen, kp)
                    if q["id"] not in used and _sec(q) < _sec(c["q"])]
            alts.sort(key=lambda q: (freshness(q), _sec(q)))
            if alts:
                used.discard(c["q"]["id"])
                used.add(alts[0]["id"])
                c["q"] = alts[0]
        if total_sec() > bp.time_budget_sec:
            warnings.append(
                f"预计用时 {total_sec()}s 超出预算 {bp.time_budget_sec}s，"
                f"已无可替换的短题。建议精简题干或拆成两次自测")

    # ---- 4.5 高阶题补位 --------------------------------------------------
    # 「覆盖优先」会先把名额占掉：3-4 是 6 题 / 5 个知识点，覆盖就吃掉 5 个，
    # 补量只剩 1 个位；这个位轮到没有 challenge 层的知识点时，pick() 会兜底
    # 抽 base 题，于是库里明明有 5 道 bloom=3，卷子里一道也进不去，
    # 每份卷都报「只测记忆」。这不是题库缺题，是抽样顺序的问题。
    #
    # 做法不是把警告删掉，而是补一道：用同知识点的低阶题换成高阶题。
    # 三条约束——同 kp（覆盖不变）、不动锚题（班级间要比）、时长不超预算。
    def _higher() -> int:
        return sum(1 for c in chosen if _bloom(c["q"]) >= 3)

    if _higher() < bp.min_higher_order:
        # 从最长、最低阶的开始换：既补了高阶，也把卷子压短
        lows = [c for c in chosen if not c["anchor"] and _bloom(c["q"]) < 3]
        lows.sort(key=lambda c: (-_sec(c["q"]), _bloom(c["q"])))
        for c in lows:
            if _higher() >= bp.min_higher_order:
                break
            kp = c["q"]["kp"]
            alts = [q for q in _candidates(bank, bp, seen, kp)
                    if q["id"] not in used and _bloom(q) >= 3]
            if not alts:
                continue
            before = total_sec()
            # 用时尽量贴近原题：换进来一道长题会把刚压好的时长又顶回去
            alts.sort(key=lambda q: (freshness(q), abs(_sec(q) - _sec(c["q"])),
                                     -_bloom(q), rng.random()))
            pick_new = next(
                (a for a in alts
                 if before - _sec(c["q"]) + _sec(a) <= max(bp.time_budget_sec, before)),
                None)
            if pick_new is None:
                continue
            old = c["q"]
            used.discard(old["id"])
            used.add(pick_new["id"])
            if pick_new["id"] in seen:
                reused.append(pick_new["id"])
            if old["id"] in reused:
                reused.remove(old["id"])
            c["q"] = pick_new               # per_kp 不变：换的是同一个知识点

    # ---- 5. 高阶题下限 ---------------------------------------------------
    higher = [c for c in chosen if _bloom(c["q"]) >= 3]
    if len(higher) < bp.min_higher_order:
        # 补位后再不够，才是真的没题可换：说清楚是哪个环节缺，别让人以为是抽样没抽到
        kps_with_high = {q["kp"] for q in _candidates(bank, bp, seen) if _bloom(q) >= 3}
        if not kps_with_high:
            why = "这张卷覆盖的知识点在库里都没有 bloom>=3 的题，要补题"
        elif all(c["anchor"] or _bloom(c["q"]) >= 3 for c in chosen):
            why = "低阶题都是锚题，锚题不能换（换了班级间就不可比）"
        else:
            why = "可换的题都被时长预算挡住了，可放宽预算或换更短的高阶题"
        warnings.append(
            f"bloom>=3 的题只有 {len(higher)} 道（要求 {bp.min_higher_order}）：{why}")

    # ---- 6. 排序：基础在前、难度递增，难度曲线平滑 ----------------------
    chosen.sort(key=lambda c: (0 if _tier(c["q"]) == TIER_BASE else 1,
                               _bloom(c["q"]), -_sec(c["q"])))

    # ---- 7. 答案键分布 ---------------------------------------------------
    # 一份 8 题的卷子里 5 题答 B，学生根本不用看题，全选 B 就能拿 62 分。
    # 这不是难度问题，是卷子失效了。
    from collections import Counter
    keys = Counter()
    n_obj = 0
    for c in chosen:
        q = c["q"]
        if q["type"] in ("single", "multi") and isinstance(q["answer"], list):
            n_obj += 1
            for k in q["answer"]:
                keys[k] += 1
    if n_obj >= 5:
        top, cnt = keys.most_common(1)[0]
        if cnt / n_obj >= 0.4:
            warnings.append(
                f"答案分布偏向 {top}（{cnt}/{n_obj}）—— 学生靠猜就能拿分，"
                f"请调整部分题的选项顺序后重新组卷")

    items = []
    for i, c in enumerate(chosen, 1):
        q = c["q"]
        items.append({"seq": i, "qid": q["id"], "kp": q["kp"], "tier": _tier(q),
                      "anchor": bool(c["anchor"]), "bloom": _bloom(q),
                      "est_sec": _sec(q)})

    missing_higher = [g["kp"] for g in gaps]
    if missing_higher:
        warnings.append("以下知识点本次未覆盖，看板上其掌握度不可解读：" + "、".join(missing_higher))

    return Paper(band=bp.band, topic=bp.topic, items=items, blueprint=bp, seed=seed,
                 est_sec=sum(i["est_sec"] for i in items),
                 gaps=gaps, warnings=warnings, reused=reused)


# ----------------------------------------------------------------------
def render_student(bank: Bank, paper: Paper) -> str:
    """学生版：不带答案，留答题位置。A4 单栏可直接打印。"""
    L = [f"# 田园课程自测 · {paper.topic}", "",
         f"学段：{paper.band}　　题量：{len(paper.items)} 题　　"
         f"预计用时：{paper.est_sec // 60} 分钟", "",
         "班级码：________　小组码：________　日期：____ 月 ____ 日", "",
         "> 不必查资料。不会的先跳过，做完再回来看。", "", "---", ""]
    for i in paper.items:
        q = bank.get(i["qid"])
        L.append(f"**{i['seq']}. {q['stem']}**")
        L.append("")
        if q.get("options"):
            for o in q["options"]:
                L.append(f"- （　）{o['key']}. {o['text']}")
        else:
            L.append("答：____________________________________________")
            L.append("")
            L.append("________________________________________________")
        L.append("")
        if q["type"] == "short":
            L.append("")
    return "\n".join(L)


def render_teacher(bank: Bank, paper: Paper) -> str:
    """教师版：答案 + 错项诊断 + 细目表。诊断列是这张表最有价值的一列。"""
    L = [f"# 自测卷（教师版）· {paper.topic}", "",
         f"学段 {paper.band}｜{len(paper.items)} 题｜预计 {paper.est_sec // 60} 分钟｜"
         f"锚题 {sum(1 for i in paper.items if i['anchor'])} 道｜seed={paper.seed}", ""]

    L += ["## 细目表", "", "| 题号 | 知识点 | 层级 | 认知 | 锚题 | 答案 |",
          "|---|---|---|---|---|---|"]
    for i in paper.items:
        q = bank.get(i["qid"])
        ans = "、".join(q["answer"]) if isinstance(q["answer"], list) else "参考"
        L.append(f"| {i['seq']} | {i['kp']} | {i['tier']} | {i['bloom']} | "
                 f"{'●' if i['anchor'] else ''} | {ans} |")
    L.append("")

    L += ["## 逐题答案与诊断", ""]
    for i in paper.items:
        q = bank.get(i["qid"])
        ans = "、".join(q["answer"]) if isinstance(q["answer"], list) else q["answer"].get("text", "")
        L.append(f"**{i['seq']}. [{i['kp']}] {q['stem']}**")
        L.append(f"- 答案：{ans}")
        diag = q.get("distractor_diag") or {}
        for k, v in diag.items():
            L.append(f"- 选 {k} → {v}")
        if not diag:
            L.append("- 主观题，按要点给分")
        L.append("")

    if paper.gaps or paper.warnings:
        L += ["## 出卷提示", ""]
        for g in paper.gaps:
            L.append(f"- 未覆盖 {g['kp']}：{g['reason']}")
        for w in paper.warnings:
            L.append(f"- {w}")
        for r in paper.reused:
            L.append(f"- 复用近期已见题：{r}")
    return "\n".join(L)
