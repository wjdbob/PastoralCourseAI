# -*- coding: utf-8 -*-
"""弱网验收用的本地提交网关（真实 TCP 服务端）。

    python tools/offline_gateway.py --data <数据目录> --port <端口>

只做一件事：把 POST /submit 的作答写进 Store。它是**独立进程**，
演练脚本会把它杀掉来制造"真的连不上"，而不是往代码里注入一个异常。

端点：
  GET  /health             → {"ok":true,"n_attempts":N}
  GET  /attempts           → {"n_attempts":N}
  POST /submit             → {"ok":true,"attempt_uid":...,"_dedup":bool}
       body: issue_id / qid / answer / duration_ms / client_ts

刻意保持极简：只用标准库 http.server，不引第三方依赖，CI 上也能起。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from assess.bank import Bank                                   # noqa: E402
from assess.store import Store                                 # noqa: E402


class Handler(BaseHTTPRequestHandler):
    # 用 1.0：每次请求响应完就关连接，客户端不必管 keep-alive，
    # 服务进程被杀掉时也不会留下半开的连接干扰端口复用。
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def _send(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _store(self):
        return Store(self.server.data_dir, self.server.bank)

    def do_GET(self):
        if self.path.startswith(("/health", "/attempts")):
            try:
                n = len(self._store().attempts())
                self._send(200, {"ok": True, "n_attempts": n})
            except Exception as e:
                self._send(500, {"ok": False, "error": str(e)})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/submit"):
            self._send(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            rec = self._store().submit(
                payload["issue_id"], payload["qid"], payload["answer"],
                duration_ms=payload.get("duration_ms", 0),
                client_ts=payload.get("client_ts"))
            self._send(200, {"ok": True, "attempt_uid": rec.get("attempt_uid"),
                             "_dedup": bool(rec.get("_dedup"))})
        except Exception as e:
            self._send(409, {"ok": False, "error": f"{type(e).__name__}: {e}"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    srv.data_dir = args.data
    srv.bank = Bank()
    try:
        srv.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
