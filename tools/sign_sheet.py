# -*- coding: utf-8 -*-
"""三学段审读单的双签汇总：把散在三个 md 里的签字栏并成一页。

为什么要汇总：

1. 签字栏在三份文件末尾，教研组要开三个文件才能签完；漏签一个学段，
   `fill_topic --check` 只报「reviewed_by 长度不足」，看不出是哪个学段漏的。
2. 更要紧的是顺序。必改项没处理就签，签完照样过不了闸——比如 SCI-3-4-04
   的课标条目号空着，双签齐了 `--apply` 仍然被拦。所以汇总页把「必改项」
   摆在签字栏上面，先改后签。
3. 这份页子不进版本库（out/），它是给人打印、手写、回收的作业材料。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FILL_DIR = os.path.join(ROOT, "prep", "fill", "T-CUC-01")
BANDS = ("3-4", "5-6", "7-9")
OUT_MD = os.path.join(ROOT, "out", "黄瓜三学段双签汇总.md")

PLACEHOLDER = ("＿", "___", "…", "待填", "待定")
# 填格时用的填充字符：老师在「＿＿＿＿」中间写名字是正常填法，得先剥掉再判
_FILL = "＿_ \t\u3000"
# 称呼不是姓名。闸要的是能追到人的名字
_TITLE_HINT = ("老师", "教师", "某", "主任", "校长", "组长")
# 中文里最典型的虚拟人名。格式上完全合规（两个字、互不相同），闸拦不住，
# 只能提示；误报代价低（真有叫王五的极少），漏报代价高（会当成真人签了字）。
_SUSPECT_NAME = re.compile(r"^[张王李赵刘][三四五六七八九]$|^某{2,}$|^[xX×]{2,}$")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def sheet_path(band: str) -> str:
    return os.path.join(FILL_DIR, f"{band}_审读单.md")


def parse_changes(text: str) -> list:
    """取「教研组改定记录」那张表：[(必改项, 说明, 改定后)]。

    表格结构固定，但会被编辑器重排成对齐的空格，所以按 | 切、不按列宽切。
    """
    lines = text.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith("##") and "改定记录" in ln:
            start = i
            break
    if start is None:
        return []
    rows = []
    for ln in lines[start + 1:]:
        s = ln.strip()
        if s.startswith("##"):
            break
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if "必改项" in cells[0]:                       # 表头
            continue
        if all(set(c) <= set("-: ") and c for c in cells):   # 分隔行
            continue
        rows.append(tuple(cells[:3]) if len(cells) >= 3 else (cells[0], cells[1], ""))
    return rows


def parse_signs(text: str) -> dict:
    """取签字区：{"1": (姓名, 日期), "2": (姓名, 日期)}，未填为 ""。"""
    out = {"1": ("", ""), "2": ("", "")}
    tail = text[text.rfind("两位审核人"):] if "两位审核人" in text else ""
    for ln in tail.splitlines():
        m = re.match(r"\s*([12])[.、]\s*(.*?)　?日期[：:]\s*(.*)$", ln)
        if not m:
            continue
        idx, name, date = m.group(1), m.group(2).strip(), m.group(3).strip()
        out[idx] = (name, date)
    return out


def _core(v: str) -> str:
    """剥掉填格用的下划线与空白，留下人真正写进去的字。"""
    return (v or "").strip(_FILL)


def sign_state(r: dict) -> tuple:
    """一格一学段的签字判定：返回 (是否已双签, 状态文字)。

    判定与措辞只此一处，第二节要按「已签但必改项还空着」出提示，
    必须和第一节那张表用同一套判断，否则两处会互相矛盾。
    """
    s = r["signs"]
    n1, d1 = s["1"]
    n2, d2 = s["2"]
    c1, c2 = _core(n1), _core(n2)
    done = bool(c1) and bool(c2)
    if done and c1 == c2:
        return False, "**两人同名，无效**"
    if done:
        notes = []
        if any(h in c1 + c2 for h in _TITLE_HINT):
            notes.append("姓名像是称呼，不是真名")
        hits = [x for x in (c1, c2) if _SUSPECT_NAME.match(x)]
        if hits:
            notes.append("疑似占位名 " + "、".join(hits))
        if any(_core(d) and not DATE_RE.fullmatch(_core(d)) for d in (d1, d2)):
            notes.append("日期不是 YYYY-MM-DD")
        return True, "已双签" + ("（" + "；".join(notes) + "）" if notes else "")
    if not _blank(n1) or not _blank(n2):
        return False, "缺一位"
    return False, "待签"


def _blank(v: str) -> bool:
    """判断一格是不是还没填。

    先剥填充字符再看剩下什么：3-4 那格填成了「＿＿王老师＿＿」，两边下划线还在，
    按老逻辑会判成「没填」。那是正常填法，不是空。
    """
    core = _core(v)
    if not core:
        return True
    return any(p in core for p in PLACEHOLDER if p.strip(_FILL))


def parse_checklists(text: str) -> list:
    """取审读单里的「待本校核对」清单——只有本校教师能答的那几条。"""
    if "**待本校核对**" not in text:
        return []
    tail = text.split("**待本校核对**")[-1]
    out = []
    for ln in tail.splitlines():
        s = ln.strip()
        if s.startswith(">"):
            break
        if s.startswith("- "):
            out.append(s[2:].strip())
    return out


def read_all() -> list:
    rows = []
    for b in BANDS:
        p = sheet_path(b)
        if not os.path.exists(p):
            rows.append({"band": b, "exists": False})
            continue
        text = open(p, encoding="utf-8").read()
        rows.append({"band": b, "exists": True, "changes": parse_changes(text),
                     "signs": parse_signs(text), "path": p,
                     "checklists": parse_checklists(text)})
    return rows


def report(rows: list) -> str:
    L = []
    A = L.append
    A("# 黄瓜搭架与攀援生长（T-CUC-01）· 三学段双签汇总")
    A("")
    A("> 由 `tools/sign_sheet.py` 生成。签字请签在**审读单原件**上，不要签在这份汇总页上——")
    A("> 汇总页只用来核对「哪个学段还差谁」，签完把结论填回 `topic_fill.json`。")
    A("")

    total_missing = 0
    total_draft = 0
    for r in rows:
        if r.get("changes"):
            for c in r["changes"]:
                got = c[2] if len(c) > 2 else ""
                if _blank(got):
                    total_missing += 1
                elif "【待本校填】" in got or "【AI 拟" in got:
                    total_draft += 1
    total = sum(len(r.get("changes") or []) for r in rows)
    A(f"三个学段共 {total} 条必改项：**{total - total_missing - total_draft} 条已有结论**，"
      f"{total_draft} 条是建议稿或待本校填，{total_missing} 条还空着。")
    A("")
    A("`【已核原文】`与`【已定】`是定论；`【已替换·请核对】`要核对那一句；"
      "`【AI 拟·待追认】`是方案、`【待本校填】`是 AI 没有数据、问了也是编——"
      "后两类在签字前都要落定。")
    A("")
    _signed = [r for r in rows if r.get("exists") and sign_state(r)[0]]
    _open_bands = []
    for r in _signed:
        n = 0
        for c in (r.get("changes") or []):
            got = c[2] if len(c) > 2 else ""
            if _blank(got) or "【待本校填】" in got or "【AI 拟" in got:
                n += 1
        if n:
            _open_bands.append((r["band"], n))
    if _open_bands:
        A("**⚠️ 已经签了字，但还有必改项没落定。** 签字是对整份内容的认可，"
          "下列条目签了却没给结论，等于把它们一并认可了：")
        A("")
        for b, n in _open_bands:
            A(f"- {b} 学段：已双签，仍有 **{n} 条**标着`【待本校填】`或`【AI 拟`")
        A("")
        A("这些必须由本校补上：AI 没有校历、花期、地块、器材、过敏学生这些信息，"
          "填进去就是编。补法见第二节各学段下面的核对点。")
    else:
        A("**签字顺序不能反**：必改项没处理就签，签完 `--apply` 照样被闸拦下——")
        A("课标条目号空着，双签齐了也没用。先把改定结果填进审读单，再签。")
    A("")

    A("## 一、签字栏（照抄到三份审读单原件上）")
    A("")
    A("| 学段 | 审核人 1 | 日期 1 | 审核人 2 | 日期 2 | 状态 |")
    A("|---|---|---|---|---|---|")
    for r in rows:
        if not r.get("exists"):
            A(f"| {r['band']} | — | — | — | — | **审读单缺失** |")
            continue
        s = r["signs"]
        n1, d1 = s["1"]
        n2, d2 = s["2"]
        c1, c2 = _core(n1), _core(n2)
        _done, state = sign_state(r)
        A(f"| {r['band']} | {c1 or '＿＿＿＿'} | {_core(d1) or '＿＿＿＿'} | "
          f"{c2 or '＿＿＿＿'} | {_core(d2) or '＿＿＿＿'} | {state} |")
    A("")
    A("两位必须是**不同真名**——`fill_topic.py --check` 有这一道闸（`len(set(names)) != 2`），")
    A("同名会被判「两位审核人必须是不同的人」。系统不会代人签字。")
    A("")
    A("状态栏里的`疑似占位名`只提示、不拦截。`张三`、`李四`这类名字两个字、互不相同、")
    A("不在黑名单里，`--apply` 会直接放行——闸只能拦明显是假的。出现这条提示，")
    A("说明那一格还没落到真人身上，别拿它当审读记录用。")
    A("")

    if _signed:
        A("## 二、必改项（签字已完成，下列未落定的仍需本校补）")
    else:
        A("## 二、签之前必须先处理完的必改项")
    A("")
    for r in rows:
        if not r.get("exists"):
            continue
        _tag = "，已双签" if sign_state(r)[0] else ""
        A(f"### {r['band']} 学段（{len(r['changes'])} 条{_tag}）")
        A("")
        if not r["changes"]:
            A("这份审读单里没有必改项表。")
            A("")
            continue
        A("| 必改项 | 说明 | 改定结果 |")
        A("|---|---|---|")
        for c in r["changes"]:
            item = c[0]
            desc = c[1] if len(c) > 1 else ""
            got = c[2] if len(c) > 2 else ""
            mark = "_待填_" if _blank(got) else got
            A(f"| {item} | {desc} | {mark} |")
        A("")
        if r.get("checklists"):
            A("这个学段还有几件事**只有本校教师能答**，AI 没有校历、花期、地块信息，"
              "问了也是编：")
            A("")
            for c in r["checklists"]:
                A(f"- {c}")
            A("")

    A("## 三、签完怎么回填")
    A("")
    A("1. 把两位真名与日期写进 `prep/fill/T-CUC-01/topic_fill.json` 的")
    A("   `topic.reviewed_by`（数组，两个不同名字）与 `topic.reviewed_at`（YYYY-MM-DD）。")
    A("2. 校验：")
    A("")
    A("```bash")
    A("python tools/fill_topic.py --check prep/fill/T-CUC-01/topic_fill.json")
    A("```")
    A("")
    A("3. 校验通过后启用（这一步才会把注册表从 `skeleton` 切成 `filled`、学生端可见）：")
    A("")
    A("```bash")
    A("python tools/fill_topic.py --apply prep/fill/T-CUC-01/topic_fill.json \\")
    A("    --reviewer 姓名一 --reviewer 姓名二 --date 2026-12-XX")
    A("```")
    A("")
    A("4. 最后跑一次 `python tools/ci.py --fast`，确认没把别处碰坏。")
    A("")
    A("## 四、签字范围说清楚")
    A("")
    A("双签签的是**学段内容**：目标卡、课时设计、任务卡、安全提示，以及上面那张必改项表。")
    A("**不含题目审核**——116 道题的审核记录在 `assess/review_log.jsonl` 与审核作业包里，")
    A("是另一条线，别混在一起签。")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------
def selftest() -> int:
    res = []

    def chk(name, cond, detail=""):
        res.append((name, bool(cond), str(detail)[:160]))

    # 1. 占位识别
    chk("空串算没填", _blank(""))
    chk("下划线算没填", _blank("＿＿＿＿"))
    chk("三个下划线算没填", _blank("___"))
    chk("真名算填了", not _blank("张玉兰"))
    # 老师把名字写在下划线中间是正常填法。旧逻辑见「＿＿」就判空，把 3-4 那一格
    # 填好的字判成了没填——判据要剥掉填充字符再看。
    chk("名字填在下划线中间算填了", not _blank("＿＿王老师＿＿＿＿"))
    chk("名字里夹下划线也算填了", not _blank("张＿兰"))
    chk("只有下划线和空格仍算没填", _blank("＿ ＿ ＿"))

    # 1b. 占位名：格式完全合规，闸拦不住，只能提示
    chk("张三算疑似占位", bool(_SUSPECT_NAME.match("张三")))
    chk("李四算疑似占位", bool(_SUSPECT_NAME.match("李四")))
    chk("某某算疑似占位", bool(_SUSPECT_NAME.match("某某")))
    chk("张玉兰不算占位", not _SUSPECT_NAME.match("张玉兰"))
    chk("李一不算占位（真有此名）", not _SUSPECT_NAME.match("李一"))
    chk("王老师归称呼那档，不算占位", not _SUSPECT_NAME.match("王老师"))

    # 2. 表格解析（含被编辑器对齐过的分隔行）
    text = """## 四、教研组改定记录

| 必改项 | 说明 | 改定后 |
|---|---|---|
| 补课标条目号 | SCI 的 ref 空着 |  |
| 课时数 | 3 课时对不对得上 | 改成 4 |

## 五、别的
"""
    rows = parse_changes(text)
    chk("解析出 2 行必改项", len(rows) == 2, rows)
    chk("第一行三项都对", rows[0][0] == "补课标条目号" and "ref 空着" in rows[0][1], rows[0])
    chk("改定结果能读出来", rows[1][2] == "改成 4", rows[1])
    chk("不会把表头当数据", all("必改项" != r[0] for r in rows))
    chk("不会把分隔行当数据", all("---" not in r[0] for r in rows))

    text2 = text.replace("|---|---|---|", "| ------ | ---------- | --- |")
    chk("分隔行被对齐过也认得出", len(parse_changes(text2)) == 2)

    # 3. 签字区解析
    sg = """两位审核人（不同真名）：

1. ＿＿＿＿＿＿　日期：＿＿＿＿＿＿
2. 张玉兰　日期：2026-12-10
"""
    d = parse_signs(sg)
    chk("第一位未填", _blank(d["1"][0]))
    chk("第二位读得出姓名", d["2"][0] == "张玉兰", d["2"])
    chk("第二位读得出日期", d["2"][1] == "2026-12-10", d["2"])

    # 4. 真库：三份审读单都在
    real = read_all()
    chk("三个学段审读单都在", all(r.get("exists") for r in real),
        [r["band"] for r in real if not r.get("exists")])
    chk("每份都解析出必改项", all(r.get("changes") for r in real),
        [(r["band"], len(r.get("changes") or [])) for r in real])

    # 5. 汇总页的提醒是二选一：没签说「先改后签」，签了说「还有遗留」
    md = report(real)
    _has_order = "签字顺序不能反" in md
    _has_open = "已经签了字，但还有必改项没落定" in md
    chk("汇总页提醒二选一（未签说顺序 / 已签说遗留）",
        _has_order != _has_open, (_has_order, _has_open))
    chk("汇总页说明了双签不能同名", "不同真名" in md)
    chk("汇总页区分了题目审核另一条线", "不含题目审核" in md)
    chk("汇总页说明了占位名只提示不拦", "只提示、不拦截" in md)

    # 占位名必须真的出现在状态栏，不能只是写了条说明
    fake = [{"band": "3-4", "exists": True, "changes": [], "checklists": [],
             "signs": {"1": ("张三", "2026-12-05"), "2": ("李四", "2026-12-05")}}]
    md_fake = report(fake)
    row_fake = [l for l in md_fake.splitlines() if l.startswith("| 3-4")]
    chk("张三李四会打出占位名提示",
        "疑似占位名 张三、李四" in md_fake, row_fake[:1])

    good = [{"band": "5-6", "exists": True, "changes": [], "checklists": [],
             "signs": {"1": ("张玉兰", "2026-12-05"), "2": ("李建国", "2026-12-05")}}]
    row_good = [l for l in report(good).splitlines() if l.startswith("| 5-6")]
    # 只看签字行：说明段里本来就有「疑似占位名」这个词，整篇搜会永远命中
    chk("真名不触发占位名提示",
        bool(row_good) and "疑似占位名" not in row_good[0], row_good[:1])
    i_order = max(md.find("签字顺序不能反"),
                  md.find("已经签了字，但还有必改项没落定"))
    i_sign = md.find("## 一、签字栏")
    chk("提醒句在签字栏之前（别等看完成绩才说顺序）",
        0 < i_order < i_sign, (i_order, i_sign))

    # 已签但必改项还挂着：这条分支不能靠真实文件的状态来碰运气
    _open = [{"band": "7-9", "exists": True, "checklists": [],
              "changes": [["课时数", "4 课时是否对得上校历", "【待本校填】见核对点 ①。"],
                          ["安全提示", "几条是否相符", "【待本校填】见核对点 ②。"]],
              "signs": {"1": ("王景岱", "2026-12-05"), "2": ("周杰", "2026-12-05")}}]
    md_open = report(_open)
    chk("已签 + 有遗留会打出⚠️警告", "⚠️ 已经签了字" in md_open)
    chk("警告里数对了遗留条数", "仍有 **2 条**" in md_open)
    chk("已签时不再说「先改后签」", "签字顺序不能反" not in md_open)

    bad = [r for r in res if not r[1]]
    for name, ok, detail in res:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ← {detail}" if not ok else ""))
    print(f"\n共 {len(res)} 项，通过 {len(res) - len(bad)}，失败 {len(bad)}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="三学段审读单双签汇总")
    ap.add_argument("--write", action="store_true", help="写 out/黄瓜三学段双签汇总.md")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()

    rows = read_all()
    md = report(rows)
    if a.write:
        os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
        with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
        print(f"已写出：{os.path.relpath(OUT_MD, ROOT)}")

    for r in rows:
        if not r.get("exists"):
            print(f"{r['band']}: 审读单缺失")
            continue
        s = r["signs"]
        n = len(r["changes"])
        st = "已双签" if (not _blank(s["1"][0]) and not _blank(s["2"][0])) else "待签"
        print(f"{r['band']}: 必改项 {n} 条，{st}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
