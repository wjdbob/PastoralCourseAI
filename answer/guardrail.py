# -*- coding: utf-8 -*-
"""Guardrail 三道闸。生成之后、返回之前执行，是唯一能挡住农艺参数幻觉的位置。

闸一 数值与药剂：出现农药名、稀释倍数、用量数值 —— 直接拦。
闸二 课标白名单：回答里引用的知识点编码必须存在且学段匹配 —— 删引用。
闸三 学段越界：出现高于当前学段的术语 —— 降级该段。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .core import BANDS
from .rules import Corpus, RuleEngine, default_corpus, default_rules

CITE_RE = re.compile(r"\[\[\s*kp\s*:\s*([A-Za-z0-9\-]+)\s*\]\]")


@dataclass
class Issue:
    gate: str          # gate1_dose / gate2_citation / gate3_term
    action: str        # block / strip / degrade
    detail: str
    level: int = 0     # 对应提示层级，0 表示整体

    def to_dict(self) -> dict:
        return {"gate": self.gate, "action": self.action, "detail": self.detail, "level": self.level}


class Guardrail:
    def __init__(self,
                 rules: Optional[RuleEngine] = None,
                 corpus: Optional[Corpus] = None):
        self.rules = rules or default_rules()
        self.corpus = corpus or default_corpus()

    # --- 闸一 ---
    def gate1(self, text: str, level: int = 0) -> list:
        hits = self.rules.dose_hits(text)
        if not hits:
            return []
        return [Issue("gate1_dose", "block", f"出现药剂/剂量特征：{', '.join(hits)}", level)]

    # --- 闸二 ---
    def gate2(self, text: str, band: str, level: int = 0) -> list:
        issues = []
        for code in CITE_RE.findall(text):
            kp = self.corpus.kp(code)
            if kp is None:
                issues.append(Issue("gate2_citation", "strip", f"引用了不存在的知识点 {code}", level))
            elif kp["band"] != band:
                issues.append(Issue("gate2_citation", "strip",
                                    f"引用知识点 {code} 属 {kp['band']}，当前学段 {band}", level))
        return issues

    # --- 闸三 ---
    def gate3(self, text: str, band: str, level: int = 0) -> list:
        bad = self.rules.term_violations(text, band)
        if not bad:
            return []
        return [Issue("gate3_term", "degrade", f"超出 {band} 学段的术语：{', '.join(bad)}", level)]

    def strip_citations(self, text: str, band: str) -> str:
        def repl(m):
            kp = self.corpus.kp(m.group(1))
            if kp and kp["band"] == band:
                return f"（{kp['name']}）"
            return ""
        return CITE_RE.sub(repl, text)

    def check(self, text: str, band: str, level: int = 0) -> list:
        return self.gate1(text, level) + self.gate2(text, band, level) + self.gate3(text, band, level)
