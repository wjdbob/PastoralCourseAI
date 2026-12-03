# -*- coding: utf-8 -*-
"""备课模式的数据结构。无第三方依赖。

一个刻意的约束：Objective.ref（课标条目号）不由模型生成，只由 kp 表带出。
模型写错条目号是常态，而条目号是教研组评审时第一个核对的东西。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

BANDS = ("3-4", "5-6", "7-9")
BAND_LABEL = {"3-4": "三—四年级", "5-6": "五—六年级", "7-9": "七—九年级"}
# 单课时长度。目标卡上的 periods 是"总课时数"，别和它混
PERIOD_MINUTES = {"3-4": 40, "5-6": 40, "7-9": 45}

FIELD, CLASSROOM, LAB = "field", "classroom", "lab"
PLACE_LABEL = {FIELD: "基地", CLASSROOM: "教室", LAB: "实验室"}

TIER_BASE, TIER_CHALLENGE = "base", "challenge"

BLOCKER, WARN = "blocker", "warn"

# C04 的四种建议。field_timing 必须挂在基地环节上，否则教师到了田里才发现没排时间
KIND_FIELD = "field_timing"
KIND_BRING = "bring"
KIND_PITFALL = "pitfall"
KIND_CROSS = "cross"
KIND_LABEL = {
    KIND_FIELD: "何时下地",
    KIND_BRING: "带什么",
    KIND_PITFALL: "易错点",
    KIND_CROSS: "跨学科接口",
}

SUBJECT_LABEL = {
    "science": "科学", "biology": "生物", "labor": "劳动",
    "chinese": "语文", "math": "数学", "cross": "跨学科",
}


@dataclass
class Issue:
    level: str          # blocker / warn
    code: str           # 机读码，便于统计"哪类问题最常出现"
    msg: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Objective:
    verb: str
    content: str
    kp_code: str
    ref: str = ""       # 课标条目号，来自 kp.curriculum_ref

    def text(self) -> str:
        return f"{self.verb}{self.content}"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Phase:
    id: str
    name: str
    place: str
    minutes: int
    activity: str
    teacher: str = ""
    student: str = ""

    @property
    def is_field(self) -> bool:
        return self.place == FIELD

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ObjectiveSelection:
    """教师为某一课时勾选的目标。

    存 kp_code 而不是目标文本：目标卡改了措辞，勾选不该失效；
    目标被删了，勾选要能被体检出来（指向一条不存在的目标）。
    """
    band: str
    period_no: int
    kp_codes: list = field(default_factory=list)
    note: str = ""            # 教师备注：为什么这么勾，哪条是凑的
    source: str = "teacher"   # teacher（教师勾选/种子）/ inferred（系统推断）

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LessonPlan:
    topic_code: str
    topic_name: str
    band: str
    period_no: int
    period_title: str
    minutes: int
    objectives: list = field(default_factory=list)     # list[Objective]
    key_points: list = field(default_factory=list)
    difficult_points: list = field(default_factory=list)
    phases: list = field(default_factory=list)         # list[Phase]
    board_notes: list = field(default_factory=list)
    materials: list = field(default_factory=list)
    safety: str = ""
    source: str = "fallback"                           # llm / repaired / fallback
    # 目标是谁定的。这份教案要能回答"这节课的目标依据是哪来的"，
    # 因为教师会拿它去上课，推断出来的目标必须显式标示。
    # teacher=教师勾选 / declared=课时模板声明 / inferred=逐层推断 / llm=模型挑选
    objective_source: str = "inferred"
    selected_kp: list = field(default_factory=list)    # 本课时勾选的目标编码，供校验比对
    points_scope: str = "topic"                        # topic=课题级跨课时 / period=本课时专用
    issues: list = field(default_factory=list)         # list[Issue]

    # ---- 派生量：验收口径直接读这几个，不靠人工数 ----
    @property
    def field_minutes(self) -> int:
        return sum(p.minutes for p in self.phases if p.is_field)

    @property
    def total_minutes(self) -> int:
        return sum(p.minutes for p in self.phases)

    @property
    def field_ratio(self) -> float:
        return self.field_minutes / self.minutes if self.minutes else 0.0

    @property
    def blockers(self) -> list:
        return [i for i in self.issues if i.level == BLOCKER]

    def phase(self, pid: str):
        for p in self.phases:
            if p.id == pid:
                return p
        return None

    def to_dict(self) -> dict:
        return {
            "topic_code": self.topic_code, "topic_name": self.topic_name,
            "band": self.band, "period_no": self.period_no,
            "period_title": self.period_title, "minutes": self.minutes,
            "objectives": [o.to_dict() for o in self.objectives],
            "key_points": self.key_points, "difficult_points": self.difficult_points,
            "points_scope": self.points_scope,
            "phases": [p.to_dict() for p in self.phases],
            "board_notes": self.board_notes, "materials": self.materials,
            "safety": self.safety, "source": self.source,
            "objective_source": self.objective_source,
            "selected_kp": self.selected_kp,
            "issues": [i.to_dict() for i in self.issues],
        }


@dataclass
class TaskCard:
    seq: int
    title: str
    kp_codes: list
    minutes: int
    materials: list
    safety_note: str
    done_criteria: str
    steps: list = field(default_factory=list)
    record_hint: str = ""
    tier: str = TIER_BASE
    band: str = ""
    issues: list = field(default_factory=list)

    @property
    def blockers(self) -> list:
        return [i for i in self.issues if i.level == BLOCKER]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["issues"] = [i.to_dict() for i in self.issues]
        return d


@dataclass
class Advice:
    phase_id: str
    kind: str
    text: str
    refs: list = field(default_factory=list)   # 依据：目标卡难点 / 学科 / 材料

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ObjectiveCard:
    band: str
    main_subject: str
    aux_subjects: list
    periods: int
    curriculum_refs: list
    objectives: list          # list[dict]，来自 JSON，尚未带 ref
    key_points: list
    difficult_points: list
    field_activity: str
    assessment_note: str
    issues: list = field(default_factory=list)

    @property
    def kp_codes(self) -> list:
        return [o["kp_code"] for o in self.objectives]

    @property
    def subjects(self) -> list:
        return [self.main_subject] + list(self.aux_subjects)

    def to_dict(self) -> dict:
        return asdict(self)
