# -*- coding: utf-8 -*-
"""C11 未覆盖问题清单：把 qa_log 里"答不了"的提问落成教研组能逐条过的单子。

看板给的是信号（"有 N 次提问没挂上知识点"），教研组要的是清单：
学段、课题、原始问题、时间。没有这张单子，"下周补库"就停在会议记录里。

进清单的两种情形，都由系统自己承认答不好：

  1. 未挂知识点 —— 连知识库的哪个条目都没找到，通常是同义词没写全；
  2. 转人工 —— 挂上了知识点，但没有可直接用的答复或提示语。

安全拦截不进清单：那是该拦的，说明闸门工作正常，不是知识库缺口。
PII 在落 qa_log 时已经脱敏，清单直接引用 raw_q，不再二次处理。
"""
from __future__ import annotations

import csv
import json
import os
import re
from collections import OrderedDict
from typing import Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOPIC_JSON = os.path.join(_HERE, os.pardir, "prep", "topic.json")

# 同一句问法常带不同标点与空白，聚合前先归一
_PUNCT = re.compile(r"[\s，。？！、；：,.?!;:~～·\-—–“”\"'‘’（）()《》〈〉\[\]【】]+")
_BANDS = ("3-4", "5-6", "7-9")


def _norm(q: str) -> str:
    return _PUNCT.sub("", q or "").lower()


def topic_names(path: Optional[str] = None) -> dict:
    """课题代号 -> 课题名。读不到就返回空表，清单里退回显示代号。"""
    p = path or _TOPIC_JSON
    try:
        with open(p, encoding="utf-8") as f:
            t = json.load(f).get("topic", {})
        return {t["code"]: t.get("name", t["code"])} if t.get("code") else {}
    except (OSError, ValueError, KeyError):
        return {}


def collect(store, class_id: Optional[str] = None, min_n: int = 1,
            include_blocked: bool = False, topic_path: Optional[str] = None) -> list:
    """扫描 qa_log，返回按「学段 + 课题 + 同一问法」聚合的清单。

    min_n 用来滤掉偶发的一两次，默认 1：v0.1 数据量小，漏掉一条就少一条线索。
    """
    names = topic_names(topic_path)
    agg = OrderedDict()

    for r in store.qa_rows(class_id):
        if r.get("risk_level") == "block" and not include_blocked:
            continue

        kp = r.get("kp") or "未匹配"
        kb = r.get("kb_hit") or []
        transferred = bool(r.get("transferred"))
        unmatched = (kp == "未匹配") or (not kb)
        if not (unmatched or transferred):
            continue

        band = r.get("band") or "（未标学段）"
        tid = r.get("topic_id") or ""
        key = (band, tid, _norm(r.get("raw_q")))
        at = r.get("created_at") or ""

        it = agg.get(key)
        if it is None:
            it = agg[key] = {
                "band": band,
                "topic_id": tid,
                "topic": names.get(tid, tid or "（未标注课题）"),
                "raw_q": (r.get("raw_q") or "").strip(),
                "first_at": at,
                "last_at": at,
                "n": 0,
                "grps": [],
                "routes": {},
                "unmatched": 0,
                "transferred": 0,
            }
        it["n"] += 1
        g = r.get("grp_id")
        if g and g not in it["grps"]:
            it["grps"].append(g)
        t = r.get("question_type") or "?"
        it["routes"][t] = it["routes"].get(t, 0) + 1
        it["unmatched"] += 1 if unmatched else 0
        it["transferred"] += 1 if transferred else 0
        if at:
            it["first_at"] = min(it["first_at"] or at, at)
            it["last_at"] = max(it["last_at"] or at, at)

    rows = []
    for it in agg.values():
        if it["n"] < min_n:
            continue
        # 单次提问不要写成"1 次……；1 次……"，读起来像两次
        n = it["n"]
        parts = []
        if it["unmatched"]:
            parts.append("未挂上知识点" if it["unmatched"] == n
                         else f"{it['unmatched']}/{n} 次未挂上知识点")
        if it["transferred"]:
            parts.append("转人工" if it["transferred"] == n
                         else f"{it['transferred']}/{n} 次转人工")
        it["reason"] = "，".join(parts)

        # 建议只给方向，不给答案：补什么由教研组定。
        # 按题型分开，是因为要找的东西不一样——事实类缺名词，概念类缺提示。
        route = max(it["routes"], key=it["routes"].get) if it["routes"] else ""
        it["route"] = route
        if route == "fact":
            it["action"] = "补实物名词表里的叫法，或补该实物的说明"
        elif route == "concept":
            it["action"] = "补该说法的知识点同义词，或补一条三级提示"
        elif route in ("operation", "safety"):
            it["action"] = "补操作步骤条目；涉险的先看安全规则有没有覆盖"
        else:
            it["action"] = "判断该不该会答，再决定补名词、补提示还是划掉"
        rows.append(it)

    rows.sort(key=lambda r: (_BANDS.index(r["band"]) if r["band"] in _BANDS else 9,
                             -r["n"], r["first_at"]))
    return rows


def _fmt_time(s: str) -> str:
    """2026-12-03T10:20:31+0800 -> 12-03 10:20。保留日期，去掉时区噪声。"""
    if not s:
        return "—"
    m = re.match(r"\d{4}-(\d{2})-(\d{2})[T ](\d{2}:\d{2})", s)
    return f"{m.group(1)}-{m.group(2)} {m.group(3)}" if m else s


def render_md(rows: list, class_id: Optional[str] = None,
              src: str = "qa_log") -> str:
    total = sum(r["n"] for r in rows)
    um = sum(1 for r in rows if r["unmatched"])
    tr = sum(1 for r in rows if r["transferred"] and not r["unmatched"])
    head = [
        "# 未覆盖问题清单（C11）",
        "",
        f"- 数据源：`{src}`" + (f"｜班级 `{class_id}`" if class_id else "｜全部班级"),
        f"- 去重后 **{len(rows)} 条**问法，合计 {total} 次提问"
        f"（未挂知识点 {um} 条、仅转人工 {tr} 条）",
        "",
        "用法：按「学生原话」逐条判断——这句话该不该会答？",
        "该会答但系统不会，就补同义词或问答条目；不该会答（超纲、与课题无关），"
        "在备注里划掉即可。**每补一条，重跑一次答疑自检，别让词表改动悄悄改坏别的路由。**",
        "",
    ]
    if not rows:
        head += ["目前没有未覆盖提问。", ""]
        return "\n".join(head)

    body = []
    cur = None
    idx = 0
    for r in rows:
        if r["band"] != cur:
            cur = r["band"]
            idx = 0
            body += ["", f"## 学段 {cur}", "",
                     "| # | 课题 | 学生原话 | 次数 | 首次 | 小组 | 系统当时 | 请判断 |",
                     "|---|---|---|---|---|---|---|---|"]
        idx += 1
        body.append(
            f"| {idx} | {r['topic']} | {r['raw_q']} | {r['n']} | "
            f"{_fmt_time(r['first_at'])} | {'、'.join(r['grps']) or '—'} | "
            f"{r['reason']} | {r['action']} |")
    return "\n".join(head + body) + "\n"


# 与 Markdown 表同列，多带两个便于排序与二次统计的字段
CSV_COLS = ["学段", "课题代号", "课题", "学生原话", "题型", "次数", "首次时间", "末次时间",
            "小组", "未挂知识点次数", "转人工次数", "进清单原因", "建议动作"]


def write_csv(rows: list, path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    # utf-8-sig：Excel 双击打开不乱码，教研组不会为此装工具
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        for r in rows:
            w.writerow([r["band"], r["topic_id"], r["topic"], r["raw_q"], r.get("route", ""),
                        r["n"], r["first_at"], r["last_at"], "、".join(r["grps"]),
                        r["unmatched"], r["transferred"], r["reason"], r["action"]])
    return path


def build(store, out_dir: str = "out", class_id: Optional[str] = None,
          min_n: int = 1, include_blocked: bool = False,
          src: str = "qa_log") -> dict:
    """一次生成清单：Markdown 给会看，CSV 给会统计。返回产物路径与条数。"""
    rows = collect(store, class_id=class_id, min_n=min_n,
                   include_blocked=include_blocked)
    os.makedirs(out_dir, exist_ok=True)
    md_p = os.path.join(out_dir, "uncovered.md")
    csv_p = os.path.join(out_dir, "uncovered.csv")
    with open(md_p, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(rows, class_id=class_id, src=src))
    write_csv(rows, csv_p)
    return {"rows": rows, "n": len(rows),
            "total": sum(r["n"] for r in rows),
            "md": md_p, "csv": csv_p}
