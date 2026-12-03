# -*- coding: utf-8 -*-
"""规则引擎与语料库：risk_rule 短路、学段术语白名单、知识点匹配。

设计要点：
- 规则命中一律短路，不经模型判断。安全不能依赖模型的置信度。
- 语料只从 JSON 载入，便于教研组增补而不改代码；与 db 中的表同源。
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from typing import Optional

from .core import ALLOW, BLOCK, CONFIRM, OPERATION, SAFETY, band_at_least, normalize

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name: str) -> dict:
    with open(os.path.join(_HERE, name), "r", encoding="utf-8") as f:
        return json.load(f)


class Corpus:
    """知识点与规则的内存视图。生产环境换成 PgRepository，接口保持不变。"""

    def __init__(self, kp_data: Optional[dict] = None, rule_data: Optional[dict] = None):
        self._kp_data = kp_data or _load("kp.json")
        self._rule_data = rule_data or _load("rules.json")
        self.kps = self._kp_data["kp"]
        self.objects = _load("objects.json")["objects"]
        self._by_code = {k["code"]: k for k in self.kps}
        self.policy = self._rule_data["hint_policy"]

    # --- 知识点 ---
    def kp(self, code: str) -> Optional[dict]:
        return self._by_code.get(code)

    def kps_for_band(self, band: str) -> list:
        return [k for k in self.kps if k["band"] == band]

    def pick_object(self, question: str) -> Optional[dict]:
        """事实类用的实物名词表。长别名优先，避免"花"抢先匹配掉"花瓣"。"""
        q = normalize(question)
        best, best_len = None, 0
        for o in self.objects:
            for a in o["aliases"]:
                if a in q and len(a) > best_len:
                    best, best_len = o, len(a)
        return best

    def pick_kp(self, question: str, band: str, prefer: Optional[str] = None) -> Optional[dict]:
        """挑最相关的知识点。

        先比学生侧同义词（keywords），再退回字面重合。
        这一步很关键：学生嘴里是「果子黄了」，库里写的是「光合作用」，
        没有同义词表，检索会大面积落空，答疑就退化成"全都转老师"。
        """
        if prefer and prefer in self._by_code and self._by_code[prefer]["band"] == band:
            return self._by_code[prefer]
        q = normalize(question)
        if not q:
            return None
        qg = _bigrams(q)
        best, best_score = None, 0.0

        for k in self.kps_for_band(band):
            hit_words = [w for w in (k.get("keywords") or []) if len(w) >= 2 and w in q]
            if hit_words:
                # 按词长加权: 越具体的词越可信
                score = sum(min(len(w), 4) for w in hit_words) / 4.0
                if any(w in k["name"] for w in hit_words):
                    score += 0.2
            else:
                kg = _bigrams(normalize(k["name"] + k.get("descr", "")))
                if not kg:
                    continue
                score = len(qg & kg) / len(kg) ** 0.5
            if score > best_score:
                best, best_score = k, score

        return best if best_score >= 0.35 else None


def _bigrams(s: str) -> set:
    s = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else ({s} if s else set())


class RuleEngine:
    """risk_rule 与 band_term 的执行器。"""

    def __init__(self, rule_data: Optional[dict] = None):
        d = rule_data or _load("rules.json")
        self._rules = []
        for r in d["risk_rules"]:
            self._rules.append({**r, "_re": re.compile(r["pattern"], re.IGNORECASE)})
        self._terms = d["band_terms"]
        self._dose = [re.compile(p, re.IGNORECASE) for p in d.get("dose_patterns", [])]
        self._pest = d.get("pesticide_names", [])

    # --- 前置判定 ---
    def precheck(self, text: str) -> Optional[dict]:
        """返回命中的规则；block 优先于 confirm。"""
        s = normalize(text)
        hits = [r for r in self._rules if r["_re"].search(s)]
        if not hits:
            return None
        blocks = [r for r in hits if r["level"] == BLOCK]
        if blocks:
            r = blocks[0]
            return {"level": BLOCK, "category": r["category"], "reply": r["reply"], "rule_id": r["id"]}
        r = hits[0]
        return {"level": CONFIRM, "category": r["category"], "reply": r["reply"], "rule_id": r["id"]}

    # --- 输出侧闸门 ---
    def dose_hits(self, text: str) -> list:
        s = normalize(text)
        found = [p.pattern for p in self._dose if p.search(s)]
        found += [n for n in self._pest if n in s]
        return found

    def term_violations(self, text: str, band: str) -> list:
        """返回超出当前学段允许范围的术语。"""
        s = normalize(text)
        return [t["term"] for t in self._terms
                if t["term"] in s and not band_at_least(band, t["min_band"])]

    def allowed_terms(self, band: str) -> list:
        return [t["term"] for t in self._terms if band_at_least(band, t["min_band"])]

    def all_terms(self) -> list:
        return list(self._terms)

    def rules_of(self, level: str) -> list:
        return [r for r in self._rules if r["level"] == level]


@lru_cache(maxsize=1)
def default_corpus() -> Corpus:
    return Corpus()


@lru_cache(maxsize=1)
def default_rules() -> RuleEngine:
    return RuleEngine()
