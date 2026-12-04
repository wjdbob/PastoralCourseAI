# -*- coding: utf-8 -*-
"""答案键均衡：把偏斜学段的正确选项搬到缺口的字母上。

为什么要有这一步
----------------
组卷会报「答案分布偏向 B（3/6）—— 学生靠猜就能拿分」。查下来不是抽样运气：
黄瓜三个学段的客观题里，答案落在 B 的是 3-4 的 9/19、5-6 的 10/22，B 占四成以上；
番茄三个学段都在 25%—29%，不用动。全库答案是随机长的，长的方向就是 B。

改的是位置，不是内容
--------------------
只互换两个选项的**文本**（key 不挪位置，学生看到的顺序仍是 A B C D），
答案字母与错项诊断的 key 跟着文本走。题干一个字不动。

语义不变式：每个选项文本对应的「是不是正确答案」「它错了错在哪」必须完全不变，
只有它落在哪个字母上变了。自测里用 _semantic() 前后逐条比对——这是「题没被改坏」
唯一的硬证据，只看「分布变好了」是不够的。

留痕
----
每题写 option_reorder（何时、换了哪对、为什么、改前改后指纹），并向 review_log
追加一条 action=reorder 记录，by 写 system:balance_keys 而不是人名。
这不是审核动作，不能冒充审核人；但它能让人查得到「谁在什么时候动过选项顺序」。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BANK = os.path.join(ROOT, "assess", "questions.json")
LOG = os.path.join(ROOT, "assess", "review_log.jsonl")
BAK_DIR = os.path.join(ROOT, "out", "_balance_bak")

TOPICS = ("T-TOM-01", "T-CUC-01")
BANDS = ("3-4", "5-6", "7-9")
LETTERS = "ABCD"

# 判据：每个（课题 × 学段）最大占比不超过 35%，且最多与最少差 ≤2 道。
# 为什么会偏：题库是分批长出来的，出题人习惯把「对的那条」放中间。
MAX_SHARE = 0.35
MAX_SPREAD = 2


# ----------------------------------------------------------------------
def _load(path: str = BANK) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save(raw: dict, path: str = BANK) -> None:
    """题库是 indent=2、不转义中文、末尾换行。换个写法会让整个文件都算改动。"""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(raw, ensure_ascii=False, indent=2) + "\n")


def _objective(q: dict) -> bool:
    return q.get("type") in ("single", "multi")


def _counts(rows: list) -> dict:
    c = {k: 0 for k in LETTERS}
    for q in rows:
        for k in q.get("answer") or []:
            if k in c:
                c[k] += 1
    return c


def _target(n: int) -> dict:
    base, rem = divmod(n, 4)
    return {k: base + (1 if i < rem else 0) for i, k in enumerate(LETTERS)}


def _semantic(q: dict) -> dict:
    """选项文本 → (是不是正确答案, 错在哪)。改顺序前后必须一模一样。"""
    ans = set(q.get("answer") or [])
    diag = q.get("distractor_diag") or {}
    return {o["text"]: (o["key"] in ans, diag.get(o["key"]))
            for o in q.get("options") or []}


def _ineligible(q: dict) -> str:
    """返回不能换的理由；空串表示可以换。"""
    if q.get("type") != "single":
        return "不是单选"
    opts = q.get("options") or []
    if [o.get("key") for o in opts] != list(LETTERS):
        return "选项不是 A—D 四选一"
    ans = q.get("answer") or []
    if len(ans) != 1 or ans[0] not in LETTERS:
        return "答案不是单个字母"
    diag = q.get("distractor_diag") or {}
    wrong = [o["key"] for o in opts if o["key"] not in ans]
    if any(k not in diag for k in wrong):
        return "错项诊断不全（换了会让看板解释错位）"
    if any(k in diag for k in ans):
        return "正确项也写了诊断（可能本来就是多选）"
    blob = (q.get("stem") or "") + "".join(o["text"] for o in opts)
    if re.search(r"选项\s*[ABCD]|答案\s*[ABCD]|[ABCD]\s*[项．.、]", blob):
        return "题面引用了选项字母"
    emph = ("以上都", "以上皆", "都不对", "都正确", "以上均", "全部正确")
    if any(w in o["text"] for o in opts for w in emph):
        return "有位置敏感选项（以上都对之类）"
    if any(re.search(r"\d", o["text"]) for o in opts):
        return "选项含数字，有内在顺序"
    return ""


def _swap(q: dict, k_from: str, k_to: str) -> None:
    """互换两个字母位置上的文本；答案与错项诊断跟着文本走。"""
    opts = q["options"]
    i = next(n for n, o in enumerate(opts) if o["key"] == k_from)
    j = next(n for n, o in enumerate(opts) if o["key"] == k_to)
    opts[i]["text"], opts[j]["text"] = opts[j]["text"], opts[i]["text"]

    diag = q.get("distractor_diag") or {}
    new = {}
    for k, v in diag.items():
        nk = k_to if k == k_from else (k_from if k == k_to else k)
        new[nk] = v
    q["distractor_diag"] = new
    # 映射是双向的：答案若本来就在 k_to 上，交换后要落到 k_from。
    # 只写 k_from→k_to 会把题改坏——实际跑时被换的题答案总在 k_from，
    # 这条分支平时走不到，是自测里「_swap 本身保持语义」抓出来的。
    flip = {k_from: k_to, k_to: k_from}
    q["answer"] = [flip.get(a, a) for a in q["answer"]]


# ----------------------------------------------------------------------
def plan_group(rows: list) -> dict:
    """给一组题（同一课题 × 学段）算出要换哪几道。达标就不动。"""
    rows = [q for q in rows if _objective(q)]
    n = len(rows)
    counts = _counts(rows)
    empty = {"n": n, "counts": counts, "target": _target(n),
             "swaps": [], "skipped": [], "short": []}
    # 已经均衡的组一道都不动：番茄三个学段都在 25%—29%，是 v0.1 交付并实名审过的存量，
    # 没有理由为了「更接近 25%」去改它。只修真正偏斜的组。
    if n < 8 or (max(counts.values()) / n <= MAX_SHARE
                 and max(counts.values()) - min(counts.values()) <= MAX_SPREAD):
        return empty
    target = _target(n)
    surplus = [(k, counts[k] - target[k]) for k in LETTERS if counts[k] > target[k]]
    deficit = [[k, target[k] - counts[k]] for k in LETTERS if counts[k] < target[k]]

    pool = {k: sorted([q for q in rows if q.get("answer") == [k]], key=lambda q: q["id"])
            for k in LETTERS}
    swaps, skipped, short = [], [], []
    used, di = set(), 0
    for sk, sn in surplus:
        need = sn
        for q in pool[sk]:
            if need <= 0:
                break
            if q["id"] in used:
                continue
            why = _ineligible(q)
            if why:
                skipped.append((q["id"], sk, why))
                continue
            while di < len(deficit) and deficit[di][1] <= 0:
                di += 1
            if di >= len(deficit):
                break
            dk = deficit[di][0]
            swaps.append((q, sk, dk))
            used.add(q["id"])
            deficit[di][1] -= 1
            need -= 1
        if need > 0:
            short.append((sk, need))
    return {"n": n, "counts": counts, "target": target,
            "swaps": swaps, "skipped": skipped, "short": short}


def anchor_risk(rows: list) -> dict:
    """每个答案字母横跨了几个知识点的锚题。

    锚题是「每个知识点各取一道」进卷的。某个字母若横跨 3 个知识点的锚题，
    就可能三道锚题同时是它——卷子还没补量就已经扎堆了，而且锚题不能换，
    组卷侧再怎么补也补不动。番茄 5-6 的 A 就是这样横跨了 3 个知识点。
    """
    per = {}
    for q in rows:
        for k in q.get("answer") or []:
            per.setdefault(k, set()).add(q["kp"])
    return {k: len(v) for k, v in per.items()}


def plan_anchor(rows: list, limit: int = 3) -> list:
    """给锚题重新分配答案字母，一次算完，不做「换一道再看」。

    两条约束：
      1) 同一个知识点里的锚题字母不重复——不然该知识点出哪道都一样；
      2) 每个字母最多横跨 limit-1 个知识点——3 道锚题若都可能是它，卷子必扎堆。

    贪心分配，能保留原字母就保留，改动越少越好。
    """
    by_kp = {}
    for q in rows:
        by_kp.setdefault(q["kp"], []).append(q)
    if len(by_kp) < limit:
        return []
    cover = {k: set() for k in LETTERS}
    count = {k: 0 for k in LETTERS}
    swaps = []
    for kp in sorted(by_kp):
        used_here = set()
        for q in sorted(by_kp[kp], key=lambda x: x["id"]):
            cur = (q.get("answer") or [None])[0]

            def ok(k):
                return k not in used_here and len(cover[k] | {kp}) < limit

            if cur in LETTERS and ok(cur):
                best = cur
            else:
                cands = [k for k in LETTERS if ok(k)] or \
                        [k for k in LETTERS if k not in used_here] or list(LETTERS)
                best = min(cands, key=lambda k: (len(cover[k]), count[k], k))
            used_here.add(best)
            cover[best].add(kp)
            count[best] += 1
            if best != cur:
                swaps.append((q, best))
    return swaps


def groups(raw: dict) -> dict:
    out = {}
    for t in TOPICS:
        for b in BANDS:
            rows = [q for q in raw["questions"]
                    if q.get("topic_id") == t and q.get("band") == b and _objective(q)]
            if rows:
                out[(t, b)] = rows
    return out


def check(raw: dict) -> list:
    """分布判据。返回问题清单，空表示达标。"""
    problems = []
    for (t, b), rows in groups(raw).items():
        c = _counts(rows)
        n = len(rows)
        top = max(c.values())
        if top / n > MAX_SHARE:
            k = max(c, key=c.get)
            problems.append(f"{t} {b}：{k} 占 {top}/{n}（{top * 100 // n}%），"
                            f"超过 {int(MAX_SHARE * 100)}%")
        if top - min(c.values()) > MAX_SPREAD:
            problems.append(f"{t} {b}：最多与最少差 {top - min(c.values())} 道，"
                            f"超过 {MAX_SPREAD}")
    return problems


# ----------------------------------------------------------------------
def run(write: bool = False, path: str = BANK, logfile: str = LOG,
        verbose: bool = True) -> dict:
    raw = _load(path)
    before = copy.deepcopy(raw)
    stamp = _now()
    applied = []
    for (t, b), rows in groups(raw).items():
        p = plan_group(rows)
        if not p["swaps"]:
            continue
        reason = (f"答案键 {p['counts'][max(p['counts'], key=p['counts'].get)]}"
                  f"/{p['n']} 偏斜；目标 {p['target']}")
        for q, k_from, k_to in p["swaps"]:
            fp_before = _fp(q)
            _swap(q, k_from, k_to)
            fp_after = _fp(q)
            assert _semantic(q) == _semantic(before_q(before, q["id"])), \
                f"{q['id']} 语义变了，停下"
            q["option_reorder"] = {"at": stamp, "swap": f"{k_from}<->{k_to}",
                                   "why": f"{t} {b} {reason}",
                                   "fp_before": fp_before, "fp_after": fp_after}
            applied.append({"qid": q["id"], "topic": t, "band": b,
                            "swap": f"{k_from}->{k_to}", "fp_before": fp_before,
                            "fp_after": fp_after, "why": reason})

    # 锚题组单独修：它不在上面的均衡范围里（番茄整体已达标），
    # 但锚题每卷必出，字母横跨 3 个知识点就必然扎堆。
    for (t, b) in list(groups(raw).keys()):
        rows = [q for q in raw["questions"]
                if q.get("anchor") and q.get("topic_id") == t and q.get("band") == b
                and _objective(q)]
        for q, target in plan_anchor(rows):
            k_from = q["answer"][0]
            fp_before = _fp(q)
            _swap(q, k_from, target)
            fp_after = _fp(q)
            assert _semantic(q) == _semantic(before_q(before, q["id"])), \
                f"{q['id']} 语义变了，停下"
            q["option_reorder"] = {"at": stamp, "swap": f"{k_from}<->{target}",
                                   "why": f"{t} {b} 锚题答案 {k_from} 横跨 {len(rows)} 个知识点，"
                                          f"每卷必出会扎堆",
                                   "fp_before": fp_before, "fp_after": fp_after}
            applied.append({"qid": q["id"], "topic": t, "band": b,
                            "swap": f"{k_from}->{target}", "fp_before": fp_before,
                            "fp_after": fp_after, "why": "锚题答案扎堆"})

    if write and applied:
        # 只给真实题库留备份。自测在临时目录里跑，也走 write=True，
        # 以前会把临时库也拷进 out/_balance_bak——每跑一次 CI 多一个垃圾文件，
        # 而且名字带着「备份」二字，回头看会以为是真库的某一版。
        if os.path.abspath(path) == os.path.abspath(BANK):
            os.makedirs(BAK_DIR, exist_ok=True)
            shutil.copy2(path, os.path.join(
                BAK_DIR, f"questions_{stamp.replace(':', '')}.json"))
        _save(raw, path)
        from assess import review as rv
        for a in applied:
            rv.append_log({"qid": a["qid"], "action": "reorder",
                           "by": "system:balance_keys", "at": stamp,
                           "from": "approved", "to": "approved",
                           "from_by": None, "note": f"选项顺序 {a['swap']}；{a['why']}",
                           "fp": a["fp_before"], "fp_after": a["fp_after"]},
                          logfile)
    if verbose:
        _report(before, raw, applied, write)
    return {"applied": applied, "n": len(applied)}


def _fp(q: dict) -> str:
    from assess.review import fingerprint
    return fingerprint(q)


def before_q(raw: dict, qid: str) -> dict:
    for q in raw["questions"]:
        if q.get("id") == qid:
            return q
    raise KeyError(qid)


def _now() -> str:
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _report(before: dict, after: dict, applied: list, write: bool) -> None:
    def line(title, raw):
        print(title)
        for (t, b), rows in groups(raw).items():
            c = _counts(rows)
            n = len(rows)
            bar = "  ".join(f"{k}={c[k]:>2}({c[k] * 100 // n:>2}%)" for k in LETTERS)
            flag = "  ← 偏斜" if max(c.values()) / n > MAX_SHARE else ""
            print(f"  {t} {b}｜{n:>2} 道｜{bar}{flag}")

    print("=" * 72)
    print("答案键分布（按课题 × 学段，只统计单选/多选）")
    print("=" * 72)
    line("改之前：", before)
    if applied:
        print()
        line("改之后：", after)
        print(f"\n{'已改' if write else '将改'} {len(applied)} 道：")
        for a in applied:
            print(f"  {a['qid']:<11} {a['band']}  {a['swap']}")
    else:
        print("\n没有需要改的题（各学段都已均衡）。")
    if write:
        print(f"\n备份：{os.path.relpath(BAK_DIR, ROOT)}/")
        print("留痕：assess/review_log.jsonl 追加 action=reorder（by=system:balance_keys）")


# ----------------------------------------------------------------------
def selftest() -> int:
    res = []

    def chk(name, cond, detail=""):
        res.append((name, bool(cond), str(detail)[:160]))

    raw = _load()
    # 库现在是均衡的：直接跑 run() 一件也不改，后面所有断言都成了空转。
    # 所以在副本里人为把黄瓜 3-4 的几道挪到 B 上，造一个偏斜库来测。
    synth = copy.deepcopy(raw)
    made = 0
    for q in synth["questions"]:
        if made >= 6:
            break
        if (q.get("topic_id") == "T-CUC-01" and q.get("band") == "3-4"
                and _objective(q) and not _ineligible(q) and q.get("answer") != ["B"]):
            old_k = q["answer"][0]
            q["answer"] = ["B"]
            q["distractor_diag"].pop("B", None)
            q["distractor_diag"][old_k] = "（自测构造的干扰项）"
            made += 1
    # 1. 语义不变式：真跑一遍（在副本上），每道题逐条比
    tmp = os.path.join(tempfile.mkdtemp(), "bank.json")
    _save(synth, tmp)
    log = os.path.join(os.path.dirname(tmp), "log.jsonl")
    r = run(write=True, path=tmp, logfile=log, verbose=False)
    after = _load(tmp)
    same, diffs = True, []
    for a in r["applied"]:
        q0, q1 = before_q(synth, a["qid"]), before_q(after, a["qid"])
        if _semantic(q0) != _semantic(q1):
            same = False
            diffs.append(a["qid"])
    chk("换完选项：每道题的「文本→正误/诊断」一个不差", same, diffs[:3])
    chk("确实改了题（否则下面的断言都是空的）", r["n"] > 0, r["n"])

    # 2. 题干、选项文本集合、选项字母序列都不许变
    bad = []
    for a in r["applied"]:
        q0, q1 = before_q(synth, a["qid"]), before_q(after, a["qid"])
        if q0["stem"] != q1["stem"]:
            bad.append((a["qid"], "题干"))
        if sorted(o["text"] for o in q0["options"]) != sorted(o["text"] for o in q1["options"]):
            bad.append((a["qid"], "选项文本集合"))
        if [o["key"] for o in q0["options"]] != [o["key"] for o in q1["options"]]:
            bad.append((a["qid"], "选项字母序列"))
    chk("题干 / 选项文本集合 / 字母序列都没变", not bad, bad[:3])

    # 3. 改完达标，且只改了一次
    chk("改完各学段答案键分布达标", not check(after), check(after)[:2])
    chk("改完再算一次，没有要改的题（幂等）",
        all(not plan_group(rows)["swaps"] for rows in groups(after).values()))

    # 4. 留痕写进了日志，且不是冒充人名
    rows = [json.loads(x) for x in open(log, encoding="utf-8")] if os.path.exists(log) else []
    chk("每题都追加了 reorder 留痕", len(rows) == r["n"], f"{len(rows)}/{r['n']}")
    chk("留痕的 by 是 system 不是人名",
        all(x["by"].startswith("system:") for x in rows),
        {x["by"] for x in rows})
    chk("留痕带改前改后两个指纹", all(x.get("fp") and x.get("fp_after") for x in rows))

    # 5. 保护：这些题一道都不许动
    prot = [q for q in raw["questions"]
            if q.get("type") == "judge" or
            (q.get("topic_id") == "T-TOM-01") or
            any(re.search(r"\d", o["text"]) for o in q.get("options") or [])]
    moved = {a["qid"] for a in r["applied"]}
    chk("判断题 / 番茄题 / 含数字选项的题一道没动",
        not (moved & {q["id"] for q in prot}), sorted(moved & {q["id"] for q in prot})[:3])

    # 5b. 锚题：每个字母最多横跨 2 个知识点，同一个知识点里不重复
    bad_anchor = []
    for (t, b) in groups(raw).keys():
        rows = [q for q in after["questions"] if q.get("anchor")
                and q.get("topic_id") == t and q.get("band") == b and _objective(q)]
        risk = anchor_risk(rows)
        if any(v >= 3 for v in risk.values()):
            bad_anchor.append((t, b, risk))
        per = {}
        for q in rows:
            per.setdefault(q["kp"], []).append((q.get("answer") or ["?"])[0])
        dup = [k for k, v in per.items() if len(v) != len(set(v))]
        if dup:
            bad_anchor.append((t, b, "同 kp 内重复", dup))
    chk("锚题答案不横跨 3 个知识点、同 kp 内不重复", not bad_anchor, bad_anchor[:2])

    # 锚题每卷必出：三道锚题若都可能是 A，整卷必然扎堆。拿三道具名题验一下
    fake = [{"id": f"F{i}", "kp": f"K{i}", "answer": ["A"], "type": "single",
             "options": [{"key": k, "text": k} for k in "ABCD"],
             "distractor_diag": {"B": "x", "C": "y", "D": "z"}} for i in range(3)]
    chk("三道全 A 的锚题会被改开", len(plan_anchor(fake)) >= 1, plan_anchor(fake))
    chk("锚题分配幂等（改完再算没有要改的）",
        not any(plan_anchor([q for q in after["questions"] if q.get("anchor")
                             and q.get("topic_id") == t and q.get("band") == b
                             and _objective(q)])
                for (t, b) in groups(raw).keys()))

    # 6. 故意弄坏（用构造题，不依赖库里某道题当前状态）
    base = {"id": "T1", "kp": "K", "type": "single", "answer": ["B"],
            "stem": "题", "options": [{"key": k, "text": f"文本{k}"} for k in LETTERS],
            "distractor_diag": {"A": "甲", "C": "丙", "D": "丁"}}

    q5 = copy.deepcopy(base)
    _swap(q5, "B", "D")
    q5["answer"] = ["B"]                       # 故意不改答案
    chk("换了位置没改答案，语义检查能抓到", _semantic(q5) != _semantic(base))

    q6 = copy.deepcopy(base)
    _swap(q6, "B", "D")
    q6["distractor_diag"] = dict(base["distractor_diag"])   # 故意不改诊断
    chk("换了位置没改诊断，语义检查能抓到", _semantic(q6) != _semantic(base))

    # 8. 正解：_swap 前后语义必须一模一样，两个方向都要测
    q7 = copy.deepcopy(base)
    _swap(q7, "B", "D")
    chk("_swap 保持语义（答案在 k_from）", _semantic(q7) == _semantic(base))
    base2 = copy.deepcopy(base)
    base2["answer"] = ["D"]
    q8 = copy.deepcopy(base2)
    _swap(q8, "B", "D")
    chk("_swap 保持语义（答案在 k_to）", _semantic(q8) == _semantic(base2),
        (q8["answer"], _semantic(q8)))

    # 8b. 真库里每道标了 option_reorder 的题：答案必须真的落在目标字母上。
    # 这一步防的是「记录了重排、答案却没跟着改」——那种题会静默判错全班。
    real = _load()
    off = []
    for q in real["questions"]:
        ro = q.get("option_reorder")
        if not ro:
            continue
        try:
            k_from, k_to = ro["swap"].split("<->")
        except (KeyError, ValueError):
            off.append((q["id"], "swap 字段读不出来"))
            continue
        if q.get("answer") != [k_to]:
            off.append((q["id"], f"答案是 {q.get('answer')}，应为 {k_to}"))
    chk("真库重排过的题，答案都落在目标字母上", not off, off[:3])

    # 9. 自测不许污染真实备份目录：临时库走 write=True，但备份只给真库留
    baks = set(os.listdir(BAK_DIR)) if os.path.isdir(BAK_DIR) else set()
    tmp2 = os.path.join(tempfile.mkdtemp(), "bank.json")
    _save(synth, tmp2)
    run(write=True, path=tmp2, logfile=os.path.join(os.path.dirname(tmp2), "l.jsonl"),
        verbose=False)
    baks2 = set(os.listdir(BAK_DIR)) if os.path.isdir(BAK_DIR) else set()
    chk("自测写临时库不往 out/_balance_bak 里丢文件", baks == baks2, sorted(baks2 - baks))

    # 9. 位置敏感 / 引用字母的题被挡住
    mk = lambda **kw: dict({"id": "X", "type": "single", "answer": ["B"],
                            "stem": "问题", "distractor_diag": {"A": "x", "C": "y", "D": "z"},
                            "options": [{"key": k, "text": k} for k in LETTERS]}, **kw)
    chk("含「以上都对」的题被挡", _ineligible(mk(options=[
        {"key": "A", "text": "甲"}, {"key": "B", "text": "乙"},
        {"key": "C", "text": "丙"}, {"key": "D", "text": "以上都对"}])) != "")
    chk("题干引用字母的题被挡", _ineligible(mk(stem="选项 B 对吗？")) != "")
    chk("四个普通选项可以换", _ineligible(mk()) == "")

    bad_rows = [x for x in res if not x[1]]
    for name, ok, detail in res:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"      {detail}")
    print(f"\n共 {len(res)} 项，通过 {len(res) - len(bad_rows)}，失败 {len(bad_rows)}")
    shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    return 1 if bad_rows else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="答案键均衡（只换选项位置，不改内容）")
    ap.add_argument("--plan", action="store_true", help="只看要改哪些，不落盘")
    ap.add_argument("--write", action="store_true", help="执行并写留痕（先备份）")
    ap.add_argument("--check", action="store_true", help="只判分布是否达标")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()
    if a.check:
        probs = check(_load())
        if probs:
            for p in probs:
                print("FAIL", p)
            return 1
        print("答案键分布达标：" + "，".join(
            f"{t} {b}" for t, b in groups(_load())))
        return 0
    run(write=a.write)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
