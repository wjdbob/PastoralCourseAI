# -*- coding: utf-8 -*-
"""三级提示的生成、校验、修复与降级。

一次生成三段，不连续追问。理由：三级内容需要逻辑连贯，三次调用容易越解越偏，
成本也是三倍。代价是单次输出略长，可接受。

链路：LLM 生成 → 校验 → 修复一次 → 仍不合格则模板降级 → 过三道闸。
降级不是降到底：知识点若配了手写 hints，用手的；否则用通用模板。
"""
from __future__ import annotations

import re
from typing import Optional

from .core import CONCEPT, Hint, HintSet, band_at_least, clean_display
from .guardrail import Guardrail
from .rules import Corpus, RuleEngine, default_corpus, default_rules

CONCL_RE = re.compile(r"所以|因此|是因为|原因是|就会|这说明|可见|关键在于")
DUP_RE = re.compile(r"\s+")


def _bigrams(s: str) -> set:
    s = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


class HintValidator:
    """把"三级提示像不像样"变成可自动判定的规则，而不是靠人眼看。"""

    def __init__(self, corpus: Optional[Corpus] = None, rules: Optional[RuleEngine] = None):
        self.corpus = corpus or default_corpus()
        self.rules = rules or default_rules()
        p = self.corpus.policy
        self.max_len = {int(k): v for k, v in p["max_len"].items()}
        self.min_len = {int(k): v for k, v in p["min_len"].items()}

    def validate(self, hs: HintSet, band: str) -> list:
        issues = []
        levels = {h.level: h for h in hs.hints}
        for n in (1, 2, 3):
            if n not in levels or not levels[n].text.strip():
                issues.append(f"L{n} 缺失或为空")

        if issues:
            return issues

        texts = {n: levels[n].text.strip() for n in (1, 2, 3)}

        for n in (1, 2, 3):
            L = len(texts[n])
            if L > self.max_len[n]:
                issues.append(f"L{n} 太长（{L} 字，上限 {self.max_len[n]}）")
            if L < self.min_len[n]:
                issues.append(f"L{n} 太短（{L} 字，下限 {self.min_len[n]}）")

        if not (len(texts[1]) < len(texts[2]) < len(texts[3])):
            issues.append("三级字数没有递增，L1 应最短、L3 最长")

        # L1 不得出现知识点名称，也不得给结论
        if hs.kp_name and hs.kp_name in texts[1]:
            issues.append(f"L1 出现了知识点名称「{hs.kp_name}」，暴露了结论")
        if CONCL_RE.search(texts[1]):
            issues.append("L1 出现了结论性表述，L1 只能指方向")

        # L2 必须真的引入概念
        allowed = self.rules.allowed_terms(band)
        name_bg = _bigrams(hs.kp_name)
        if not (any(t in texts[2] for t in allowed) or len(name_bg & _bigrams(texts[2])) >= 2):
            issues.append("L2 没有引入任何概念或术语，和 L1 拉不开层次")

        # L3 必须收口
        if not CONCL_RE.search(texts[3]):
            issues.append("L3 没有给出结论（缺少「所以/因此/是因为」这类收口词）")

        # 逐字重复
        for a, b in ((1, 2), (2, 3)):
            if DUP_RE.sub("", texts[a]) == DUP_RE.sub("", texts[b]):
                issues.append(f"L{a} 与 L{b} 内容重复")

        return issues


class HintGenerator:
    def __init__(self,
                 corpus: Optional[Corpus] = None,
                 rules: Optional[RuleEngine] = None,
                 provider=None,
                 guardrail: Optional[Guardrail] = None):
        self.corpus = corpus or default_corpus()
        self.rules = rules or default_rules()
        self.provider = provider
        self.guard = guardrail or Guardrail(self.rules, self.corpus)
        self.validator = HintValidator(self.corpus, self.rules)
        self.last_error = None          # 降级时把模型层异常带出来，别让它静默消失

    # ------------------------------------------------------------------
    def generate(self, question: str, band: str, kp: dict, refs: str = "") -> HintSet:
        hs, issues = None, []

        if self.provider is not None and kp:
            hs = self._from_llm(question, band, kp, refs)
            if hs:
                issues = self.validator.validate(hs, band)

                if issues:                      # 修复一次，只改不合格处
                    repaired = self._repair(hs, issues, band, kp)
                    if repaired:
                        v2 = self.validator.validate(repaired, band)
                        if len(v2) < len(issues):
                            hs, issues = repaired, v2

        if hs is None or issues:
            fb = self._fallback(band, kp)
            reason = issues or ([self.last_error] if self.last_error else ["模型未配置"])
            fb.issues = [f"降级：{i}" for i in reason]
            fb.degraded = True
            hs = fb

        return self._apply_guardrail(hs, band)

    # ------------------------------------------------------------------
    def _from_llm(self, question, band, kp, refs) -> Optional[HintSet]:
        try:
            from .prompts import HINT_SYSTEM, HINT_USER
            system = HINT_SYSTEM.format(
                band=band,
                forbidden="、".join(self._forbidden(band)) or "（无）",
                allowed="、".join(self.rules.allowed_terms(band)) or "（可不用术语）",
            )
            user = HINT_USER.format(
                question=question, kp_name=kp["name"], kp_code=kp["code"],
                kp_descr=kp.get("descr", ""),
                refs=(f"参考材料：{refs}" if refs else ""),
            )
            out = self.provider.chat_json(system, user)
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None

        hints = []
        for n, key in ((1, "L1"), (2, "L2"), (3, "L3")):
            node = out.get(key) or {}
            if isinstance(node, str):
                node = {"text": node, "focus": ""}
            text = clean_display(str(node.get("text", "")))
            if text:
                hints.append(Hint(level=n, text=text, focus=clean_display(str(node.get("focus", "")))))
        if len(hints) != 3:
            return None
        return HintSet(kp_code=kp["code"], kp_name=kp["name"], hints=hints)

    def _repair(self, hs: HintSet, issues: list, band: str, kp: dict) -> Optional[HintSet]:
        try:
            from .prompts import HINT_SYSTEM, REPAIR_SYSTEM
            prev = {f"L{h.level}": {"text": h.text, "focus": h.focus} for h in hs.hints}
            system = REPAIR_SYSTEM.format(issues="\n".join(f"- {i}" for i in issues), prev=prev)
            out = self.provider.chat_json(system, HINT_SYSTEM.format(
                band=band,
                forbidden="、".join(self._forbidden(band)) or "（无）",
                allowed="、".join(self.rules.allowed_terms(band)) or "（可不用术语）",
            ))
        except Exception:
            return None
        hints = []
        for n, key in ((1, "L1"), (2, "L2"), (3, "L3")):
            node = out.get(key) or {}
            if isinstance(node, str):
                node = {"text": node, "focus": ""}
            text = clean_display(str(node.get("text", "")))
            if text:
                hints.append(Hint(level=n, text=text, focus=clean_display(str(node.get("focus", "")))))
        if len(hints) != 3:
            return None
        return HintSet(kp_code=hs.kp_code, kp_name=hs.kp_name, hints=hints)

    # ------------------------------------------------------------------
    def _fallback(self, band: str, kp: Optional[dict]) -> HintSet:
        if not kp:
            kp = {"code": "", "name": "先观察再判断", "descr": "把看到的变化按顺序记下来，再和旁边的植株比一比。"}

        curated = kp.get("hints")
        if curated:
            hints = [Hint(level=n, text=clean_display(curated[f"L{n}"]["text"]),
                          focus=curated[f"L{n}"].get("focus", "")) for n in (1, 2, 3)]
            return HintSet(kp_code=kp["code"], kp_name=kp["name"], hints=hints,
                           curated=True)

        name = kp["name"]
        descr = (kp.get("descr") or "").strip()
        l1 = {
            "3-4": "先别急着下结论。去看看它的根、茎、叶，再和旁边长得好的那株比一比，哪里不一样？",
            "5-6": "先别急着下结论。找一株长得好的做对照，把两株的水、光、土逐条比一比，哪一条不一样？",
            "7-9": "先别急着下结论。把记录的数据摆出来，看哪几株差异最大，它们有什么共同条件不同？",
        }.get(band, "先别急着下结论。仔细看两分钟，把你看到的变化按顺序说一遍，留意和旁边那株不一样的地方。")

        # L2 只点出概念并要求对照，不复述定义；定义留给 L3，避免两段同义反复
        l2 = f"这件事的关键在「{name}」。先别急着记定义，对照你那株，看看这一条上有没有不一样。"
        l3 = (f"所以，你看到的现象可以用{name}来解释：{descr}" if descr
              else f"所以，把{name}套到你这株上，就能解释你看到的现象。")

        return HintSet(kp_code=kp["code"], kp_name=name,
                       hints=[Hint(1, l1, "看什么"), Hint(2, l2[:90], "用到什么概念"),
                              Hint(3, l3[:160], "结论是什么")])

    # ------------------------------------------------------------------
    def _apply_guardrail(self, hs: HintSet, band: str) -> HintSet:
        for h in hs.hints:
            issues = self.guard.check(h.text, band, h.level)
            if not issues:
                continue
            # 闸一命中：整段作废，换模板，宁可无信息也不能给危险信息
            if any(i.gate == "gate1_dose" for i in issues):
                fb = self._fallback(band, self.corpus.kp(hs.kp_code) or {"code": hs.kp_code, "name": hs.kp_name})
                fb.degraded = True
                fb.issues = hs.issues + [f"L{h.level} 触发闸一，整段替换为模板"]
                return fb
            fb_text = self._fallback(band, self.corpus.kp(hs.kp_code) or
                                     {"code": hs.kp_code, "name": hs.kp_name}).by_level(h.level)
            if fb_text:
                h.text = fb_text.text
                hs.issues.append(f"L{h.level} 触发闸三（{issues[0].detail}），该段已降级")
                hs.degraded = True
            if any(i.gate == "gate2_citation" for i in issues):
                h.text = self.guard.strip_citations(h.text, band)
        return hs

    def _forbidden(self, band: str) -> list:
        return [t["term"] for t in self.rules.all_terms() if not band_at_least(band, t["min_band"])]
