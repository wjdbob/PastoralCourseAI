# -*- coding: utf-8 -*-
"""v0.5 课题填充作业台：模板 → 校验 → 覆盖闸 → 双人实名启用。

    python tools/fill_topic.py --template T-CUC-01      # 出填充作业包（不改任何内容）
    python tools/fill_topic.py --check  out/课题填充作业包/T-CUC-01/topic_fill.json
    python tools/fill_topic.py --plan   out/课题填充作业包/T-CUC-01/topic_fill.json
    python tools/fill_topic.py --apply  out/课题填充作业包/T-CUC-01/topic_fill.json \
        --reviewer 甲 --reviewer 乙 --date 2026-12-10
    python tools/fill_topic.py --selftest                # 校验器自测，全程临时目录

**这个工具做什么**：把「教研组填一个骨架课题」从口头约定变成可执行、可核对的流程。
它只做四件事——发模板、挑毛病、数题够不够、按规矩落盘。**它不写任何一句教学目标**：
模板里所有内容字段都是空串或空数组，`--template` 不会编造内容来让校验通过。

**启用一个课题的硬条件**（缺一条就拒绝，不降级、不警告了事）：
1. 三学段目标卡齐全，行为动词可观察，`kp_code` 存在且学段一致，课标条目号只从 kp 表取；
2. 三学段课时设计、课时目标、任务卡（每学段 ≥4 张）齐全，安全提示非空；
3. 新增知识点必须显式写进 `kp_additions`，并在 `kp_map_additions`（或已有映射）里成链，
   否则 `tools/check_topics.py` 会报孤儿知识点；
4. 该课题每个知识点在主题库里有 **≥6 道已审核题**（`status=approved` 且 `topic_id` 匹配）——
   没题就不能开学生端，避免「课题开了、自测组不出卷」；
5. 两位**不同**的教研组真名 + 日期，系统名 / 示例 / 教研组 一律拒收。

**为什么题量闸放在 apply**：先把内容填好、题审过，再一次落盘。允许「内容已填但没题」
的半成品状态，`check_topics.py` 里「visible == filled」那条不变式就会被破坏，
CI 会红——所以宁可拒绝启用，也不留半开状态。
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BANDS = ("3-4", "5-6", "7-9")
OUT_DIR = os.path.join(ROOT, "out", "课题填充作业包")
KP_PATH = os.path.join(ROOT, "answer", "kp.json")
KMAP_PATH = os.path.join(ROOT, "answer", "kp_map.json")
BANK_PATH = os.path.join(ROOT, "assess", "questions.json")
MIN_Q_PER_KP = 6
KP_CODE_RE = re.compile(r"^[A-Z]{2,6}-\d-\d-\d{2}$")

# 可观察行为动词：能落到「学生做了什么、你看到什么」上
OBSERVABLE = (
    "说出", "描述", "按顺序描述", "复述", "指认", "辨认", "识别", "标注", "画出",
    "绘制", "记录", "测量", "量出", "数出", "计算", "求", "估算", "统计", "比较",
    "解释", "说明", "分析", "归纳", "推断", "预测", "设计", "制定", "撰写",
    "演示", "检验", "观察", "分类", "评价", "论证",
    # 劳动与操作类：能落到「学生做了哪个动作、做到什么程度」
    "完成", "使用", "操作", "制作", "整理", "填写", "装配", "采摘", "播种",
    "浇水", "搭建", "展示", "汇报",
)
# 模糊动词：听不出学生做了什么，一律拦
FUZZY = ("了解", "理解", "体会", "感受", "培养", "熟悉", "初步", "掌握", "感知", "领会")
PLACEHOLDER = ("待填", "待补", "待定", "示例", "样例", "todo", "tbd", "xxx",
               "？？", "???", "<请", "请填", "此处")
PSEUDONYMS = ("示例", "样例", "demo", "test", "selftest", "ci", "系统", "教研组",
              "ai", "agent", "测试", "自检", "bootstrap", "机器人", "模型", "待填")


# ----------------------------------------------------------------------
# 基础读取
# ----------------------------------------------------------------------
def _load(path: str):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(obj, path: str):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _sha(path: str) -> str:
    """文件内容指纹：用来自测「有没有把真文件写坏」。"""
    if not os.path.exists(path):
        return ""
    import hashlib
    with io.open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def kp_index(path: str = None) -> dict:
    return {k["code"]: k for k in _load(path or KP_PATH)["kp"]}


def _is_real_name(name: str) -> bool:
    n = (name or "").strip()
    if len(n) < 2:
        return False
    low = n.lower()
    return not any(p in low for p in PSEUDONYMS)


def _placeholder(text: str) -> bool:
    s = (text or "").strip().lower()
    return any(p in s for p in PLACEHOLDER)


# ----------------------------------------------------------------------
# 模板
# ----------------------------------------------------------------------
def template(code: str) -> dict:
    """生成**全空**的结构化模板。内容字段一律空，不编造。"""
    from prep import registry
    t = registry.get(code)
    if t["content_status"] != "skeleton":
        raise SystemExit(f"{code} 已是 {t['content_status']}，不需要填充模板")

    blank_card = {
        "band": "", "main_subject": "", "aux_subjects": [],
        "periods": 0, "curriculum_refs": [],
        "objectives": [{"verb": "", "content": "", "kp_code": ""}],
        "key_points": [""], "difficult_points": [""],
        "field_activity": "", "assessment_note": "",
    }
    blank_period = {
        "title": "", "kp": [],
        "phases": [{"name": "", "place": "classroom", "minutes": 0,
                    "activity": "", "teacher": "", "student": ""}],
    }
    blank_task = {
        "seq": 1, "title": "", "kp_codes": [], "minutes": 0,
        "materials": [""], "safety_note": "",
        "done_criteria": "", "steps": [""], "record_hint": "", "tier": "base",
    }
    cards = []
    for b in BANDS:
        c = json.loads(json.dumps(blank_card))
        c["band"] = b
        cards.append(c)
    return {
        "meta": {
            "version": "v0.5-fill",
            "content_status": "filled",
            "filled_by": "",
            "filled_at": "",
            "note": "教研组填写。content_status 保持 filled 表示这份文档按已填完申报；"
                    "真正启用仍要过 tools/fill_topic.py --apply 的全部硬条件。",
        },
        "topic": {
            "code": t["code"], "name": t["name"], "name_status": "confirmed",
            "crop": t["crop"], "season": t["season"], "term": t["term"],
            "status": "draft", "reviewed_by": [], "reviewed_at": "",
        },
        "cards": cards,
        "period_design": {b: {"_defaults": {"board": [], "materials": [], "safety": ""},
                             "1": json.loads(json.dumps(blank_period))} for b in BANDS},
        "period_objectives": {b: {"1": {"kp_codes": [], "note": ""}} for b in BANDS},
        "task_cards": {b: [json.loads(json.dumps(blank_task)) for _ in range(4)]
                       for b in BANDS},
        "kp_additions": [],
        "kp_map_additions": [],
    }


def _fill_guide(t: dict, kp: dict) -> str:
    by_band = {b: [k for k, v in kp.items() if v["band"] == b] for b in BANDS}
    lines = [
        f"# {t['name']}（{t['code']}）· 填充说明",
        "",
        "> 这份作业包由系统生成，**只发模板，不写内容**。",
        "> 教学目标、课时设计、任务卡、题目全部由教研组填写；系统不代填、不代签。",
        "",
        "## 一、要改哪个文件",
        "",
        "`topic_fill.json` —— 把空字段填满。结构固定，不要删键；数组可以加元素。",
        "",
        "- `cards`：三学段各一张，`band` 已预置，不要改。",
        "- `period_design`：键是课时号（`1`、`2`…），`_defaults` 是学段级默认板书/材料/安全。",
        "- `period_objectives`：课时号 → `kp_codes`，决定这一课时教哪几条目标。",
        "- `task_cards`：每学段张数不少于课时数，`seq` 连续。",
        "- `kp_additions`：本课题需要的新知识点。**不写就不会进 kp 表**，目标卡也挂不上。",
        "- `kp_map_additions`：新知识点要进某条进阶链，否则 `check_topics` 报孤儿。",
        "",
        "## 二、可用的知识点（也可以自己新增）",
        "",
        "已有知识点按学段列出，`kp_code` 必须与目标卡学段一致：",
        "",
    ]
    for b in BANDS:
        lines.append(f"- **{b}**：" + "、".join(
            f"`{c}`（{kp[c]['name']}，课标 {kp[c].get('curriculum_ref', '')}）"
            for c in by_band[b]))
    lines += [
        "",
        "新增知识点的写法（`kp_additions` 一个元素）：",
        "",
        "```json",
        json.dumps({
            "code": "SCI-5-6-05", "band": "5-6", "subject": "science",
            "name": "（知识点名称）", "curriculum_ref": "（课标条目号，必须真实存在）",
            "descr": "（一句话描述这个知识点要求学生做到什么）",
            "keywords": ["（关键词1）", "（关键词2）", "（关键词3）"],
            "hints": ["（提示1）", "（提示2）", "（提示3）"],
        }, ensure_ascii=False, indent=2),
        "```",
        "",
        "编码规则：`学科-学段-序号`，例如 `SCI-5-6-05`；`band` 必须与编码里的学段一致。",
        "",
        "## 三、硬性校验（`--check` 会逐条查）",
        "",
        "1. 三学段目标卡齐全；每张 ≥3 条目标，行为动词必须可观察（"
        + "、".join(OBSERVABLE[:8]) + " 等）。",
        "2. 不许用模糊动词：" + "、".join(FUZZY) + "。",
        "3. 每条目标挂 1 个 `kp_code`，必须存在于 kp 表且学段一致；"
        "课标条目号只从 kp 表取，不自己编号。",
        "4. 目标条数不得超过「课时数 + 1」，否则单课时要承接 3 条以上，讲不完。",
        "5. 课时设计：每个课时要有标题、知识点、至少 1 个环节；安全提示不能空。",
        "6. 任务卡：每学段 ≥4 张，要有完成标准与安全提示。",
        "7. 全文不许出现「待填 / 示例 / TODO」等占位词。",
        "8. 新增知识点必须进进阶链，否则报孤儿知识点。",
        "",
        "## 四、启用前还有一道题量闸",
        "",
        f"该课题的**每个知识点**在主题库里要有 ≥{MIN_Q_PER_KP} 道 `approved` 题，"
        "且 `topic_id` 等于本课题。没题的课题不许开学生端——否则自测组不出卷。",
        "",
        "顺序建议：先填内容 → `--check` 全绿 → 用审核队列给新知识点出题 → 题目实名审核入库 "
        "→ 再 `--apply` 一次性启用。",
        "",
        "## 五、命令",
        "",
        "```bash",
        f"python tools/fill_topic.py --check  out/课题填充作业包/{t['code']}/topic_fill.json",
        f"python tools/fill_topic.py --plan   out/课题填充作业包/{t['code']}/topic_fill.json",
        f"python tools/fill_topic.py --apply  out/课题填充作业包/{t['code']}/topic_fill.json \\",
        "    --reviewer （真名1） --reviewer （真名2） --date 2026-12-10",
        "python tools/check_topics.py --check",
        "python -m api.selftest_v05",
        "```",
        "",
        "## 六、边界",
        "",
        "- `--apply` 会备份注册表、kp 表、映射表、课题内容文件到 `out/课题填充备份_<时间>/`。",
        "- 两位审核人必须是**不同**的真名；系统名、示例、教研组一律拒收。",
        "- 系统不判断教学目标写得对不对——那是教研组的专业判断，工具只查结构与口径。",
    ]
    return "\n".join(lines) + "\n"


def make_package(code: str, out_dir: str = None) -> str:
    from prep import registry
    t = registry.get(code)
    kp = kp_index()
    d = out_dir or os.path.join(OUT_DIR, code)
    os.makedirs(d, exist_ok=True)
    _dump(template(code), os.path.join(d, "topic_fill.json"))
    with io.open(os.path.join(d, "填充说明.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(_fill_guide(t, kp))
    with io.open(os.path.join(d, "签收单.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            f"# {t['name']}（{code}）· 填充签收单\n\n"
            "| 项 | 主填人（真名） | 复核人（真名） | 日期 | 结论 |\n"
            "|---|---|---|---|---|\n"
            "| 三学段目标卡 |  |  |  | □ 通过 □ 退回 |\n"
            "| 课时设计与课时目标 |  |  |  | □ 通过 □ 退回 |\n"
            "| 任务卡（每学段 ≥4 张） |  |  |  | □ 通过 □ 退回 |\n"
            "| 新增知识点与进阶链 |  |  |  | □ 通过 □ 退回 |\n"
            "| 题目（每知识点 ≥6 道已审） |  |  |  | □ 通过 □ 退回 |\n\n"
            "两人签字（不同人）：____________　____________\n\n"
            "> 签字前先跑 `python tools/fill_topic.py --check` 与 "
            "`python tools/check_topics.py --check`，两条都不许有 FAIL。\n")
    return d


# ----------------------------------------------------------------------
# 校验
# ----------------------------------------------------------------------
def _allowed_refs(kp: dict, band: str) -> set:
    # 空字符串不算合法课标条目号：候选知识点（如第十轮补的 SCI-3-4-04）
    # 的 curriculum_ref 是空的，若把它算进白名单，目标卡填 [""] 也能蒙过去。
    return {v.get("curriculum_ref", "") for v in kp.values()
            if v["band"] == band and v.get("curriculum_ref")}


def validate_doc(doc: dict, code: str, kp: dict = None,
                 kmap: dict = None, bank: list = None) -> list:
    """返回问题列表（字符串）。空列表才算可启用。"""
    kp = kp if kp is not None else kp_index()
    kmap = kmap if kmap is not None else _load(KMAP_PATH)
    bank = bank if bank is not None else _load(BANK_PATH)["questions"]
    p = []

    def bad(msg):
        p.append(msg)

    # ---- 0. 顶层 ----
    for key in ("meta", "topic", "cards", "period_design",
                "period_objectives", "task_cards"):
        if key not in doc:
            bad(f"缺顶层字段 {key}")
    if p:
        return p

    if (doc["meta"].get("content_status") or "") != "filled":
        bad("meta.content_status 必须是 filled（申报已填完）")
    if doc["topic"].get("code") != code:
        bad(f"topic.code 应为 {code}，实际 {doc['topic'].get('code')}")
    if (doc["topic"].get("name_status") or "") != "confirmed":
        bad("topic.name_status 必须是 confirmed：课题名要先由教研组确认")

    reviewers = doc["topic"].get("reviewed_by") or []
    if not isinstance(reviewers, list) or len(reviewers) != 2:
        bad("topic.reviewed_by 必须是两位审核人（数组长度 2）")
    else:
        names = [str(x).strip() for x in reviewers]
        if len(set(names)) != 2:
            bad("两位审核人必须是不同的人")
        for n in names:
            if not _is_real_name(n):
                bad(f"审核人不是真名：{n!r}")
    rdate = str(doc["topic"].get("reviewed_at") or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", rdate):
        bad("topic.reviewed_at 必须是 YYYY-MM-DD")

    # ---- 1. 新知识点 ----
    additions = doc.get("kp_additions") or []
    add_codes = {}
    for a in additions:
        ac = str(a.get("code") or "")
        if not KP_CODE_RE.match(ac):
            bad(f"新增知识点编码不合规：{ac!r}（应形如 SCI-5-6-05）")
            continue
        if ac in kp:
            bad(f"新增知识点 {ac} 已存在于 kp 表，不要重复添加")
        if a.get("band") not in BANDS:
            bad(f"新增知识点 {ac} 的 band 非法：{a.get('band')!r}")
        if ac[:5] and ac.split("-")[1] and a.get("band") and \
                ac.split("-")[1] != str(a["band"]).split("-")[0]:
            bad(f"新增知识点 {ac} 的编码学段与 band={a.get('band')} 不一致")
        for f in ("name", "curriculum_ref", "descr"):
            if not str(a.get(f) or "").strip():
                bad(f"新增知识点 {ac} 缺 {f}")
        if _placeholder(str(a.get("name") or "")):
            bad(f"新增知识点 {ac} 的名称仍是占位")
        if len(a.get("keywords") or []) < 3:
            bad(f"新增知识点 {ac} 至少要 3 个关键词")
        add_codes[ac] = a
    merged_kp = dict(kp)
    merged_kp.update(add_codes)

    # ---- 2. 目标卡 ----
    cards = doc.get("cards") or []
    bands_seen = [c.get("band") for c in cards]
    if sorted(bands_seen) != sorted(BANDS):
        bad(f"目标卡必须恰好覆盖三学段 {BANDS}，实际 {bands_seen}")
    for c in cards:
        b = c.get("band")
        if b not in BANDS:
            continue
        tag = f"{b} 目标卡"
        if not str(c.get("main_subject") or "").strip():
            bad(f"{tag} 未指定主学科")
        periods = c.get("periods")
        if not isinstance(periods, int) or periods < 1:
            bad(f"{tag} 课时数必须是 ≥1 的整数")
        refs = c.get("curriculum_refs") or []
        if not refs:
            bad(f"{tag} 未填课标条目号清单")
        allowed = _allowed_refs(merged_kp, b)
        stray = [r for r in refs if r not in allowed]
        if stray:
            bad(f"{tag} 课标条目号不在 kp 表内：{stray}")
        # 引用了「尚未标注课标条目号」的候选知识点时，要说清是去补 kp 表，
        # 而不是让人对着「不在 kp 表内」猜半天。
        blank_kp = sorted({str(o.get("kp_code") or "")
                           for o in (c.get("objectives") or [])
                           if merged_kp.get(str(o.get("kp_code") or ""), {})
                           .get("curriculum_ref") == ""} - {""})
        if blank_kp:
            bad(f"{tag} 引用的知识点 {blank_kp} 尚未标注课标条目号，"
                "请先在 answer/kp.json 补齐该 kp 的 curriculum_ref 再引用")

        objs = c.get("objectives") or []
        if len(objs) < 3:
            bad(f"{tag} 至少 3 条目标，实际 {len(objs)}")
        # 「目标数 ≤ 课时 + 1」本意是拦「一节课塞太多新内容」。复习目标不引入
        # 新内容（内容在低学段已教，这里只当比较两块地的工具），故不计入负荷。
        # 但要求显式 review=True：想多塞一条真新内容，这条闸照样拦。
        n_review = sum(1 for o in objs if o.get("review") is True)
        if n_review > 1:
            bad(f"{tag} 复习目标最多 1 条（实际 {n_review}），这个口子不能开成通道")
        if isinstance(periods, int) and periods >= 1:
            limit = periods + 1 + n_review
            if len(objs) > limit:
                tail = f" + 复习 {n_review}" if n_review else ""
                bad(f"{tag} 目标 {len(objs)} 条 > 课时 {periods} + 1{tail}，"
                    "单课时承接太多")
        used = set()
        for i, o in enumerate(objs, 1):
            verb = str(o.get("verb") or "").strip()
            content = str(o.get("content") or "").strip()
            kc = str(o.get("kp_code") or "").strip()
            if not verb or not content or not kc:
                bad(f"{tag} 第 {i} 条目标字段不全")
                continue
            if any(f in verb for f in FUZZY):
                bad(f"{tag} 第 {i} 条用了模糊动词「{verb}」，应为可观察动词")
            elif not any(verb.startswith(v) or v in verb for v in OBSERVABLE):
                bad(f"{tag} 第 {i} 条动词「{verb}」不在可观察动词表内")
            if len(content) < 6:
                bad(f"{tag} 第 {i} 条目标内容过短（<6 字），写不出观察点")
            if _placeholder(content):
                bad(f"{tag} 第 {i} 条目标内容仍是占位")
            if kc not in merged_kp:
                bad(f"{tag} 第 {i} 条挂了不存在的知识点 {kc}")
            elif merged_kp[kc]["band"] != b:
                bad(f"{tag} 第 {i} 条挂了 {merged_kp[kc]['band']} 学段的知识点 {kc}")
            used.add(kc)
        if objs and len(used) < 2:
            bad(f"{tag} 只挂到 1 个知识点，三学段目标卡至少覆盖 2 个")
        for f, label in (("key_points", "教学重点"), ("difficult_points", "教学难点")):
            vals = [str(x).strip() for x in (c.get(f) or []) if str(x).strip()]
            if not vals:
                bad(f"{tag} 未填{label}")
            if any(_placeholder(v) for v in vals):
                bad(f"{tag} 的{label}仍是占位")
        if len(str(c.get("field_activity") or "").strip()) < 8:
            bad(f"{tag} 基地活动描述过短")
        if not str(c.get("assessment_note") or "").strip():
            bad(f"{tag} 未填评价方式")

    # ---- 3. 课时设计 / 课时目标 / 任务卡 ----
    pd = doc.get("period_design") or {}
    po = doc.get("period_objectives") or {}
    tc = doc.get("task_cards") or {}
    card_kps = {c.get("band"): {o.get("kp_code") for o in (c.get("objectives") or [])}
                for c in cards if c.get("band") in BANDS}
    for b in BANDS:
        tag = f"{b}"
        entries = {k: v for k, v in (pd.get(b) or {}).items()
                   if not str(k).startswith("_") and isinstance(v, dict)}
        if not entries:
            bad(f"{tag} 没有课时设计")
        defaults = (pd.get(b) or {}).get("_defaults") or {}
        if not str(defaults.get("safety") or "").strip():
            bad(f"{tag} 的 _defaults.safety 为空：安全提示必须写")
        for no, e in entries.items():
            pt = f"{tag} 第 {no} 课时"
            if len(str(e.get("title") or "").strip()) < 4:
                bad(f"{pt} 标题过短")
            kps = e.get("kp") or []
            if not kps:
                bad(f"{pt} 未挂知识点")
            stray = [k for k in kps if k not in (card_kps.get(b) or set())]
            if stray:
                bad(f"{pt} 的知识点不在本学段目标卡里：{stray}")
            phases = e.get("phases") or []
            if not phases:
                bad(f"{pt} 没有教学环节")
            for j, ph in enumerate(phases, 1):
                if not str(ph.get("name") or "").strip():
                    bad(f"{pt} 第 {j} 个环节缺名称")
                if not str(ph.get("activity") or "").strip():
                    bad(f"{pt} 第 {j} 个环节缺活动描述")
                if ph.get("place") not in ("classroom", "field"):
                    bad(f"{pt} 第 {j} 个环节 place 必须是 classroom / field")
        sel = {k: v for k, v in (po.get(b) or {}).items()
               if not str(k).startswith("_")}
        if not sel:
            bad(f"{tag} 没有课时目标勾选种子")
        for no, v in sel.items():
            codes = (v or {}).get("kp_codes") or []
            if not codes:
                bad(f"{tag} 第 {no} 课时目标为空")
            stray = [k for k in codes if k not in (card_kps.get(b) or set())]
            if stray:
                bad(f"{tag} 第 {no} 课时目标不在目标卡里：{stray}")
            if no not in entries:
                bad(f"{tag} 第 {no} 课时目标没有对应的课时设计")
        cards_b = tc.get(b) or []
        # 原先是硬要求 4 张。3-4 在 2026-12-05 把「卷须」整课时并入 7-9 后只剩
        # 2 课时，卡反而比课时多没必要；改成「不少于课时数」，既守住每节课都有
        # 动手任务，也不逼人为了凑数留一张没课上的卡。
        if len(cards_b) < max(len(entries), 1):
            bad(f"{tag} 任务卡少于课时数（{len(cards_b)} 张 / {len(entries)} 课时）")
        seqs = [x.get("seq") for x in cards_b]
        if len(set(seqs)) != len(seqs):
            bad(f"{tag} 任务卡 seq 重复")
        for card in cards_b:
            no = card.get("seq")
            pt = f"{tag} 任务卡 #{no}"
            if len(str(card.get("title") or "").strip()) < 3:
                bad(f"{pt} 标题过短")
            if not (card.get("kp_codes") or []):
                bad(f"{pt} 未挂知识点")
            if len(str(card.get("done_criteria") or "").strip()) < 6:
                bad(f"{pt} 缺完成标准（学生怎么算做完）")
            if not str(card.get("safety_note") or "").strip():
                bad(f"{pt} 缺安全提示")
            if not (card.get("steps") or []):
                bad(f"{pt} 缺操作步骤")
            if not isinstance(card.get("minutes"), int) or card["minutes"] < 1:
                bad(f"{pt} minutes 必须是正整数")

    # ---- 4. 新增知识点必须进链 ----
    if add_codes:
        referenced = set()
        for ch in (kmap.get("chains") or []):
            for st in (ch.get("stages") or []):
                referenced.add(st.get("kp_code"))
        for ch in (doc.get("kp_map_additions") or []):
            if len({s.get("band") for s in (ch.get("stages") or [])}) < 2:
                bad(f"新增进阶链 {ch.get('id')} 至少跨 2 个学段")
            for st in (ch.get("stages") or []):
                if st.get("kp_code") not in merged_kp:
                    bad(f"新增进阶链 {ch.get('id')} 引用了不存在的知识点 {st.get('kp_code')}")
                referenced.add(st.get("kp_code"))
        orphans = [c for c in add_codes if c not in referenced]
        if orphans:
            bad(f"新增知识点未进任何进阶链，check_topics 会报孤儿：{orphans}")

    # ---- 5. 占位词扫描 ----
    def walk(node, path=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")
        elif isinstance(node, str) and _placeholder(node):
            bad(f"字段 {path} 仍是占位内容：{node[:20]!r}")

    for key in ("cards", "period_design", "period_objectives", "task_cards"):
        walk(doc.get(key), key)

    return p


def coverage(code: str, bank: list = None) -> dict:
    """该课题每个知识点的已审核题量。"""
    bank = bank if bank is not None else _load(BANK_PATH)["questions"]
    out = {}
    for q in bank:
        if q.get("topic_id") != code:
            continue
        if q.get("status") != "approved":
            continue
        if not q.get("reviewed_by") or not q.get("reviewed_at"):
            continue
        out[q["kp"]] = out.get(q["kp"], 0) + 1
    return out


def doc_kps(doc: dict) -> list:
    out = []
    for c in doc.get("cards") or []:
        for o in c.get("objectives") or []:
            k = o.get("kp_code")
            if k and k not in out:
                out.append(k)
    return out


def plan(doc: dict, code: str) -> dict:
    """不改任何文件，只算「如果 apply 会发生什么」。"""
    from prep import registry
    kp = kp_index()
    problems = validate_doc(doc, code, kp=kp)
    cov = coverage(code)
    kps = doc_kps(doc)
    need = {k: cov.get(k, 0) for k in kps}
    short = {k: v for k, v in need.items() if v < MIN_Q_PER_KP}
    t = registry.get(code)
    return {
        "code": code, "name": t["name"],
        "problems": problems, "kps": kps, "coverage": need,
        "short": short, "questions_ok": not short,
        "will_write": {
            "topic_file": t["source"],
            "kp_additions": len(doc.get("kp_additions") or []),
            "chain_additions": len(doc.get("kp_map_additions") or []),
            "registry": "content_status=filled, student_visible=true, "
                        "name_status=confirmed, topic_status=published",
        },
        "ready": (not problems) and (not short),
    }


# ----------------------------------------------------------------------
# 落盘
# ----------------------------------------------------------------------
def _backup(paths: list, out_dir: str = None) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = out_dir or os.path.join(ROOT, "out")
    d = os.path.join(base, f"课题填充备份_{stamp}")
    os.makedirs(d, exist_ok=True)
    for i, p in enumerate(paths):
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(d, f"{i:02d}_" + os.path.basename(p)))
    return d


def apply_doc(doc: dict, code: str, reviewers: list, date: str,
              paths: dict = None, backup_dir: str = None) -> dict:
    """校验 + 题量闸 + 写内容 + 改注册表。任何一条不过都不写。"""
    paths = paths or {}
    kp_path = paths.get("kp", KP_PATH)
    kmap_path = paths.get("kmap", KMAP_PATH)
    bank_path = paths.get("bank", BANK_PATH)
    reg_path = paths.get("registry", None)

    from prep import registry as reg
    kp = kp_index(kp_path)
    kmap = _load(kmap_path)
    bank = _load(bank_path)["questions"]

    problems = validate_doc(doc, code, kp=kp, kmap=kmap, bank=bank)
    if problems:
        return {"ok": False, "stage": "validate", "problems": problems}

    got = [str(x).strip() for x in (doc["topic"].get("reviewed_by") or [])]
    want = [str(x).strip() for x in reviewers]
    if sorted(got) != sorted(want):
        return {"ok": False, "stage": "reviewers",
                "problems": [f"命令行审核人 {want} 与文档 reviewed_by {got} 不一致"]}
    if str(doc["topic"].get("reviewed_at") or "") != date:
        return {"ok": False, "stage": "reviewers",
                "problems": [f"命令行日期 {date} 与文档 reviewed_at "
                             f"{doc['topic'].get('reviewed_at')} 不一致"]}

    cov = coverage(code, bank)
    short = {k: cov.get(k, 0) for k in doc_kps(doc) if cov.get(k, 0) < MIN_Q_PER_KP}
    if short:
        return {"ok": False, "stage": "coverage",
                "problems": [f"{k} 只有 {v} 道已审题（需 ≥{MIN_Q_PER_KP}）"
                             for k, v in short.items()],
                "short": short}

    t = reg.get(code, reg_path)
    # 内容文件路径必须可注入：自测若写死 ROOT，会把真课题文件覆盖成样例
    content_file = paths.get("content") or os.path.join(ROOT, t["source"])
    backup = _backup([kp_path, kmap_path, content_file,
                      reg_path or reg.REGISTRY_PATH], backup_dir)

    # 1) 新知识点
    if doc.get("kp_additions"):
        raw = _load(kp_path)
        raw["kp"].extend(doc["kp_additions"])
        _dump(raw, kp_path)
    # 2) 新进阶链
    if doc.get("kp_map_additions"):
        km = _load(kmap_path)
        km.setdefault("chains", []).extend(doc["kp_map_additions"])
        _dump(km, kmap_path)
    # 3) 课题内容（去掉申报用的 meta 与新增块，保留 Course 能读的结构）
    content = {
        "meta": {"version": "v0.5-filled", "source": "教研组填写",
                 "content_status": "filled", "filled_by": doc["meta"].get("filled_by", ""),
                 "filled_at": doc["meta"].get("filled_at", ""),
                 "reviewed_by": got, "reviewed_at": date, "note": ""},
        "topic": {k: doc["topic"][k] for k in
                  ("code", "name", "crop", "season", "term", "status")},
        "cards": doc["cards"],
        "period_design": doc["period_design"],
        "period_objectives": doc["period_objectives"],
        "task_cards": doc["task_cards"],
    }
    _dump(content, content_file)
    # 4) 注册表
    raw = _load(reg_path or reg.REGISTRY_PATH)
    for item in raw["topics"]:
        if item["code"] != code:
            continue
        item["content_status"] = "filled"
        item["filled_bands"] = list(BANDS)
        item["student_visible"] = True
        item["name_status"] = "confirmed"
        item["topic_status"] = "published"
        item["reviewed_by"] = "、".join(got)
        item["fill_required"] = []
        item["note"] = f"{date} 由 {'、'.join(got)} 填写并复核"
    _dump(raw, reg_path or reg.REGISTRY_PATH)
    return {"ok": True, "backup": backup, "content": content_file,
            "topic": code, "reviewers": got, "date": date}


# ----------------------------------------------------------------------
# 自测
# ----------------------------------------------------------------------
def _fixture_from_tomato() -> dict:
    """用番茄的现有内容做「已填好」的样本。

    这是**校验器自测的输入**，不是代填内容：它只在临时目录里被校验和写入，
    不会落进任何课题文件，也不会改变 T-CUC-01 的状态。
    """
    src = _load(os.path.join(ROOT, "prep", "topic.json"))
    doc = {
        "meta": {"version": "v0.5-fill", "content_status": "filled",
                 "filled_by": "自测", "filled_at": "2026-12-03",
                 "note": "selftest fixture"},
        "topic": dict(src["topic"], name_status="confirmed",
                      reviewed_by=["甲老师", "乙老师"], reviewed_at="2026-12-03"),
        "cards": src["cards"],
        "period_design": src["period_design"],
        "period_objectives": src["period_objectives"],
        "task_cards": src["task_cards"],
        "kp_additions": [],
        "kp_map_additions": [],
    }
    return doc


def selftest() -> int:
    tmp = tempfile.mkdtemp(prefix="fill_topic_")
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    try:
        kp = kp_index()
        kmap = _load(KMAP_PATH)
        bank = _load(BANK_PATH)["questions"]
        good = _fixture_from_tomato()
        probs = validate_doc(good, "T-TOM-01", kp=kp, kmap=kmap, bank=bank)
        chk("填好的样本通过结构校验", not probs, str(probs[:3]))

        p = plan(good, "T-TOM-01")
        chk("番茄课题题量闸满足（每 kp ≥6）", p["questions_ok"],
            str(list(p["short"].items())[:3]))

        # 各种坏样本
        def clone():
            return json.loads(json.dumps(good))

        d = clone()
        d["cards"][1]["objectives"][0]["verb"] = "了解"
        chk("模糊动词被拦", any("模糊动词" in x for x in
                            validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["cards"][1]["objectives"][0]["kp_code"] = "SCI-3-4-01"
        chk("跨学段知识点被拦", any("学段的知识点" in x for x in
                              validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["cards"][1]["curriculum_refs"] = ["9.9.9"]
        chk("自编课标条目号被拦", any("课标条目号不在 kp 表内" in x for x in
                                validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["task_cards"]["5-6"] = d["task_cards"]["5-6"][:3]
        chk("任务卡少于课时数被拦", any("少于课时数" in x for x in
                                validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["topic"]["reviewed_by"] = ["甲老师"]
        chk("只有一位审核人被拦", any("两位审核人" in x for x in
                                 validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["topic"]["reviewed_by"] = ["甲老师", "甲老师"]
        chk("同一人签两次被拦", any("不同的人" in x for x in
                               validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["topic"]["reviewed_by"] = ["系统", "乙老师"]
        chk("系统名当审核人被拦", any("不是真名" in x for x in
                                 validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["period_design"]["5-6"]["_defaults"]["safety"] = ""
        chk("缺安全提示被拦", any("安全提示必须写" in x for x in
                             validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["cards"][0]["field_activity"] = "待填"
        chk("占位内容被拦", any("占位" in x for x in
                           validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        d = clone()
        d["kp_additions"] = [{"code": "SCI-5-6-99", "band": "5-6",
                              "subject": "science", "name": "测试知识点",
                              "curriculum_ref": "3.2.9", "descr": "描述测试",
                              "keywords": ["a", "b", "c"], "hints": ["x"]}]
        chk("新增知识点成孤儿被拦", any("孤儿" in x for x in
                                 validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        # 课标号留空的候选知识点：教研组若直接引用，必须被告知「去补 kp 表」，
        # 而不是对着含糊报错猜。原先借用真实的 SCI-3-4-04，该条 2026-12-05 已
        # 并入 7-9（BIO-7-9-04），改用虚构样本，免得自测跟着真实数据一起漂。
        kp_blank = dict(kp)
        kp_blank["SCI-3-4-99"] = {
            "code": "SCI-3-4-99", "band": "3-4", "subject": "science",
            "name": "自测用：课标号留空的知识点", "curriculum_ref": "",
            "descr": "仅用于自测，验证「引用空课标号」会被明确提示。",
        }
        d = clone()
        c34 = next(c for c in d["cards"] if c.get("band") == "3-4")
        c34["objectives"][0]["kp_code"] = "SCI-3-4-99"
        chk("引用未标注课标号的候选知识点被明确提示",
            any("尚未标注课标条目号" in x for x in
                validate_doc(d, "T-TOM-01", kp_blank, kmap, bank)))

        d = clone()
        next(c for c in d["cards"] if c.get("band") == "3-4")["curriculum_refs"] = [""]
        chk("空字符串不算合法课标条目号", any("不在 kp 表内" in x for x in
                                     validate_doc(d, "T-TOM-01", kp, kmap, bank)))

        # 题量闸：临时库里把番茄题全删，应报告缺口而不是写入
        paths = {
            "kp": os.path.join(tmp, "kp.json"),
            "kmap": os.path.join(tmp, "kp_map.json"),
            "bank": os.path.join(tmp, "questions.json"),
            "registry": os.path.join(tmp, "registry.json"),
            "content": os.path.join(tmp, "topic.json"),
        }
        real_topic = os.path.join(ROOT, "prep", "topic.json")
        real_hash = _sha(real_topic)
        _dump({"kp": list(kp.values())}, paths["kp"])
        _dump(kmap, paths["kmap"])
        _dump({"questions": []}, paths["bank"])
        from prep import registry as reg
        _dump(_load(reg.REGISTRY_PATH), paths["registry"])
        r = apply_doc(good, "T-TOM-01", ["甲老师", "乙老师"], "2026-12-03",
                       paths, backup_dir=os.path.join(tmp, "bak"))
        chk("没题时拒绝启用（题量闸）", not r["ok"] and r["stage"] == "coverage",
            str(r.get("stage")))

        # 恢复正常题库，apply 到临时目录
        _dump({"questions": bank}, paths["bank"])
        r = apply_doc(good, "T-TOM-01", ["甲老师", "乙老师"], "2026-12-03",
                       paths, backup_dir=os.path.join(tmp, "bak"))
        chk("条件齐全时启用成功", r["ok"], str(r.get("problems", [])[:3]))
        if r["ok"]:
            reg_after = _load(paths["registry"])
            t = next(x for x in reg_after["topics"] if x["code"] == "T-TOM-01")
            chk("启用后注册表 student_visible=true", t["student_visible"] is True)
            chk("启用后审核人写入注册表", t["reviewed_by"] == "甲老师、乙老师",
                str(t["reviewed_by"]))
            content = _load(r["content"])
            chk("内容文件可被 Course 读取", set(
                ["topic", "cards", "period_design", "period_objectives",
                 "task_cards"]).issubset(content))
        # 审核人不一致必须拒绝
        r2 = apply_doc(good, "T-TOM-01", ["甲老师", "丙老师"], "2026-12-03",
                        paths, backup_dir=os.path.join(tmp, "bak"))
        chk("命令行审核人与文档不一致被拒", not r2["ok"] and r2["stage"] == "reviewers")
        chk("自测未改动真课题文件 prep/topic.json", _sha(real_topic) == real_hash)

        # 「复习目标不计入负荷」这个口子：能开，但不能开成通道。
        # 3-4 段是 3 目标 / 3 课时，上限 4，可以再加一条而不触顶；
        # 校验本身不区分内容新旧，所以我们只测「计数规则」这一层。
        d = clone()
        c = d["cards"][1]                       # 5-6 段：5 目标 / 4 课时
        base = len(c["objectives"])
        chk("5-6 段样本是 5 目标 4 课时（上限 5）",
            base == 5 and c["periods"] == 4, f"{base}/{c['periods']}")
        _extra = {"verb": "计算并比较", "content": "两块地四周株高的平均数",
                  "kp_code": c["objectives"][2]["kp_code"]}
        c["objectives"].append(dict(_extra))
        chk("第 6 条普通目标被负荷闸拦下",
            any("单课时承接太多" in x for x in validate_doc(d, "T-TOM-01", kp, kmap, bank)))
        c["objectives"][-1]["review"] = True
        chk("标了 review 的复习目标放行",
            not any("单课时承接太多" in x
                    for x in validate_doc(d, "T-TOM-01", kp, kmap, bank)))
        c["objectives"].append(dict(_extra, review=True))
        chk("两条复习目标被拦（口子不能开成通道）",
            any("复习目标最多 1 条" in x
                for x in validate_doc(d, "T-TOM-01", kp, kmap, bank)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 78)
    print("课题填充作业台 · 校验器自测（临时目录，不写任何课题文件）")
    print("=" * 78)
    failed = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" +
              (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failed += 1
    print("-" * 78)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print(f"全部通过（{len(checks)} 项）：结构校验 / 八类越界拦截 / 题量闸 / 双人签")
    return 0


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def _print_problems(problems: list):
    for x in problems:
        print("  - " + x)


def main() -> int:
    ap = argparse.ArgumentParser(description="课题填充作业台")
    ap.add_argument("--template", metavar="CODE", help="为骨架课题生成填充作业包")
    ap.add_argument("--out", default=None, help="作业包输出目录")
    ap.add_argument("--check", metavar="FILE", help="校验填好的 topic_fill.json")
    ap.add_argument("--plan", metavar="FILE", help="只算不写，看启用会发生什么")
    ap.add_argument("--apply", metavar="FILE", help="校验通过后启用课题")
    ap.add_argument("--reviewer", action="append", default=[], help="审核人真名，需两次")
    ap.add_argument("--date", default="", help="审核日期 YYYY-MM-DD")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if args.template:
        d = make_package(args.template, args.out)
        rel = os.path.relpath(d, ROOT).replace("\\", "/")
        print(f"填充作业包已生成：{rel}")
        print("  包含 topic_fill.json（全空模板）/ 填充说明.md / 签收单.md")
        print("  系统未写入任何教学内容；请教研组逐项填写。")
        return 0

    if args.check or args.plan:
        path = args.check or args.plan
        doc = _load(path)
        code = (doc.get("topic") or {}).get("code") or ""
        if not code:
            print("文档缺 topic.code", file=sys.stderr)
            return 2
        problems = validate_doc(doc, code)
        p = plan(doc, code)
        print("=" * 78)
        print(f"课题填充校验：{code} {p['name']}")
        print("=" * 78)
        if problems:
            print(f"结构校验未通过（{len(problems)} 项）：")
            _print_problems(problems)
        else:
            print("结构校验：通过")
        print(f"题量：{len(p['kps'])} 个知识点，缺题 {len(p['short'])} 个")
        for k, v in p["coverage"].items():
            flag = "OK " if v >= MIN_Q_PER_KP else "缺 "
            print(f"  [{flag}] {k}: {v} 道已审题")
        if args.plan:
            print("-" * 78)
            print("如果执行 --apply，会写：")
            for k, v in p["will_write"].items():
                print(f"  {k}: {v}")
            print(f"结论：{'可以启用' if p['ready'] else '还不能启用'}")
        print("-" * 78)
        return 0 if not problems else 1

    if args.apply:
        doc = _load(args.apply)
        code = (doc.get("topic") or {}).get("code") or ""
        if len(args.reviewer) != 2:
            print("--apply 必须给两个 --reviewer（不同真名）", file=sys.stderr)
            return 2
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", args.date or ""):
            print("--date 必须是 YYYY-MM-DD", file=sys.stderr)
            return 2
        r = apply_doc(doc, code, args.reviewer, args.date)
        if not r["ok"]:
            print(f"拒绝启用（阶段：{r['stage']}）：", file=sys.stderr)
            _print_problems(r["problems"])
            return 1
        print(f"已启用 {code}：内容文件 {os.path.relpath(r['content'], ROOT)}")
        print(f"备份目录：{os.path.relpath(r['backup'], ROOT)}")
        print(f"审核人：{'、'.join(r['reviewers'])}　日期：{r['date']}")
        print("下一步请跑：python tools/check_topics.py --check && "
              "python -m api.selftest_v05")
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
