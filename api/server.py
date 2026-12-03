# -*- coding: utf-8 -*-
"""零依赖 HTTP 服务：把 HTTP 请求翻译成 dispatch 的四元组，再写回响应。

    python -m api.server                    # 127.0.0.1:8765
    python -m api.server --port 9000        # 换端口
    python -m api.server --host 0.0.0.0     # 局域网（基地平板访问；注意仅在可信网络）

设计约束：
- 只用标准库 http.server；CI 不装 fastapi / flask。
- 静态资源只从 web/ 目录出，realpath 前缀校验挡目录穿越。
- 默认绑定 127.0.0.1，不主动暴露到公网。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from .service import ROOT, Context, JSON_CTYPE, dispatch

WEB_DIR = os.path.join(ROOT, "web")
DEFAULT_PORT = 8765

MIME = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "PastoralCourseAI/0.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # 默认打到 stderr 会淹没自检输出；需要时用 --verbose
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send(self, status: int, data: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_OPTIONS(self):
        self._send(204, b"", "text/plain; charset=utf-8")

    def do_HEAD(self):
        self._handle("GET")

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method: str):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = {k: v[-1] for k, v in
                 parse_qs(parsed.query, keep_blank_values=True).items()}

        body = {}
        if method == "POST":
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._send(400, _json({"ok": False, "error": "Content-Length 非法"}),
                                  JSON_CTYPE)
            raw = self.rfile.read(length) if length else b""
            if raw:
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    return self._send(400, _json({"ok": False, "error": "请求体不是合法 JSON"}),
                                      JSON_CTYPE)
                if not isinstance(body, dict):
                    return self._send(400, _json({"ok": False, "error": "请求体必须是 JSON 对象"}),
                                      JSON_CTYPE)

        if path.startswith("/api/"):
            status, data, ctype = dispatch(self.server.ctx, method, path, query, body)
            return self._send(status, data, ctype)
        return self._static(path)

    def _static(self, path: str):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.realpath(os.path.join(WEB_DIR, rel))
        # 目录穿越防线：realpath 必须仍在 web/ 内
        if not (full == os.path.realpath(WEB_DIR)
                or full.startswith(os.path.realpath(WEB_DIR) + os.sep)):
            return self._send(403, _json({"ok": False, "error": "禁止访问"}), JSON_CTYPE)
        if not os.path.isfile(full):
            return self._send(404, _json({"ok": False, "error": f"资源不存在: {path}"}),
                              JSON_CTYPE)
        ext = os.path.splitext(full)[1].lower()
        ctype = MIME.get(ext) or mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or "javascript" in ctype or "json" in ctype:
            ctype = ctype.split(";")[0] + "; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        # Service Worker 与 manifest 不能被 no-store 卡住更新
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if rel in ("sw.js", "manifest.webmanifest"):
            self.send_header("Cache-Control", "no-cache")
        else:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Service-Worker-Allowed", "/")
        self._cors()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def _json(obj: dict) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def make_server(ctx: Context, host: str = "127.0.0.1", port: int = 0,
                verbose: bool = False):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.ctx = ctx
    srv.verbose = verbose
    srv.daemon_threads = True
    return srv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="田园校本课程智能体 · 零依赖 HTTP 服务")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--data-dir", default=None, help="埋点数据目录（默认 data/）")
    ap.add_argument("--bank", default=None, help="题库路径（默认 assess/questions.json）")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    ctx = Context(data_dir=args.data_dir, bank_path=args.bank)
    srv = make_server(ctx, args.host, args.port, args.verbose)
    url = f"http://{args.host}:{srv.server_address[1]}/"
    print(f"服务已启动：{url}")
    print("  API 健康检查： " + url + "api/health")
    print("  单页 H5：      " + url)
    print("  Ctrl+C 停止")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
