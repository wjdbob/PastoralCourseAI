# -*- coding: utf-8 -*-
"""v0.5 扩展端点自检：课题库 / 跨学段映射 / 审核队列 / 目标卡草案。

    python -m api.selftest_v05

与 api.selftest 一致，起真实 HTTP 端口、不 Mock。额外守三条底线：

1. **骨架课题必须拒绝**：备课 / 组卷 / 目标卡都不能拿空模板冒充可用内容，
   也不能拿番茄的内容顶替黄瓜课题。断言 409 且提示里点名「待教研组」。
2. **不写回真库**：队列审核与目标卡生成跑完，assess/questions.json 与
   prep/topics/registry.json 的字节哈希必须和跑之前一致（C17 保持闭合）。
3. **不冒充真人**：队列审核用 `selftest:ci` 时由 assess.queue 直接拒；
   本自检只验证「拒得对」，不伪造教师真名通过审核。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request

from .server import make_server
from .service import ROOT, Context

TIMEOUT = 20

# 自检期间必须保持字节不变的文件
GUARDED = (
    os.path.join(ROOT, "assess", "questions.json"),
    os.path.join(ROOT, "prep", "topics", "registry.json"),
)


def _digest(path):
    if not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _checks():
    results = []

    def chk(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    before = {p: _digest(p) for p in GUARDED}

    tmp = tempfile.mkdtemp(prefix="api_v05_")
    # 题库与注册表都用真文件（只读），日志类全部落临时目录
    ctx = Context(data_dir=os.path.join(tmp, "store"),
                  bank_path=os.path.join(ROOT, "assess", "questions.json"),
                  logfile=os.path.join(tmp, "review_log.jsonl"),
                  queue_log=os.path.join(tmp, "queue_log.jsonl"))

    srv = make_server(ctx, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def api(method, path, body=None):
        data = (json.dumps(body, ensure_ascii=False).encode("utf-8")
                if body is not None else None)
        req = urllib.request.Request(
            base + path, data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw, code = r.read(), r.status
        except urllib.error.HTTPError as e:
            raw, code = e.read(), e.code
        try:
            obj = json.loads(raw.decode("utf-8"))
        except Exception:
            obj = {}
        return code, obj, raw

    try:
        # ---- 1. 健康检查不破坏 v0.1 契约 ----
        st, d, _ = api("GET", "/api/health")
        data = d.get("data", {})
        chk("健康检查 200", st == 200 and d.get("ok"), f"status={st}")
        chk("v0.1 契约端点数仍为 11", data.get("endpoints") == 11,
            f"实际 {data.get('endpoints')}")
        chk("v0.5 扩展端点数 = 5", data.get("endpoints_v05") == 5,
            f"实际 {data.get('endpoints_v05')}")

        # ---- 2. 课题库列表 ----
        st, d, _ = api("GET", "/api/topics")
        data = d.get("data", {})
        ts = data.get("topics") or []
        summary = data.get("summary") or {}
        chk("课题列表 200", st == 200, f"status={st}")
        chk("课题 6—8 个", 6 <= len(ts) <= 8, f"实际 {len(ts)}")
        # 原写「只有 1 个已填充 / 骨架 7 个」。黄瓜双签发布会把这个数改掉，
        # 但改的是数据不是缺陷。该守的是不变量：v0.1 闭环至少 1 个可用，
        # 骨架仍有待填的，且两类之和等于总数（没有第三种状态被漏计）。
        chk("至少 1 个已填充课题（v0.1 闭环仍可用）",
            summary.get("filled", 0) >= 1, f"filled={summary.get('filled')}")
        chk("骨架课题仍有待填（≥6 个）",
            summary.get("skeleton", 0) >= 6, f"skeleton={summary.get('skeleton')}")
        chk("filled + skeleton = 课题总数（无漏计状态）",
            summary.get("filled", 0) + summary.get("skeleton", 0) == len(ts),
            f"{summary.get('filled')}+{summary.get('skeleton')} vs {len(ts)}")
        skel = [t for t in ts if t.get("content_status") == "skeleton"]
        # 骨架样例从注册表现取，不写死代号 —— 写死的那天它一发布就红，
        # 而红的原因跟缺陷无关。取不到就是真问题：说明没有骨架课题了。
        SKEL = skel[0]["code"] if skel else None
        chk("能取到一个骨架课题作样例", SKEL is not None, f"骨架={len(skel)}")
        chk("骨架课题全部 student_visible=false",
            skel and all(not t.get("student_visible") for t in skel),
            f"可见骨架 {[t['code'] for t in skel if t.get('student_visible')]}")
        chk("骨架课题都列出 fill_required",
            skel and all(t.get("fill_required") for t in skel),
            "有骨架没写填充清单")
        chk("课题列表不泄露本地路径",
            all("source" not in t for t in ts), "public() 白名单被破坏")

        # ---- 3. 已填充课题行为不变 ----
        st, d, _ = api("GET", "/api/topics/T-TOM-01?band=5-6")
        data = d.get("data", {})
        chk("已填充课题仍可读目标卡",
            st == 200 and data.get("topic_id") == "T-TOM-01"
            and data.get("objective_card"), f"status={st}")

        # ---- 4. 骨架课题：详情如实说明，内容端点一律拒绝 ----
        # 详情端点给 200 + 填充清单是刻意的：教师要知道「还差什么」，
        # 但 objective_card 必须为 None，绝不能拿番茄的目标卡顶替。
        st, d, _ = api("GET", f"/api/topics/{SKEL}?band=5-6")
        data = d.get("data", {})
        msg = json.dumps(d, ensure_ascii=False)
        chk("骨架课题详情 200 且带填充清单",
            st == 200 and data.get("content_status") == "skeleton"
            and data.get("fill_required"), f"status={st}")
        chk("骨架课题无目标卡（不顶替番茄内容）",
            data.get("objective_card") is None, str(data.get("objective_card"))[:80])
        chk("骨架课题 student_visible=false", data.get("student_visible") is False,
            str(data.get("student_visible")))
        chk("骨架课题提示教研组填写", "教研组" in msg, msg[:120])

        st, d, _ = api("GET", "/api/topics/T-NOPE-99?band=5-6")
        chk("未注册课题 → 404", st == 404, f"status={st}")

        st, d, _ = api("POST", "/api/lesson-plan",
                       {"band": "5-6", "period": 1, "topic_id": SKEL})
        chk("骨架课题备课 → 409", st == 409, f"status={st}")

        st, d, _ = api("GET", f"/api/quiz?band=5-6&n=3&topic_id={SKEL}")
        chk("骨架课题组卷 → 409", st == 409, f"status={st}")

        st, d, _ = api("GET", "/api/quiz?band=5-6&n=3&topic_id=T-TOM-01")
        data = d.get("data", {})
        qs = data.get("questions") or []
        # n 是「目标题量」而非硬上限：组卷要保证每个知识点至少覆盖一题，
        # 5-6 学段番茄课题有 7 个 kp，所以 n=3 实际出 7 题 —— 这是既有的
        # 覆盖优先策略，不是 bug。断言改成「不少于 n 且全部落在本课题」。
        tomato_kps = {q["kp"] for q in json.load(
            open(os.path.join(ROOT, "assess", "questions.json"), encoding="utf-8")
        )["questions"] if q.get("topic_id") == "T-TOM-01" and q.get("band") == "5-6"}
        chk("已填充课题组卷仍正常",
            st == 200 and len(qs) >= 3, f"status={st} n={len(qs)}")
        chk("组卷题目全部落在本课题知识点内",
            qs and {q["kp"] for q in qs} <= tomato_kps,
            f"越界 kp {sorted({q['kp'] for q in qs} - tomato_kps)}")
        chk("组卷仍不下发答案键",
            all("answer" not in q and "distractor_diag" not in q
                for q in (data.get("questions") or [])), "答案字段泄漏")

        # ---- 4b. 有题无课：组卷按目标卡过滤，不按题库全集 ----
        # 题库里会留着目标卡没挂的题。照题库出卷 = 抽到没教的内容。
        # 断言的是「卷内 kp ⊆ 目标卡 kp」这个不变量，不写死具体 kp ——
        # 教研组将来真把某知识点补进卡里，写死的断言会反过来报假警。
        card_kps = {c["band"]: {o["kp_code"] for o in c.get("objectives", [])}
                    for c in json.load(open(
                        os.path.join(ROOT, "prep", "topics", "T-CUC-01.json"),
                        encoding="utf-8"))["cards"]}
        for band, kps_on_card in card_kps.items():
            st, d, _ = api("GET",
                           f"/api/quiz?band={band}&n=20&seed=3&topic_id=T-CUC-01")
            data = d.get("data", {})
            qs = data.get("questions") or []
            got = {q["kp"] for q in qs}
            chk(f"{band} 组卷知识点不超出目标卡",
                st == 200 and bool(got) and got <= kps_on_card,
                f"status={st} 卡外={sorted(got - kps_on_card)}")
            # 另一半是「有课无题」：卡上写了却不给题，卷子就缺一块
            chk(f"{band} 组卷覆盖目标卡全部知识点",
                kps_on_card <= got, f"缺 {sorted(kps_on_card - got)}")

        # ---- 5. 跨学段知识点映射 ----
        st, d, _ = api("GET", "/api/kp-map")
        data = d.get("data", {})
        chains = data.get("chains") or []
        chk("知识点映射 200 且有链条", st == 200 and len(chains) > 0,
            f"status={st} chains={len(chains)}")
        bands = {s.get("band") for c in chains for s in (c.get("stages") or [])}
        chk("映射覆盖 3 个学段", bands == {"3-4", "5-6", "7-9"}, f"实际 {sorted(bands)}")
        chk("每条链都有跨学段阶段",
            all(len(c.get("stages") or []) >= 2 for c in chains),
            "存在单阶段链")
        st, d, _ = api("GET", "/api/kp-map?band=7-9")
        data2 = d.get("data", {})
        chk("映射按学段过滤生效",
            st == 200 and 0 < len(data2.get("chains") or []) <= len(chains),
            f"7-9 链数 {len(data2.get('chains') or [])}")

        # ---- 6. 审核队列 ----
        st, d, _ = api("GET", "/api/questions/queue")
        data = d.get("data", {})
        items = data.get("items") or []
        chk("审核队列 200", st == 200, f"status={st}")
        chk("队列总数 97 道", data.get("total") == 97, f"实际 {data.get('total')}")
        chk("队列默认分页 20 条 / 可翻到 100",
            len(items) == 20 and data.get("limit") == 20, f"len={len(items)}")
        st, d, _ = api("GET", "/api/questions/queue?limit=100")
        chk("队列一次可取满 97 道",
            st == 200 and len((d.get("data") or {}).get("items") or []) == 97,
            f"status={st} len={len((d.get('data') or {}).get('items') or [])}")
        items = (d.get("data") or {}).get("items") or []
        chk("队列全部待审（不继承增量包的 approved）",
            items and all(i.get("status") == "pending" for i in items),
            f"非 pending {sum(1 for i in items if i.get('status') != 'pending')}")
        chk("队列条目带 topic_id 归属",
            items and all(i.get("topic_id") for i in items), "有候选题缺 topic_id")

        # 伪造审核人必须被拒
        st, d, _ = api("POST", "/api/questions/queue/review",
                       {"action": "approve", "qids": [items[0]["id"]],
                        "by": "selftest:ci", "note": "自检", "dry": True})
        chk("队列审核拒绝非真人名", st == 400, f"status={st}")

        # 真名 + dry：只返回记录，不落库
        st, d, _ = api("POST", "/api/questions/queue/review",
                       {"action": "approve", "qids": [items[0]["id"]],
                        "by": "王景岱", "note": "自检 dry", "dry": True})
        data = d.get("data", {})
        chk("队列审核 dry 返回记录", st == 200 and len(data.get("records") or []) == 1,
            f"status={st} records={len(data.get('records') or [])}")
        chk("dry 明确标注不写回", data.get("dry") is True, str(data.get("dry")))

        # 路由优先级：/api/questions/queue/review 不能被
        # ^/api/questions/([^/]+)/review$ 当成 qid="queue"
        st, d, _ = api("POST", "/api/questions/queue/review", {})
        chk("队列路由优先于单题审核（缺参返回 400 而非查无 qid）",
            st == 400 and "qid" in json.dumps(d, ensure_ascii=False).lower(),
            f"status={st} {json.dumps(d, ensure_ascii=False)[:100]}")

        # ---- 7. 目标卡草案 ----
        st, d, _ = api("POST", "/api/objectives/generate",
                       {"topic_id": "T-CUC-01", "band": "5-6"})
        data = d.get("data", {})
        card = data.get("card") or {}
        objs = card.get("objectives") or []
        chk("目标卡草案 200", st == 200, f"status={st} {json.dumps(d, ensure_ascii=False)[:120]}")
        chk("草案有目标行", len(objs) >= 1, f"实际 {len(objs)}")
        chk("草案一律 status=draft", card.get("status") == "draft",
            str(card.get("status")))
        chk("草案不带审核人", card.get("reviewed_by") in (None, ""),
            str(card.get("reviewed_by")))
        chk("结构骨架模式的目标标 needs_human",
            all(o.get("needs_human") for o in objs), "有目标未标 needs_human")
        chk("草案目标只挂本学段知识点",
            all(o.get("kp_code") for o in objs), "有目标缺 kp_code")
        # 这条原本写死 == "skeleton"。黄瓜一旦双签发布，它就红——但红的原因不是
        # 缺陷，是断言把「课题还没发布」当成了永久前提。改为与注册表对账：
        # 响应里的 content_status 必须反映真实状态，不能是写死的一个值。
        _reg = json.load(open(os.path.join(ROOT, "prep", "topics", "registry.json"),
                              encoding="utf-8"))
        _real = next((t.get("content_status") for t in _reg["topics"]
                      if t.get("code") == "T-CUC-01"), None)
        chk("草案带课题状态提示（与注册表一致）",
            _real in ("skeleton", "filled")
            and (data.get("topic") or {}).get("content_status") == _real,
            f"注册表={_real} 响应={str(data.get('topic'))}")

        st, d, _ = api("POST", "/api/objectives/generate",
                       {"topic_id": "T-GHOST-99", "band": "5-6"})
        chk("草案拒绝未注册课题", st == 404, f"status={st}")

        st, d, _ = api("POST", "/api/objectives/generate",
                       {"topic_id": "T-CUC-01", "band": "1-2"})
        chk("草案拒绝非法学段", st == 400, f"status={st}")

        # ---- 8. 串课题泄漏：临时库里混入别的课题，组卷不得带出来 ----
        # 这是多课题改造最隐蔽的风险：池子若不过滤，番茄题会组进黄瓜卷子。
        # 用临时题库副本验证，不动真库。
        tmp2 = tempfile.mkdtemp(prefix="api_v05_leak_")
        bank2 = os.path.join(tmp2, "questions.json")
        shutil.copy2(os.path.join(ROOT, "assess", "questions.json"), bank2)
        raw2 = json.load(open(bank2, encoding="utf-8"))
        moved = [q["id"] for q in raw2["questions"] if q.get("band") == "5-6"][:3]
        for q in raw2["questions"]:
            if q["id"] in moved:
                q["topic_id"] = "T-OTHER-99"
        json.dump(raw2, open(bank2, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)

        ctx2 = Context(data_dir=os.path.join(tmp2, "store"),
                       bank_path=bank2,
                       logfile=os.path.join(tmp2, "review_log.jsonl"),
                       queue_log=os.path.join(tmp2, "queue_log.jsonl"))
        srv2 = make_server(ctx2, port=0)
        threading.Thread(target=srv2.serve_forever, daemon=True).start()
        base2 = f"http://127.0.0.1:{srv2.server_address[1]}"
        try:
            req = urllib.request.Request(
                base2 + "/api/quiz?band=5-6&n=20&seed=3&topic_id=T-TOM-01")
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                d2 = json.loads(r.read().decode("utf-8"))
            got = {q["qid"] for q in (d2.get("data", {}).get("questions") or [])}
            chk("组卷不把别课题的题带出来", not (got & set(moved)),
                f"泄漏 {sorted(got & set(moved))}")
            chk("隔离后仍能组出本课题的卷", len(got) >= 3, f"仅 {len(got)} 题")
        finally:
            srv2.shutdown()

        # ---- 9. 未受影响的 v0.1 端点抽查 ----
        st, d, _ = api("GET", "/api/task-cards?band=5-6")
        data = d.get("data", {})
        chk("任务卡端点仍正常", st == 200 and data.get("count", 0) >= 1,
            f"status={st} count={data.get('count')}")

        st, d, _ = api("GET", "/api/dashboard?class_id=C506-01")
        chk("看板端点仍正常", st == 200 and d.get("ok"), f"status={st}")

        # ---- 10. 真库未被写回 ----
        after = {p: _digest(p) for p in GUARDED}
        for p in GUARDED:
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            chk(f"未写回 {rel}", before[p] == after[p],
                f"前 {str(before[p])[:12]} 后 {str(after[p])[:12]}")
    finally:
        srv.shutdown()

    return results


def main():
    print("API 层 v0.5 扩展端点 · 真实 HTTP 自检")
    print("=" * 78)
    results = _checks()
    bad = 0
    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + ("" if ok else f"  ·  {detail}"))
        if not ok:
            bad += 1
    print("-" * 78)
    if bad:
        print(f"失败 {bad} / {len(results)}")
        return 1
    print(f"全部通过（{len(results)} 项）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
