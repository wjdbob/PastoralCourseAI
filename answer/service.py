# -*- coding: utf-8 -*-
"""答疑编排：路由 → 按类型产出不同形态的回答。"""
from __future__ import annotations

from typing import Optional

from .classifier import LLMClassifier, Router
from .core import (ALLOW, BLOCK, CONCEPT, CONFIRM, FACT, OPERATION, SAFETY,
                   Answer, RouteResult)
from .guardrail import Guardrail
from .hints import HintGenerator
from .prompts import OPERATION_CONFIRM_SUFFIX, SAFETY_TRANSFER_TEXT
from .core import normalize
from .rules import Corpus, RuleEngine, default_corpus, default_rules


def _meaningful_len(text: str) -> int:
    import re
    return len(re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", normalize(text)))


import re as _re

_DEF_Q = _re.compile(r"(什么是|是什么|是什么意思|指什么|指的是)")


class AnswerService:
    def __init__(self, provider=None,
                 corpus: Optional[Corpus] = None,
                 rules: Optional[RuleEngine] = None):
        self.corpus = corpus or default_corpus()
        self.rules = rules or default_rules()
        self.provider = provider
        self.router = Router(self.corpus, self.rules,
                             LLMClassifier(provider) if provider else None)
        self.hints = HintGenerator(self.corpus, self.rules, provider,
                                   Guardrail(self.rules, self.corpus))

    # ------------------------------------------------------------------
    def answer(self, question: str, band: str,
               kp_code: Optional[str] = None,
               task_card: Optional[dict] = None) -> Answer:
        route = self.router.route(question, band, task_card)
        logs = [f"route={route.type} conf={route.confidence} src={route.source} risk={route.risk_level}"]

        kp = self.corpus.pick_kp(question, band, kp_code)
        if kp is None and route.type in (CONCEPT, FACT):
            logs.append("未匹配到知识点，可能命中未覆盖问题")

        # 「子房是什么」被分到事实类，就会答成「这是番茄的花」。问的是知识点
        # 定义时应该走引导，直接把定义倒出来等于替学生把结论说了。
        if route.type == FACT and kp is not None and _DEF_Q.search(question):
            route.type = CONCEPT
            logs.append("reclassify: 问的是知识点定义，按概念类引导")

        # 信息量不足时不硬答，也不转教师，先反问一句
        if _meaningful_len(question) < 6 and route.type != SAFETY:
            return Answer(route=route,
                          text="你想问的是哪一株、哪个部位？说具体一点，我才能帮你判断。",
                          transfer=False, logs=logs + ["clarify: 问题信息量不足，先反问"])

        if route.type == SAFETY:
            return Answer(route=route,
                          text=route.reply_template or SAFETY_TRANSFER_TEXT,
                          transfer=True, logs=logs + ["safety: 不生成答案，转教师"])

        if route.type == OPERATION:
            return self._operation(route, logs)

        if route.type == FACT:
            return self._fact(route, kp, band, logs, question)

        # confirm 规则命中却没有知识点可挂：说明这是个操作问题被融合成了概念类，
        # 回退到操作类话术，别用「老师更了解」把具体指引糊过去
        if route.type == CONCEPT and route.reply_template and kp is None:
            route.type = OPERATION
            return self._operation(route, logs + ["fallback: confirm 命中且无知识点，按操作类回答"])

        # concept
        hs = self.hints.generate(question, band, kp) if kp else None
        if hs is None:
            return Answer(route=route,
                          text="老师更了解你这块地的情况，先把看到的说给老师听？",
                          transfer=True, logs=logs + ["concept: 无匹配知识点，转教师"])
        if hs.degraded:
            src = "手写兜底" if hs.curated else "通用模板"
            logs.append(f"hints: {src}（" + "；".join(hs.issues[:2]) + "）")
        return Answer(route=route, text=hs.by_level(1).text, hints=hs,
                      transfer=route.risk_level == CONFIRM, logs=logs)

    # ------------------------------------------------------------------
    def _operation(self, route: RouteResult, logs: list) -> Answer:
        if route.risk_level == BLOCK:
            return Answer(route=route, text=route.reply_template or SAFETY_TRANSFER_TEXT,
                          transfer=True, logs=logs + ["operation: 被判 block，转教师"])
        if route.reply_template:
            text = route.reply_template
            if route.risk_level == CONFIRM and "确认" not in text:
                text = text + OPERATION_CONFIRM_SUFFIX
            return Answer(route=route, text=text, transfer=route.risk_level == CONFIRM, logs=logs)
        return Answer(route=route,
                      text="先别定。看看土壤和叶片现在的状态，把你的判断说给老师，由老师定这一锄怎么下。"
                           + OPERATION_CONFIRM_SUFFIX,
                      transfer=True, logs=logs + ["operation: 无对应规则，走通用话术"])

    def _fact(self, route: RouteResult, kp: Optional[dict], band: str, logs: list,
              question: str = "") -> Answer:
        obj = self.corpus.pick_object(question)
        if obj is None:
            return Answer(route=route,
                          text="这个我不敢乱说，怕认错。先把它的样子画下来或者拍下来，等老师过来问一句？",
                          transfer=True, logs=logs + ["fact: 实物名词表未命中，转教师（不猜）"])
        text = f"这是{obj['name']}。{obj['note']} 你是怎么认出来的？"
        return Answer(route=route, text=text, transfer=False, logs=logs)


def build(provider=None) -> AnswerService:
    return AnswerService(provider=provider)
