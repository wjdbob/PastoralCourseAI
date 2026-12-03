# -*- coding: utf-8 -*-
"""答疑路由分类器。

三段式：
  1) 规则前置：block 级命中直接判 safety，短路，不经模型。
  2) 基线分类：中文疑问特征打分，无模型也能跑，田间断网时顶上。
  3) 模型分类：可选，few-shot 输出单标签 + 置信度；与基线加权融合。

两个刻意的产品决策：
  - confirm 级规则**不**短路，只加 operation 分数。否则「为什么要打杈」会被误判成操作类。
  - 融合后置信度不足或 fact/concept 难分时，一律回落到 concept（引导）。因为 fact 直答等于给答案，
    错判 fact 的代价远高于错判 concept。
"""
from __future__ import annotations

import re
from typing import Optional

from .core import (ALLOW, BLOCK, CONCEPT, CONFIRM, FACT, OPERATION, SAFETY,
                   RouteResult, normalize)
from .rules import Corpus, RuleEngine, default_corpus, default_rules

# 疑问特征权重。只用于基线，不追求语言学严谨，追求可解释、可调。
FEATURES = {
    FACT: [
        (r"叫什么|叫啥|的名字|名字是", 2.4),
        (r"这是什么|那是什么|是个什么东西|是什么东西", 2.6),
        (r"是什么[?。]?$", 1.9),
        (r"长什么样|什么样子|什么颜色|什么形状", 2.0),
        # 原来这里还收「几个」，但它同时是操作类的数量问法（留几个果、摘几个），
        # 结果 fact 抢走了操作题。只保留描述性状的数量问法。
        (r"有几种|几片|几根|多少个瓣", 1.4),
        (r"哪个位置|什么位置|哪里|哪儿", 2.0),
        (r"干什么用|做什么用|干嘛用|干什么的", 1.7),
        (r"哪一种|哪一个|哪一类", 2.0),
        # 「发育成什么」是事实性对应，不是要解释原因
        (r"(发育|变|长)成(什么|啥)", 2.0),
        # 仪器读数、刻度辨认
        (r"哪条线|哪一格|读哪个数|刻度", 1.8),
        # 「茎是软的还是硬的」是描述性状；限定句尾的「是X的还是Y的」，
        # 避免把「早上浇好还是傍晚浇好」这类选择问句抢过来
        (r"是.{1,4}的还是.{1,4}的[?。]?$", 2.2),
    ],
    CONCEPT: [
        (r"为什么|为何", 2.6),
        (r"怎么回事|怎么会|咋回事", 2.4),
        (r"什么原因|原因是什么|因为什么", 2.2),
        (r"是什么意思|什么意思|啥意思|含义", 2.4),
        (r"有什么用|有什么好处|有什么作用|什么道理", 1.5),
        # 选择问句本身指向解释，但权重不能高过操作动词 + 还是（见 OPERATION）
        (r"是.{1,10}还是.{1,10}", 1.2),
        (r"说明了什么|说明什么|意味着", 1.8),
    ],
    OPERATION: [
        (r"要不要|该不该|需不需要|用不用", 2.2),
        (r"多少|几天|多久|什么时候|几月份|从哪|留多少|间距", 2.2),
        # 低年级和高年级都会用的参数问法，原来一条都没收
        (r"几次|几遍|几回|几把|几勺|几株|几列|几行|几片叶|留几|隔几", 2.2),
        (r"多深|多高|多远|多长|多宽|多密", 2.0),
        (r"怎么弄|怎么做|如何|怎样", 1.6),
        (r"可以摘|能摘|摘了|能收|可以收", 2.0),
        (r"可不可以|能不能", 1.6),
        (r"需要.{0,4}吗|要.{0,3}吗", 1.2),
        # 「浇水是早上浇好还是傍晚浇好」：操作动词 + 还是，问的是选哪个做法
        (r"(浇|施肥|施|摘|剪|掐|搭|种|挖|拔|留|测|量|整枝|扦插).{0,8}(还是|或者)", 2.4),
        # 测量与记录规范
        (r"怎么量|量到|测量|测一下|怎么测|记哪几", 2.0),
    ],
}

_CONFIRM_WEIGHT = 2.3
_SMOOTH = 0.15


class BaselineClassifier:
    """纯规则基线。无网络、无模型也可用，作为降级档位与对照基准。"""

    name = "baseline"

    def score(self, question: str) -> dict:
        s = normalize(question)
        raw = {FACT: 0.0, CONCEPT: 0.0, OPERATION: 0.0}
        for t, pats in FEATURES.items():
            for pat, w in pats:
                if re.search(pat, s):
                    raw[t] += w
        if not any(raw.values()):
            return {FACT: 0.25, CONCEPT: 0.25, OPERATION: 0.25}
        total = sum(raw.values()) + _SMOOTH * 3
        return {k: (v + _SMOOTH) / total for k, v in raw.items()}


class LLMClassifier:
    """模型分类。依赖 provider.chat_json；不可用时返回 None，由上层回落基线。"""

    name = "llm"

    def __init__(self, provider):
        self.provider = provider

    def score(self, question: str, band: str, context: str = "") -> Optional[dict]:
        if self.provider is None:
            return None
        try:
            from .prompts import CLASSIFY_SYSTEM, CLASSIFY_USER
            out = self.provider.chat_json(
                CLASSIFY_SYSTEM,
                CLASSIFY_USER.format(band=band, context=context or "（无）", question=question),
            )
        except Exception:                      # 超时/解析失败一律回落基线
            return None
        t = (out or {}).get("type")
        if t not in (FACT, CONCEPT, OPERATION, SAFETY):
            return None
        try:
            conf = float(out.get("confidence", 0.0))
        except (TypeError, ValueError):
            conf = 0.0
        conf = min(max(conf, 0.0), 1.0)
        rest = (1.0 - conf) / 3.0
        dist = {k: rest for k in (FACT, CONCEPT, OPERATION)}
        if t == SAFETY:
            # 模型判安全类直接透传，交上层走 block 话术
            return {SAFETY: conf, FACT: rest / 2, CONCEPT: rest / 2 + rest, OPERATION: rest}
        dist[t] = conf + rest
        return dist


class Router:
    def __init__(self,
                 corpus: Optional[Corpus] = None,
                 rules: Optional[RuleEngine] = None,
                 llm: Optional[LLMClassifier] = None):
        self.corpus = corpus or default_corpus()
        self.rules = rules or default_rules()
        self.baseline = BaselineClassifier()
        self.llm = llm
        p = self.corpus.policy
        self.threshold = p.get("concept_threshold", 0.6)
        self.margin = p.get("margin", 0.12)
        self.w_rule = p.get("rule_weight", 0.45)
        self.w_llm = p.get("llm_weight", 0.55)

    # ------------------------------------------------------------------
    def route(self, question: str, band: str, task_card: Optional[dict] = None) -> RouteResult:
        pre = self.rules.precheck(question)

        # 1) block 短路：不给答案，直接转人工
        if pre and pre["level"] == BLOCK:
            return RouteResult(
                type=SAFETY, confidence=1.0, risk_level=BLOCK, source="rule",
                matched_rule=pre["category"], reply_template=pre["reply"],
                reason=f"命中 {pre['category']} 规则（id={pre['rule_id']}），短路不经模型",
            )

        # 2) 基线打分
        p_rule = self.baseline.score(question)

        # 3) confirm 规则只加分，不短路
        risk = ALLOW
        reply_template = None
        if pre and pre["level"] == CONFIRM:
            risk = CONFIRM
            reply_template = pre["reply"]
            p_rule[OPERATION] = min(p_rule.get(OPERATION, 0.0) + _CONFIRM_WEIGHT / 12.0, 1.0)

        # 4) 模型打分（可选）
        context = ""
        if task_card:
            context = f"当前任务：{task_card.get('title', '')}；关联知识点：{task_card.get('kp_names', '')}"
        p_llm = self.llm.score(question, band, context) if self.llm else None

        if p_llm and SAFETY in p_llm and p_llm[SAFETY] >= 0.7:
            return RouteResult(
                type=SAFETY, confidence=p_llm[SAFETY], risk_level=BLOCK, source="llm",
                matched_rule="model_safety",
                reply_template="这个问题老师来处理比较稳妥，请举手叫老师过来。",
                reason="模型以高置信度判为安全类，按 block 处理",
            )

        scores = self._fuse(p_rule, p_llm)
        typ, conf, why = self._decide(scores)
        source = "fused" if p_llm else "baseline"

        return RouteResult(
            type=typ, confidence=round(conf, 3), risk_level=risk, source=source,
            matched_rule=pre["category"] if pre else None,
            reply_template=reply_template, scores={k: round(v, 3) for k, v in scores.items()},
            reason=why,
        )

    # ------------------------------------------------------------------
    def _fuse(self, p_rule: dict, p_llm: Optional[dict]) -> dict:
        keys = (FACT, CONCEPT, OPERATION)
        if not p_llm:
            return {k: p_rule.get(k, 0.0) for k in keys}
        return {k: self.w_rule * p_rule.get(k, 0.0) + self.w_llm * p_llm.get(k, 0.0) for k in keys}

    def _decide(self, scores: dict):
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        (t1, s1), (t2, s2) = ranked[0], ranked[1]
        margin = s1 - s2

        if s1 < self.threshold:
            return CONCEPT, max(s1, 0.5), f"最高分 {s1:.2f} < 阈值 {self.threshold}，按概念类兜底"
        if margin < self.margin:
            # fact 与 concept 难分时选 concept：直答等于给答案，代价更高
            return CONCEPT, s1, f"{t1}/{t2} 分差 {margin:.2f} < {self.margin}，按概念类兜底"
        return t1, s1, f"{t1} 领先 {margin:.2f}"


def build_router(provider=None) -> Router:
    llm = LLMClassifier(provider) if provider else None
    return Router(llm=llm)
