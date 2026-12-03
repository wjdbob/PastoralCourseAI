# -*- coding: utf-8 -*-
"""C19 真实断连验收：杀进程制造断网，客户端真的连不上，重启后零丢失补传。

    python tools/offline_network_drill.py

和 `offline_drill.py` 的区别：
  旧脚本  `flush(network=down)` —— 往代码里注入一个会抛异常的回调，
           只是"假装没网"，存取层从头到尾都在同一个进程里跑。
  本脚本  起一个**独立 HTTP 网关进程**监听 127.0.0.1，
           杀掉它 ⇒ 端口无监听 ⇒ `urllib` 真的抛 ConnectionRefusedError；
           重启同一端口再补传。断的是 TCP 连接，不是函数返回值。

验收覆盖弱网里最容易翻车的两件事：
  1. 断网期间的作答一条不丢（本地 outbox + fsync）
  2. 补传不翻倍（服务端按 issue+qid 幂等），尤其是
     "服务端已收到、客户端没收到确认" 这一经典场景

产物：out/弱网验收作业单.md（逐步观测值 + 复现命令 + 局限说明）
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess import offline                                     # noqa: E402
from assess.bank import Bank                                   # noqa: E402
from assess.store import Store                                 # noqa: E402

GATEWAY = os.path.join(ROOT, "tools", "offline_gateway.py")
REPORT = os.path.join(ROOT, "out", "弱网验收作业单.md")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def port_closed(port: int) -> tuple:
    """socket 级证据：直接 connect 一次，连不上返回 (True, 异常描述)。

    HTTP 客户端的「超时」只能说明没拿到响应；这里绕过 HTTP 直接探 TCP，
    把结果写成 `ConnectionRefusedError(10061)` 或 `TimeoutError`，
    避免用 connect_ex 在非阻塞模式下拿到含糊的 10035。
    """
    s = socket.socket()
    s.settimeout(0.6)
    try:
        s.connect(("127.0.0.1", port))
        return False, "居然连上了"
    except OSError as e:
        return True, f"{type(e).__name__}({getattr(e, 'errno', '?')})"
    finally:
        s.close()


def call(port: int, path: str, payload=None, timeout: float = 2.0,
         method: str = "GET") -> dict:
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class HttpStore:
    """给 Outbox.flush 用的「远端」：submit 走真实 HTTP，而不是本地函数调用。"""

    def __init__(self, port: int, timeout: float = 2.0):
        self.port = port
        self.timeout = timeout

    def submit(self, issue_id, qid, answer, duration_ms=0, client_ts=None):
        r = call(self.port, "/submit", {
            "issue_id": issue_id, "qid": qid, "answer": answer,
            "duration_ms": duration_ms, "client_ts": client_ts,
        }, timeout=self.timeout, method="POST")
        if not r.get("ok"):
            raise RuntimeError(r.get("error", "submit rejected"))
        return r


def _ts() -> str:
    return datetime.datetime.now().astimezone().strftime("%H:%M:%S")


def start_gateway(port: int, data_dir: str, log: list):
    proc = subprocess.Popen(
        [sys.executable, GATEWAY, "--data", data_dir, "--port", str(port)],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 10
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"网关进程启动即退出，code={proc.returncode}")
        try:
            r = call(port, "/health", timeout=0.8)
            log.append(f"- {_ts()} 网关就绪：127.0.0.1:{port}，"
                       f"health n_attempts={r['n_attempts']}")
            return proc
        except (urllib.error.URLError, OSError, ConnectionError):
            time.sleep(0.12)
    proc.terminate()
    raise RuntimeError("网关 10 秒内未就绪")


def stop_gateway(proc, log: list):
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    log.append(f"- {_ts()} 网关进程已终止（端口不再监听）")


def main() -> int:
    src = os.path.join(ROOT, "data", "demo")
    if not os.path.isdir(src):
        print("没有 data/demo，先跑 python -m assess.cli demo")
        return 2
    tmp = tempfile.mkdtemp(prefix="netdrill_")
    data = os.path.join(tmp, "data")
    shutil.copytree(src, data)
    os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)

    bank = Bank()
    st = Store(data, bank)
    issues = st.issues("C506-01")
    if not issues:
        shutil.rmtree(tmp, ignore_errors=True)
        print("data/demo 里没有 C506-01 的派发记录")
        return 2
    iss = issues[0]
    qids = [i["qid"] for i in iss["items"]]

    # 这份卷在 demo 里已答过；演习要的是「新卷」，先清掉旧作答，
    # 否则补传全被幂等接住，看到的是 dedup 而不是真实入库。
    p_att = os.path.join(data, "attempt.jsonl")
    if os.path.exists(p_att):
        kept = [l for l in io.open(p_att, encoding="utf-8")
                if l.strip() and json.loads(l).get("issue_id") != iss["issue_id"]]
        with io.open(p_att, "w", encoding="utf-8", newline="\n") as f:
            f.writelines(kept)

    outbox_path = os.path.join(tmp, "outbox.jsonl")
    port = free_port()
    proc, checks, log = None, [], []
    now = lambda: datetime.datetime.now().astimezone().strftime("%H:%M:%S")

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"｜{detail}" if detail else "")
        print(line)
        log.append(f"- {now()} {line}")

    try:
        log.append(f"- 演习对象：{iss['issue_id']}（{len(qids)} 题），小组 {iss['grp_id']}")
        log.append(f"- 服务端：`python tools/offline_gateway.py --data <临时目录> --port {port}`")

        # ---- 1. 在线基线：先证明这条链路本身是通的 ----
        # data/demo 里还留着其他卷的作答，所以按「启动时的增量」核算，
        # 不假设服务端是空的。
        proc = start_gateway(port, data, log)
        n0 = call(port, "/health")["n_attempts"]
        log.append(f"- 启动时已有 {n0} 条其他卷的作答，以下全部按增量核算")
        r = HttpStore(port).submit(iss["issue_id"], qids[0],
                                   _answer(bank, qids[0]), duration_ms=30000,
                                   client_ts="2026-12-03T14:30:00+0800")
        base = call(port, "/health")["n_attempts"]
        chk("在线提交成功、服务端落库", base == n0 + 1 and r.get("attempt_uid"),
            f"n_attempts {n0} → {base}")

        # ---- 2. 真实断连：杀掉进程，端口不再监听 ----
        stop_gateway(proc, log)
        proc = None
        closed, errno = port_closed(port)
        chk("杀进程后端口确无监听（socket 级证据）", closed,
            f"直连探测：{errno}")
        ob = offline.Outbox(outbox_path)
        refused, fail_types = 0, collections.Counter()
        down_store = HttpStore(port, timeout=0.6)
        for i, qid in enumerate(qids[1:]):
            try:
                down_store.submit(iss["issue_id"], qid, _answer(bank, qid),
                                  duration_ms=31000 + i * 1000,
                                  client_ts=f"2026-12-03T14:{31 + i:02d}:00+0800")
            except Exception as e:
                refused += 1
                fail_types[f"{type(e).__name__}: {e}"] += 1
                ob.enqueue(iss["issue_id"], qid, _answer(bank, qid),
                           duration_ms=31000 + i * 1000,
                           client_ts=f"2026-12-03T14:{31 + i:02d}:00+0800")
        for desc, n in fail_types.most_common():
            log.append(f"- 真实网络失败 ×{n}：{desc}")
        chk("断网期间每次提交都在网络层失败", refused == len(qids) - 1,
            f"失败 {refused}/{len(qids) - 1}（端口无监听，非注入异常）")

        # 服务端已死，只能直接读文件核对
        n_offline = len(Store(data, bank).attempts())
        chk("断网期间服务端零新增", n_offline == base, f"{base} → {n_offline}")
        chk("作答全部落在本地队列", ob.status()["pending"] == len(qids) - 1,
            f"pending={ob.status()['pending']}")

        # ---- 3. 换实例读队列：模拟客户端重启 ----
        ob2 = offline.Outbox(outbox_path)
        chk("换实例后队列仍是原样（本地不丢）",
            ob2.status()["pending"] == len(qids) - 1,
            f"total={ob2.status()['total']}, pending={ob2.status()['pending']}")

        # ---- 4. 恢复：重启同一端口，补传 ----
        proc = start_gateway(port, data, log)
        r1 = ob2.flush(HttpStore(port))
        n_after = call(port, "/health")["n_attempts"]
        chk("恢复后补传全部成功", r1["sent"] == len(qids) - 1 and r1["failed"] == 0,
            f"sent={r1['sent']}, failed={r1['failed']}, pending={r1['pending']}")
        chk("服务端总数 = 基线 + 在线 1 + 补传 n",
            n_after == n0 + len(qids),
            f"n_attempts={n_after}（期望 {n0 + len(qids)}）")

        # ---- 5. 最危险的一幕：服务端已收、客户端没收到确认 ----
        # 把本地 synced 位抹掉，当作客户端在收到 200 前崩溃。
        rows = ob2.rows()
        for x in rows:
            if x.get("attempt_uid"):
                x["synced"] = False
                x["attempt_uid"] = None
        ob2._rewrite(rows)
        r2 = offline.Outbox(outbox_path).flush(HttpStore(port))
        n_replay = call(port, "/health")["n_attempts"]
        chk("重复补传被服务端幂等接住，不翻倍",
            r2["dedup"] == len(qids) - 1 and r2["sent"] == 0 and n_replay == n_after,
            f"dedup={r2['dedup']}, sent={r2['sent']}, n_attempts={n_replay}")

        # ---- 6. 再跑一次 flush：队列已清空，不应产生任何写入 ----
        r3 = offline.Outbox(outbox_path).flush(HttpStore(port))
        chk("队列清空后再 flush 无副作用",
            r3 == {"sent": 0, "dedup": 0, "failed": 0, "pending": 0},
            str(r3))

    finally:
        stop_gateway(proc, log)
        shutil.rmtree(tmp, ignore_errors=True)

    ok = all(c[1] for c in checks)
    lines = [
        "# C19 弱网验收作业单（真实 TCP 断连）", "",
        f"- 时间：{datetime.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S%z')}",
        "- 命令：`python tools/offline_network_drill.py`",
        f"- 结论：**{'通过' if ok else '未通过'}**（{sum(1 for c in checks if c[1])}/{len(checks)} 项断言）", "",
        "## 和旧演习的区别", "",
        "`tools/offline_drill.py` 用 `flush(network=down)` 注入一个抛异常的回调，",
        "存取层始终在同一进程里，属于逻辑模拟。本作业单起**独立 HTTP 网关进程**，",
        "杀掉它后用 `socket.connect_ex` 确认端口已无监听，`urllib` 提交真的在网络层失败",
        "（本机回环上常见 `URLError: timed out` 或 `ConnectionRefusedError`，取决于 TCP 栈），",
        "重启同端口再补传。断的是 TCP 连接，不是函数返回值。", "",
        "## 逐步观测", ""] + log + [
        "", "## 验收口径", "",
        "1. 断网期作答零丢失：队列 append + fsync，换实例读同一文件仍在。",
        "2. 补传不翻倍：服务端按 (issue_id, qid) 幂等；",
        "   专门重放「服务端已收、客户端没收到 200」这一最容易翻车的场景。", "",
        "## 仍要讲清的局限", "",
        "- 这是**本机回环 TCP 断连**，不是拔网线 / 4G 切换 / 高延迟丢包。",
        "  半开连接、超时重试、请求发出后响应丢失等广域网问题未覆盖。",
        "- 客户端是 Python 脚本，不是浏览器；浏览器侧离线缓存与 Service Worker 重放未验。",
        "- 服务端是单进程 HTTP 网关 + JSONL 文件，不是生产数据库；",
        "  数据库层的唯一约束与事务行为以 `db/001_schema.sql` 与 `tools/check_db.py` 为准。", "",
    ]
    io.open(REPORT, "w", encoding="utf-8", newline="\n").write("\n".join(lines))
    print("-" * 72)
    print(f"真实断连演习：{'通过' if ok else '未通过'}｜作业单 {REPORT}")
    return 0 if ok else 1


def _answer(bank, qid):
    q = bank.get(qid)
    return list(q["answer"]) if q["type"] != "short" else {"text": "（离线作答）"}


if __name__ == "__main__":
    sys.exit(main())
