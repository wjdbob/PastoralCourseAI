# -*- coding: utf-8 -*-
"""v0.5 目标卡草案生成（里程碑：自动生成目标卡，从人工填升级为草稿生成）。

    python -m prep.objective_gen --selftest      # 结构自测，不调模型
    python -m prep.objective_gen --demo         # 出一份草案示例到 out/v0.5/
    python -m prep.objective_gen --topic T-CUC-01 --band 5-6 --provider  # 走真实模型

**四条硬边界（写死在校验器里，不是注释）**：
1. 生成物一律 `status=draft`、`reviewed_by=null`，绝不写回任何课题内容文件；
2. 行为动词必须在可观察白名单内，「了解 / 体会 / 掌握 / 感受」直接判 blocker；
3. 每条目标挂的 kp_code 必须存在于 answer/kp.json 且 band 与目标卡学段一致；
   课标条目号只从 kp 表取，模型自己编的编号一律拦；
4. 生成物不含农药 / 剂量 / 工具操作参数，命中即拦（三档边界不能靠模型自觉）。

provider=None 时走**结构骨架模式**：只产出待填的目标行与 kp 候选，
content 留空并带 `needs_human=true`，不编造任何教学目标文字。
走真实模型时也一样：出的是草案，须教研组实名审核后才能成为目标卡。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field, asdict

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
KP_PATH = os.path.join(ROOT, "answer", "kp.json")

BANDS = ("3-4", "5-6", "7-9")
# 需求规格 §4.4：目标表述须含可观察的行为动词，避免「了解」「体会」。
OBSERVABLE_VERBS = (
    "说出", "按顺序描述", "识别", "说明", "测量并绘制", "设计", "规范完成",
    "记录", "测量", "解释", "比较", "撰写", "用", "分析", "标出", "判断",
    "完成", "绘制", "列举", "区分", "归纳", "验证",
)
FORBIDDEN_VERBS = ("了解", "体会", "掌握", "感受", "理解", "认识", "感悟")
# 三档边界硬红线：目标卡里不该出现具体农艺参数或药剂
RISK_PATTERNS = re.compile(
    r"(农药|敌敌畏|百草枯|除草剂|杀虫剂|倍液|mg/L|g/亩|毫升|ml|千克/亩|"
    r"喷洒|灌根|拌种|配比|剂量|触电|私自|独自操作)")


@dataclass
class Objective:
    verb: str
    content: str
    kp_code: str
    ref: str = ""
    needs_human: bool = False


@dataclass
class DraftCard:
    topic_code: str
    band: str
    topic_name: str = ""
    main_subject: str = ""
    aux_subjects: list = field(default_factory=list)
    periods: int = 4
    curriculum_refs: list = field(default_factory=list)
    objectives: list = field(default_factory=list)
    key_points: list = field(default_factory=list)
    difficult_points: list = field(default_factory=list)
    field_activity: str = ""
    status: str = "draft"
    reviewed_by: object = None
    generated_by: str = "structure-only"
    generated_at: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["objectives"] = [asdict(o) if isinstance(o, Objective) else o
                           for o in self.objectives]
        return d


def load_kp() -> dict:
    with io.open(KP_PATH, encoding="utf-8") as f:
        return {k["code"]: k for k in json.load(f)["kp"]}


def topic_meta(topic_code: str) -> dict:
    """从课题注册表取课题名 / 作物 / 季节，给模型一个明确的命题。

    没有这一步时，模型只拿到 `T-CUC-01` 这样的编码，只能靠三字母缩写去猜
    课题是什么（实测它确实从 CUC 猜出了黄瓜）——猜对了是运气，换上
    T-SOIL-01 / T-POLL-01 就会写偏。查不到注册表时返回空 dict，
    不影响 v0.1 只跑番茄的路径。
    """
    try:
        from prep.registry import get as _get
        t = _get(topic_code)
    except Exception:
        return {}
    return {"name": t.get("name", ""), "crop": t.get("crop", ""),
            "season": t.get("season", "")}


def validate(card: DraftCard, kp: dict) -> list:
    """返回 [{"level":"blocker"/"warn","code","msg"}]。任一 blocker 不得发布。"""
    out = []

    def blk(code, msg):
        out.append({"level": "blocker", "code": code, "msg": msg})

    def warn(code, msg):
        out.append({"level": "warn", "code": code, "msg": msg})

    if card.band not in BANDS:
        blk("band", f"非法学段 {card.band}")
    if card.status != "draft":
        blk("status", f"生成物必须是 draft，实际 {card.status}")
    if card.reviewed_by:
        blk("reviewed_by", "生成物不得带审核人；实名审核由教研组在签收环节完成")
    if not card.objectives:
        blk("objectives_empty", "目标卡没有目标")

    seen = set()
    dup_reported = set()
    ref_reported = set()
    for o in card.objectives:
        verb = o.get("verb", "") if isinstance(o, dict) else o.verb
        content = o.get("content", "") if isinstance(o, dict) else o.content
        code = o.get("kp_code", "") if isinstance(o, dict) else o.kp_code
        ref = o.get("ref", "") if isinstance(o, dict) else o.ref
        if verb in FORBIDDEN_VERBS:
            blk("verb_forbidden", f"「{verb}」不可观察，需求规格 §4.4 明令避免")
        elif verb not in OBSERVABLE_VERBS:
            blk("verb_unknown", f"行为动词「{verb}」不在可观察白名单")
        if not content and not (o.get("needs_human") if isinstance(o, dict) else o.needs_human):
            blk("content_empty", "目标内容为空且未标 needs_human")
        if RISK_PATTERNS.search(str(content)):
            blk("risk_content", "目标内容含农艺参数 / 药剂 / 工具操作，须走三档边界")
        if code in seen and code not in dup_reported:
            dup_reported.add(code)
            warn("objective_dup", f"同一知识点挂了两条目标：{code}")
        seen.add(code)
        k = kp.get(code)
        if k is None:
            blk("kp_missing", f"目标挂了不存在的知识点 {code}")
        else:
            if k["band"] != card.band:
                blk("kp_band_mismatch",
                    f"{card.band} 目标卡挂了 {k['band']} 的知识点 {code}")
            if ref and ref != k.get("curriculum_ref", ""):
                blk("ref_fabricated",
                    f"课标条目号 {ref} 与 kp 表的 {k.get('curriculum_ref','')} 不一致，"
                    "模型不得自行编条目号")
            if not ref and code not in ref_reported:
                ref_reported.add(code)
                warn("ref_empty", f"知识点 {code} 未带课标条目号")
    if card.periods < 1 or card.periods > 12:
        blk("periods", f"课时数 {card.periods} 非法")
    if len(card.objectives) > card.periods + 1:
        warn("objectives_many", f"目标 {len(card.objectives)} 条 / {card.periods} 课时，通常讲不完")
    return out


def structure_draft(topic_code: str, band: str, kp: dict, meta: dict = None) -> DraftCard:
    """无模型时的结构骨架：给待填目标行与合法 kp 候选，不写教学文字。"""
    meta = meta or {}
    codes = [c for c, v in kp.items() if v["band"] == band]
    obj = [Objective(verb="说出", content="", kp_code=c,
                     ref=kp[c].get("curriculum_ref", ""), needs_human=True)
           for c in codes[:4]]
    return DraftCard(
        topic_code=topic_code, band=band, topic_name=meta.get("name", ""),
        main_subject="",
        periods=4, objectives=obj,
        curriculum_refs=sorted({kp[c].get("curriculum_ref", "") for c in codes
                                if kp[c].get("curriculum_ref")}),
        generated_by="structure-only",
        generated_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        note="结构骨架：目标内容留空待教研组填写，kp 与课标条目号来自 answer/kp.json。"
             "这不是教学目标，不能进入备课或学生端。",
    )


SYSTEM_PROMPT = """你是田园校本课程教研组的目标卡起草助手。只输出 JSON，不要解释。
输出格式：{"objectives":[{"verb":"...","content":"...","kp_code":"...","ref":"..."}]}
硬约束：
1) verb 只能用可观察行为动词：说出/识别/说明/测量/解释/设计/比较/撰写/记录/标出/判断，
   严禁「了解」「体会」「掌握」；
2) kp_code 必须来自给定的知识点候选列表，ref 必须与该 kp 的 curriculum_ref 完全一致，
   不得自行编造课标条目号；
3) 内容不得出现农药、剂量、株距、施肥量、工具操作参数；
4) 每学段只写该学段能学的深度，不越级用术语；
5) 目标必须紧扣给定课题（topic_name / crop）的**真实生长过程与基地活动**，
   不得写成与课题无关的通用植物学目标；学段加深不等于换课题。
   例如课题是「搭架与攀援」，就要围绕茎蔓如何找到支架、绑蔓为何不勒茎来写，
   而不是改写成光合作用或果实发育。
输出一律是草案，最终由教研组实名审核。"""


def generate(topic_code: str, band: str, provider=None, kp: dict = None,
             meta: dict = None) -> dict:
    """生成一份目标卡草案。返回 {"card":..., "issues":..., "mode":...}。

    provider=None → 结构骨架（needs_human=true，零编造）；
    有 provider → 调模型出文字草案，但仍走同一套校验器，且一律 draft。

    meta 缺省时自动从课题注册表读课题名 / 作物 / 季节；读不到就给空，
    模型只拿得到 topic_code。这一层决定模型「知不知道自己在给谁写目标」。
    """
    kp = kp or load_kp()
    if band not in BANDS:
        raise ValueError(f"非法学段 {band}，可选 {BANDS}")
    if meta is None:
        meta = topic_meta(topic_code)
    base = structure_draft(topic_code, band, kp, meta)
    mode = "structure-only"
    if provider is not None:
        candidates = [{"kp_code": c, "name": v["name"],
                       "curriculum_ref": v.get("curriculum_ref", ""),
                       "descr": v.get("descr", "")}
                      for c, v in kp.items() if v["band"] == band]
        payload = {"topic_code": topic_code, "band": band,
                   "kp_candidates": candidates,
                   "instruction": "按候选知识点起草 3—5 条目标，只输出 JSON"}
        if meta.get("name"):
            payload["topic_name"] = meta["name"]
            payload["crop"] = meta.get("crop", "")
            payload["season"] = meta.get("season", "")
        user = json.dumps(payload, ensure_ascii=False)
        try:
            raw = provider.chat_json(SYSTEM_PROMPT, user)
        except Exception as e:
            return {"card": base.to_dict(), "issues": validate(base, kp),
                    "mode": "structure-only",
                    "fallback_reason": f"模型不可用，降级为结构骨架：{type(e).__name__}"}
        rows = raw.get("objectives") or []
        base.objectives = [Objective(
            verb=str(r.get("verb", "")), content=str(r.get("content", "")),
            kp_code=str(r.get("kp_code", "")), ref=str(r.get("ref", "")),
            needs_human=False) for r in rows]
        base.generated_by = "model-draft"
        base.note = ("模型生成草案：status=draft，须教研组逐条实名审核后方可成为目标卡。"
                     + (f"命题来自课题注册表「{meta.get('name')}」，未写回任何课题文件。"
                        if meta.get("name") else "未取到课题名，模型只能凭 topic_code 推断命题。"))
        mode = "model-draft"
    issues = validate(base, kp)
    return {"card": base.to_dict(), "issues": issues, "mode": mode,
            "publishable": not [i for i in issues if i["level"] == "blocker"]}


# ----------------------------------------------------------------------
# 自测：好草案放行 / 四类坏草案必须被拦，不调模型、不写任何课题文件
# ----------------------------------------------------------------------
def selftest() -> int:
    from answer.provider import ReplayProvider
    kp = load_kp()
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    good = structure_draft("T-CUC-01", "5-6", kp)
    iss = validate(good, kp)
    chk("结构骨架通过校验（无 blocker）",
        not [i for i in iss if i["level"] == "blocker"], str(iss[:2]))
    chk("结构骨架所有目标都标 needs_human",
        all(o.get("needs_human") for o in good.to_dict()["objectives"]))
    chk("结构骨架不带审核人", good.to_dict()["reviewed_by"] is None)
    chk("结构骨架 status=draft", good.to_dict()["status"] == "draft")

    # 1. 模糊动词
    bad = structure_draft("T-CUC-01", "5-6", kp)
    bad.objectives[0].verb = "了解"
    bad.objectives[0].content = "了解植物生长"
    bad.objectives[0].needs_human = False
    codes = [i["code"] for i in validate(bad, kp)]
    chk("拦「了解」等不可观察动词", "verb_forbidden" in codes)

    # 2. 跨学段 kp
    bad2 = structure_draft("T-CUC-01", "5-6", kp)
    bad2.objectives[0].kp_code = "BIO-7-9-01"
    bad2.objectives[0].ref = "3.3.2"
    codes2 = [i["code"] for i in validate(bad2, kp)]
    chk("拦跨学段知识点", "kp_band_mismatch" in codes2)

    # 3. 编造课标条目号
    bad3 = structure_draft("T-CUC-01", "5-6", kp)
    bad3.objectives[0].ref = "9.9.9-伪造"
    codes3 = [i["code"] for i in validate(bad3, kp)]
    chk("拦模型自编课标条目号", "ref_fabricated" in codes3)

    # 4. 农艺参数 / 安全红线
    bad4 = structure_draft("T-CUC-01", "5-6", kp)
    bad4.objectives[0].content = "用 500 倍液喷洒农药并独自操作电动工具"
    bad4.objectives[0].needs_human = False
    codes4 = [i["code"] for i in validate(bad4, kp)]
    chk("拦农艺参数与安全红线", "risk_content" in codes4)

    # 5. 冒充已发布
    bad5 = structure_draft("T-CUC-01", "5-6", kp)
    bad5.status = "published"
    bad5.reviewed_by = "系统自动生成"
    codes5 = [i["code"] for i in validate(bad5, kp)]
    chk("拦生成物冒充 published / 代签", "status" in codes5 and "reviewed_by" in codes5)

    # 6. 同一知识点挂多条、且该 kp 没有课标条目号时，warn 不能每条目标刷一遍
    #    （第十轮实测：7-9 四条目标挂同一个新 kp，刷出 7 条重复 warn，人看着像出大事）
    kp_blank = dict(kp)
    kp_blank["SCI-5-6-99"] = {"code": "SCI-5-6-99", "band": "5-6",
                              "subject": "science", "name": "测试知识点",
                              "curriculum_ref": "", "descr": "仅用于自测"}
    b_dup = structure_draft("T-CUC-01", "5-6", kp_blank)
    b_dup.objectives = [Objective("说出", "说出一条观察结果", "SCI-5-6-99"),
                        Objective("记录", "记录一条观察结果", "SCI-5-6-99"),
                        Objective("比较", "比较两条观察结果", "SCI-5-6-99")]
    iss_dup = validate(b_dup, kp_blank)
    chk("同一知识点重复挂载的 warn 只报一次",
        sum(1 for i in iss_dup if i["code"] == "ref_empty") == 1
        and sum(1 for i in iss_dup if i["code"] == "objective_dup") == 1,
        str([i["code"] for i in iss_dup]))

    # 7. ReplayProvider 模拟模型出一份合法草案
    # 用 callable 形式：传单个 dict 会被按整数下标索引而抛 KeyError，
    # 这里要的是「模型确实返回了内容」这条路径，不能被回放工具自身的坑带偏。
    c5 = [c for c, v in kp.items() if v["band"] == "5-6"][:3]
    model_out = {"objectives": [
        {"verb": "说明", "content": "说明传粉发生的位置", "kp_code": c5[0],
         "ref": kp[c5[0]].get("curriculum_ref", "")},
        {"verb": "测量", "content": "测量株高并记录", "kp_code": c5[1],
         "ref": kp[c5[1]].get("curriculum_ref", "")},
    ]}
    replay = ReplayProvider(lambda s, u: model_out)
    r = generate("T-CUC-01", "5-6", provider=replay, kp=kp)
    chk("模型草案走同一校验器且为 draft",
        r["mode"] == "model-draft" and r["card"]["status"] == "draft"
        and r["card"]["reviewed_by"] is None and r["publishable"],
        str(r["issues"][:2]))

    # 8. 模型不可用要降级、不能抛给业务层
    class Broken:
        def chat_json(self, *a):
            raise RuntimeError("no llm")
    r2 = generate("T-CUC-01", "5-6", provider=Broken(), kp=kp)
    chk("模型不可用时降级为结构骨架",
        r2["mode"] == "structure-only" and "fallback_reason" in r2)

    # 9. 命题必须来自注册表，而不是靠 topic_code 三字母缩写猜
    seen_user = {}

    class Spy:
        def chat_json(self, system, user):
            seen_user["system"] = system
            seen_user["user"] = user
            return model_out
    r3 = generate("T-CUC-01", "5-6", provider=Spy(), kp=kp)
    chk("模型请求里带课题名与作物，不靠编码猜命题",
        '"topic_name"' in seen_user.get("user", "")
        and "黄瓜" in seen_user.get("user", ""),
        str(seen_user.get("user", ""))[:120])
    chk("草案卡自身记下课题名，便于人工核对",
        r3["card"].get("topic_name") == "黄瓜搭架与攀援生长", str(r3["card"].get("topic_name")))
    # 未注册课题不得抛异常，只能退化为「没有命题信息」
    r4 = generate("T-NOT-EXIST", "5-6",
                  provider=ReplayProvider(lambda s, u: model_out), kp=kp)
    chk("未注册课题不抛异常，退化为仅凭 topic_code",
        r4["mode"] == "model-draft" and r4["card"].get("topic_name") == "")

    # 10. 生成不写回任何课题文件
    before = {}
    for f in ("prep/topic.json", "prep/topics/registry.json"):
        p = os.path.join(ROOT, f)
        before[f] = os.path.getmtime(p) if os.path.exists(p) else None
    generate("T-CUC-01", "5-6", provider=ReplayProvider(lambda s, u: model_out), kp=kp)
    after = {f: (os.path.getmtime(os.path.join(ROOT, f))
                 if os.path.exists(os.path.join(ROOT, f)) else None)
             for f in before}
    chk("生成过程不写回课题内容文件", before == after)

    print("=" * 78)
    print("v0.5 目标卡草案生成器 · 结构自测（不调真实模型）")
    print("=" * 78)
    failed = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" +
              (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failed += 1
    print("-" * 78)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print(f"全部通过（{len(checks)} 项）：生成即 draft，五类越界均被拦，不写回课题文件")
    return 0


def demo() -> int:
    """出草案示例到 out/v0.5/，明确标注是示例、未审核、不可发布。"""
    from answer.provider import ReplayProvider
    kp = load_kp()
    c = [x for x, v in kp.items() if v["band"] == "5-6"][:3]
    demo_out = {"objectives": [
        {"verb": "说明", "content": "说明花的结构与传粉的位置", "kp_code": c[0],
         "ref": kp[c[0]].get("curriculum_ref", "")},
        {"verb": "测量", "content": "测量株高并按周记录", "kp_code": c[1],
         "ref": kp[c[1]].get("curriculum_ref", "")},
        {"verb": "设计", "content": "设计一个只改变一个条件的对照观察", "kp_code": c[2],
         "ref": kp[c[2]].get("curriculum_ref", "")},
    ]}
    r = generate("T-CUC-01", "5-6", provider=ReplayProvider(lambda s, u: demo_out), kp=kp)
    out_dir = os.path.join(ROOT, "out", "v0.5")
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "目标卡草案示例_T-CUC-01_5-6.json")
    payload = {
        "_warning": "这是 ReplayProvider 演示用的草案示例，不是黄瓜课题的真实目标卡。"
                    "status=draft、reviewed_by=null，不得发布、不得写回课题文件。",
        "mode": r["mode"], "publishable": r["publishable"],
        "issues": r["issues"], "card": r["card"],
    }
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已生成草案示例：{os.path.relpath(p, ROOT)}")
    print(f"mode={r['mode']} status={r['card']['status']} "
          f"reviewed_by={r['card']['reviewed_by']} publishable={r['publishable']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--topic", default="T-CUC-01")
    ap.add_argument("--band", default="5-6")
    ap.add_argument("--provider", action="store_true", help="走 .env.local 里的真实模型")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.demo:
        return demo()
    provider = None
    if args.provider:
        from answer.provider import from_env
        provider = from_env()
        if provider is None:
            print("未配置 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL，降级为结构骨架模式")
    r = generate(args.topic, args.band, provider=provider)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["publishable"] else 1


if __name__ == "__main__":
    sys.exit(main())
