# -*- coding: utf-8 -*-
"""A4 排版估算。

C03 的验收里有一条「A4 单页不溢出」。这一条不能靠打印出来再改：
安全提示被挤到第二页，等于这张卡在田里没有安全提示。

所以先把字号、页边距、每个字段的折行数算出来，排不下就当场报，
并指出该精简哪一段——而不是等教师打印 40 张之后才发现。
"""
from __future__ import annotations

import math
import unicodedata

# 打印参数固定，不由用户调。多变一个变量，估算就不可信
PAGE_W_MM, PAGE_H_MM = 210.0, 297.0
MARGIN_MM = 15.0
FONT_PT = 10.5
LINE_HEIGHT = 1.5
MM_PER_PT = 0.3528

CONTENT_W_MM = PAGE_W_MM - 2 * MARGIN_MM
CONTENT_H_MM = PAGE_H_MM - 2 * MARGIN_MM

CHAR_W_MM = FONT_PT * MM_PER_PT                 # 一个全角字宽 ≈ 3.70mm
LINE_H_MM = FONT_PT * LINE_HEIGHT * MM_PER_PT   # 行高 ≈ 5.56mm

CHARS_PER_LINE = int(CONTENT_W_MM // CHAR_W_MM)      # ≈ 48
LINES_PER_PAGE = int(CONTENT_H_MM // LINE_H_MM)      # ≈ 48


def char_width(ch: str) -> float:
    """按显示宽度折算，不算字符个数。'（　）' 和 'A' 占的宽度差一倍。"""
    if unicodedata.east_asian_width(ch) in ("F", "W", "A"):
        return 1.0
    return 0.55


def em_width(text: str) -> float:
    return sum(char_width(c) for c in (text or ""))


def wrap_lines(text: str, width: int = CHARS_PER_LINE) -> int:
    if not text:
        return 0
    return max(1, math.ceil(em_width(text) / width))


def measure(blocks: list) -> dict:
    """blocks: [{"label","text","lines","keep"}]。

    lines 是额外固定行（如记录栏的空行），keep=True 的块不参与"精简建议"
    ——安全提示不能因为排版紧就被压掉。
    """
    detail, total = [], 0
    for b in blocks:
        n = wrap_lines(b.get("text", "")) + int(b.get("lines", 0))
        if b.get("label"):
            n += 1 if wrap_lines(b["label"]) else 0
        detail.append({**b, "n_lines": n})
        total += n
    pages = max(1, math.ceil(total / LINES_PER_PAGE))
    return {
        "total_lines": total,
        "capacity_lines": LINES_PER_PAGE,
        "pages": pages,
        "overflow": total > LINES_PER_PAGE,
        "slack": LINES_PER_PAGE - total,
        "blocks": detail,
        "chars_per_line": CHARS_PER_LINE,
    }


def suggest(report: dict) -> list:
    """溢出时给可执行的建议，不给"请精简内容"这种废话。"""
    if not report["overflow"]:
        return []
    out = [f"超出 {report['total_lines'] - report['capacity_lines']} 行（"
           f"容量 {report['capacity_lines']} 行）"]
    shrink = [b for b in report["blocks"]
              if not b.get("keep") and b["n_lines"] > 1 and b.get("label")]
    shrink.sort(key=lambda b: -b["n_lines"])
    for b in shrink[:3]:
        out.append(f"「{b['label']}」占 {b['n_lines']} 行，压到 "
                   f"{max(1, b['n_lines'] - 2)} 行可放出 2 行")
    if report["slack"] < 0:
        out.append("或把记录栏空行由 6 行改为 4 行")
    return out
