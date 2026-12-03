# -*- coding: utf-8 -*-
"""模型调用抽象。只用标准库，避免给部署增加依赖。

约定：所有 provider 只暴露 chat_json(system, user) -> dict。
拿不到模型时不要抛给业务层，返回 None 由上层降级。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Optional


def _extract_json(raw: str) -> dict:
    """从可能带代码围栏或解释的文本里抠出第一个 JSON 对象。"""
    if not raw:
        raise ValueError("空响应")
    s = raw.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    start, depth = None, 0
    for i, ch in enumerate(s):
        if ch == "{":
            if start is None:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                return json.loads(s[start:i + 1])
    raise ValueError(f"响应中找不到 JSON：{raw[:120]}")


class OpenAICompatProvider:
    """/chat/completions 兼容接口（DeepSeek / 通义 / 智谱 / vLLM 均可）。"""

    def __init__(self, base_url: str, api_key: str, model: str,
                 temperature: float = 0.3, timeout: int = 20):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.timeout = timeout

    def chat_json(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise RuntimeError(f"模型调用失败：{e}") from e
        content = body.get("choices", [{}])[0].get("message", {}).get("content", "")
        return _extract_json(content)


class ReplayProvider:
    """测试用：按顺序回放预设响应，或用一个函数根据入参生成响应。"""

    def __init__(self, responses):
        self._responses = responses
        self._i = 0
        self.calls = []

    def chat_json(self, system: str, user: str) -> dict:
        self.calls.append((system, user))
        if callable(self._responses):
            return self._responses(system, user)
        if self._i >= len(self._responses):
            raise RuntimeError("ReplayProvider 响应已用尽")
        r = self._responses[self._i]
        self._i += 1
        return r


def _load_env_file(path: Optional[str] = None) -> None:
    """从项目根的 .env.local 读配置。

    只补空缺，不覆盖已有环境变量：CI 或临时 export 的优先级更高，
    免得仓库里一份过期的 key 把线上配置顶掉。
    .env.local 不该进版本库，密钥不要躺在代码里。
    """
    if path is None:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(here, ".env.local")
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip("'\"")
                if k and v and not os.getenv(k):
                    os.environ[k] = v
    except OSError:
        pass


def from_env(dotenv: bool = True) -> Optional[OpenAICompatProvider]:
    """按环境变量装配。任一缺失则返回 None，系统自动退到规则基线。"""
    if dotenv:
        _load_env_file()
    key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
    base = os.getenv("LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL")
    model = os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL")
    if not (key and base and model):
        return None
    return OpenAICompatProvider(base, key, model)
