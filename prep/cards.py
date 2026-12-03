# -*- coding: utf-8 -*-
"""C01 课题与目标卡管理。

这一层只做三件事：载入、体检、判断学生端可见性。
不做"帮教师写目标"——目标是教研组的责任，模型只能围绕它排课。

学生端可见性 = 该学段有目标卡 且 体检无 blocker。
"未填学段不可见"必须落在这里，而不是靠界面把按钮置灰：
界面拦得住老师，拦不住接口。
"""
from __future__ import annotations

import json
import os
from typing import Optional

from .models import (BANDS, BLOCKER, WARN, Issue, Objective, ObjectiveCard,
                     SUBJECT_LABEL)

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Course:
    """课题 + 三份目标卡 + 知识点索引 + 课时设计 + 课时勾选。"""

    def __init__(self, path: Optional[str] = None, kp_path: Optional[str] = None,
                 selections_path: Optional[str] = None,
                 topic_id: Optional[str] = None):
        """topic_id 为 None 时完全走 v0.1 路径（读 prep/topic.json）。

        v0.5：传 topic_id 时先过注册表闸 —— 骨架课题直接抛 TopicNotReady，
        不加载空模板冒充可用内容，也不拿番茄的内容顶替别的课题。
        """
        if topic_id is not None and path is None:
            from .registry import content_path, require_filled
            require_filled(topic_id)
            path = content_path(topic_id)
        raw = _load(path or os.path.join(_HERE, "topic.json"))
        self.topic = raw["topic"]
        self.meta = raw.get("meta", {})
        self.cards = {c["band"]: ObjectiveCard(**c) for c in raw["cards"]}
        self.task_seeds = raw.get("task_cards", {})
        # 课时设计：每个课时教哪几条目标、叫什么、分几段、带什么、提示什么。
        # 与下面的勾选种子分开存：种子可以被教师改，设计是改动的基准，
        # 所以教师清空勾选后要能回到这里。两者目标当前同值，但生命周期不同。
        # 以 _ 开头的键是 JSON 里的说明与 _defaults 字段，遍历时必须跳过。
        _pd = raw.get("period_design") or {}
        self._design = {
            b: {int(k): dict(v) for k, v in m.items()
                if not str(k).startswith("_") and isinstance(v, dict)}
            for b, m in _pd.items()
            if not str(b).startswith("_") and isinstance(m, dict)
        }
        # 学段级默认值：某课时没写板书/材料/安全时落到这里。
        # 从前它们是三条代码常量，现在跟课时设计放一起，改措辞不必碰代码。
        self._defaults = {
            b: dict(m.get("_defaults") or {})
            for b, m in _pd.items()
            if not str(b).startswith("_") and isinstance(m, dict)
        }
        # 设计版本。教师勾选存盘时记下这个号，对不上就说明课时设计在他勾完之后动过，
        # 已存的勾选可能还挂在老课时号上（编码没变、语义变了，validate_selection 抓不到）
        self._design_version = int(_pd.get("_version") or 0)
        # 加载时被判为"漂移、已作废"的勾选，由上层报给教师
        self._stale = []
        # 课题自带的课时勾选（教研组初稿）。运行时由 data/prep 的覆盖文件替换，
        # 但覆盖只按 (学段, 课时) 逐条改，不会把整份种子清掉
        self._sel = {b: {int(k): list(v.get("kp_codes", []))
                         for k, v in m.items()}
                     for b, m in (raw.get("period_objectives") or {}).items()}
        self._sel_note = {b: {int(k): v.get("note", "") for k, v in m.items()}
                          for b, m in (raw.get("period_objectives") or {}).items()}
        if selections_path and os.path.exists(selections_path):
            self._merge_selections(_load(selections_path))
        self.selections_path = selections_path

        kp = _load(kp_path or os.path.join(ROOT, "answer", "kp.json"))
        self._kp = {k["code"]: k for k in kp["kp"]}

    def _merge_selections(self, data: dict) -> None:
        """data 形如 {"_design_version": 1, "5-6": {"2": {"kp_codes": [...], "note": ""}}}。

        版本对得上就直接合并——教师勾的偏离是刻意的，不该复核。
        对不上说明课时设计动过（对调、增删、换目标），此时逐条复核：
        一条勾选若与本节声明不同、且整条都落在**别的**课时的声明里，
        基本可以断定是顺序调整后漂过来的，作废并回落声明，
        记进 self._stale 让上层报出来——静默采用它，教师会以为自己的勾选还在。
        只落在本节、或含本节声明的，当作教师刻意调整，保留。
        """
        stored = data.get("_design_version")
        if stored is None:
            # 旧格式：版本戳还叫 _declared_version 时存的。同一个计数器，接着用，
            # 否则升级后第一次加载会把教师所有勾选都当成"版本未知"重判一遍
            stored = data.get("_declared_version")
        same_ver = stored is not None and int(stored) == self._design_version
        for band, m in (data or {}).items():
            if str(band).startswith("_") or not isinstance(m, dict):
                continue
            self._sel.setdefault(band, {})
            self._sel_note.setdefault(band, {})
            for k, v in m.items():
                if str(k).startswith("_"):
                    continue
                codes = list(v.get("kp_codes", [])) if isinstance(v, dict) else list(v)
                note = v.get("note", "") if isinstance(v, dict) else ""
                if not same_ver and self._drifted(band, int(k), codes):
                    declared = list((self._design.get(band) or {})
                                    .get(int(k), {}).get("kp") or [])
                    self._stale.append({
                        "band": band, "period": int(k), "kp_codes": codes,
                        "declared": declared,
                    })
                    # 回落到声明，而不是留空：留空会让矩阵显示"这课时没勾"，
                    # 而教案实际用的是声明——界面和产物对不上，比报错更难查
                    codes, note = declared, ""
                self._sel[band][int(k)] = codes
                self._sel_note[band][int(k)] = note

    def _drifted(self, band: str, period_no: int, codes: list) -> bool:
        """这条勾选是不是从别的课时漂过来的。

        判据要窄：只认"整条落在别的课时的声明里、且与本节声明毫无交集"。
        放宽成"与本节声明不同"会误伤——教师本来就可以勾声明之外的目标。
        """
        mine = set(codes or [])
        if not mine:
            return False                    # 空勾选（教师主动清空）不算漂移
        cur = set((self._design.get(band) or {}).get(int(period_no), {}).get("kp") or [])
        if mine & cur:
            return False                    # 含本节声明，说明是就地调整
        others = set()
        for pno, entry in (self._design.get(band) or {}).items():
            if int(pno) != int(period_no):
                others |= set(entry.get("kp") or [])
        return mine <= others

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def kp(self, code: str) -> Optional[dict]:
        return self._kp.get(code)

    def card(self, band: str) -> Optional[ObjectiveCard]:
        return self.cards.get(band)

    def objectives(self, band: str) -> list:
        """带课标条目号的目标。条目号只从 kp 表取，模型与教师都不填。"""
        card = self.card(band)
        if not card:
            return []
        out = []
        for o in card.objectives:
            kp = self.kp(o["kp_code"]) or {}
            out.append(Objective(verb=o["verb"], content=o["content"],
                                 kp_code=o["kp_code"],
                                 ref=kp.get("curriculum_ref", "")))
        return out

    def kp_descrs(self, band: str) -> list:
        out = []
        for code in (self.card(band).kp_codes if self.card(band) else []):
            kp = self.kp(code)
            if kp:
                out.append({"code": code, "name": kp["name"], "descr": kp.get("descr", "")})
        return out

    def period_objectives(self, band: str) -> dict:
        """{课时号: [kp_code, ...]}。没有勾选的课时不出现在返回值里。"""
        return {int(k): list(v) for k, v in (self._sel.get(band) or {}).items()}

    def declared_kp(self, band: str) -> dict:
        """{课时号: [kp_code, ...]}。课时设计声明的目标，与教师勾选解耦。

        数组顺序是教学顺序，不是目标卡顺序（5-6 第 4 课时先设计实验、
        再用两组数据画曲线）。读的是 topic.json 的 period_design。
        """
        return {int(k): list(v.get("kp") or [])
                for k, v in (self._design.get(band) or {}).items()}

    def period_design(self, band: str, period_no: int) -> dict:
        """本课时的设计：title / kp / phases / 四样内容，缺项由调用方决定怎么落。

        返回空 dict 表示"这个课时没有设计"（新增课时忘了写），
        不是"设计成空课"——调用方必须据此挂 warn，不能静默当成通用稿。
        """
        return dict((self._design.get(band) or {}).get(int(period_no)) or {})

    def band_defaults(self, band: str) -> dict:
        """学段级默认值：板书 / 材料 / 安全。课时没写的落这里。"""
        return dict(self._defaults.get(band) or {})

    def period_titles(self, band: str) -> dict:
        """{课时号: 标题}。标题属于课时设计，不在代码里。"""
        return {no: str(e.get("title") or "")
                for no, e in (self._design.get(band) or {}).items()}

    def period_title(self, band: str, period_no: int) -> str:
        return str((self._design.get(band) or {}).get(int(period_no), {}).get("title") or "")

    @property
    def design_version(self) -> int:
        """课时设计的版本号。保存勾选时要把它一起写下去。"""
        return self._design_version

    def stale_selections(self) -> list:
        """加载时判为"已错位、不采用"的勾选。

        每条形如 {"band", "period", "kp_codes", "declared"}。上层必须报出来：
        教师勾过的东西被系统悄悄换掉，比一开始就没勾更让人不信任。
        """
        return list(self._stale)

    def stale_periods(self, band: str) -> set:
        """被判错位的课时号。

        这些课时在 period_objectives 里仍有值，但值是回落的声明，
        不是教师勾的——排课时不能把它当"教师勾选"，否则教案会印错来源。
        """
        return {s["period"] for s in self._stale if s["band"] == band}

    def stale_issues(self, band: str) -> list:
        """错位勾选的提示，矩阵和发布闸共用一份文案。

        只报不拦：声明已经顶上，课能上；但教师必须知道自己的勾选被换掉了。
        """
        out = []
        for s in self._stale:
            if s["band"] != band:
                continue
            cur = "、".join(s["declared"]) or "（本节暂无声明）"
            out.append(Issue(WARN, "selection_stale",
                             f"第 {s['period']} 课时的勾选（{'、'.join(s['kp_codes'])}）"
                             f"是课时安排调整前存的，与本节现在的目标对不上，"
                             f"已按模板声明排（{cur}），请复查后再勾"))
        return out

    def period_note(self, band: str, period_no: int) -> str:
        return (self._sel_note.get(band) or {}).get(int(period_no), "")

    def apply_selection(self, band: str, period_no: int,
                        kp_codes: list, note: str = "") -> None:
        """只在内存里改，不落盘。给"勾了会怎样"的预览用。

        dry-run 不该借道写文件再读回来——写坏了就是真坏了。
        """
        self._sel.setdefault(band, {})[int(period_no)] = list(kp_codes)
        if note:
            self._sel_note.setdefault(band, {})[int(period_no)] = note

    def subject_labels(self, band: str) -> list:
        card = self.card(band)
        return [SUBJECT_LABEL.get(s, s) for s in (card.subjects if card else [])]

    # ------------------------------------------------------------------
    # 体检
    # ------------------------------------------------------------------
    def audit(self, band: Optional[str] = None) -> list:
        """返回 list[Issue]。任一 blocker 存在时，该学段不得进入备课/答疑/自测。"""
        bands = [band] if band else list(BANDS)
        out = []
        for b in bands:
            out.extend(self._audit_band(b))
        return out

    def _audit_band(self, band: str) -> list:
        """目标卡体检 + 运行数据的一致性。"""
        out = []
        card = self.card(band)
        if card is None:
            out.append(Issue(BLOCKER, "card_missing", f"{band} 学段未填目标卡，学生端不可见"))
            return out
        out.extend(self._audit_card(card))
        out.extend(self.stale_issues(band))
        return out

    def _audit_card(self, card: ObjectiveCard) -> list:
        out, b = [], card.band

        if not card.objectives:
            out.append(Issue(BLOCKER, "objectives_empty", f"{b} 目标卡没有目标"))
        if not card.periods or card.periods < 1:
            out.append(Issue(BLOCKER, "periods_invalid", f"{b} 课时数缺失"))
        if not card.main_subject:
            out.append(Issue(BLOCKER, "subject_missing", f"{b} 未指定主学科"))

        seen = set()
        for o in card.objectives:
            code = o.get("kp_code") or ""
            if not o.get("verb") or not o.get("content"):
                out.append(Issue(BLOCKER, "objective_incomplete",
                                 f"{b} 目标缺少行为动词或内容：{o}"))
            if code in seen:
                out.append(Issue(WARN, "objective_dup", f"{b} 同一知识点挂了两个目标：{code}"))
            seen.add(code)

            kp = self.kp(code)
            if kp is None:
                out.append(Issue(BLOCKER, "kp_missing",
                                 f"{b} 目标挂了不存在的知识点 {code}"))
            elif kp["band"] != b:
                # 最隐蔽的一类错：5-6 的目标卡挂了 7-9 的知识点，分层会被绕过
                out.append(Issue(BLOCKER, "kp_band_mismatch",
                                 f"{b} 目标挂了 {kp['band']} 学段的知识点 {code}"))
            elif not kp.get("curriculum_ref"):
                out.append(Issue(WARN, "ref_missing",
                                 f"{b} 知识点 {code} 无课标条目号，评审时无法核对"))

        if not card.curriculum_refs:
            out.append(Issue(WARN, "refs_empty", f"{b} 未填课标条目号清单"))
        if not card.key_points:
            out.append(Issue(WARN, "key_empty", f"{b} 未填教学重点"))
        if not card.difficult_points:
            out.append(Issue(WARN, "difficult_empty", f"{b} 未填教学难点，C04 易错点建议会空"))
        if not (card.field_activity or "").strip():
            out.append(Issue(WARN, "field_empty", f"{b} 未填基地活动"))
        # 单课时最多认真承接 2 条目标，所以课时数 +1 是"排得开"的上限。
        # 按固定 4 条判会误伤：5-6 有 5 条目标 / 4 课时，第 4 课时两条互为工具，
        # 是刻意设计而不是讲不完——真正的排不下由 C01b 的课时矩阵去报。
        if len(card.objectives) > card.periods + 1:
            out.append(Issue(WARN, "objectives_many",
                             f"{b} 目标 {len(card.objectives)} 条、只有 {card.periods} 课时，"
                             f"单课时要承接 3 条以上，通常讲不完"))
        return out

    def bands_ready(self) -> list:
        return [b for b in BANDS if not [i for i in self.audit(b) if i.level == BLOCKER]]

    def student_visible(self, band: str) -> bool:
        """学生端（答疑/自测）能否使用该学段。"""
        return band in self.bands_ready()

    def publish_blockers(self) -> list:
        """课题能否发布：三个学段都要能过。v0.1 只要求试点学段，故此处只做提示。"""
        return [i for i in self.audit() if i.level == BLOCKER]

    def summary(self) -> dict:
        return {
            "topic": self.topic["code"], "name": self.topic["name"],
            "bands_filled": [b for b in BANDS if self.card(b)],
            "bands_ready": self.bands_ready(),
            "blockers": len([i for i in self.audit() if i.level == BLOCKER]),
            "warns": len([i for i in self.audit() if i.level == WARN]),
        }


def default_course() -> Course:
    return Course()
