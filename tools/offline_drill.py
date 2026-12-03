# -*- coding: utf-8 -*-
"""C19 离线演习：模拟断网 -> 作答 -> 恢复 -> 补传，核对"零丢失"。

验收口径是「断网 10 分钟后恢复，作答零丢失」。这个脚本把它拆成可核对的四条：

  1. 断网期间作答全部落本地，服务端 0 条；
  2. 进程重启（换 Outbox 实例）队列不丢；
  3. 恢复后补传，服务端条数 == 学生实际作答条数；
  4. 再补传一次，条数不翻倍。

只读 data 下的派发记录，写入独立的临时目录，不动现有数据。

    python tools/offline_drill.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess import offline                                    # noqa: E402
from assess.bank import Bank                                  # noqa: E402
from assess.store import Store                                # noqa: E402


def main() -> int:
    bank = Bank()
    src = os.path.join(ROOT, "data", "demo")
    if not os.path.isdir(src):
        print("没有 data/demo，先跑 python -m assess.cli demo")
        return 2

    tmp = tempfile.mkdtemp(prefix="drill_")
    try:
        data = os.path.join(tmp, "data")
        shutil.copytree(src, data)
        st = Store(data, bank)
        issues = st.issues("C506-01")
        if not issues:
            print("data/demo 里没有 C506-01 的派发记录")
            return 2
        iss = issues[0]
        qids = [i["qid"] for i in iss["items"]]

        # 这份卷在 demo 里已经答过了。演习要的是"新卷断网作答"，
        # 先清掉它的旧作答，否则补传会被服务端幂等接住，看到的全是 dedup。
        p_att = os.path.join(data, "attempt.jsonl")
        if os.path.exists(p_att):
            kept = []
            with open(p_att, encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    if json.loads(line).get("issue_id") != iss["issue_id"]:
                        kept.append(line)
            with open(p_att, "w", encoding="utf-8") as f:
                f.writelines(kept)

        print(f"演习：{iss['issue_id']} 共 {len(qids)} 题，小组 {iss['grp_id']}")

        # 1) 预取：断网前把题下到本地
        pack = offline.prefetch(st, iss["paper"]["band"],
                                os.path.join(tmp, "prefetch.json"))
        print(f"预取 {pack['n_question']} 道题")

        # 2) 断网：作答只落本地
        ob = offline.Outbox(os.path.join(tmp, "outbox.jsonl"))

        def down():
            raise ConnectionError("断网中")

        for i, qid in enumerate(qids):
            q = bank.get(qid)
            ans = list(q["answer"]) if q["type"] != "short" else {"text": "（离线作答）"}
            ob.enqueue(iss["issue_id"], qid, ans, duration_ms=30000 + i * 1000,
                       client_ts=f"2026-12-03T14:{30 + i // 60:02d}:{i % 60:02d}+0800")
        before = len(st.attempts("C506-01"))
        r1 = ob.flush(st, network=down)
        mid = len(st.attempts("C506-01"))
        print(f"断网：入队 {len(qids)}，补传失败 {r1['failed']}，"
              f"服务端新增 {mid - before} 条（应为 0）")

        # 3) 重启：换实例读同一文件
        ob2 = offline.Outbox(os.path.join(tmp, "outbox.jsonl"))
        s = ob2.status()
        print(f"重启：队列共 {s['total']}，待传 {s['pending']}（应等于 {len(qids)}）")

        # 4) 恢复：补传
        r2 = ob2.flush(st)
        after = len(st.attempts("C506-01"))
        print(f"恢复：新增 {r2['sent']}，服务端累计 {after - before} 条"
              f"（应为 {len(qids)}），待传 {r2['pending']}")

        # 5) 再补一次：不能翻倍
        ob2.flush(st)
        again = len(st.attempts("C506-01"))
        print(f"重复补传：服务端仍 {again - before} 条（不应增加）")

        # 6) 每题恰好一条
        rows = [a for a in st.attempts("C506-01") if a["issue_id"] == iss["issue_id"]]
        uniq = {a["question_id"] for a in rows}
        ok = (mid - before == 0 and s["pending"] == len(qids)
              and after - before == len(qids) and again == after
              and len(rows) == len(uniq) == len(qids))
        print(f"\n核对：作答题数 {len(qids)}｜服务端 {len(rows)}｜去重后 {len(uniq)}"
              f"｜结论 {'零丢失 ✓' if ok else '有丢失 ✗'}")
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
