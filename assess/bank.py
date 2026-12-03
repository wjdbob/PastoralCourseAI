# -*- coding: utf-8 -*-
"""题库：加载、质量校验、候选检索。

组卷的第一道坎不是抽题算法，是题目本身不干净：
错项没有诊断 -> 看板只能报正确率，说不出"错在哪种误解"；
答案键不在选项里 -> 全班都答错，看板显示"这个知识点没掌握"，其实是题目坏了。
所以入库前先过一遍闸，坏题直接拒，不参与组卷。
"""
from __future__ import annotations

import json
import os
from typing import Iterable, Optional

OBJECTIVE = ("single", "multi", "judge", "sort")
HERE = os.path.dirname(os.path.abspath(__file__))


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Item(dict):
    """题目对象，按键取值，保持与 JSON 一致，方便直接落库/序列化。"""

    @property
    def id(self) -> str:
        return self["id"]

    @property
    def kp(self) -> str:
        return self["kp"]

    @property
    def objective(self) -> bool:
        return self["type"] in OBJECTIVE


class Bank:
    def __init__(self, path: Optional[str] = None):
        self.path = path or os.path.join(HERE, "questions.json")
        raw = _load(self.path)
        self.meta = raw.get("meta", {})
        self.questions = [Item(q) for q in raw["questions"]]
        self._by_id = {q["id"]: q for q in self.questions}
        self.issues = self._validate()

    # ------------------------------------------------------------------
    # 质量闸
    # ------------------------------------------------------------------
    def _validate(self) -> list:
        """返回 [{"id","level","msg"}]。level=reject 的题不得参与组卷。"""
        out = []
        seen = set()
        for q in self.questions:
            qid = q.get("id", "?")
            if qid in seen:
                out.append({"id": qid, "level": "reject", "msg": "题目 ID 重复"})
            seen.add(qid)

            for f in ("id", "band", "kp", "type", "stem", "answer", "status"):
                if not q.get(f):
                    out.append({"id": qid, "level": "reject", "msg": f"缺字段 {f}"})
            if q.get("type") not in OBJECTIVE + ("short", "image"):
                out.append({"id": qid, "level": "reject", "msg": f"未知题型 {q.get('type')}"})

            if q.get("status") != "approved":
                out.append({"id": qid, "level": "warn", "msg": "未审核，不参与组卷"})
                continue

            if q.get("type") == "short":
                if not isinstance(q.get("answer"), dict) or not q["answer"].get("text"):
                    out.append({"id": qid, "level": "reject", "msg": "主观题缺参考答案"})
                if q.get("distractor_diag"):
                    out.append({"id": qid, "level": "warn", "msg": "主观题不应有错项诊断"})
                continue

            opts = q.get("options") or []
            keys = [o.get("key") for o in opts]
            if len(keys) < 2:
                out.append({"id": qid, "level": "reject", "msg": "客观题选项少于 2 个"})
                continue
            if len(set(keys)) != len(keys):
                out.append({"id": qid, "level": "reject", "msg": "选项 key 重复"})
            ans = q.get("answer")
            if not isinstance(ans, list) or not ans:
                out.append({"id": qid, "level": "reject", "msg": "答案必须是数组"})
                continue
            bad = [a for a in ans if a not in keys]
            if bad:
                out.append({"id": qid, "level": "reject",
                            "msg": f"答案键 {bad} 不在选项中 —— 上线后会导致全班判错"})
            if q["type"] == "judge" and set(keys) != {"T", "F"}:
                out.append({"id": qid, "level": "reject", "msg": "判断题选项必须恰为 T/F"})

            diag = q.get("distractor_diag") or {}
            missing = [k for k in keys if k not in ans and k not in diag]
            if missing:
                out.append({"id": qid, "level": "reject",
                            "msg": f"错项 {missing} 缺诊断 —— 看板无法解释错在哪"})
            extra = [k for k in diag if k in ans]
            if extra:
                out.append({"id": qid, "level": "warn",
                            "msg": f"正确项 {extra} 也写了诊断，请确认是否为多选"})

            if not q.get("tier"):
                out.append({"id": qid, "level": "warn", "msg": "缺 tier，按 base 处理"})
            if not q.get("est_sec"):
                out.append({"id": qid, "level": "warn", "msg": "缺 est_sec，按题型默认值处理"})
            if q.get("bloom") not in (1, 2, 3, 4, 5, 6):
                out.append({"id": qid, "level": "warn", "msg": "缺 bloom，认知层级统计会失真"})
        return out

    # ------------------------------------------------------------------
    def rejected_ids(self) -> set:
        return {i["id"] for i in self.issues if i["level"] == "reject"}

    def approved(self, topic_id: Optional[str] = None) -> list:
        """topic_id 为 None 时不过滤 —— v0.1 全部调用方零改动。"""
        bad = self.rejected_ids()
        return [q for q in self.questions
                if q["status"] == "approved" and q["id"] not in bad
                and (topic_id is None or q.get("topic_id") == topic_id)]

    def get(self, qid: str) -> Optional[Item]:
        return self._by_id.get(qid)

    def kp_codes(self, band: Optional[str] = None,
                 topic_id: Optional[str] = None) -> list:
        seen = []
        for q in self.approved(topic_id):
            if band and q["band"] != band:
                continue
            if q["kp"] not in seen:
                seen.append(q["kp"])
        return seen

    def pool(self, band: str, kps: Iterable[str],
             topic_id: Optional[str] = None) -> list:
        """组卷候选池。v0.5 多课题后必须按 topic_id 隔离，否则会把番茄题
        组进黄瓜课题的卷子 —— 这是最隐蔽的一类串课题。"""
        kps = set(kps)
        return [q for q in self.approved(topic_id)
                if q["band"] == band and q["kp"] in kps]

    # ------------------------------------------------------------------
    @staticmethod
    def grade(question: dict, answer) -> Optional[bool]:
        """判卷。主观题返回 None（需教师批改）。绝不在这里猜。"""
        if question["type"] not in OBJECTIVE:
            return None
        if answer is None:
            return False
        chosen = answer if isinstance(answer, list) else [answer]
        return set(map(str, chosen)) == set(map(str, question["answer"]))

    def is_correct_key_suspect(self, question: dict) -> bool:
        """答案键体检的静态部分：正确项诊断里出现"正确"字样，通常是标错。"""
        if not question.objective:
            return False
        diag = question.get("distractor_diag") or {}
        for k in question["answer"]:
            if "正确" in str(diag.get(k, "")):
                return True
        return False
