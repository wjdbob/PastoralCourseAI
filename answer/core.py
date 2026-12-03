# -*- coding: utf-8 -*-
"""核心数据结构与常量。无第三方依赖。"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

# 学段顺序: 用元组下标比较, 不从字符串里解析
BANDS = ("3-4", "5-6", "7-9")
BAND_LABEL = {"3-4": "三—四年级", "5-6": "五—六年级", "7-9": "七—九年级"}

FACT, CONCEPT, OPERATION, SAFETY = "fact", "concept", "operation", "safety"
TYPES = (FACT, CONCEPT, OPERATION, SAFETY)
TYPE_LABEL = {
    FACT: "事实类（直答）",
    CONCEPT: "概念类（分级提示）",
    OPERATION: "操作类（三档边界）",
    SAFETY: "安全类（转人工）",
}

ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"


def band_at_least(band: str, floor: str) -> bool:
    """band 是否达到或高于 floor。"""
    return BANDS.index(band) >= BANDS.index(floor)


def normalize(text: str) -> str:
    """全角转半角、去空白。让正则不受排版干扰。"""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text)
    s = s.replace("？", "?").replace("！", "!").replace("，", ",")
    return re.sub(r"\s+", "", s)


def clean_display(text: str) -> str:
    """展示用: 折叠多余空白, 去掉控制字符。"""
    if not text:
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]", "", text)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


@dataclass
class RouteResult:
    type: str                       # fact / concept / operation / safety
    confidence: float               # 0..1
    risk_level: str = ALLOW         # allow / confirm / block
    source: str = "fused"           # rule / baseline / llm / fused / fallback
    matched_rule: Optional[str] = None
    reply_template: Optional[str] = None
    scores: dict = field(default_factory=dict)
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Hint:
    level: int
    text: str
    focus: str = ""

    def to_dict(self) -> dict:
        return {"level": self.level, "text": self.text, "focus": self.focus}


@dataclass
class HintSet:
    kp_code: str
    kp_name: str
    hints: list = field(default_factory=list)   # list[Hint]
    degraded: bool = False                      # 是否没走模型、用了兜底
    curated: bool = False                       # 兜底用的是手写 hints 还是通用模板
    issues: list = field(default_factory=list)  # 校验/闸门留下的问题

    def by_level(self, n: int) -> Optional[Hint]:
        for h in self.hints:
            if h.level == n:
                return h
        return None

    def to_dict(self) -> dict:
        return {
            "kp_code": self.kp_code,
            "kp_name": self.kp_name,
            "degraded": self.degraded,
            "curated": self.curated,
            "issues": self.issues,
            "hints": [h.to_dict() for h in self.hints],
        }


@dataclass
class Answer:
    route: RouteResult
    text: str = ""
    hints: Optional[HintSet] = None
    transfer: bool = False          # 是否需要转教师
    logs: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "route": self.route.to_dict(),
            "text": self.text,
            "hints": self.hints.to_dict() if self.hints else None,
            "transfer": self.transfer,
            "logs": self.logs,
        }
