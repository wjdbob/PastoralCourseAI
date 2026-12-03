# -*- coding: utf-8 -*-
"""产物落盘与发布闸。

发布闸是这一层唯一的理由：备课生成的东西默认是 draft，教师点"发布"前
必须过一次汇总校验。判定用报告，不用布尔——教师要知道"差哪一条"。
"""
from __future__ import annotations

import json
import os
import time
from typing import Optional

from .models import BLOCKER, WARN, Issue

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)


class PrepStore:
    def __init__(self, root: Optional[str] = None):
        self.root = root or os.path.join(ROOT, "data", "prep")
        os.makedirs(self.root, exist_ok=True)

    def _path(self, *parts) -> str:
        return os.path.join(self.root, *parts)

    def _write(self, path: str, obj) -> str:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        return path

    # ------------------------------------------------------------------
    def save_plan(self, plan) -> str:
        return self._write(self._path(f"plan_{plan.band}_p{plan.period_no}.json"), plan.to_dict())

    def save_tasks(self, band: str, cards: list) -> str:
        return self._write(self._path(f"tasks_{band}.json"),
                           [t.to_dict() for t in sorted(cards, key=lambda x: x.seq)])

    def save_advice(self, band: str, period_no: int, advices: list) -> str:
        return self._write(self._path(f"advice_{band}_p{period_no}.json"),
                           [a.to_dict() for a in advices])

    def load_plan(self, band: str, period_no: int) -> Optional[dict]:
        p = self._path(f"plan_{band}_p{period_no}.json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    # ------------------------------------------------------------------
    # 课时勾选。单独一个文件，不写回 topic.json：
    # 种子是教研组的初稿，教师的改动是运行数据，两者混在一起，
    # 一次 git checkout 就会把老师一下午的勾选冲掉。
    # ------------------------------------------------------------------
    @property
    def selections_path(self) -> str:
        return self._path("selections.json")

    def load_selections(self) -> dict:
        p = self.selections_path
        if not os.path.exists(p):
            return {}
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def _topic_version(self) -> int:
        """读 topic.json 里的课时设计版本，给没显式传的调用方兜底。

        兜底是必须的：save_selection 一旦漏写版本，加载时就会被当成
        "版本未知"而走复核，教师刻意改的勾选会被判成漂移——静默丢数据。
        """
        try:
            with open(os.path.join(_HERE, "topic.json"), encoding="utf-8") as f:
                return int((json.load(f).get("period_design") or {}).get("_version") or 0)
        except (OSError, ValueError, TypeError):
            return 0

    def save_selection(self, band: str, period_no: int,
                       kp_codes: list, note: str = "",
                       design_version: Optional[int] = None) -> str:
        """存一条勾选，并记下当时的课时设计版本。

        记版本是为了将来能判断"这条勾选是不是写给老课时安排的"：
        教研组对调两节课后，第 3 课时的勾选还挂在 "3" 上，编码没变、语义变了，
        光看编码查不出来。
        """
        data = self.load_selections()
        data["_design_version"] = int(
            design_version if design_version is not None else self._topic_version())
        data.setdefault(band, {})[str(int(period_no))] = {
            "kp_codes": list(kp_codes), "note": note,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        return self._write(self.selections_path, data)

    def clear_selection(self, band: str, period_no: int,
                        design_version: Optional[int] = None) -> str:
        """清空要写成"显式空"，不能删键。

        删键会让读取时回落到 topic.json 的种子——教师明明取消了这节课的目标，
        下次备课却又能排出来一条，这种"删了又回来"最难排查。
        """
        return self.save_selection(band, period_no, [], "",
                                   design_version=design_version)


def publish_check(course, plan=None, cards=None, advice_issues=None) -> list:
    """汇总三道产物的校验结果，返回 Issue 列表。

    只看 blocker 会漏掉"能用但不该发"的情况，所以 warn 也一并返回，
    由界面决定是"阻止发布"还是"提示后仍可发布"。
    """
    out = []
    for i in course.audit():
        out.append(Issue(i.level, f"card/{i.code}", i.msg))

    if plan is not None:
        out += [Issue(i.level, f"plan/{i.code}", i.msg) for i in plan.issues]
    if cards is not None:
        for t in cards:
            out += [Issue(i.level, f"task{t.seq}/{i.code}", i.msg) for i in t.issues]
    if advice_issues:
        out += [Issue(i.level, f"advice/{i.code}", i.msg) for i in advice_issues]
    return out


def blocked(issues: list) -> bool:
    return any(i.level == BLOCKER for i in issues)
