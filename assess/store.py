# -*- coding: utf-8 -*-
"""埋点与聚合。JSONL 追加写，无第三方依赖，口径与 db/004_paper.sql 的视图一致。

两个刻意的设计：

1) 派发即快照。issue 里存一份卷内题快照。题库后来改了题干或答案键，
   已发出去的卷不受影响——否则学生上周做的卷，这周批改时答案变了。
2) attempt_uid 由 (issue, question) 派生。同一份卷同一题重复提交只算一次，
   这是离线补传能不能用的前提：田里断网，学生点了三次提交，回来后补传三次。
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Optional

from .bank import Bank

DAY = 86400


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _uid(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:20]


class Store:
    def __init__(self, root: str = "data", bank: Optional[Bank] = None):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.bank = bank
        self.f_issue = os.path.join(root, "issue.jsonl")
        self.f_attempt = os.path.join(root, "attempt.jsonl")
        self.f_qa = os.path.join(root, "qa.jsonl")

    # ------------------------------------------------------------------
    def _append(self, path: str, obj: dict) -> dict:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        return obj

    @staticmethod
    def _read(path: str) -> list:
        if not os.path.exists(path):
            return []
        out = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out

    # ------------------------------------------------------------------
    # 派发
    # ------------------------------------------------------------------
    def issue(self, paper, class_id: str, grp_id: str, sess_id: Optional[str] = None,
              due_at: Optional[str] = None) -> dict:
        """派发一份卷给一个小组。items 快照进来，后续题库改动不影响历史。"""
        iid = _uid("issue", class_id, grp_id, paper.topic, paper.band, paper.seed,
                   len(self._read(self.f_issue)))
        rec = {
            "issue_id": iid,
            "paper": {"band": paper.band, "topic": paper.topic, "seed": paper.seed},
            "class_id": class_id, "grp_id": grp_id, "sess_id": sess_id,
            "items": [{"seq": i["seq"], "qid": i["qid"], "kp": i["kp"],
                       "tier": i["tier"], "anchor": i["anchor"],
                       "est_sec": i["est_sec"]} for i in paper.items],
            "issued_at": _now(), "due_at": due_at, "closed_at": None,
        }
        return self._append(self.f_issue, rec)

    def issues(self, class_id: Optional[str] = None,
               grp_id: Optional[str] = None) -> list:
        rows = self._read(self.f_issue)
        if class_id:
            rows = [r for r in rows if r["class_id"] == class_id]
        if grp_id:
            rows = [r for r in rows if r["grp_id"] == grp_id]
        return rows

    # ------------------------------------------------------------------
    # 作答
    # ------------------------------------------------------------------
    def submit(self, issue_id: str, qid: str, answer,
               duration_ms: int = 0, client_ts: Optional[str] = None,
               manual_correct: Optional[bool] = None,
               device_tag: Optional[str] = None) -> dict:
        """落一条 attempt。

        - 客观题：服务端判卷，不接受客户端传 is_correct（客户端会说谎）。
        - 主观题：没有 manual_correct 就记为未批改(graded=false)，
          不计入正确率。否则"没批"会被算成"答错"，直接污染掌握度。
        - 幂等：同 (issue, qid) 重复提交返回已有记录，不新增。
        """
        if self.bank is None:
            raise RuntimeError("Store 需要 bank 才能判卷")
        issue = next((r for r in self.issues() if r["issue_id"] == issue_id), None)
        if issue is None:
            raise KeyError(f"issue 不存在: {issue_id}")
        item = next((i for i in issue["items"] if i["qid"] == qid), None)
        if item is None:
            raise KeyError(f"该题不在本次派发的卷内: {qid}")

        uid = _uid(issue_id, qid)
        exist = [a for a in self._read(self.f_attempt) if a["attempt_uid"] == uid]
        if exist:
            return dict(exist[-1], _dedup=True)

        q = self.bank.get(qid)
        auto = Bank.grade(q, answer)
        graded = auto is not None or manual_correct is not None
        correct = auto if auto is not None else manual_correct

        rec = {
            "attempt_uid": uid, "issue_id": issue_id, "question_id": qid,
            "kp": item["kp"], "class_id": issue["class_id"], "grp_id": issue["grp_id"],
            "sess_id": issue.get("sess_id"),
            "answer": answer if isinstance(answer, (list, dict)) else [answer],
            "is_correct": correct, "graded": graded,
            "duration_ms": int(duration_ms or 0),
            "client_ts": client_ts, "device_tag": device_tag,
            "created_at": _now(),
        }
        return self._append(self.f_attempt, rec)

    def grade(self, issue_id: str, qid: str, correct: bool) -> dict:
        """主观题批改：把 graded 置真。JSONL 是追加写，这里写成一条批改记录，
        读取时以最后一条为准。真实实现是 UPDATE attempt SET ..."""
        rec = {"attempt_uid": _uid(issue_id, qid), "grade_patch": True,
               "is_correct": bool(correct), "graded": True, "graded_at": _now()}
        return self._append(self.f_attempt, rec)

    def attempts(self, class_id: Optional[str] = None) -> list:
        """读取 attempts，合并批改补丁，去重。"""
        raw = self._read(self.f_attempt)
        merged = {}
        order = []
        for r in raw:
            uid = r["attempt_uid"]
            if uid not in merged:
                merged[uid] = dict(r)
                order.append(uid)
            else:
                if r.get("grade_patch"):
                    merged[uid].update({"is_correct": r["is_correct"],
                                        "graded": True})
                else:
                    pass      # 重复提交，忽略
        rows = [merged[u] for u in order]
        if class_id:
            rows = [r for r in rows if r["class_id"] == class_id]
        return rows

    # ------------------------------------------------------------------
    # 答疑埋点
    # ------------------------------------------------------------------
    def log_qa(self, rec: dict) -> dict:
        return self._append(self.f_qa, rec)

    def reveal(self, qa_id: str, level: int) -> dict:
        """学生点了"还是不会"，解锁到第 level 级。追加一条解锁记录。

        hint_level 必须是"学生实际看到的最深层级"，不是"系统生成了几级"。
        「全班卡在 L2」这个信号就靠它，只看生成层级永远看不出来。
        """
        allowed = (1, 2, 3)
        if level not in allowed:
            raise ValueError("level 只能是 1/2/3")
        return self._append(self.f_qa, {"qa_id": qa_id, "reveal_patch": True,
                                        "level": level, "revealed_at": _now()})

    def qa_rows(self, class_id: Optional[str] = None) -> list:
        raw = self._read(self.f_qa)
        merged, order = {}, []
        for r in raw:
            qid = r.get("qa_id")
            if qid is None:
                continue
            if qid not in merged:
                merged[qid] = dict(r)
                merged[qid].setdefault("hint_level", 0)
                order.append(qid)
            elif r.get("reveal_patch"):
                merged[qid]["hint_level"] = max(merged[qid]["hint_level"], r["level"])
        rows = [merged[q] for q in order]
        if class_id:
            rows = [r for r in rows if r["class_id"] == class_id]
        return rows
