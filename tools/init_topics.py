# -*- coding: utf-8 -*-
"""v0.5 课题库初始化：生成注册表与 7 份骨架模板。

    python tools/init_topics.py --check   # 只校验，不写（CI 用）
    python tools/init_topics.py           # 生成 / 对齐（幂等，不覆盖已填内容）

**不代填不代签**：候选课题名标 candidate，三学段目标卡、课时设计、
任务卡、题目一律留空；fill_guide 只说明「该填什么、谁填、验收口径」。
骨架文件永远不会被当成可用内容，registry.student_visible=false +
content_status=skeleton 双重拦住学生端。

幂等约定：若骨架文件已存在且 content_status 已是 filled（教研组填过），
直接跳过，不把人家填好的目标卡冲回空模板 —— 这是上一轮
「红队脚本覆盖已签收表」踩过的坑。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPICS_DIR = os.path.join(ROOT, "prep", "topics")
REGISTRY = os.path.join(TOPICS_DIR, "registry.json")

# 候选课题框架：作物 / 季节是元数据，不是教学内容；全部标 candidate，待教研组确认。
# 第 1 个是 v0.1 唯一已填充课题，source 直接指向 prep/topic.json，不复制一份，
# 避免出现两份会漂移的番茄数据。
TOPICS = [
    ("T-TOM-01", "番茄从开花到结果", "番茄", "春季", "confirmed", "filled",
     "prep/topic.json", ["3-4", "5-6", "7-9"],
     "v0.1 唯一已填充课题；目标卡为顾问初稿，topic.status 仍为 draft，须教研组审核后才可改 published"),
    ("T-CUC-01", "黄瓜搭架与攀援生长", "黄瓜", "春夏", "candidate", "skeleton",
     "prep/topics/T-CUC-01.json", [], "候选课题名，待教研组确认与填充"),
    ("T-BEAN-01", "菜豆从播种到结荚", "菜豆", "春季", "candidate", "skeleton",
     "prep/topics/T-BEAN-01.json", [], "候选课题名，待教研组确认与填充"),
    ("T-LEAF-01", "叶菜的生长与采收", "青菜", "秋冬", "candidate", "skeleton",
     "prep/topics/T-LEAF-01.json", [], "候选课题名，待教研组确认与填充"),
    ("T-SOIL-01", "土壤与堆肥", "堆肥", "秋冬", "candidate", "skeleton",
     "prep/topics/T-SOIL-01.json", [], "候选课题名；涉及工具与发酵安全，须先过三档边界评审"),
    ("T-POLL-01", "传粉昆虫与基地观察", "传粉昆虫", "春季", "candidate", "skeleton",
     "prep/topics/T-POLL-01.json", [], "候选课题名；观察类，须写明不捕捉、过敏者不进花丛区"),
    ("T-CORN-01", "玉米的授粉与籽粒", "玉米", "夏秋", "candidate", "skeleton",
     "prep/topics/T-CORN-01.json", [], "候选课题名，待教研组确认与填充"),
    ("T-SEED-01", "种子与育苗", "种子", "冬春", "candidate", "skeleton",
     "prep/topics/T-SEED-01.json", [], "候选课题名，待教研组确认与填充"),
]

BANDS = ["3-4", "5-6", "7-9"]

# 骨架里「必须填什么」的清单。既是给教研组的作业单，也是 CI 的校验依据。
FILL_REQUIRED = [
    "三学段目标卡（每学段 objectives 含可观察行为动词 + kp_code + 课标条目号）",
    "三学段课时设计 period_design（每课时 title / kp / phases / 材料 / 安全）",
    "三学段课时目标勾选种子 period_objectives",
    "三学段任务卡 task_cards（每学段 ≥4 张，含完成标准与安全提示）",
    "新增知识点写入 answer/kp.json 并挂课标条目号与学段",
    "跨学段知识点映射写入 answer/kp_map.json",
    "每知识点 ≥6 道已审核题（走审核队列，实名补签后才可进卷）",
    "教研组两人实名审核并在签收单签字",
]

FILL_GUIDE = {
    "owner": "教研组：1 人主填目标卡与课时设计，1 人做学科与安全复核",
    "status_rule": "填完仍为 draft；只有双人实名审核通过，才把 registry.json 的 content_status 改为 filled、topic_status 改为 published",
    "objectives_rule": "目标须含可观察行为动词（说出 / 记录 / 测量 / 解释 / 设计 / 说明 / 比较 / 撰写），避免「了解」「体会」",
    "kp_rule": "每条目标挂 1 个 kp_code，kp.band 必须与目标卡学段一致，课标条目号只从 kp 表取",
    "safety_rule": "涉及农药、用电、锋利工具、过敏原的内容一律走三档边界评审，转人工类不得写进学生任务卡",
    "question_rule": "AI 生成题一律 draft 入队，教研组逐条审核 + 实名补签后状态才为 approved；未审核题进卷率必须为 0",
    "acceptance": [
        "python tools/check_topics.py --check 全绿",
        "python -m prep.selftest 全绿（新课题目标卡无 blocker）",
        "python tools/check_papers.py 3 学段 × 8 卷覆盖零缺口",
        "prep/registry.py 的 student_visible 对该课题为 true",
        "签收单有两位真名、日期与结论",
    ],
    "not_allowed": [
        "系统不代填教学目标、课标条目号、任务卡、题目",
        "系统不代签、不把 reviewed_by 填成系统名或教研组名",
        "骨架课题不得对学生端可见，不得进入备课 / 组卷 / 答疑",
    ],
}


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def registry_obj() -> dict:
    items = []
    for code, name, crop, season, nstat, cstat, source, filled_bands, note in TOPICS:
        items.append({
            "code": code, "name": name, "name_status": nstat,
            "crop": crop, "season": season, "term": "2026-2027-1",
            "topic_status": "draft", "content_status": cstat,
            "source": source,
            "bands": BANDS,
            "filled_bands": filled_bands,
            "student_visible": cstat == "filled",
            "reviewed_by": None,
            "fill_required": [] if cstat == "filled" else list(FILL_REQUIRED),
            "note": note,
        })
    return {
        "version": "v0.5",
        "note": "课题注册表是元数据，不是教学内容。7 个候选课题为骨架模板，"
                "内容全部留空待教研组填写；name_status=candidate 表示课题名尚未确认。"
                "系统不代填、不代签。",
        "content_status_values": {
            "filled": "三学段目标卡 / 课时设计 / 任务卡 / 题目已由教研组填完并实名审核",
            "skeleton": "仅有骨架模板，内容为空，学生端不可见，备课与组卷一律拒绝",
        },
        "topics": items,
    }


def skeleton_obj(code, name, crop, season) -> dict:
    return {
        "meta": {
            "version": "v0.5-skeleton",
            "content_status": "skeleton",
            "generated_by": "tools/init_topics.py",
            "note": "骨架模板。教学目标、课时设计、任务卡、题目全部留空，"
                    "须教研组按 fill_guide 填写并双人实名审核后，"
                    "方可把 registry.json 的 content_status 改为 filled。系统不代填、不代签。",
        },
        "topic": {
            "code": code, "name": name, "name_status": "candidate",
            "crop": crop, "season": season, "term": "2026-2027-1",
            "status": "draft", "reviewed_by": None,
        },
        "cards": [],
        "period_design": {},
        "period_objectives": {},
        "task_cards": {},
        "fill_guide": dict(FILL_GUIDE),
        "fill_required": list(FILL_REQUIRED),
    }


def _read(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def check() -> list:
    out = []

    def bad(msg):
        out.append(msg)

    if not os.path.isfile(REGISTRY):
        return ["缺 prep/topics/registry.json"]
    try:
        reg = _read(REGISTRY)
    except ValueError as e:
        return [f"registry.json 不是合法 JSON：{e}"]
    want = registry_obj()
    if reg.get("topics") != want["topics"]:
        bad("registry.json 与生成器声明不一致（可能被手改过，请复核）")
    if not (6 <= len(reg.get("topics", [])) <= 8):
        bad("课题数不在 6—8 个")

    for row in reg.get("topics", []):
        code, cstat = row["code"], row["content_status"]
        p = os.path.join(ROOT, row["source"])
        if not os.path.isfile(p):
            bad(f"{code} 内容文件不存在：{row['source']}")
            continue
        if cstat == "filled":
            continue                       # 番茄，v0.1 真数据，绝不覆盖
        try:
            sk = _read(p)
        except ValueError as e:
            bad(f"{code} 骨架文件不是合法 JSON：{e}")
            continue
        if sk.get("meta", {}).get("content_status") == "filled":
            continue                       # 教研组已填过，不校验、不覆盖
        for f in ("cards", "period_design", "period_objectives", "task_cards"):
            if sk.get(f):
                bad(f"{code} 是骨架却已有 {f} 内容，请确认是否漏改 content_status")
        if not sk.get("fill_required") or not sk.get("fill_guide"):
            bad(f"{code} 缺 fill_required / fill_guide，教研组不知道该填什么")
        if sk.get("topic", {}).get("reviewed_by"):
            bad(f"{code} 骨架不该有审核人")
    return out


def apply() -> list:
    os.makedirs(TOPICS_DIR, exist_ok=True)
    written = []
    # 注册表：只有不存在时才写，避免把教研组手改过的确认结果冲掉
    if not os.path.isfile(REGISTRY):
        with io.open(REGISTRY, "w", encoding="utf-8", newline="\n") as f:
            f.write(_dump(registry_obj()))
        written.append("prep/topics/registry.json")
    for row in registry_obj()["topics"]:
        if row["content_status"] != "skeleton":
            continue
        p = os.path.join(ROOT, row["source"])
        if os.path.isfile(p):
            try:
                if _read(p).get("meta", {}).get("content_status") == "filled":
                    continue
            except ValueError:
                pass
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(_dump(skeleton_obj(row["code"], row["name"],
                                       row["crop"], row["season"])))
        written.append(os.path.relpath(p, ROOT).replace("\\", "/"))
    return written


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验不写")
    args = ap.parse_args()
    if args.check:
        errs = check()
        if errs:
            for e in errs:
                print("  [FAIL] " + e)
            print(f"课题库校验未通过：{len(errs)} 项")
            return 1
        reg = _read(REGISTRY)
        print(f"课题库校验通过：{len(reg['topics'])} 个课题，"
              f"已填充 {sum(1 for t in reg['topics'] if t['content_status']=='filled')} 个，"
              f"骨架 {sum(1 for t in reg['topics'] if t['content_status']=='skeleton')} 个")
        return 0
    files = apply()
    print("已生成 / 对齐：")
    for p in files:
        print("  " + p)
    print("骨架内容全部留空，须教研组按 fill_guide 填写并实名审核。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
