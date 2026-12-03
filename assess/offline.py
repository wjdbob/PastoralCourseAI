# -*- coding: utf-8 -*-
"""C19 弱网与离线：预取 + 本地队列 + 补传。

验收口径是「断网 10 分钟后恢复，作答零丢失」。三件事缺一不可：

  预取  断网时还能看到题目。没有它，学生连题都打不开，"作答零丢失"无从谈起。
  队列  作答先写本地盘，不依赖网络成功。写完就算数，传不上去由队列负责。
  重试  恢复后按顺序补传；失败的留在队列里，不吞、不静默跳过。

零丢失的判据不是"最后都传上去了"，而是"同一条作答，传之前和传之后只有一份"。
所以队列主键 uid 与服务端 attempt_uid 同源（sha1(issue|qid)），
服务端 submit 本来就幂等——重复补传不会多出一条 attempt。
补传成功只打 synced 标记，不删记录：删了就没法回答"这条到底传没传"。

本地盘要能扛住进程重启，所以入队直接 append + flush，不攒在内存里。
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Optional


def _uid(issue_id: str, qid: str) -> str:
    # 与服务端 Store.submit 的 attempt_uid 同源，补传才能被幂等接住
    return hashlib.sha1(f"{issue_id}|{qid}".encode("utf-8")).hexdigest()[:16]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# ----------------------------------------------------------------------
# 预取
# ----------------------------------------------------------------------
def prefetch(store, band: str, path: Optional[str] = None) -> dict:
    """把该学段已派发卷的题目快照到本地。

    只取作答必需的东西：题干、选项 key 与文本、题型、预估用时。
    答案与错项诊断不下发——离线包是要放在学生设备上的，
    把 answer 带下去等于把答案发到每台机器。
    """
    p = path or f"prefetch_{band}.json"
    papers, seen = [], set()
    for iss in store.issues():
        if iss["paper"]["band"] != band:
            continue
        items = []
        for it in iss["items"]:
            q = store.bank.get(it["qid"]) if store.bank else None
            if q is None:
                continue
            items.append({
                "seq": it["seq"], "qid": it["qid"], "kp": it["kp"],
                "type": q["type"], "est_sec": q.get("est_sec"),
                "stem": q["stem"],
                "options": [{"key": o["key"], "text": o["text"]}
                            for o in (q.get("options") or [])],
            })
            seen.add(it["qid"])
        papers.append({"issue_id": iss["issue_id"], "grp_id": iss["grp_id"],
                       "band": band, "items": items})
    pack = {"band": band, "at": _now(), "n_question": len(seen), "papers": papers}
    d = os.path.dirname(os.path.abspath(p))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pack, f, ensure_ascii=False, indent=1)
    return {"path": p, "n_question": len(seen), "n_paper": len(papers)}


def load_prefetch(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ----------------------------------------------------------------------
# 本地作答队列
# ----------------------------------------------------------------------
class Outbox:
    """本地作答队列。一条作答对应一行，补传只改状态，不删行。"""

    def __init__(self, path: str = "outbox.jsonl"):
        self.path = path
        d = os.path.dirname(os.path.abspath(path))
        if d:
            os.makedirs(d, exist_ok=True)

    # -- 读写 ----------------------------------------------------------
    def rows(self) -> list:
        if not os.path.exists(self.path):
            return []
        out = []
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out

    def _rewrite(self, rows: list) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    def _append(self, rec: dict) -> None:
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())      # 断电也不能丢：学生点完"提交"就该算数

    # -- 入队 ----------------------------------------------------------
    def enqueue(self, issue_id: str, qid: str, answer,
                duration_ms: int = 0, client_ts: Optional[str] = None) -> dict:
        """作答落本地。同一 (issue, qid) 重复点提交只留一条。"""
        uid = _uid(issue_id, qid)
        for r in self.rows():
            if r["uid"] == uid:
                return dict(r, _dedup=True)
        rec = {
            "uid": uid, "issue_id": issue_id, "qid": qid,
            "answer": answer if isinstance(answer, (list, dict)) else [answer],
            "duration_ms": int(duration_ms or 0),
            "client_ts": client_ts, "enqueued_at": _now(),
            "synced": False, "attempt_uid": None, "error": None, "tries": 0,
        }
        self._append(rec)
        return rec

    def pending(self) -> list:
        return [r for r in self.rows() if not r.get("synced")]

    def status(self) -> dict:
        rows = self.rows()
        return {"total": len(rows),
                "synced": sum(1 for r in rows if r.get("synced")),
                "pending": sum(1 for r in rows if not r.get("synced")),
                "failed": sum(1 for r in rows if r.get("error"))}

    # -- 补传 ----------------------------------------------------------
    def flush(self, store, network=None) -> dict:
        """逐条补传。失败的留在队列并记原因，下一轮接着试。

        network 是给测试用的注入点：传一个会抛异常的可调用对象，
        就能在不动真实存取层的前提下模拟"还没恢复"。
        """
        rows = self.rows()
        sent = dup = fail = 0
        for r in rows:
            if r.get("synced"):
                continue
            try:
                if network is not None:
                    network()
                rec = store.submit(r["issue_id"], r["qid"], r["answer"],
                                   duration_ms=r["duration_ms"],
                                   client_ts=r.get("client_ts"))
                r["synced"] = True
                r["attempt_uid"] = rec.get("attempt_uid")
                r["error"] = None
                r["synced_at"] = _now()
                if rec.get("_dedup"):
                    dup += 1          # 服务端早已有这条，说明上次其实传成功了
                else:
                    sent += 1
            except Exception as e:     # 网络、库、卷子被删，都算"这轮没成"
                r["tries"] = int(r.get("tries") or 0) + 1
                r["error"] = f"{type(e).__name__}: {e}"[:160]
                fail += 1
        self._rewrite(rows)
        return {"sent": sent, "dedup": dup, "failed": fail,
                "pending": sum(1 for r in rows if not r.get("synced"))}
