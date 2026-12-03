#!/usr/bin/env bash
# CI 的 shell 入口（Git Bash / Linux / macOS 均可）。
# 实际检查全在 tools/ci.py 里，这里只负责定位项目根并转发参数。
set -euo pipefail
cd "$(dirname "$0")/.."
exec python tools/ci.py "$@"
