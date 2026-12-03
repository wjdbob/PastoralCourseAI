# -*- coding: utf-8 -*-
"""v0.5 课题注册表：多课题的入口、完整度与学生端可见性。

设计原则（承接 v0.1「不伪装」的一贯口径）：

- **注册表是元数据，不是内容**。它只回答「有哪些课题、各自填到哪一步、
  能不能进学生端」；教学目标、课时设计、任务卡、题目一律在内容文件里。
- **骨架课题不等于可用课题**。`content_status=skeleton` 的课题，
  备课 / 任务卡 / 组卷 / 答疑一律拒绝（409），并给出「待教研组填充」的
  可操作提示，而不是拿番茄的内容冒充，也不是生成一份看着正常的空壳。
- **默认路径不变**。`Course()` 不传 topic_id 时仍读 prep/topic.json，
  v0.1 的 19 项能力、11 个端点、全部自检行为完全不受影响。
- **不代填不代签**。候选课题名标 name_status=candidate，
  目标卡字段留空并附 fill_guide，审核人一律 null。
"""
from __future__ import annotations

import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
REGISTRY_PATH = os.path.join(_HERE, "topics", "registry.json")

BANDS = ("3-4", "5-6", "7-9")
FILLED = "filled"
SKELETON = "skeleton"


class TopicNotReady(Exception):
    """课题存在但内容未填充，不能进入备课 / 组卷 / 学生端。"""

    def __init__(self, code: str, required: list):
        super().__init__(f"课题 {code} 内容未填充，待教研组补齐")
        self.code = code
        self.required = required


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def registry(path: str = None) -> dict:
    return _load(path or REGISTRY_PATH)


def topics(path: str = None) -> list:
    return registry(path)["topics"]


def get(code: str, path: str = None) -> dict:
    for t in topics(path):
        if t["code"] == code:
            return t
    raise KeyError(f"课题 {code} 不在注册表 topics/registry.json 中")


def summary(path: str = None) -> dict:
    ts = topics(path)
    return {
        "total": len(ts),
        "filled": sum(1 for t in ts if t["content_status"] == FILLED),
        "skeleton": sum(1 for t in ts if t["content_status"] == SKELETON),
        "visible": sum(1 for t in ts if t.get("student_visible")),
        "codes": [t["code"] for t in ts],
    }


def content_path(code: str, path: str = None) -> str:
    """返回课题内容文件的绝对路径。骨架课题也返回路径，但不应被 Course 加载。"""
    t = get(code, path)
    return os.path.join(ROOT, t["source"])


def require_filled(code: str, path: str = None) -> dict:
    """备课 / 任务卡 / 组卷 / 答疑的前置闸。未填充直接抛 TopicNotReady。"""
    t = get(code, path)
    if t["content_status"] != FILLED:
        raise TopicNotReady(code, list(t.get("fill_required") or []))
    return t


def content(code: str, path: str = None) -> dict:
    """读课题内容文件（不校验完整度，供 /api/topics/{id} 返回骨架说明）。"""
    return _load(content_path(code, path))


def public(t: dict) -> dict:
    """给前端的字段白名单：不含本地文件路径，不含内部说明。"""
    return {
        "code": t["code"], "name": t["name"],
        "name_status": t["name_status"], "crop": t["crop"],
        "season": t["season"], "term": t["term"],
        "topic_status": t["topic_status"],
        "content_status": t["content_status"],
        "bands": t["bands"], "filled_bands": t["filled_bands"],
        "student_visible": t.get("student_visible", False),
        "reviewed_by": t.get("reviewed_by"),
        "fill_required": t.get("fill_required", []),
        "note": t.get("note", ""),
    }


def validate(path: str = None) -> list:
    """返回 [{"level":"blocker"/"warn","code","msg"}]。进 CI 的结构校验。"""
    out = []
    try:
        raw = registry(path)
    except (OSError, ValueError) as e:
        return [{"level": "blocker", "code": "registry", "msg": f"注册表读不出来：{e}"}]

    ts = raw.get("topics") or []
    if not (6 <= len(ts) <= 8):
        out.append({"level": "blocker", "code": "count",
                    "msg": f"v0.5 里程碑要求 6—8 个课题，实际 {len(ts)}"})
    codes = [t.get("code") for t in ts]
    if len(set(codes)) != len(codes):
        out.append({"level": "blocker", "code": "dup", "msg": "课题编码重复"})
    for t in ts:
        c = t.get("code", "?")
        for f in ("code", "name", "name_status", "crop", "season", "term",
                  "topic_status", "content_status", "source", "bands",
                  "filled_bands", "fill_required"):
            if f not in t:
                out.append({"level": "blocker", "code": c, "msg": f"缺字段 {f}"})
        if t.get("content_status") not in (FILLED, SKELETON):
            out.append({"level": "blocker", "code": c,
                        "msg": f"未知 content_status {t.get('content_status')}"})
        if set(t.get("bands") or []) - set(BANDS):
            out.append({"level": "blocker", "code": c, "msg": "bands 含非法学段"})
        if not os.path.isfile(os.path.join(ROOT, t.get("source", ""))):
            out.append({"level": "blocker", "code": c,
                        "msg": f"内容文件不存在：{t.get('source')}"})
        vis = bool(t.get("student_visible"))
        if t.get("content_status") == SKELETON and vis:
            out.append({"level": "blocker", "code": c,
                        "msg": "骨架课题不得对学生端可见"})
        if t.get("content_status") == SKELETON and t.get("filled_bands"):
            out.append({"level": "blocker", "code": c,
                        "msg": "骨架课题不应声明已填学段"})
        if t.get("content_status") == SKELETON and not t.get("fill_required"):
            out.append({"level": "blocker", "code": c,
                        "msg": "骨架课题必须列出 fill_required，否则教研组不知道填什么"})
        if t.get("content_status") == FILLED and not vis:
            out.append({"level": "warn", "code": c,
                        "msg": "已填充课题但 student_visible=false，请确认是否刻意下线"})
        if t.get("name_status") == "candidate" and t.get("reviewed_by"):
            out.append({"level": "blocker", "code": c,
                        "msg": "候选课题名未经教研组确认，却已有审核人"})
    return out
