# -*- coding: utf-8 -*-
"""课标条目号体检：找出「空着」和「拿领域名冒充条目号」的知识点。

为什么单独做一个工具：

1. 这两类问题卡的不是系统，是「可申报」。`fill_topic.py --check` 会拦空的那种，
   但拦不住 `统计与概率/方差` —— 它是个合法字符串，看着像条目号，其实不是，
   申报时对不上课标原文。
2. 这类缺口会反复出现：每新增一个知识点就要填一次。手写一张清单，明天就过期。
3. 清单要能直接交给教研组，所以每一条都带上「同学科同学段已经用过的条目号」——
   让他们顺着现有编号规律去课标里找，而不是我们替他们编一个号码。

红线：本工具只分类、不生成条目号。自编课标号是这个项目明令禁止的
（`prep/objective_gen.py` 有专门一道闸拦它）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

KP_PATH = os.path.join(ROOT, "answer", "kp.json")
OUT_MD = os.path.join(ROOT, "out", "课标条目号待查清单.md")

# 条目号的形状：至少一段「数字.数字」，比如 3.1.1、2.2.3、3.4.1
NUM_REF = re.compile(r"\d+\.\d+")

# 学科 → 该查哪本课标。只给书名，不给条目号——号码必须人去原文里核。
SUBJECT_BOOK = {
    "science": "《义务教育科学课程标准（2022年版）》",
    "biology": "《义务教育生物学课程标准（2022年版）》",
    "math": "《义务教育数学课程标准（2022年版）》",
    "chinese": "《义务教育语文课程标准（2022年版）》",
    "labor": "《义务教育劳动课程标准（2022年版）》",
    "cross": "《义务教育课程方案（2022年版）》里的跨学科主题学习要求",
}


def _load(path: str = KP_PATH) -> list:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["kp"]


def classify(kp: dict) -> str:
    """ok / noted / pending / empty / domain。

    只看形状与标注，不判断号码对不对——对不对只能人对着课标原文核。

    加 noted 与 pending 两个桶，是因为 2026-12-05 落地课标号后出现了两类值：
      noted    数学、语文、劳动三套课标根本不用「X.Y」编号，写的是定位串
               （ref_status = position / methodology / out_of_standard）。
               它们看着不像号，但**是对的**，不能再算「领域名」。
      pending  编号已知不对、原文又没核到，系统拒绝给号（BIO-7-9-03）。
    不加这两桶，清单会把 8 条正确的标注报成问题，真正的待核反而被淹掉。
    """
    ref = (kp.get("curriculum_ref") or "").strip()
    st = (kp.get("ref_status") or "").strip()
    if st == "pending_curriculum_ref":
        return "pending"
    if not ref:
        return "empty"
    if st in ("position", "methodology", "out_of_standard"):
        return "noted"
    return "ok" if NUM_REF.search(ref) else "domain"


def scan(kps: list) -> dict:
    out = {"ok": [], "noted": [], "pending": [], "empty": [], "domain": []}
    for k in kps:
        out[classify(k)].append(k)
    return out


def peers(kps: list, target: dict) -> list:
    """同 subject 同学段、已经填了真条目号的知识点，按条目号排序。

    这是给教研组的「参照系」：看到 3.1.1=植物体的基本组成、3.1.2=植物生长需要
    水阳光空气，就能判断「茎」该往 3.1 这一节里找。
    """
    rows = [k for k in kps
            if k.get("subject") == target.get("subject")
            and k.get("band") == target.get("band")
            and classify(k) == "ok"
            and k.get("code") != target.get("code")]
    return sorted(rows, key=lambda k: [int(x) for x in
                                       re.findall(r"\d+", k["curriculum_ref"])[:3]]
                  or [999])


def report(kps: list) -> str:
    s = scan(kps)
    L = []
    A = L.append
    A("# 课标条目号待查清单")
    A("")
    A("> 由 `tools/curriculum_refs.py` 生成，**每次 kp.json 变动后重跑即可**，不要手改这份文件。")
    A("> 系统只分类、不填号码：自编课标条目号是本项目的红线。")
    A("")
    A(f"知识点共 **{len(kps)}** 条：条目号 {len(s['ok'])}｜"
      f"按课标口径标注 {len(s['noted'])}｜待核 {len(s['pending'])}｜"
      f"空 {len(s['empty'])}｜领域名 {len(s['domain'])}。")
    A("")
    if not s["empty"] and not s["domain"] and not s["pending"]:
        A("没有待查项。")
        return "\n".join(L) + "\n"

    A("## 一、编号已知不对、但原文未核到（系统拒绝给号）")
    A("")
    if not s["pending"]:
        A("无。")
        A("")
    else:
        A("| 知识点 | 学段 | 学科 | 名称 | 现在挂的 |")
        A("|---|---|---|---|---|")
        for k in s["pending"]:
            A(f"| `{k['code']}` | {k['band']} | {k.get('subject','')} | "
              f"{k['name']} | `{k['curriculum_ref']}`（已确认不属该编号） |")
        A("")
        A("这些号在课标里指别的东西，但正确的号没拿到原文，所以**不填新号**——"
          "填一个看起来合理的，比留着错的更难发现。")
        A("")

    A("## 二、卡住校验的（`fill_topic.py --check` 直接报错）")
    A("")
    if not s["empty"]:
        A("无。")
        A("")
    else:
        A("| 知识点 | 学段 | 学科 | 名称 | 现在填的 |")
        A("|---|---|---|---|---|")
        for k in s["empty"]:
            A(f"| `{k['code']}` | {k['band']} | {k.get('subject','')} | "
              f"{k['name']} | （空） |")
        A("")
        A("这两条挂住的不只是一个字段：黄瓜 3-4 与 7-9 的目标卡引用了它们，"
          "目标卡没有课标条目号就不能申报，`--apply` 也就过不去。")
        A("")

    A("## 三、不挡校验、但挡「可申报」的（没标注、又不像号的）")
    A("")
    if not s["domain"]:
        A("无。")
        A("")
    else:
        A("| 知识点 | 学段 | 学科 | 名称 | 现在填的 |")
        A("|---|---|---|---|---|")
        for k in s["domain"]:
            A(f"| `{k['code']}` | {k['band']} | {k.get('subject','')} | "
              f"{k['name']} | `{k['curriculum_ref']}` |")
        A("")

    A("## 四、按学科看：哪个学科一条真条目号都没有")
    A("")
    A("这一节比逐条看更能说明问题——如果某个学科下所有知识点都「按口径标注」，"
      "那不是漏了几个，是**这套课标本身就不分 X.Y 条目**，只能写定位串。")
    A("")
    subj = {}
    keys = ("ok", "noted", "pending", "empty", "domain")
    for k in kps:
        s0 = subj.setdefault(k.get("subject", "?"), {x: 0 for x in keys})
        s0[classify(k)] += 1
    A("| 学科 | 条目号 | 按口径标注 | 待核 | 空 | 领域名 | 课标出处 |")
    A("|---|---|---|---|---|---|---|")
    for name, c in sorted(subj.items(), key=lambda x: (x[1]["ok"], x[0])):
        book = SUBJECT_BOOK.get(name, "（未登记该学科对应的课标）")
        if c["ok"] == 0 and c["noted"] > 0:
            flag = "**该课标不分条目号**"
        elif c["ok"] == 0:
            flag = "**整科无真条目号**"
        else:
            flag = ""
        A(f"| {name} | {c['ok']} | {c['noted']} | {c['pending']} | {c['empty']} | "
          f"{c['domain']} | {book} {flag} |")
    A("")

    A("## 五、去哪里找（同科同段已用过的条目号）")
    A("")
    A("编号规律自己看最可靠：同一学科同一学段里，相邻号码往往同属一节。")
    A("")
    for k in s["empty"] + s["domain"] + s["pending"]:
        ps = peers(kps, k)
        A(f"**`{k['code']}` {k['name']}**（{k['band']} / {k.get('subject','')}）")
        A("")
        if ps:
            A("| 已用条目号 | 对应知识点 |")
            A("|---|---|")
            for p in ps:
                A(f"| {p['curriculum_ref']} | {p['name']} |")
        else:
            book = SUBJECT_BOOK.get(k.get("subject", ""), "对应学科的课程标准")
            A(f"这一学科这一学段一条真条目号都没有，没有参照可顺。"
              f"直接查 {book}，按其「{k['curriculum_ref'].split('/')[0]}」领域找。")
        A("")

    A("## 五、填回哪里、怎么验")
    A("")
    A("1. 改 `answer/kp.json` 里该知识点的 `curriculum_ref`（只改这一个字段）。")
    A("2. 重跑本工具：`python tools/curriculum_refs.py` —— 该条应从待查里消失。")
    A("3. 重跑课题校验：`python tools/fill_topic.py --check prep/fill/T-CUC-01/topic_fill.json`。")
    A("4. 目标卡里的「课标条目号」一行也要同步改（审读单里那一列）。")
    A("")
    A("四条都过了，才有资格走 `--apply` 把课题从 `skeleton` 切成 `filled`。")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------
def selftest() -> int:
    res = []

    def chk(name, cond, detail=""):
        res.append((name, bool(cond), str(detail)[:160]))

    # 1. 分类：三种形状
    chk("空串判为空", classify({"curriculum_ref": ""}) == "empty")
    chk("只有空格也判为空", classify({"curriculum_ref": "   "}) == "empty")
    chk("缺这个键也判为空", classify({}) == "empty")
    chk("3.1.1 判为正常", classify({"curriculum_ref": "3.1.1"}) == "ok")
    chk("3.1.1、3.1.2 多条也算正常",
        classify({"curriculum_ref": "3.1.1、3.1.2"}) == "ok")
    chk("领域名判为待换", classify({"curriculum_ref": "统计与概率/方差"}) == "domain")
    chk("跨学科领域名也判为待换",
        classify({"curriculum_ref": "跨学科/物质与能量"}) == "domain")
    chk("纯中文无号码判为待换", classify({"curriculum_ref": "写作"}) == "domain")

    # 2. scan 分桶，且总数守恒
    fake = [
        {"code": "A", "band": "3-4", "subject": "science", "name": "甲",
         "curriculum_ref": "3.1.1"},
        {"code": "B", "band": "3-4", "subject": "science", "name": "乙",
         "curriculum_ref": ""},
        {"code": "C", "band": "5-6", "subject": "math", "name": "丙",
         "curriculum_ref": "统计与概率/方差"},
    ]
    s = scan(fake)
    chk("scan 三个桶数量对", (len(s["ok"]), len(s["empty"]), len(s["domain"])) == (1, 1, 1),
        {k: len(v) for k, v in s.items()})
    chk("scan 不丢条目", sum(len(v) for v in s.values()) == len(fake))

    # 2b. 落地课标号带来的两类新值，必须归对桶，否则正确的标注会被报成问题
    chk("写了定位串且标了 position 的，算「按口径标注」不算领域名",
        classify({"curriculum_ref": "数学课标·第四学段·统计与概率·(5)",
                  "ref_status": "position"}) == "noted")
    chk("标了 out_of_standard 的，也算已标注",
        classify({"curriculum_ref": "超出本学段（科学课标7-9·7.1）",
                  "ref_status": "out_of_standard"}) == "noted")
    chk("已知编号不对、又没给新号的，单列「待核」而不是当成正常",
        classify({"curriculum_ref": "3.4.1",
                  "ref_status": "pending_curriculum_ref"}) == "pending")

    # 3. 参照系只给同 subject 同 band，不含自己
    ps = peers(fake, fake[1])
    chk("参照系只列同科同段", [p["code"] for p in ps] == ["A"], [p["code"] for p in ps])
    chk("参照系不含自己", all(p["code"] != "B" for p in ps))

    # 4. 报告不出现「替人编的号码」——红线检查
    md = report(fake)
    chk("报告里没有「建议填」这种越界措辞",
        "建议填" not in md and "应填" not in md)
    chk("报告写清了这条红线", "自编" in md and "红线" in md)
    chk("报告带回了填写步骤", "--apply" in md and "kp.json" in md)

    # 5. 全干净时说「没有待查项」，不能空表糊弄
    clean = [dict(fake[0])]
    md2 = report(clean)
    chk("全干净时明确说没有待查项", "没有待查项" in md2)

    # 6. 真库扫一遍：分类必须覆盖全部条目，不能有落不进桶的
    real = _load()
    s2 = scan(real)
    chk("真库每条都落进一个桶", sum(len(v) for v in s2.values()) == len(real),
        f"{len(real)} 条")
    # 7. 库里出现的每个学科都得有课标出处，否则清单会印出「（未登记）」
    unknown = sorted({k.get("subject", "?") for k in real} - set(SUBJECT_BOOK))
    chk("真库每个学科都登记了课标出处", not unknown, unknown)

    bad = [r for r in res if not r[1]]
    for name, ok, detail in res:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ← {detail}" if not ok else ""))
    print(f"\n共 {len(res)} 项，通过 {len(res) - len(bad)}，失败 {len(bad)}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="课标条目号体检（只分类，不生成号码）")
    ap.add_argument("--check", action="store_true", help="有待查项就返回 1（用于外部调用）")
    ap.add_argument("--write", action="store_true", help="写 out/课标条目号待查清单.md")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()

    kps = _load()
    s = scan(kps)
    md = report(kps)
    if a.write:
        os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
        with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
        print(f"已写出：{os.path.relpath(OUT_MD, ROOT)}")
    print(f"知识点 {len(kps)} 条：条目号 {len(s['ok'])}｜按课标口径标注 {len(s['noted'])}｜"
          f"待核 {len(s['pending'])}｜空 {len(s['empty'])}｜领域名 {len(s['domain'])}")
    for k in s["pending"]:
        print(f"  [待核] {k['code']}  {k['band']}  {k['name']}  ← {k['curriculum_ref']}（已知不属该号）")
    for k in s["empty"]:
        print(f"  [空]   {k['code']}  {k['band']}  {k['name']}")
    for k in s["domain"]:
        print(f"  [领域] {k['code']}  {k['band']}  {k['name']}  ← {k['curriculum_ref']}")
    if a.check and (s["empty"] or s["domain"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
