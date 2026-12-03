# -*- coding: utf-8 -*-
"""四项真人 / 真机验收的统一状态：C02 评分、看板认可、docx 页数、真机弱网。

    python tools/acceptance_status.py                 # 看四项现在什么状态
    python tools/acceptance_status.py --json          # 机器可读
    python tools/acceptance_status.py --strict        # 有任何一项未通过就返回 1
    python tools/acceptance_status.py --demo          # 自测解析器，进 CI

**为什么单独做一个汇总**：这四项材料分散在四个文件里，各自有各自的校验脚本，
每次问「还差什么」都要翻四遍。这个工具把它们合成一张表，**只读不写**：
它不会替你填分、不会代签字、不会把空表当成通过。

**判定口径**：
- PASS：材料齐全、格式合法、是真人真名，且结论达标；
- PENDING：还没填，或只填了一半；
- FAIL：填了但不合法（占位名、日期格式错、结论不达标、任务卡跨页）。

三种状态都不影响 CI 主链路——`tools/ci.py` 只跑 `--demo` 验证解析器本身。
把「真人还没做」当成构建失败，等于逼着人去伪造材料。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PKG = os.path.join(ROOT, "out", "真人验收材料包_v0.1")
DOCX_MD = os.path.join(PKG, "docx页数核验清单.md")
WEAK_MD = os.path.join(ROOT, "out", "前端与弱网验收作业单.md")

PASS, PENDING, FAIL = "PASS", "PENDING", "FAIL"
TICK = re.compile(r"[☑√✓●▣■]|\[[xX]\]")
BLANK = re.compile(r"_{2,}|＿{2,}")
FORBIDDEN = ("示例", "样例", "demo", "test", "系统", "教研组", "自检",
             "sample", "example", "待填", "bootstrap", "机器人", "模型", "占位")


def _read(path: str) -> str:
    if not os.path.exists(path):
        return ""
    return io.open(path, encoding="utf-8").read()


def _real_name(name: str) -> bool:
    n = (name or "").strip()
    if len(n) < 2:
        return False
    low = n.lower()
    return not any(w in low for w in FORBIDDEN)


def _status(problems: list, filled: bool) -> str:
    if not filled:
        return PENDING
    return FAIL if problems else PASS


# ----------------------------------------------------------------------
# 1. C02 教师评分
# ----------------------------------------------------------------------
def check_c02() -> dict:
    import check_human_evidence as he
    path = os.path.join(PKG, he.C02_CSV)
    if not os.path.exists(path):
        return {"item": "C02 教师评分", "status": PENDING, "filled": False,
                "detail": "缺 C02_评分记录.csv", "problems": []}
    problems, s = he.check_c02(path)
    filled = bool(s.get("n"))
    detail = (f"{s.get('n', 0)} 条有效｜≥4 分 {s.get('ratio', 0):.0%}"
              f"｜{s.get('verdict', '')}") if filled else "只有表头，尚未回收"
    return {"item": "C02 教师评分", "status": _status(problems, filled),
            "filled": filled, "detail": detail, "problems": problems}


# ----------------------------------------------------------------------
# 2. 看板薄弱点认可
# ----------------------------------------------------------------------
def check_dashboard() -> dict:
    import check_human_evidence as he
    path = os.path.join(PKG, he.DASH_MD)
    if not os.path.exists(path):
        return {"item": "看板薄弱点认可", "status": PENDING, "filled": False,
                "detail": "缺 看板薄弱点认可表.md", "problems": []}
    problems, s = he.check_dashboard(path)
    filled = bool(s.get("teacher"))
    detail = (f"总体 {s.get('overall', '')}｜{s.get('teacher', '')}"
              f"｜{s.get('date', '')}") if filled else "回收校验区未填"
    return {"item": "看板薄弱点认可", "status": _status(problems, filled),
            "filled": filled, "detail": detail, "problems": problems}


# ----------------------------------------------------------------------
# 3. docx 页数核验
# ----------------------------------------------------------------------
def check_docx(path: str = None) -> dict:
    md = _read(path or DOCX_MD)
    if not md:
        return {"item": "docx 页数与打印", "status": PENDING, "filled": False,
                "detail": "缺 docx页数核验清单.md", "problems": []}
    problems = []
    lines = md.splitlines()

    plans, cards = [], []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 6 and re.match(r"^\d+$", cells[0]) and "docx" in cells[1]:
            plans.append(cells)
        elif len(cells) >= 4 and re.match(r"^第\s*\d\s*张$", cells[0]):
            cards.append(cells)

    if len(plans) != 11:
        problems.append(f"教案 docx 应有 11 行，实际 {len(plans)} 行")
    done_plans = 0
    for c in plans:
        pages, overflow, who, date = c[2], c[3], c[4], c[5]
        ok_pages = bool(re.match(r"^\d{1,2}$", pages)) and int(pages) > 0
        ticked = bool(TICK.search(overflow))
        chose_no = "☑ 否" in overflow or "☑否" in overflow
        if ok_pages and ticked and chose_no and _real_name(who) and \
                re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", date):
            done_plans += 1
        else:
            if pages and not ok_pages:
                problems.append(f"{c[1]} 页数不合法：{pages!r}")
            elif pages and ok_pages and TICK.search(overflow) and not chose_no:
                problems.append(f"{c[1]} 标记为溢出 / 裁切，须回去改排版")
            elif pages and not ticked:
                problems.append(f"{c[1]} 未勾选是否溢出")
            elif pages and not _real_name(who):
                problems.append(f"{c[1]} 核验人不是真名：{who!r}")

    if len(cards) != 4:
        problems.append(f"任务卡应有 4 行，实际 {len(cards)} 行")
    done_cards = 0
    for c in cards:
        pages, single = c[1], c[2]
        ok_pages = pages == "1"
        ticked = bool(TICK.search(single))
        chose_yes = "☑ 是" in single or "☑是" in single
        if ok_pages and ticked and chose_yes:
            done_cards += 1
        elif pages:
            if not ok_pages:
                problems.append(f"{c[0]} 页数为 {pages}，任务卡必须 1 张 1 页")
            elif not chose_yes:
                problems.append(f"{c[0]} 未确认单页不溢出")

    sign_line = next((x for x in lines if "核验人（真名）" in x), "")
    m = re.search(r"核验人（真名）：(.+?)　软件与版本：(.+?)　日期：(.+)$", sign_line)
    signed = False
    if not m:
        problems.append("核验页脚签字行格式不对或未填")
    else:
        vals = [v.strip() for v in m.groups()]
        if any(BLANK.search(v) or not v for v in vals):
            problems.append("核验页脚仍留空或下划线占位")
        elif not _real_name(vals[0]):
            problems.append(f"核验人不是真名：{vals[0]!r}")
        elif not re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", vals[2]):
            problems.append(f"核验日期格式应为 YYYY-MM-DD：{vals[2]!r}")
        else:
            signed = True

    filled = bool(done_plans or done_cards or signed)
    detail = f"教案 {done_plans}/11｜任务卡 {done_cards}/4" + ("｜已签字" if signed else "")
    # 只填了一部分时不算 FAIL，算 PENDING
    status = PENDING if not filled else (
        PASS if (not problems and done_plans == 11 and done_cards == 4 and signed)
        else (FAIL if any("不合法" in p or "必须 1 张 1 页" in p or "不是真名" in p
                          for p in problems) else PENDING))
    return {"item": "docx 页数与打印", "status": status, "filled": filled,
            "detail": detail, "problems": problems}


# ----------------------------------------------------------------------
# 4. 真机弱网
# ----------------------------------------------------------------------
def check_weaknet(path: str = None) -> dict:
    md = _read(path or WEAK_MD)
    if not md:
        return {"item": "真机弱网", "status": PENDING, "filled": False,
                "detail": "缺 前端与弱网验收作业单.md", "problems": []}
    problems = []
    lines = md.splitlines()
    rows = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and re.match(r"^[A-F]$", cells[0]):
            rows.append(cells)
    if len(rows) != 6:
        problems.append(f"判据汇总应有 6 行（A—F），实际 {len(rows)} 行")

    done = 0
    for c in rows:
        verdict = c[2].upper()
        if verdict in ("PASS", "通过"):
            done += 1
        elif verdict in ("FAIL", "不通过"):
            problems.append(f"{c[0]} {c[1]} 记为 FAIL：{c[3] or '未写原因'}")
        elif verdict:
            problems.append(f"{c[0]} 判定不合法：{c[2]!r}（只能 PASS / FAIL）")

    # 各组「**结果**」行不能还留着下划线
    section_lines = [x for x in lines if x.startswith("**结果**")]
    unfilled = sum(1 for x in section_lines if BLANK.search(x))
    if section_lines and unfilled:
        problems.append(f"仍有 {unfilled} 组的「结果」是下划线占位")

    sign_line = next((x for x in lines if "执行人（真名）" in x), "")
    m = re.search(r"执行人（真名）：(.+?)　日期：(.+)$", sign_line)
    signed = False
    if not m:
        problems.append("执行人签字行格式不对或未填")
    else:
        who, date = [v.strip() for v in m.groups()]
        if BLANK.search(who) or BLANK.search(date) or not who or not date:
            problems.append("执行人或日期仍留空")
        elif not _real_name(who):
            problems.append(f"执行人不是真名：{who!r}")
        elif not re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", date):
            problems.append(f"执行日期格式应为 YYYY-MM-DD：{date!r}")
        else:
            signed = True
    env_line = next((x for x in lines if "浏览器与版本" in x and "设备" in x), "")
    m2 = re.search(r"浏览器与版本：(.+?)　设备 / 网络环境：(.+)$", env_line)
    if not m2 or any(BLANK.search(v.strip()) or not v.strip() for v in m2.groups()):
        problems.append("浏览器版本或设备 / 网络环境未填")

    filled = bool(done or signed)
    detail = f"六组通过 {done}/6" + ("｜已签字" if signed else "") + \
             (f"｜仍有 {unfilled} 组结果占位" if unfilled else "")
    status = PENDING if not filled else (
        PASS if (not problems and done == 6 and signed) else
        (FAIL if any("FAIL" in p or "不是真名" in p or "不合法" in p for p in problems)
         else PENDING))
    return {"item": "真机弱网", "status": status, "filled": filled,
            "detail": detail, "problems": problems}


# ----------------------------------------------------------------------
# 汇总输出
# ----------------------------------------------------------------------
def collect(docx_path: str = None, weak_path: str = None) -> list:
    return [check_c02(), check_dashboard(),
            check_docx(docx_path), check_weaknet(weak_path)]


ICON = {PASS: "PASS  ", PENDING: "待做  ", FAIL: "FAIL  "}


def _w(s: str) -> int:
    """终端显示宽度：中日韩字符算 2 列。"""
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in s)


def _pad(s: str, width: int) -> str:
    return s + " " * max(0, width - _w(s))


def render(items: list) -> str:
    L = ["四项真人 / 真机验收状态", "=" * 74,
         _pad("项", 18) + _pad("状态", 8) + "实情", "-" * 74]
    for it in items:
        L.append(_pad(it["item"], 18) + _pad(ICON[it["status"]], 8) + it["detail"])
        for p in it["problems"][:4]:
            L.append("  · " + p)
        if len(it["problems"]) > 4:
            L.append(f"  · ……另有 {len(it['problems']) - 4} 项")
    n = {k: sum(1 for x in items if x["status"] == k) for k in (PASS, PENDING, FAIL)}
    L += ["-" * 74,
          f"合计：PASS {n[PASS]}｜待做 {n[PENDING]}｜FAIL {n[FAIL]}"]
    if n[PENDING] or n[FAIL]:
        L.append("这四项没有自动化替代，材料在 out/真人验收材料包_v0.1/ 与 out/前端与弱网验收作业单.md。")
    else:
        L.append("四项均已由真人 / 真机执行并签字，可进入签收。")
    return "\n".join(L)


# ----------------------------------------------------------------------
# 自测
# ----------------------------------------------------------------------
DOCX_GOOD = """# 页数核验

| # | 文件 | 打开后实际页数 | 是否溢出 / 裁切 | 核验人 | 日期 |
|---|---|---|---|---|---|
""" + "\n".join(
    f"| {i} | `plan_5-6_p{i}.docx` | 3 | ☑ 否 □ 是 | 甲老师 | 2026-12-10 |"
    for i in range(1, 12)) + """

| 卡 | 页数 | 单页不溢出 | 备注 |
|---|---|---|---|
| 第 1 张 | 1 | ☑ 是 □ 否 |  |
| 第 2 张 | 1 | ☑ 是 □ 否 |  |
| 第 3 张 | 1 | ☑ 是 □ 否 |  |
| 第 4 张 | 1 | ☑ 是 □ 否 |  |

核验人（真名）：甲老师　软件与版本：WPS 12.1　日期：2026-12-10
"""

WEAK_GOOD = """# 弱网作业单

## 一、A 组

**结果**：通过，首页 1.2s

## 二、B 组

**结果**：通过

## 三、判据汇总

| 组 | 项目 | PASS / FAIL | 备注 |
|---|---|---|---|
| A | SW 注册与外壳缓存 | PASS |  |
| B | 离线打开页面 | PASS |  |
| C | 离线作答与幂等补传 | PASS |  |
| D | 只读接口离线回退 | PASS |  |
| E | 广域网弱网 | PASS | 4G 下无挂死 |
| F | A4 打印单页 | PASS |  |

执行人（真名）：乙老师　日期：2026-12-10
浏览器与版本：Edge 131　设备 / 网络环境：基地平板 / 4G 热点
"""


def demo() -> int:
    checks = []
    tmp = tempfile.mkdtemp(prefix="acceptance_")
    try:
        good_docx = os.path.join(tmp, "docx_good.md")
        good_weak = os.path.join(tmp, "weak_good.md")
        io.open(good_docx, "w", encoding="utf-8").write(DOCX_GOOD)
        io.open(good_weak, "w", encoding="utf-8").write(WEAK_GOOD)

        r = check_docx(good_docx)
        checks.append(("填好的 docx 清单判 PASS", r["status"] == PASS,
                       str(r["problems"][:2])))
        r = check_weaknet(good_weak)
        checks.append(("填好的弱网单判 PASS", r["status"] == PASS,
                       str(r["problems"][:2])))

        # 空表
        empty = os.path.join(tmp, "empty.md")
        io.open(empty, "w", encoding="utf-8").write("# 空\n")
        checks.append(("空 docx 清单判 PENDING",
                       check_docx(empty)["status"] == PENDING, ""))
        checks.append(("空弱网单判 PENDING",
                       check_weaknet(empty)["status"] == PENDING, ""))

        # 任务卡跨页
        bad = os.path.join(tmp, "docx_bad.md")
        io.open(bad, "w", encoding="utf-8").write(
            DOCX_GOOD.replace("| 第 2 张 | 1 | ☑ 是 □ 否 |  |",
                              "| 第 2 张 | 2 | ☑ 是 □ 否 | 跨页了 |"))
        r = check_docx(bad)
        checks.append(("任务卡跨页判 FAIL",
                       r["status"] == FAIL and any("1 张 1 页" in p for p in r["problems"]),
                       str(r["problems"][:2])))

        # 占位名
        fake = os.path.join(tmp, "weak_fake.md")
        io.open(fake, "w", encoding="utf-8").write(
            WEAK_GOOD.replace("乙老师", "示例乙"))
        r = check_weaknet(fake)
        checks.append(("占位执行人名判 FAIL",
                       r["status"] == FAIL and any("不是真名" in p for p in r["problems"]),
                       str(r["problems"][:2])))

        # 只填一组，其余空白 → PENDING
        part = os.path.join(tmp, "weak_part.md")
        io.open(part, "w", encoding="utf-8").write(
            WEAK_GOOD.replace("| B | 离线打开页面 | PASS |  |",
                              "| B | 离线打开页面 |  |  |"))
        checks.append(("只填一半仍判 PENDING",
                       check_weaknet(part)["status"] == PENDING, ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 74)
    print("四项验收状态解析器 · 自测（临时文件，不碰真实材料）")
    print("=" * 74)
    failed = 0
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" +
              (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failed += 1
    print("-" * 74)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print(f"全部通过（{len(checks)} 项）：PASS / PENDING / FAIL 三态判定")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="四项真人 / 真机验收状态")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--demo", action="store_true")
    args = ap.parse_args()

    if args.demo:
        return demo()

    items = collect()
    if args.json:
        print(json.dumps({"items": items}, ensure_ascii=False, indent=2))
    else:
        print(render(items))
    if args.strict:
        return 0 if all(i["status"] == PASS for i in items) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
