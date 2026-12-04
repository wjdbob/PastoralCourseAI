# -*- coding: utf-8 -*-
"""候选题审核作业包：导出 → 回收校验 → 合并预案 → 可选写回。

    python tools/review_queue_sheet.py --export          # 出 97 道审核表（xlsx + md）
    python tools/review_queue_sheet.py --import out/题目审核作业包/候选97道审核表.xlsx
    python tools/review_queue_sheet.py --import ... --write          # 把结论写进队列留痕
    python tools/review_queue_sheet.py --import ... --apply-bank --ack-c17
    python tools/review_queue_sheet.py --selftest        # 回收校验器自测

**为什么要有这个工具**：v0.5 的审核队列只能一题一题在页面上点，教研组 97 道题
点不完。这个工具把队列导出成一张表，让他们像改作业一样批完，再把结论收回来。

**三条硬规矩**：
1. 不代填。「同意通过 / 驳回」必须由审核人自己填，`--import` 只读不写结论。
2. 不代签。审核人必须是真名，`示例 / 系统 / 教研组 / bootstrap` 一律拒收；
   驳回必须写理由。
3. 默认不写回主题库。`--apply-bank` 必须同时给 `--ack-c17`，
   而且要求 97 道全部有结论、没有「待定」。写回前自动备份并留合并清单。

**与 C17 的关系**：写回不等于重开 C17。只要每一道都是真名审核，
合并后仍是「全部已实名」，C17 依旧闭合。真正会重开 C17 的是上一轮的
`add_questions_round2.py --apply`——它把 `bootstrap:v0.1` 一起写进去。
本工具走审核表，写回时带真人姓名与时间，所以 `assess/queue.py` 的
「主题库必须 107 道」不变式改为「107 + 合并清单里的条数」。
"""
from __future__ import annotations

import argparse
import collections
import datetime
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

CAND = os.path.join(ROOT, "assess", "candidates_round2.json")
BANK = os.path.join(ROOT, "assess", "questions.json")
QUEUE_LOG = os.path.join(ROOT, "assess", "review_queue.jsonl")
MANIFEST = os.path.join(ROOT, "assess", "bank_merge.json")
OUT_DIR = os.path.join(ROOT, "out", "题目审核作业包")

COLS = ["编号", "学段", "知识点", "归属课题", "题型", "题干", "选项", "答案", "错项诊断",
        "结论", "审核人真名", "驳回理由", "来源"]
APPROVE = ("同意通过", "通过", "approve", "approved")
REJECT = ("驳回", "不通过", "reject", "rejected")
PENDING = ("", "待定", "pending", "未审")
ACK_TEXT = "确认写回主题库"


def _topic_codes() -> list:
    """注册表里的全部课题编码。归属只能取这些值，不接受自由文本。"""
    from prep import registry
    return [t["code"] for t in registry.topics()]


def _topic_bands() -> dict:
    from prep import registry
    return {t["code"]: list(t.get("bands") or []) for t in registry.topics()}


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(obj, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _opts_text(q: dict) -> str:
    return "；".join(f"{o['key']}.{o['text']}" for o in (q.get("options") or []))


def _ans_text(q: dict) -> str:
    return "、".join(str(x) for x in (q.get("answer") or []))


def _diag_text(q: dict) -> str:
    return "；".join(f"{k}:{v}" for k, v in (q.get("distractor_diag") or {}).items())


def _origin_text(q: dict) -> str:
    """题目来历：单包导出时留空，合并包（如黄瓜开课总表）显示批次。

    只作审读参考——同样是「待审」，新出的题没有先例，复用题已在别处出过一轮，
    教研组看这一列决定花多少力气。
    """
    return q.get("origin_batch") or ""


# ----------------------------------------------------------------------
# 导出
# ----------------------------------------------------------------------
def export(out_dir: str = None, make_xlsx: bool = True, topic: str = None,
           cand_path: str = None, title: str = None) -> dict:
    """出审核作业包。

    topic 只用于「整批预填归属课题」——一次为某个课题审题时省掉逐行填。
    预填是操作者的选择，不是系统替人下的结论：题干写着别的作物时仍须改或驳回。

    cand_path 指向别的候选包时（如黄瓜 33 道），题包自带的 topic_id 会预填到归属列——
    那不是默认值，是出题时就定好的归属；教研组仍可改。
    """
    path = cand_path or CAND
    rows = _load(path)
    n = len(rows)
    src_name = ("round2 增量包" if path == CAND
                else ("黄瓜开课总表题包" if "total" in os.path.basename(path)
                      else ("黄瓜课题增量包" if "cucumber" in path
                            else os.path.basename(path))))
    base = title or f"候选{n}道审核表"
    d = out_dir or OUT_DIR
    os.makedirs(d, exist_ok=True)
    xlsx_path = os.path.join(d, base + ".xlsx")
    md_path = os.path.join(d, base + ".md")

    if topic:
        codes = _topic_codes()
        if topic not in codes:
            raise ValueError(f"未知课题 {topic}，可选：{'、'.join(codes)}")

    if make_xlsx:
        try:
            import openpyxl
            from openpyxl.styles import Alignment, Font, PatternFill
            from openpyxl.worksheet.datavalidation import DataValidation

            wb = openpyxl.Workbook()
            note = wb.active
            note.title = "0-填写说明"
            for line in [
                [f"候选题目审核表（{n} 道，来自{src_name}，未实名）"],
                ["怎么填：J 列结论选「同意通过 / 驳回 / 待定」；同意或驳回都要在 K 列写审核人真名。"],
                ["驳回必须在 L 列写理由；「待定」可以留空，但合并前必须清零。"],
                ["D 列「归属课题」必须填：题库按课题隔离组卷，填错等于这道题白审。"],
                ["  选填值来自 prep/topics/registry.json 的 8 个课题编码；留空会被拒收。"],
                ["  题干写着番茄的题不要派给黄瓜/叶菜：内容对不上，学生一看就知道不是自己那块地。"],
                ["M 列「来源」只作参考：合并包里标了这批题来自哪个增量包，不影响填写。"],
                ["真名必须本人填写：示例 / 系统 / 教研组 / bootstrap 一律拒收。"],
                ["回收：python tools/review_queue_sheet.py --import 本文件"],
                ["写回：python tools/review_queue_sheet.py --import 本文件 --apply-bank --ack-c17"],
                ["注意：写回会改 assess/questions.json；不写回则题库仍是 107 道。"],
            ]:
                note.append(line)
            note.column_dimensions["A"].width = 118

            ws = wb.create_sheet("1-待审核")
            ws.append(COLS)
            for q in rows:
                ws.append([q["id"], q["band"], q["kp"],
                           q.get("topic_id") or topic or "", q.get("type", ""),
                           q.get("stem", ""), _opts_text(q), _ans_text(q),
                           _diag_text(q), "", "", "", _origin_text(q)])
            head = PatternFill("solid", fgColor="E1F5EE")
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = head
            widths = [14, 9, 18, 14, 9, 56, 62, 10, 62, 14, 18, 36, 14]
            for i, w in enumerate(widths, start=1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
            for r in range(2, ws.max_row + 1):
                for col in (6, 7, 9):
                    ws.cell(row=r, column=col).alignment = Alignment(wrap_text=True, vertical="top")
            ws.freeze_panes = "F2"
            ws.auto_filter.ref = f"A1:M{ws.max_row}"

            dv = DataValidation(type="list", formula1='"同意通过,驳回,待定"', allow_blank=True)
            dv.error = "请选择：同意通过 / 驳回 / 待定"
            dv.errorTitle = "结论不合法"
            ws.add_data_validation(dv)
            dv.add(f"J2:J{ws.max_row}")

            dt = DataValidation(type="list",
                                formula1='"' + ",".join(_topic_codes()) + '"',
                                allow_blank=True)
            dt.error = "只能填注册表里的课题编码"
            dt.errorTitle = "归属课题不合法"
            ws.add_data_validation(dt)
            dt.add(f"D2:D{ws.max_row}")
            wb.save(xlsx_path)
        except ImportError:
            make_xlsx = False

    lines = [f"# 候选题目审核表（{n} 道）", "",
             "> 由 `tools/review_queue_sheet.py --export` 生成。",
             "> 结论列留空，等教研组逐条填；系统不预填、不代签。",
             "> 「归属课题」列必须填，题库按课题隔离组卷；留空会被拒收。", "",
             "| 编号 | 学段 | 知识点 | 归属课题 | 题型 | 题干 | 答案 | 结论 | 审核人 | 理由 | 来源 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for q in rows:
        stem = (q.get("stem") or "").replace("|", "／")
        lines.append(f"| {q['id']} | {q['band']} | {q['kp']} | "
                     f"{q.get('topic_id') or topic or ''} | {q.get('type','')} | "
                     f"{stem} | {_ans_text(q)} |  |  |  | {_origin_text(q)} |")
    lines += ["", "## 明细（含选项与错项诊断）", ""]
    for q in rows:
        lines += [f"### {q['id']}（{q['band']} · {q['kp']}）", "",
                  q.get("stem", ""), "",
                  "选项：" + _opts_text(q), "",
                  "答案：" + _ans_text(q), "",
                  "错项诊断：" + (_diag_text(q) or "—"), ""]
    with io.open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    readme = f"""# 题目审核作业包

> {n} 道候选题来自{src_name}，**尚未写回主题库**，主题库仍是 107 道全实名。

## 文件

- `{base}.xlsx`：逐条填结论 / 真名 / 理由（推荐用这个）。
- `{base}.md`：同样内容的可读版本，含选项与错项诊断。
- 本说明。

## 怎么审

1. **先填「归属课题」**（D 列）。题库按课题隔离组卷：一道题标成番茄，黄瓜课题就永远拿不到它。
   可选值是 `prep/topics/registry.json` 里的 8 个编码，留空会被拒收。
   题干写着「番茄花」「番茄整枝」的，不要派给黄瓜/叶菜——内容对不上，学生一眼就知道不是自己那块地。
2. 再看「答案」和「错项诊断」——这两列是判质量的依据，错项诊断要说得通。
3. 结论选「同意通过 / 驳回 / 待定」；同意和驳回都必须填真名。
4. 驳回必须写理由：题干有歧义、答案不对、超纲、和学段不符，写清是哪一种。
5. 拿不准就填「待定」，不要硬选——合并前会把待定算作阻塞。

## 一次只开一个课题时

```bash
python tools/review_queue_sheet.py --export --topic T-CUC-01
```

整批预填 D 列。这只是默认值，不是替你下的结论：遇到别的作物语境的题，仍要改或驳回。

## 回收

```bash
# 只看校验结果，不写任何文件
python tools/review_queue_sheet.py --import out/题目审核作业包/候选97道审核表.xlsx

# 把结论写进队列留痕（不动主题库）
python tools/review_queue_sheet.py --import out/题目审核作业包/候选97道审核表.xlsx --write

# 写回主题库（会改 assess/questions.json，先备份）
python tools/review_queue_sheet.py --import out/题目审核作业包/候选97道审核表.xlsx \\
    --apply-bank --ack-c17
```

## 写回对 C17 的影响

只要每题都是真名审核，写回后仍是「全部已实名」，C17 不会重开。
`--apply-bank` 会在 `out/审核合并备份/` 留一份题库副本，
并在 `assess/bank_merge.json` 记下合并了哪些题、谁审的、什么时候、归哪个课题。

## 边界

- 本工具不判断题目质量，只校验「有没有人负责、归哪个课题」。
- 归属课题由人填，系统只校验它在注册表里；**不会替你猜**。旧版表没有这一列，回收时会被拒，
  请用新版 `--export` 重新出表。
- 待定为 0 才能合并；只要还有待定，题库不动。
- 驳回的题不会写回，也不会被删——留在候选包里等下一轮。
"""
    # 合并包（如黄瓜开课总表）才有的段落：这批题由哪些批次拼成、归属为什么是钉死的
    if rows and all(q.get("origin_batch") for q in rows):
        cnt = collections.Counter(q["origin_batch"] for q in rows)
        tcode = rows[0].get("topic_id") or ""
        desc = {"新出": "按课题语境新写，没有先例，建议逐字看",
                "round2复用": "取自 round2 增量包，题面不带作物语境",
                "round3复用": "取自 round3 增量包，题面不带作物语境"}
        tbl = "\n".join(f"| {k} | {cnt[k]} | {desc[k]} |"
                        for k in desc if cnt.get(k))
        readme = readme.replace("## 怎么审", f"""## 这批题从哪来

| 来源 | 道数 | 说明 |
|---|---|---|
{tbl}

合起来 {len(rows)} 道，已按知识点配额配好，归属全部预填 `{tcode}`。
这是开课配额算出来的，不是随手派的：**一道题只有一个课题归属**，
借给这个课题就归不了别的课题——所以别批次要用同一道题，得另想增量。

## 怎么审""", 1)

    readme_name = "README.md" if os.path.abspath(path) == os.path.abspath(CAND) \
        else f"README_{base}.md"
    with io.open(os.path.join(d, readme_name), "w", encoding="utf-8", newline="\n") as f:
        f.write(readme)

    return {"xlsx": xlsx_path if make_xlsx else None, "md": md_path, "count": len(rows)}


# ----------------------------------------------------------------------
# 回收
# ----------------------------------------------------------------------
def read_sheet(path: str) -> list:
    """读 xlsx 或 csv，返回 [{qid, verdict, by, note, topic}]。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = None
        for name in wb.sheetnames:
            if "待审核" in name or "补签" in name:
                ws = wb[name]
                break
        if ws is None:
            ws = wb[wb.sheetnames[-1]]
        head, head_row = None, 0
        for r, row in enumerate(ws.iter_rows(min_row=1, max_row=6, values_only=True), start=1):
            vals = [str(x or "").strip() for x in row]
            if "编号" in vals and "结论" in vals:
                head, head_row = vals, r
                break
        if head is None:
            raise ValueError("表里找不到含「编号」「结论」的表头行")
        idx = {name: head.index(name) for name in COLS if name in head}
        out = []
        for row in ws.iter_rows(min_row=head_row + 1, values_only=True):
            vals = ["" if x is None else str(x).strip() for x in row]
            if len(vals) < len(head):
                vals += [""] * (len(head) - len(vals))
            qid = vals[idx["编号"]] if "编号" in idx else ""
            if not qid:
                continue
            out.append({
                "qid": qid,
                "verdict": vals[idx["结论"]] if "结论" in idx else "",
                "by": vals[idx["审核人真名"]] if "审核人真名" in idx else "",
                "note": vals[idx["驳回理由"]] if "驳回理由" in idx else "",
                "topic": vals[idx["归属课题"]] if "归属课题" in idx else "",
                "has_topic_col": "归属课题" in idx,
            })
        return out
    if ext in (".csv", ".txt"):
        import csv
        with io.open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        return [{"qid": (r.get("编号") or "").strip(),
                 "verdict": (r.get("结论") or "").strip(),
                 "by": (r.get("审核人真名") or "").strip(),
                 "note": (r.get("驳回理由") or "").strip(),
                 "topic": (r.get("归属课题") or "").strip(),
                 "has_topic_col": "归属课题" in (r or {})} for r in rows]
    raise ValueError(f"不支持的表格式：{ext}（用 xlsx 或 csv）")


def normalize(verdict: str) -> str:
    v = (verdict or "").strip()
    if v in APPROVE:
        return "approve"
    if v in REJECT:
        return "reject"
    if v in PENDING or not v:
        return "pending"
    return "invalid"


def validate_rows(rows: list, candidates: list = None) -> tuple:
    """返回 (decisions, problems)。decisions 只含 approve/reject。

    已审的行必须标明「归属课题」：题库按 topic_id 严格隔离组卷，缺了这一项，
    题目即使审过也组不进任何一个新课题的卷子——等于白审。
    """
    from assess.queue import _is_real_name

    cand = candidates if candidates is not None else _load(CAND)
    valid = {q["id"]: q for q in cand}
    codes = set(_topic_codes())
    bands = _topic_bands()
    decisions, problems, seen = {}, [], set()
    missing_col_reported = False
    for i, r in enumerate(rows, start=2):
        qid = r["qid"]
        if qid in seen:
            problems.append(f"第 {i} 行编号重复：{qid}")
            continue
        seen.add(qid)
        if qid not in valid:
            problems.append(f"第 {i} 行编号不在候选包：{qid}")
            continue
        act = normalize(r["verdict"])
        if act == "invalid":
            problems.append(f"{qid} 结论非法：{r['verdict']!r}")
            continue
        if act == "pending":
            continue
        if not _is_real_name(r["by"]):
            problems.append(f"{qid} 的审核人不是真名：{r['by']!r}")
            continue
        if act == "reject" and not (r["note"] or "").strip():
            problems.append(f"{qid} 驳回但没写理由")
            continue
        topic = (r.get("topic") or "").strip()
        if not topic:
            if r.get("has_topic_col") is False and not missing_col_reported:
                problems.append("表里没有「归属课题」列：请用新版 "
                                "--export 重新出表，旧表无法确定题目归哪个课题")
                missing_col_reported = True
            else:
                problems.append(f"{qid} 已审但没填「归属课题」")
            continue
        if topic not in codes:
            problems.append(f"{qid} 的归属课题不在注册表：{topic!r}")
            continue
        band = valid[qid].get("band")
        if bands.get(topic) and band and band not in bands[topic]:
            problems.append(f"{qid} 是 {band} 学段，但课题 {topic} 不含该学段")
            continue
        decisions[qid] = {"action": act, "by": r["by"].strip(),
                          "note": (r["note"] or "").strip(), "topic": topic}
    return decisions, problems


def summary(rows: list, decisions: dict) -> dict:
    total = len(rows)
    appr = sum(1 for d in decisions.values() if d["action"] == "approve")
    rej = sum(1 for d in decisions.values() if d["action"] == "reject")
    by, topics = {}, {}
    for d in decisions.values():
        by[d["by"]] = by.get(d["by"], 0) + 1
        if d["action"] == "approve":
            t = d.get("topic") or "（未填）"
            topics[t] = topics.get(t, 0) + 1
    return {"total": total, "approve": appr, "reject": rej,
            "pending": total - appr - rej, "reviewers": by, "topics": topics}


def plan(decisions: dict, s: dict, bank_path: str = None,
         manifest_path: str = None) -> dict:
    bank = _load(bank_path or BANK)["questions"]
    mp = manifest_path or MANIFEST
    manifest = _load(mp) if os.path.exists(mp) else None
    already = len(manifest["applied"]) if manifest else 0
    return {
        "bank_now": len(bank) - already,
        "bank_after": len(bank) - already + s["approve"],
        "approve": s["approve"], "reject": s["reject"], "pending": s["pending"],
        "ready": s["pending"] == 0 and s["approve"] > 0,
        "reviewers": s["reviewers"],
    }


def write_log(decisions: dict, dry: bool = True, path: str = None) -> dict:
    """把结论写进队列留痕。dry=True 只算不写。

    页面审核队列只装 round2 的 97 道。合并包（如黄瓜开课总表）里有借自
    round3 和黄瓜包的题，它们从没进过队列，`act()` 会抛「不在候选队列」。
    那不是错误——那些题的签字以 `assess/bank_merge.json` 为准，
    这里单独归一类，别让 64 条正常情况伪装成 64 条失败。
    """
    from assess import queue as q
    queue_ids = {c["id"] for c in q.load_candidates()}
    written, outside, errors = [], [], []
    for qid, d in decisions.items():
        if qid not in queue_ids:
            outside.append(qid)
            continue
        try:
            q.act(d["action"], [qid], d["by"], d["note"], path=path, dry=dry)
        except (ValueError, KeyError) as e:
            errors.append(f"{qid}: {e}")
        else:
            written.append(qid)
    return {"written": written, "outside": outside, "errors": errors}


def apply_bank(decisions: dict, s: dict, ack: str, bank_path: str = None,
               out_dir: str = None, manifest_path: str = None,
               cand_path: str = None) -> dict:
    """把 approved 的题合并进主题库，全部带真人姓名与时间。"""
    if ack != ACK_TEXT:
        return {"ok": False, "problems": [f"缺少确认：--ack-c17 {ACK_TEXT}"]}
    if s["pending"]:
        return {"ok": False, "problems": [f"还有 {s['pending']} 道待定，不能合并"]}
    if not s["approve"]:
        return {"ok": False, "problems": ["没有一道同意通过，合并没有意义"]}

    bank_path = bank_path or BANK
    codes = set(_topic_codes())

    # 防御：validate_rows 已拦过，但直接调用时也可能缺归属。
    # 缺了就整批拒绝——绝不用默认值把题塞进某个课题。
    bad_topic = [qid for qid, dec in decisions.items()
                 if dec["action"] == "approve" and dec.get("topic") not in codes]
    if bad_topic:
        return {"ok": False, "problems": [
            f"{len(bad_topic)} 道题没有合法归属课题（如 {bad_topic[0]}），拒绝写回"]}

    bank = _load(bank_path)
    cand = {q["id"]: q for q in _load(cand_path or CAND)}
    no_src = [qid for qid, dec in decisions.items()
              if dec["action"] == "approve" and qid not in cand]
    if no_src:
        return {"ok": False, "problems": [
            f"{len(no_src)} 道题不在候选包里（如 {no_src[0]}）；"
            f"回收时要用 --candidate 指向出表时的同一个题包"]}
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")

    d = out_dir or os.path.join(ROOT, "out", "审核合并备份",
                                datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    shutil.copy2(bank_path, os.path.join(d, "questions_before.json"))

    existing = {q["id"] for q in bank["questions"]}
    added, skipped = [], []
    for qid, dec in decisions.items():
        if dec["action"] != "approve":
            continue
        if qid in existing:
            skipped.append(qid)
            continue
        src = cand[qid]
        item = {k: src.get(k) for k in
                ("id", "band", "kp", "type", "bloom", "tier", "anchor", "est_sec",
                 "stem", "options", "answer", "distractor_diag")}
        item.update({
            "status": "approved",
            "source": src.get("source") or "round2-candidates",
            "merged_from": os.path.basename(cand_path or CAND),
            "topic_id": dec["topic"],
            "reviewed_by": dec["by"], "reviewed_at": stamp,
            "review_note": ("审核表结论：同意通过" +
                            (f"；{dec['note']}" if dec["note"] else "")),
        })
        bank["questions"].append(item)
        added.append(qid)

    _dump(bank, bank_path)
    mp = manifest_path or MANIFEST
    old = _load(mp) if os.path.exists(mp) else {"version": 1, "applied": []}
    for qid in added:
        old["applied"].append({"qid": qid, "by": decisions[qid]["by"],
                               "topic": decisions[qid]["topic"], "at": stamp})
    old["bank_after"] = len(bank["questions"])
    old["source"] = os.path.basename(cand_path or CAND)
    by_topic = {}
    for qid in added:
        t = decisions[qid]["topic"]
        by_topic[t] = by_topic.get(t, 0) + 1
    old["by_topic"] = by_topic
    _dump(old, mp)
    return {"ok": True, "added": added, "skipped": skipped,
            "by_topic": by_topic,
            "bank_after": len(bank["questions"]), "backup": d}


# ----------------------------------------------------------------------
# 自测
# ----------------------------------------------------------------------
def selftest() -> int:
    tmp = tempfile.mkdtemp(prefix="review_sheet_")
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    try:
        d = export(os.path.join(tmp, "pkg"))
        # openpyxl 是可选依赖：云端 CI 不装第三方包，此时应降级成 md 而不是报错
        try:
            import openpyxl  # noqa: F401
            has_xlsx = True
        except ImportError:
            has_xlsx = False
        if has_xlsx:
            chk("导出 xlsx 与 md", bool(d["xlsx"]) and os.path.exists(d["md"]), str(d))
        else:
            chk("无 openpyxl 时降级为 md（不报错）",
                d["xlsx"] is None and os.path.exists(d["md"]), str(d))
        rows = [{"qid": q["id"], "verdict": "", "by": "", "note": "",
                 "topic": "T-CUC-01" if i < 10 else "T-TOM-01",
                 "has_topic_col": True}
                for i, q in enumerate(_load(CAND))]
        chk("导出表 97 行", len(rows) == 97, str(len(rows)))

        # 预填：一次只为某个课题审题时用
        d2 = export(os.path.join(tmp, "pkg_pre"), make_xlsx=False, topic="T-CUC-01")
        md = io.open(d2["md"], encoding="utf-8").read()
        chk("--topic 预填写进作业表", "| T-CUC-01 |" in md)
        try:
            export(os.path.join(tmp, "pkg_bad"), make_xlsx=False, topic="T-XXX-99")
            chk("未知课题预填直接报错", False)
        except ValueError as e:
            chk("未知课题预填直接报错", "未知课题" in str(e))

        appr = dict(rows[0])
        appr.update({"verdict": "同意通过", "by": "王景岱"})
        rej = dict(rows[1])
        rej.update({"verdict": "驳回", "by": "李教研", "note": "题干有歧义"})
        dec, probs = validate_rows([appr, rej])
        chk("合法结论被接收", not probs and len(dec) == 2, str(probs[:2]))
        chk("结论带上归属课题", dec[appr["qid"]]["topic"] == "T-CUC-01", str(dec.get(appr["qid"])))

        bad = dict(rows[2])
        bad.update({"verdict": "同意通过", "by": "教研组"})
        _, p1 = validate_rows([bad])
        chk("系统名当审核人被拒", any("不是真名" in x for x in p1), str(p1))

        bad2 = dict(rows[3])
        bad2.update({"verdict": "驳回", "by": "王景岱", "note": ""})
        _, p2 = validate_rows([bad2])
        chk("驳回无理由被拒", any("没写理由" in x for x in p2), str(p2))

        bad3 = dict(rows[4])
        bad3.update({"verdict": "差不多通过", "by": "王景岱"})
        _, p3 = validate_rows([bad3])
        chk("非法结论被拒", any("结论非法" in x for x in p3), str(p3))

        bad4 = {"qid": "Q34-999", "verdict": "同意通过", "by": "王景岱", "note": "",
                "topic": "T-TOM-01", "has_topic_col": True}
        _, p4 = validate_rows([bad4])
        chk("不存在的编号被拒", any("不在候选包" in x for x in p4), str(p4))

        # 归属课题三道闸：这是本轮修的核心——缺了就白审
        no_topic = dict(rows[5])
        no_topic.update({"verdict": "同意通过", "by": "王景岱", "topic": ""})
        _, p5 = validate_rows([no_topic])
        chk("已审但没填归属课题被拒", any("没填「归属课题」" in x for x in p5), str(p5))

        bad_topic = dict(rows[6])
        bad_topic.update({"verdict": "同意通过", "by": "王景岱", "topic": "T-XXXX-99"})
        _, p6 = validate_rows([bad_topic])
        chk("归属课题不在注册表被拒", any("不在注册表" in x for x in p6), str(p6))

        old_sheet = dict(rows[7])
        old_sheet.update({"verdict": "同意通过", "by": "王景岱",
                          "topic": "", "has_topic_col": False})
        _, p7 = validate_rows([old_sheet])
        chk("旧版表（无归属列）被拒并提示重出",
            any("重新出表" in x for x in p7), str(p7))

        d_missing = {"Q34-25": {"action": "approve", "by": "王景岱", "note": ""}}
        r0 = apply_bank(d_missing, {"pending": 0, "approve": 1}, ACK_TEXT,
                        bank_path=os.path.join(tmp, "b0.json"),
                        manifest_path=os.path.join(tmp, "m0.json"))
        chk("缺归属时拒绝写回主题库", not r0["ok"] and "归属" in r0["problems"][0],
            str(r0.get("problems")))

        # 全量通过 + 合并预案
        tmp_manifest = os.path.join(tmp, "manifest.json")

        def fresh_bank(name):
            """自测基线固定取「107 道番茄原题」，不复制真库。

            真库会随各批次写回变长（黄瓜总表写回后已 223 道），直接复制它，
            204 / 107+97 这些断言全部失准——本轮就是这么挂的。
            """
            base = _load(BANK)
            tom = [q for q in base["questions"]
                   if q.get("topic_id") in (None, "T-TOM-01")
                   and not q.get("merged_from")]
            p = os.path.join(tmp, name)
            _dump({"meta": base.get("meta", {}), "questions": tom}, p)
            return p, len(tom)

        tmp_bank, nbase = fresh_bank("bank.json")
        chk("自测基线固定 107 道番茄题", nbase == 107, nbase)

        allappr = [{"qid": q["id"], "verdict": "同意通过", "by": "王景岱", "note": "",
                    "topic": r["topic"], "has_topic_col": True}
                   for q, r in zip(_load(CAND), rows)]
        decisions, _ = validate_rows(allappr)
        s = summary(allappr, decisions)
        pl = plan(decisions, s, bank_path=tmp_bank, manifest_path=tmp_manifest)
        chk("全通过时预案 ready", pl["ready"] and pl["approve"] == 97, str(pl))
        chk("预案给出合并后题量 204", pl["bank_after"] == 204, str(pl["bank_after"]))

        # 有待定时不 ready、不合并
        half = allappr[:96] + [dict(allappr[96], verdict="待定", by="")]
        decisions2, _ = validate_rows(half)
        s2 = summary(half, decisions2)
        chk("有待定时不 ready", not plan(decisions2, s2, manifest_path=tmp_manifest)["ready"])
        r = apply_bank(decisions2, s2, ACK_TEXT, bank_path=os.path.join(tmp, "b.json"),
                       manifest_path=tmp_manifest)
        chk("有待定时拒绝合并", not r["ok"], str(r["problems"]))

        # 临时题库上真正合并一次（基线上面已经建好）
        r2 = apply_bank(decisions, s, ACK_TEXT, bank_path=tmp_bank,
                        out_dir=os.path.join(tmp, "bak"),
                        manifest_path=tmp_manifest)
        chk("全通过时合并成功", r2["ok"] and len(r2["added"]) == 97,
            str(r2.get("problems"))[:120])
        merged = _load(tmp_bank)["questions"]
        chk("合并后题量 107 + 97", len(merged) == 204, str(len(merged)))
        # 真库里已经有别批次合并进来的题（merged_from 非空），这里只认本次 97 道的范围，
        # 否则 decisions 里查不到那批题的结论会 KeyError。
        newq = [q for q in merged if q.get("merged_from") and q["id"] in decisions]
        chk("合并题都带真人姓名", all(q.get("reviewed_by") == "王景岱" for q in newq))
        mismatch = [q["id"] for q in newq
                    if q.get("topic_id") != decisions[q["id"]]["topic"]]
        chk("合并题的归属与审核表逐条一致", not mismatch, str(mismatch[:3]))
        chk("合并结果按课题分组统计",
            r2.get("by_topic") == {"T-CUC-01": 10, "T-TOM-01": 87}, str(r2.get("by_topic")))
        chk("合并后没有题落回番茄默认值",
            sum(1 for q in newq if q["topic_id"] == "T-CUC-01") == 10,
            str(sum(1 for q in newq if q["topic_id"] == "T-CUC-01")))
        chk("合并后无 bootstrap 审核人",
            not any(str(q.get("reviewed_by")).startswith("bootstrap") for q in merged))

        # 队列留痕：dry 不写
        log = os.path.join(tmp, "queue.jsonl")
        before = os.path.exists(log)
        from assess import queue as qmod
        probs_log = []
        for qid, dec in list(decisions.items())[:2]:
            try:
                qmod.act(dec["action"], [qid], dec["by"], dec["note"],
                         path=log, dry=True)
            except Exception as e:
                probs_log.append(str(e))
        chk("dry 写留痕不落盘", (not before) and (not os.path.exists(log)) and not probs_log,
            str(probs_log))

        # 合并包里借自 round3 的题从没进过页面队列，不能当成 64 条失败
        wl = write_log({"QCU-34-01": {"action": "approve", "by": "王景岱", "note": ""}},
                       dry=True, path=log)
        chk("队列外的题归为 outside 而不是报错",
            wl["outside"] == ["QCU-34-01"] and not wl["errors"] and not wl["written"],
            str(wl))
        one = list(decisions.keys())[0]
        wl2 = write_log({one: decisions[one]}, dry=True, path=log)
        chk("队列内的题正常归 written",
            wl2["written"] == [one] and not wl2["outside"], str(wl2))

        # 换候选包：黄瓜 33 道
        cuc = os.path.join(ROOT, "assess", "candidates_cucumber.json")
        if os.path.exists(cuc):
            dc = export(os.path.join(tmp, "cuc"), make_xlsx=False, cand_path=cuc)
            chk("黄瓜包导出 33 行", dc["count"] == 33, dc["count"])
            chk("黄瓜包文件名带道数", "33" in os.path.basename(dc["md"]),
                os.path.basename(dc["md"]))
            crow = _load(cuc)
            crows = [{"qid": q["id"], "verdict": "同意通过", "by": "王景岱",
                      "note": "", "topic": q["topic_id"]} for q in crow]
            cdec, cprob = validate_rows(crows, crow)
            chk("黄瓜包 33 道全部可审", not cprob and len(cdec) == 33, str(cprob[:2]))
            # 用错题包校验：黄瓜题号不在 round2 里，必须被拒
            chk("黄瓜题号不会被当成 round2 通过",
                any("不在候选包" in x for x in
                    validate_rows(crows, _load(CAND))[1]))
            # 写回临时库：归属全落 T-CUC-01，source 保留批次
            cb, _ = fresh_bank("cuc_bank.json")
            cm = os.path.join(tmp, "cuc_manifest.json")
            rc = apply_bank(cdec, summary(crows, cdec), ACK_TEXT, bank_path=cb,
                            out_dir=os.path.join(tmp, "cuc_bak"),
                            manifest_path=cm, cand_path=cuc)
            cmerged = [q for q in _load(cb)["questions"]
                       if q.get("merged_from") == os.path.basename(cuc)]
            chk("黄瓜包写回 33 道", rc["ok"] and len(cmerged) == 33,
                str(rc.get("problems"))[:100])
            chk("黄瓜包写回全归 T-CUC-01",
                all(q["topic_id"] == "T-CUC-01" for q in cmerged))
            chk("黄瓜包写回保留 source",
                all(q.get("source") == "cucumber-candidates" for q in cmerged))

        # 黄瓜开课总表：33 新出 + 83 复用压成一个包，一次审完一次写回
        tot = os.path.join(ROOT, "assess", "candidates_cucumber_total.json")
        if os.path.exists(tot):
            dt = export(os.path.join(tmp, "tot"), make_xlsx=False, cand_path=tot)
            chk("总表导出 116 行", dt["count"] == 116, dt["count"])
            tsrc = _load(tot)
            trs = [{"qid": q["id"], "verdict": "同意通过", "by": "王景岱",
                    "note": "", "topic": q["topic_id"], "has_topic_col": True}
                   for q in tsrc]
            tdec, tprob = validate_rows(trs, tsrc)
            chk("总表 116 道全部可审", not tprob and len(tdec) == 116, str(tprob[:2]))
            tb, _ = fresh_bank("tot_bank.json")
            tm = os.path.join(tmp, "tot_manifest.json")
            rt = apply_bank(tdec, summary(trs, tdec), ACK_TEXT, bank_path=tb,
                            out_dir=os.path.join(tmp, "tot_bak"),
                            manifest_path=tm, cand_path=tot)
            tmerged = [q for q in _load(tb)["questions"]
                       if q.get("merged_from") == os.path.basename(tot)]
            chk("总表写回 116 道", rt["ok"] and len(tmerged) == 116,
                str(rt.get("problems"))[:100])
            chk("总表写回全归 T-CUC-01",
                all(q["topic_id"] == "T-CUC-01" for q in tmerged))
            chk("总表写回人人是真名",
                all(q["reviewed_by"] == "王景岱" for q in tmerged))
            import collections as _c
            after = _load(tb)["questions"]
            # 口径与 tools/fill_topic.py 的 coverage() 逐字一致：三样齐全才算「已审题」
            # （status=approved + 真人姓名 + 时间），缺一样题量闸就不认。
            counted = [q for q in after
                       if q.get("topic_id") == "T-CUC-01"
                       and q.get("status") == "approved"
                       and q.get("reviewed_by") and q.get("reviewed_at")]
            cnt = _c.Counter((q["band"], q["kp"]) for q in counted)
            chk("写回后过题量闸口径：黄瓜 17 个知识点各 ≥6",
                len(cnt) == 17 and min(cnt.values()) >= 6,
                f"{len(cnt)} 个 kp，最少 {min(cnt.values()) if cnt else 0}")
            chk("写回后番茄题一道没少",
                sum(1 for q in after if q["topic_id"] == "T-TOM-01") == 107,
                sum(1 for q in after if q["topic_id"] == "T-TOM-01"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 78)
    print("候选题审核作业包 · 回收校验器自测（临时目录，不动主题库）")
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
    print(f"全部通过（{len(checks)} 项）：导出 / 真名闸 / 理由闸 / 待定阻塞 / 合并 / 合并清单")
    return 0


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="候选题审核作业包")
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--title", default=None, metavar="NAME",
                    help="出表文件名与标题（如「黄瓜开课总表」）；默认「候选N道审核表」")
    ap.add_argument("--topic", default=None, metavar="CODE",
                    help="导出时整批预填归属课题（如 T-CUC-01）；只是默认值，不是替人下结论")
    ap.add_argument("--import", dest="import_path", default=None, metavar="FILE")
    ap.add_argument("--candidate", default=None, metavar="FILE",
                    help="候选包路径，默认 assess/candidates_round2.json（97 道）；"
                         "换包时导出、回收、写回必须用同一个")
    ap.add_argument("--write", action="store_true", help="把结论写进队列留痕")
    ap.add_argument("--apply-bank", action="store_true", help="把同意通过的题写回主题库")
    ap.add_argument("--ack-c17", default="", metavar="TEXT",
                    help=f"写回确认，必须原样写「{ACK_TEXT}」")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if args.export:
        d = export(args.out, topic=args.topic, cand_path=args.candidate,
                   title=args.title)
        rel = lambda p: os.path.relpath(p, ROOT).replace("\\", "/") if p else "（未生成）"
        print(f"审核作业包已生成（{d['count']} 道）：")
        print("  " + rel(d["xlsx"]))
        print("  " + rel(d["md"]))
        print("结论列留空，等教研组填写；系统未预填任何结论。")
        if args.topic:
            print(f"「归属课题」已整批预填 {args.topic}——这是默认值，遇到别的作物语境的题仍要改或驳回。")
        elif any(q.get("topic_id") for q in _load(args.candidate or CAND)):
            print("「归属课题」按题包自带的 topic_id 预填——是出题时定好的归属，不是替你下的结论。")
        else:
            print("「归属课题」列留空，必须逐条填：题库按课题隔离组卷，留空会被拒收。")
        return 0

    if args.import_path:
        rows = read_sheet(args.import_path)
        cands = _load(args.candidate) if args.candidate else None
        decisions, problems = validate_rows(rows, cands)
        s = summary(rows, decisions)
        pl = plan(decisions, s)
        print("=" * 78)
        print("审核表回收校验")
        print("=" * 78)
        print(f"读入 {s['total']} 行｜同意 {s['approve']}｜驳回 {s['reject']}"
              f"｜待定 {s['pending']}")
        if s["reviewers"]:
            print("审核人：" + "、".join(f"{k}({v})" for k, v in s["reviewers"].items()))
        if s["topics"]:
            print("通过题目的课题分布：" +
                  "、".join(f"{k}({v})" for k, v in s["topics"].items()))
        if problems:
            print(f"\n校验问题（{len(problems)} 项）：")
            for p in problems[:20]:
                print("  - " + p)
            if len(problems) > 20:
                print(f"  ... 另有 {len(problems) - 20} 项")
        else:
            if s["approve"] + s["reject"] == 0:
                print("校验：结构通过，但表还是空的——全部待定，尚未开始审")
            else:
                print("校验：通过（结论合法、审核人为真名、驳回都有理由）")
        print("-" * 78)
        print(f"合并预案：题库 {pl['bank_now']} → {pl['bank_after']} 道"
              f"｜{'可以合并' if pl['ready'] else '还不能合并'}")

        if args.write and not problems:
            w = write_log(decisions, dry=False)
            print(f"队列留痕：{len(w['written'])} 条写入页面审核队列")
            if w["outside"]:
                print(f"  {len(w['outside'])} 条不在页面队列（合并包里借自 round3 / 别的批次），"
                      f"签字记在 assess/bank_merge.json")
            if w["errors"]:
                print(f"  {len(w['errors'])} 条未写：{w['errors'][:3]}")
        elif args.write:
            print("有校验问题，未写留痕。")

        if args.apply_bank:
            if problems:
                print("有校验问题，拒绝写回主题库。", file=sys.stderr)
                return 1
            r = apply_bank(decisions, s, args.ack_c17, cand_path=args.candidate)
            if not r["ok"]:
                print("写回失败：", file=sys.stderr)
                for p in r["problems"]:
                    print("  - " + p, file=sys.stderr)
                return 1
            print(f"已写回 {len(r['added'])} 道，题库现为 {r['bank_after']} 道")
            print(f"备份：{os.path.relpath(r['backup'], ROOT)}")
            print("合并清单：assess/bank_merge.json")
            print("下一步：python tools/ci.py")
        return 0 if not problems else 1

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
