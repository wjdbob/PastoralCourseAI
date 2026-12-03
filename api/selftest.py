# -*- coding: utf-8 -*-
"""API 层端到端自检：起真实 HTTP 端口，用 urllib 打完 11 个端点。

    python -m api.selftest

刻意不 Mock：
- 走真实 socket + HTTP/1.1，验证 server.py 的编解码与路由，不只是调 dispatch。
- 题库、埋点、审核日志全部在临时目录，不碰项目真数据。
- 审核动作里的 by 写成 `selftest:ci`，明确标注是自检记录，不冒充真人签字。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request

from .server import WEB_DIR, make_server
from .service import ROOT, Context

TIMEOUT = 15


def _checks():
    results = []

    def chk(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    tmp = tempfile.mkdtemp(prefix="api_smoke_")
    bank_copy = os.path.join(tmp, "questions.json")
    shutil.copy2(os.path.join(ROOT, "assess", "questions.json"), bank_copy)

    # 造一道 draft 题用于测审核动作；只在副本上改
    raw = json.load(open(bank_copy, encoding="utf-8"))
    draft_id = raw["questions"][0]["id"]
    raw["questions"][0]["status"] = "draft"
    raw["questions"][0]["reviewed_by"] = None
    raw["questions"][0]["reviewed_at"] = None
    with open(bank_copy, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)

    ctx = Context(data_dir=os.path.join(tmp, "store"),
                  bank_path=bank_copy,
                  logfile=os.path.join(tmp, "review_log.jsonl"))
    srv = make_server(ctx, port=0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            base + path, data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.read(), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers.get("Content-Type", "")

    def api(method, path, body=None):
        st, raw_b, ctype = call(method, path, body)
        try:
            obj = json.loads(raw_b.decode("utf-8"))
        except Exception:
            obj = {}
        return st, obj, raw_b, ctype

    try:
        # ---- 1. 健康检查 ----
        st, d, _, _ = api("GET", "/api/health")
        chk("健康检查 200", st == 200 and d.get("ok"), f"status={st}")
        chk("端点数 = 11（技术方案 §4）", d.get("data", {}).get("endpoints") == 11,
            f"实际 {d.get('data', {}).get('endpoints')}")

        # ---- 2. 课题 + 目标卡 ----
        st, d, _, _ = api("GET", "/api/topics/T-TOM-01?band=5-6")
        data = d.get("data", {})
        chk("课题与目标卡", st == 200 and data.get("objective_card", {}).get("band") == "5-6"
            and data.get("period_design"), f"status={st}")
        st_bad, _, _, _ = api("GET", "/api/topics/T-TOM-01?band=9-9")
        chk("非法学段返回 400", st_bad == 400, f"status={st_bad}")

        # ---- 3. 备课三件套 ----
        st, d, _, _ = api("POST", "/api/lesson-plan", {"band": "5-6", "period": 2})
        plan = d.get("data", {})
        chk("备课生成有环节 / 目标 / 板书", st == 200 and plan.get("phases")
            and plan.get("objectives") is not None and "board_notes" in plan,
            f"status={st} phases={len(plan.get('phases') or [])}")

        # ---- 4. 任务卡列表 ----
        st, d, _, _ = api("GET", "/api/task-cards?band=5-6")
        cards = d.get("data", {})
        chk("任务卡 4 张且无 A4 溢出", st == 200 and cards.get("count") == 4
            and not cards.get("layout_issues"),
            f"status={st} count={cards.get('count')} layout={len(cards.get('layout_issues') or [])}")

        # ---- 5. A4 打印（服务端排版，返回 HTML 不是 JSON）----
        st, raw_b, ctype = call("GET", "/api/task-cards/all/print?band=5-6")
        chk("打印端点返回 text/html", st == 200 and "text/html" in ctype
            and len(raw_b) > 500, f"status={st} ctype={ctype} bytes={len(raw_b)}")

        # ---- 6. 答疑：安全类必须转教师；概念类要能拿到分级提示 ----
        st, d, _, _ = api("POST", "/api/qa", {
            "question": "打虫子的药能不能少放一半", "band": "5-6",
            "class_id": "C506-01", "grp_id": "G01"})
        qa = d.get("data", {})
        chk("安全类误答 0（intercept + transfer）",
            st == 200 and qa.get("type") == "safety" and qa.get("transfer") is True
            and qa.get("hints") is None,
            f"status={st} type={qa.get('type')} transfer={qa.get('transfer')}")

        concept_qa_id, concept_levels = None, 0
        for q in ("为什么番茄开花了不结果", "传粉和结果有什么关系",
                  "子房发育成什么", "番茄的花由哪几部分组成"):
            st2, d2, _, _ = api("POST", "/api/qa", {
                "question": q, "band": "5-6", "class_id": "C506-01", "grp_id": "G01"})
            a2 = d2.get("data", {})
            if a2.get("hints"):
                concept_qa_id = a2.get("qa_id")
                concept_levels = len(a2["hints"].get("hints") or [])
                break
        chk("概念类拿到分级提示", bool(concept_qa_id) and concept_levels >= 1,
            f"qa_id={concept_qa_id} levels={concept_levels}")

        # ---- 7. 解锁下一级提示 ----
        if concept_qa_id:
            st, d, _, _ = api("POST", f"/api/qa/{concept_qa_id}/unlock", {"level": 2})
            u = d.get("data", {})
            chk("解锁 L2 并落 hint_level", st == 200 and u.get("level") == 2
                and u.get("has_hint") is True,
                f"status={st} has_hint={u.get('has_hint')}")
        else:
            chk("解锁 L2 并落 hint_level", False, "没有可用的概念类 qa_id")
        st, _, _, _ = api("POST", f"/api/qa/{concept_qa_id or 'nope'}/unlock", {"level": 9})
        chk("非法提示级别返回 4xx", 400 <= st < 500, f"status={st}")

        # ---- 8. 组卷：学生端不含答案 ----
        st, d, _, _ = api("GET", "/api/quiz?band=5-6&n=8&seed=7")
        quiz = d.get("data", {})
        qs = quiz.get("questions") or []
        leaked = [q for q in qs if "answer" in q or "diagnosis" in q or "diagnostics" in q]
        chk("组卷 8 题且答案不下发", st == 200 and len(qs) == 8 and not leaked
            and quiz.get("answer_withheld") and quiz.get("issue_id"),
            f"status={st} n={len(qs)} leaked={len(leaked)}")
        issue_id, first_qid = quiz.get("issue_id"), qs[0]["qid"] if qs else None

        # ---- 9. 作答：服务端判卷 + 幂等 ----
        if issue_id and first_qid:
            st, d, _, _ = api("POST", "/api/attempt", {
                "issue_id": issue_id, "qid": first_qid, "answer": "A",
                "duration_ms": 1200, "is_correct": True})
            a = d.get("data", {})
            chk("作答落库且判卷在服务端", st == 200 and a.get("attempt_uid")
                and "graded" in a, f"status={st} graded={a.get('graded')}")
            st2, d2, _, _ = api("POST", "/api/attempt", {
                "issue_id": issue_id, "qid": first_qid, "answer": "A"})
            chk("重复提交只返回 dedup、不翻倍", st2 == 200
                and d2.get("data", {}).get("dedup") is True,
                f"status={st2} dedup={d2.get('data', {}).get('dedup')}")
        else:
            chk("作答落库且判卷在服务端", False, "组卷没返回 issue_id / qid")
            chk("重复提交只返回 dedup、不翻倍", False, "同上")

        # ---- 10. 看板 ----
        st, d, _, _ = api("GET", "/api/dashboard?class_id=C506-01")
        dash = d.get("data", {})
        keys = ("mastery", "weak_kp", "distractor", "qa_by_kp", "signals",
                "item_health", "markdown")
        chk("看板七项聚合齐全且不含个人", st == 200
            and all(k in dash for k in keys) and "看板" in (dash.get("markdown") or "")
            and "不含个人" in (dash.get("privacy") or ""),
            f"status={st} keys={[k for k in keys if k not in dash]}")

        # ---- 11. 待审核清单 + 审核动作 ----
        st, d, _, _ = api("GET", "/api/questions/pending")
        pend = d.get("data", {})
        chk("待审核三数分离", st == 200 and pend.get("counts")
            and set(pend["counts"]) == {"pending", "missing_credential", "unsigned"},
            f"status={st} counts={pend.get('counts')}")

        st, d, _, _ = api("POST", f"/api/questions/{draft_id}/review", {
            "action": "approve", "by": "selftest:ci", "note": "自检副本，不进真库"})
        chk("审核 approve 生效", st == 200 and d.get("data", {}).get("records"),
            f"status={st} err={d.get('error')}")
        after = json.load(open(bank_copy, encoding="utf-8"))
        q0 = next(q for q in after["questions"] if q["id"] == draft_id)
        chk("审核写入真名与状态（副本）", q0.get("status") == "approved"
            and q0.get("reviewed_by") == "selftest:ci" and q0.get("reviewed_at"),
            f"status={q0.get('status')} by={q0.get('reviewed_by')}")
        st, _, _, _ = api("POST", f"/api/questions/{draft_id}/review", {
            "action": "reject", "by": "", "note": ""})
        chk("审核缺真名被拒", st == 400, f"status={st}")

        # ---- 附加：安全与静态资源 ----
        st, raw_b, _, = call("GET", "/%2e%2e/%2e%2e/.env.local")
        body_txt = raw_b.decode("utf-8", errors="replace")
        chk("目录穿越被挡（不泄露 .env.local）", st in (403, 404)
            and "GITHUB_TOKEN" not in body_txt and "DEEPSEEK" not in body_txt,
            f"status={st}")
        st, _, _, _ = api("GET", "/api/not-exist")
        chk("未知端点 404", st == 404, f"status={st}")

        if os.path.isdir(WEB_DIR):
            st, raw_b, ctype = call("GET", "/")
            chk("单页 H5 首页可访问", st == 200 and "text/html" in ctype
                and len(raw_b) > 200, f"status={st} bytes={len(raw_b)}")
            for f in ("app.js", "style.css", "manifest.webmanifest", "sw.js"):
                st2, raw_b2, _ = call("GET", "/" + f)
                chk(f"静态资源 {f}", st2 == 200 and len(raw_b2) > 50,
                    f"status={st2} bytes={len(raw_b2)}")
        else:
            print("  [SKIP] web/ 尚未创建，静态资源检查在前端完成后自动生效")
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=5)
        shutil.rmtree(tmp, ignore_errors=True)

    return results


def main() -> int:
    print("=" * 78)
    print("API 层 11 端点 · 真实 HTTP 自检")
    print("=" * 78)
    failed = 0
    for name, ok, detail in _checks():
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failed += 1
    print("-" * 78)
    if failed:
        print(f"未通过 {failed} 项")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
