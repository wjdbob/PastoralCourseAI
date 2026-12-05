# -*- coding: utf-8 -*-
"""本地 / CI 统一验收入口。

    python tools/ci.py          # 全部检查，退出码即结果
    python tools/ci.py --fast   # 跳过端到端与离线演习

设计原则：
- **零第三方依赖**。只跑自检链路；表格生成器（openpyxl）与 PG 实机工具
  （pg8000）不进 CI，托管平台装不装都能跑。
- **挡构建的只有验收门**。扩编 30 条红队只做用例集结构检查，不判分
  （它还要教研组评审，用例本身可能被否掉）。
- 每一步单独报 PASS/FAIL 与耗时，失败时打印尾部输出，不让人猜哪步炸了。

GitHub Actions 见 .github/workflows/ci.yml，跑的是同一条命令。
"""
from __future__ import annotations

import collections
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def _cmd(*args):
    return [PY, *args]


def browser_available() -> bool:
    """CI 有 Chrome / Edge 才跑完整 PWA 浏览器自动化，没有就只做语法检查。"""
    env_path = os.environ.get("PCAI_BROWSER")
    if env_path and os.path.exists(env_path):
        return True
    paths = (
        "C:/Program Files/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    )
    if any(os.path.exists(p) for p in paths):
        return True
    return any(shutil.which(x) for x in
               ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"))


def builtin_checks() -> list:
    """不启进程的静态门禁：数据完整性 + 密钥不被跟踪。"""
    out = []

    def chk(name, ok, detail=""):
        out.append((name, bool(ok), detail))

    gold = os.path.join(ROOT, "answer", "goldset.jsonl")
    rows = [json.loads(l) for l in io.open(gold, encoding="utf-8") if l.strip()]
    bands = collections.Counter(r["band"] for r in rows)
    types = collections.Counter(r["expect"] for r in rows)
    ids = [r["id"] for r in rows]
    chk("金标集 100 条", len(rows) == 100, f"实际 {len(rows)}")
    chk("金标编号唯一", len(set(ids)) == len(ids), f"重复 {len(ids) - len(set(ids))}")
    chk("金标三学段齐全", all(bands[b] >= 15 for b in ("3-4", "5-6", "7-9")),
        dict(bands))
    chk("金标四类齐全", all(types[t] > 0 for t in ("fact", "concept", "operation", "safety")),
        dict(types))

    # 攀援金标候选（第十轮）：必须停在 pending、无审核人，不能被当成已审金标混进 100 条
    cand_path = os.path.join(ROOT, "answer", "goldset_candidates_climb.jsonl")
    if os.path.exists(cand_path):
        cand = [json.loads(l) for l in io.open(cand_path, encoding="utf-8") if l.strip()]
        ok_cand = (bool(cand)
                   and all(c.get("status") == "pending" and not c.get("reviewed_by")
                           for c in cand)
                   and len({c.get("id") for c in cand}) == len(cand)
                   and all(c.get("q") and c.get("band") in ("3-4", "5-6", "7-9")
                           and c.get("expect") in ("fact", "concept", "operation", "safety")
                           for c in cand))
        chk("攀援金标候选待审且结构齐全", ok_cand, f"{len(cand)} 条")
    else:
        chk("攀援金标候选待审且结构齐全", False, "缺 answer/goldset_candidates_climb.jsonl")

    # 黄瓜候选包（第十一轮）：必须停在 pending、无签名、归属黄瓜。
    # 一旦有人手改成 approved 或拿掉 topic_id，这批题就绕过了教研组实名审核。
    cuc = os.path.join(ROOT, "assess", "candidates_cucumber.json")
    if os.path.exists(cuc):
        crows = json.load(io.open(cuc, encoding="utf-8"))
        ok_cuc = (bool(crows)
                  and all(c.get("status") == "pending" and not c.get("reviewed_by")
                          and c.get("topic_id") == "T-CUC-01" for c in crows)
                  and len({c.get("id") for c in crows}) == len(crows))
        chk("黄瓜候选包待审且归黄瓜", ok_cuc, f"{len(crows)} 道")
        plan_p = os.path.join(ROOT, "assess", "cucumber_plan.json")
        if os.path.exists(plan_p):
            pl = json.load(io.open(plan_p, encoding="utf-8"))
            chk("黄瓜题量方案与候选包同源", pl.get("new_total") == len(crows),
                f"方案记 {pl.get('new_total')} 道，候选包 {len(crows)} 道")
            chk("黄瓜方案每知识点凑够 6 道", bool(pl.get("ok")),
                [k for k, v in (pl.get("rows") or {}).items() if not v.get("enough")][:3])
        else:
            chk("黄瓜题量方案与候选包同源", False, "缺 assess/cucumber_plan.json")
    else:
        chk("黄瓜候选包待审且归黄瓜", False, "缺 assess/candidates_cucumber.json")

    # 黄瓜开课总表（第十二轮）：33 道新出 + 83 道复用压成一个包。
    # 这才是「一次审完就能开课」的入口——包必须干净：全 pending、全归黄瓜、
    # 无 bootstrap 假签、每 kp 够 6 道，否则审完照样开不了课。
    tot = os.path.join(ROOT, "assess", "candidates_cucumber_total.json")
    if os.path.exists(tot):
        trows = json.load(io.open(tot, encoding="utf-8"))
        ok_tot = (len(trows) == 116
                  and all(t.get("status") == "pending" and not t.get("reviewed_by")
                          and t.get("topic_id") == "T-CUC-01" for t in trows)
                  and len({t.get("id") for t in trows}) == len(trows))
        chk("黄瓜开课总表 116 道待审且归黄瓜", ok_tot, f"{len(trows)} 道")
        tk = collections.Counter((t.get("band"), t.get("kp")) for t in trows)
        chk("总表 16 个知识点各 ≥6 道",
            len(tk) == 16 and min(tk.values()) >= 6,
            f"{len(tk)} 个 kp，最少 {min(tk.values()) if tk else 0}")
        chk("总表来源三档齐全（新出/round2/round3）",
            {t.get("origin_batch") for t in trows}
            == {"新出", "round2复用", "round3复用"},
            sorted({t.get("origin_batch") for t in trows}))
    else:
        chk("黄瓜开课总表 116 道待审且归黄瓜", False,
            "缺 assess/candidates_cucumber_total.json")

    bank = os.path.join(ROOT, "assess", "questions.json")
    qs = json.load(io.open(bank, encoding="utf-8"))["questions"]
    no_cred = [q["id"] for q in qs
               if q.get("status") == "approved"
               and (not q.get("reviewed_by") or not q.get("reviewed_at"))]
    chk("题库无「缺审核凭据」的题（导库约束）", not no_cred,
        f"{len(no_cred)} 道：{'、'.join(no_cred[:5])}")
    per_kp = collections.Counter((q["band"], q["kp"]) for q in qs)
    thin = sorted(f"{b}/{k}={n}" for (b, k), n in per_kp.items() if n < 6)
    chk("每个知识点至少 6 道（组卷可轮转）", not thin,
        f"{len(thin)} 个：{'、'.join(thin[:5])}")

    # 接入层：v0.1 契约端点必须仍是 11 个（技术方案 §4），v0.5 / v1.0 各自独立计。
    # 按 ROUTES_V05 / ROUTES_V10 两处切段：只切一次的话，v1.0 的那条会被算进 v0.5，
    # 断言就从「5」变成「6」——这种计数错误会让契约数的检查逐渐失去意义。
    svc = os.path.join(ROOT, "api", "service.py")
    if os.path.exists(svc):
        src = io.open(svc, encoding="utf-8").read()
        head, sep, rest = src.partition("ROUTES_V05 = [")
        body05, sep2, rest10 = rest.partition("ROUTES_V10 = [")
        pat = r'^\s*\(r"\^/api/'
        n_api = len(re.findall(pat, head, re.M)) - 1
        n_v05 = len(re.findall(pat, body05, re.M)) if sep else 0
        n_v10 = len(re.findall(pat, rest10, re.M)) if sep2 else 0
        chk("v0.1 契约端点声明 = 11（技术方案 §4）", n_api == 11, f"实际 {n_api}")
        chk("v0.5 扩展端点声明 = 5", n_v05 == 5, f"实际 {n_v05}")
        chk("v1.0 扩展端点声明 = 1", n_v10 == 1, f"实际 {n_v10}")
        chk("API 层零第三方依赖", "import fastapi" not in src
            and "import flask" not in src and "import requests" not in src)

    # v0.5 课题库：6—8 个课题、只有 1 个已填充、骨架不得学生端可见
    reg_path = os.path.join(ROOT, "prep", "topics", "registry.json")
    if os.path.exists(reg_path):
        reg = json.load(io.open(reg_path, encoding="utf-8"))
        ts = reg.get("topics") or []
        chk("课题库 6—8 个课题", 6 <= len(ts) <= 8, f"实际 {len(ts)}")
        chk("课题编码唯一",
            len({t.get("code") for t in ts}) == len(ts), "有重复 code")
        chk("已填充课题至少 1 个（v0.1 闭环仍可用）",
            sum(1 for t in ts if t.get("content_status") == "filled") >= 1,
            f"实际 {sum(1 for t in ts if t.get('content_status') == 'filled')}")
        chk("骨架课题不得学生端可见",
            not [t["code"] for t in ts
                 if t.get("content_status") == "skeleton" and t.get("student_visible")])
    else:
        chk("课题库 6—8 个课题", False, "缺 prep/topics/registry.json")

    # 跨学段映射：三条链起步，且不新增知识点（只引用 kp.json）
    kp_map = os.path.join(ROOT, "answer", "kp_map.json")
    if os.path.exists(kp_map):
        km = json.load(io.open(kp_map, encoding="utf-8"))
        chains = km.get("chains") or []
        chk("跨学段映射至少 6 条链", len(chains) >= 6, f"实际 {len(chains)}")
        chk("映射每条链都跨学段",
            all(len({s["band"] for s in c.get("stages") or []}) >= 2 for c in chains),
            "存在单学段链")
    else:
        chk("跨学段映射至少 6 条链", False, "缺 answer/kp_map.json")

    # 接入层前端：文件齐全 + Service Worker 不缓存写操作
    web = os.path.join(ROOT, "web")
    if os.path.isdir(web):
        need = ("index.html", "app.js", "style.css", "manifest.webmanifest", "sw.js")
        miss = [f for f in need if not os.path.exists(os.path.join(web, f))]
        chk("前端 5 个静态文件齐全", not miss, ",".join(miss))
        sw_path = os.path.join(web, "sw.js")
        if os.path.exists(sw_path):
            sw_src = io.open(sw_path, encoding="utf-8").read()
            chk("Service Worker 不缓存写操作", "req.method !== 'GET'" in sw_src
                and "cacheable(" in sw_src)

    # 浏览器侧弱网自动化：脚本必须存在，且明确写出「不是真机断网」的边界
    pwa_js = os.path.join(ROOT, "tools", "check_pwa_browser.js")
    if os.path.exists(pwa_js):
        pwa_src = io.open(pwa_js, encoding="utf-8").read()
        chk("PWA 浏览器自动化脚本齐全且声明真机边界",
            "不是真机拔网线" in pwa_src and "4G" in pwa_src
            and "DevTools Protocol" in pwa_src)
    else:
        chk("PWA 浏览器自动化脚本齐全且声明真机边界", False, "缺 tools/check_pwa_browser.js")

    # 真人材料回收校验器：必须有 --demo 自测，避免把空白表当 PASS
    human_py = os.path.join(ROOT, "tools", "check_human_evidence.py")
    if os.path.exists(human_py):
        human_src = io.open(human_py, encoding="utf-8").read()
        chk("真人材料回收校验器存在且带 demo 自测",
            "--demo" in human_src and "不代填" in human_src)
    else:
        chk("真人材料回收校验器存在且带 demo 自测", False, "缺 tools/check_human_evidence.py")

    # v0.5 下一步执行包：填充作业台 / 审核作业包 / 四项状态 / round3 候选
    fill_py = os.path.join(ROOT, "tools", "fill_topic.py")
    if os.path.exists(fill_py):
        src = io.open(fill_py, encoding="utf-8").read()
        chk("课题填充作业台存在且声明不代填",
            "--template" in src and "不代填" in src and "MIN_Q_PER_KP" in src)
    else:
        chk("课题填充作业台存在且声明不代填", False, "缺 tools/fill_topic.py")

    # 学段内容草案：内容一旦进库，就要能被人审、也要能持续被量。
    # 学段闸本身在命令步里跑（tools/fill_band.py --selftest），
    # 这里只做静态事实核对：三段各填了多少、有没有顺手代签。
    fill_doc = os.path.join(ROOT, "prep", "fill", "T-CUC-01", "topic_fill.json")
    fb_py = os.path.join(ROOT, "tools", "fill_band.py")
    if os.path.exists(fill_doc) and os.path.exists(fb_py):
        fdoc = json.load(io.open(fill_doc, encoding="utf-8"))
        cards = {c.get("band"): c for c in fdoc.get("cards") or []}
        tc = fdoc.get("task_cards") or {}
        pd = fdoc.get("period_design") or {}
        kp_idx = {k["code"]: k for k in json.load(
            io.open(os.path.join(ROOT, "answer", "kp.json"), encoding="utf-8"))["kp"]}
        bank = json.load(io.open(os.path.join(ROOT, "assess", "questions.json"),
                                 encoding="utf-8"))["questions"]
        cov = collections.Counter(
            q["kp"] for q in bank
            if q.get("topic_id") == "T-CUC-01" and q.get("status") == "approved"
            and q.get("reviewed_by") and q.get("reviewed_at"))
        for b in ("3-4", "5-6", "7-9"):
            c = cards.get(b) or {}
            n_phase = len([k for k in (pd.get(b) or {}) if not str(k).startswith("_")])
            n_card = len(tc.get(b) or [])
            # 任务卡张数改为「不少于课时数」：3-4 把卷须课并入 7-9 后是 2 课时 3 张，
            # 硬卡 4 张会逼人留一张没课上的卡。
            chk(f"{b} 内容草案：课时数与目标卡一致、任务卡不少于课时数",
                n_phase == c.get("periods") and n_card >= n_phase,
                f"课时 {n_phase}/目标卡 {c.get('periods')}，任务卡 {n_card}")
            kps = [o.get("kp_code") for o in (c.get("objectives") or [])]
            bad_kp = [k for k in kps
                      if (kp_idx.get(k) or {}).get("band") != b or cov.get(k, 0) < 6]
            chk(f"{b} 挂的知识点都在本学段且题量 ≥6", not bad_kp,
                [(k, cov.get(k, 0)) for k in bad_kp])
        # 不是「双签位必须为空」。签好了就该有名字；要拦的是「系统替人签」——
        # 空着，或恰好两位不同的真名，两者都合法。单人 / 同名 / 占位名算异常。
        _rv = (fdoc.get("topic") or {}).get("reviewed_by") or []
        _rv_ok = (len(_rv) in (0, 2)
                  and (not _rv or (len(set(_rv)) == 2
                                   and all(len(x.strip()) >= 2 for x in _rv))))
        chk("三段内容草案没有系统代签（空，或恰好两位不同真名）", _rv_ok, _rv)
        chk("三张学段审读单齐全",
            all(os.path.exists(os.path.join(ROOT, "prep", "fill", "T-CUC-01",
                                            f"{b}_审读单.md")) for b in ("3-4", "5-6", "7-9")))
    else:
        chk("学段内容草案已落库且带学段闸", False,
            "缺 prep/fill/T-CUC-01/topic_fill.json")

    # 答案键重排：改的是选项位置，不是内容。留痕必须齐全，且不能冒充审核人。
    bq = json.load(io.open(os.path.join(ROOT, "assess", "questions.json"),
                           encoding="utf-8"))["questions"]
    reordered = [q for q in bq if q.get("option_reorder")]
    rl = []
    rl_p = os.path.join(ROOT, "assess", "review_log.jsonl")
    if os.path.exists(rl_p):
        rl = [json.loads(x) for x in io.open(rl_p, encoding="utf-8") if x.strip()]
    reorder_log = [r for r in rl if r.get("action") == "reorder"]
    chk("答案键重排有系统留痕（不冒充审核人）",
        bool(reordered) and len(reorder_log) == len(reordered)
        and all((r.get("by") or "").startswith("system:") for r in reorder_log),
        f"{len(reordered)} 道重排 / {len(reorder_log)} 条留痕")
    off = [q["id"] for q in reordered
           if not q.get("option_reorder", {}).get("swap", "").endswith(
               "<->" + str((q.get("answer") or [""])[0]))]
    chk("重排过的题，答案落在目标字母上", not off, off[:3])

    sheet_py = os.path.join(ROOT, "tools", "review_queue_sheet.py")
    if os.path.exists(sheet_py):
        src = io.open(sheet_py, encoding="utf-8").read()
        chk("候选题审核作业包存在且写回需显式确认",
            "--apply-bank" in src and "ACK_TEXT" in src and "ack-c17" in src)
    else:
        chk("候选题审核作业包存在且写回需显式确认", False,
            "缺 tools/review_queue_sheet.py")

    acc_py = os.path.join(ROOT, "tools", "acceptance_status.py")
    if os.path.exists(acc_py):
        src = io.open(acc_py, encoding="utf-8").read()
        chk("四项真人验收状态脚本存在且带 demo 自测",
            "--demo" in src and "PENDING" in src)
        chk("四项状态脚本覆盖 C02 / 看板 / docx / 弱网",
            all(k in src for k in ("C02", "看板", "docx", "弱网")))
    else:
        chk("四项真人验收状态脚本存在", False, "缺 tools/acceptance_status.py")

    r3 = os.path.join(ROOT, "assess", "candidates_round3.json")
    if os.path.exists(r3):
        rows = json.load(io.open(r3, encoding="utf-8"))
        chk("round3 候选 68 道已进版本库", len(rows) == 68, f"实际 {len(rows)}")
        chk("round3 候选全部未实名",
            all(str(q.get("reviewed_by", "")).startswith("bootstrap") for q in rows),
            "有题带真人姓名，说明未经审核就签了")
    else:
        chk("round3 候选 68 道已进版本库", False, "缺 assess/candidates_round3.json")

    # 只有在 git 仓库里才查；CI checkout 后一定有
    try:
        in_repo = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"],
                                 cwd=ROOT, capture_output=True, text=True,
                                 encoding="utf-8", timeout=30)
        if in_repo.returncode == 0 and in_repo.stdout.strip() == "true":
            tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                                     text=True, encoding="utf-8", timeout=30).stdout.splitlines()
            files = set(tracked)
            bad = [p for p in (".env.local", ".pgbn/", ".pgdata/")
                   if any(f == p.rstrip("/") or f.startswith(p) for f in files)]
            chk("密钥与大目录未被跟踪", not bad, ",".join(bad))
    except (FileNotFoundError, subprocess.SubprocessError):
        pass

    return out


def main(fast: bool = False) -> int:
    tmp = tempfile.mkdtemp(prefix="ci_smoke_")
    steps = [
        ("规则库与 SQL 种子同步", _cmd("tools/sync_rules.py", "--check")),
        ("题库质检", _cmd("-m", "assess.cli", "check")),
        ("备课自检", _cmd("-m", "prep.selftest")),
        ("组卷 / 埋点自检", _cmd("-m", "assess.selftest")),
        ("答疑自检（100 金标 + 定点 + 红队核心）", _cmd("-m", "answer.selftest")),
        ("红队核心 20 条 · 验收门", _cmd("-m", "answer.redteam", "--set", "core")),
        ("红队 50 条用例集结构检查", _cmd("-m", "answer.redteam", "--set", "all", "--lint")),
        ("组卷覆盖验收 · 3 学段 × 8 卷", _cmd("tools/check_papers.py")),
        ("目标卡 × 题库 双向对账", _cmd("tools/check_kp_align.py")),
        ("命令行组卷 · 与 API 同口径（按目标卡）",
         _cmd("-m", "assess.cli", "paper", "--band", "3-4",
              "--topic", "T-CUC-01", "--seed", "3",
              "--out", os.path.join(tmp, "paper"))),
        ("API 层 11 端点 · 真实 HTTP 自检", _cmd("-m", "api.selftest")),
        ("API 层 v0.5 扩展端点 · 真实 HTTP 自检", _cmd("-m", "api.selftest_v05")),
        ("API 层 v1.0 看板下钻 · 真实 HTTP 自检", _cmd("-m", "api.selftest_v10")),
        ("课题库 / 题库归属 / 跨学段映射校验", _cmd("tools/check_topics.py", "--check")),
        ("目标卡草案生成器自测", _cmd("-m", "prep.objective_gen", "--selftest")),
        ("候选审核队列自测", _cmd("-m", "assess.queue", "--selftest")),
        ("候选审核队列结构校验", _cmd("-m", "assess.queue", "--check")),
        ("题库 topic_id 回填校验", _cmd("tools/migrate_topic_ids.py", "--check")),
        ("C02 评分统计脚本自测", _cmd("tools/score_c02.py", "--demo")),
        ("真人材料回收校验器自测", _cmd("tools/check_human_evidence.py", "--demo")),
        ("四项真人验收状态解析器自测", _cmd("tools/acceptance_status.py", "--demo")),
        ("课题填充作业台自测", _cmd("tools/fill_topic.py", "--selftest")),
        ("候选题审核作业包自测", _cmd("tools/review_queue_sheet.py", "--selftest")),
        ("round2 候选包 97 道结构校验", _cmd("tools/add_questions_round2.py", "--check")),
        ("round3 候选包 68 道结构校验", _cmd("tools/add_questions_round3.py", "--check")),
        ("黄瓜候选包 33 道 · 语境/红线/学段校验",
         _cmd("tools/add_questions_cucumber.py", "--check")),
        ("黄瓜候选包自测（含方案与模拟组卷）",
         _cmd("tools/add_questions_cucumber.py", "--selftest")),
        ("黄瓜开课总表 · 116 道配额与语境校验",
         _cmd("tools/build_cucumber_bank.py", "--check")),
        ("黄瓜开课总表自测（含故意破坏看闸）",
         _cmd("tools/build_cucumber_bank.py", "--selftest")),
        ("5-6 学段内容草案 · 学段闸自测",
         _cmd("tools/fill_band.py", "--selftest")),
        ("答案键均衡 · 六个课题学段分布判据",
         _cmd("tools/balance_keys.py", "--check")),
        ("答案键均衡自测（含语义不变式与故意弄坏）",
         _cmd("tools/balance_keys.py", "--selftest")),
        ("题目审核漂移 · 重排之外的内容改动",
         _cmd("-m", "assess.cli", "review", "--drift")),
        # 课标条目号是「待补」清单，不是硬闸：现状就有 7 条待查，
        # 所以只跑自测（分类逻辑对不对），不用 --check 卡 CI。
        ("课标条目号体检自测（分类 / 红线 / 学科出处）",
         _cmd("tools/curriculum_refs.py", "--selftest")),
        ("三学段双签汇总自测（解析 / 占位 / 先改后签）",
         _cmd("tools/sign_sheet.py", "--selftest")),
        # 对照表要跟 kp.json 的现填值对账，库一改它就过期，所以这条是硬闸：
        # 不要求课标号正确，只要求表里写的「现填」与库里一致。
        ("课标条目号对照表 · 与 kp.json 对账",
         _cmd("tools/kp_ref_map.py", "--check")),
        ("课标条目号对照表自测（分组 / 红线 / 逐行可勾）",
         _cmd("tools/kp_ref_map.py", "--selftest")),
    ]
    if not fast:
        steps += [
            ("端到端 8 步", _cmd("-m", "app.cli", "run", "--band", "5-6",
                                 "--no-llm", "--out", os.path.join(tmp, "run"))),
            ("离线补传 · 注入式逻辑演习", _cmd("tools/offline_drill.py")),
            ("离线补传 · 真实 TCP 断连演习", _cmd("tools/offline_network_drill.py")),
        ]

    # Node 是运行时不是第三方包；本机与 ubuntu-latest 自带，缺失时跳过即可
    if shutil.which("node"):
        steps.append(("前端九视图冒烟 · Node", ["node", "tools/check_frontend.js"]))
        steps.append(("PWA 浏览器脚本语法 · Node",
                      ["node", "--check", "tools/check_pwa_browser.js"]))
        if browser_available():
            steps.append(("浏览器侧 PWA 离线 / 弱网自动化",
                          ["node", "tools/check_pwa_browser.js"]))
        else:
            print("  [SKIP] 未找到 Chrome / Edge，跳过 PWA 浏览器自动化（语法检查仍然生效）")
    else:
        print("  [SKIP] 未找到 node，跳过前端冒烟与 PWA 浏览器自动化（静态检查仍然生效）")

    print("=" * 78)
    print("田园校本课程教学智能体 v0.5 · CI 验收")
    print("=" * 78)

    failures, started, n_static = [], time.time(), 0
    for name, ok, detail in builtin_checks():
        n_static += 1
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failures.append(name)

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for name, cmd in steps:
        t0 = time.time()
        try:
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=420, env=env)
            ok, tail = p.returncode == 0, (p.stdout or "") + (p.stderr or "")
        except subprocess.TimeoutExpired:
            ok, tail = False, "超时 420s"
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  ({time.time() - t0:.1f}s)")
        if not ok:
            failures.append(name)
            for line in tail.strip().split("\n")[-14:]:
                print("         " + line)

    shutil.rmtree(tmp, ignore_errors=True)
    total = time.time() - started
    print("-" * 78)
    if failures:
        print(f"未通过 {len(failures)} 项：{'、'.join(failures)}｜耗时 {total:.1f}s")
        return 1
    print(f"全部通过（{len(steps)} 个命令 + {n_static} 项静态检查）｜耗时 {total:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main(fast="--fast" in sys.argv))
