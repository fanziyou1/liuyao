"""LLM 客户端：LLMClient 协议 + OpenAI 兼容 HTTP 实现（httpx 直连）。

设计要点：

- 不依赖 openai SDK，直接 POST ``{base_url}/chat/completions``，
  超时与错误分类完全自控；
- 错误分类（供 AIInterpreter 决策重试/降级）：

  - ``LLMAuthError``：401/403/429 或未配置 API Key → **不重试，直接降级**；
  - ``LLMEmptyError``：返回空内容 → 不重试，直接降级；
  - ``LLMRetryableError``：服务端 5xx / 响应结构异常 → 可重试；
  - ``httpx.TimeoutException`` / ``httpx.TransportError``：由 interpreter 捕获重试。

- 构造函数可注入 ``transport``（httpx.AsyncBaseTransport），测试时
  用 ``httpx.MockTransport`` 替换，无需真实网络。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """LLM 调用相关错误基类。"""


class LLMAuthError(LLMError):
    """认证失败 / 限流（401/403/429）或未配置密钥 —— 不重试，直接降级。"""

    def __init__(self, status_code: int, message: str = "") -> None:
        self.status_code = status_code
        super().__init__(message or f"LLM 认证/限流错误（HTTP {status_code}）")


class LLMEmptyError(LLMError):
    """LLM 返回空内容 —— 不重试，直接降级。"""


class LLMRetryableError(LLMError):
    """LLM 服务端异常（5xx 等）—— 可重试。"""


class OpenAICompatClient:
    """OpenAI 兼容 /chat/completions 客户端（实现 LLMClient 协议）。"""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        """初始化客户端。

        Args:
            base_url: 如 ``https://api.deepseek.com/v1``。
            api_key: Bearer 密钥；为空视为未配置（调用即抛 LLMAuthError）。
            model: 模型名，如 ``deepseek-chat``。
            transport: 可注入的 httpx 传输层（测试用 MockTransport）。
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self._transport = transport
        # 长连接客户端：首次调用时惰性创建并复用（连接池/TLS 会话保持），
        # 避免每次调用重新进行 TCP + TLS 握手；应用关闭时经 aclose() 释放。
        self._client: Optional[httpx.AsyncClient] = None

    def _get_client(self) -> httpx.AsyncClient:
        """惰性获取共享 AsyncClient（绑定首次调用的事件循环）。"""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=None, transport=self._transport)
        return self._client

    async def aclose(self) -> None:
        """关闭底层连接池（应用停机时调用；幂等）。"""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def chat(self, messages: list[dict[str, str]], timeout: float = 30.0) -> str:
        """发送对话并返回模型输出文本。

        Args:
            messages: OpenAI 格式消息列表。
            timeout: 单次请求超时秒数。

        Returns:
            模型输出的文本内容。

        Raises:
            LLMAuthError: 未配置密钥 / 401 / 403 / 429。
            LLMEmptyError: 返回内容为空。
            LLMRetryableError: 5xx 或响应结构异常。
            httpx.TimeoutException / httpx.TransportError: 网络层异常（由上层重试）。
        """
        if not self.api_key:
            raise LLMAuthError(401, "未配置 LLM_API_KEY，无法调用 LLM 服务")

        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # 复用长连接客户端（连接池 + TLS 会话保持）；超时按单次请求粒度覆盖
        client = self._get_client()
        response = await client.post(url, json=payload, headers=headers, timeout=timeout)

        if response.status_code in (401, 403, 429):
            raise LLMAuthError(response.status_code, f"LLM 服务返回 HTTP {response.status_code}")
        if response.status_code >= 400:
            raise LLMRetryableError(f"LLM 服务返回 HTTP {response.status_code}")

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMRetryableError(f"LLM 响应结构异常: {exc!r}") from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMEmptyError("LLM 返回内容为空")
        return content


# 便于类型标注与运行时检查（LLMClient 定义在 schemas 中，这里重导出）
from app.models.schemas import LLMClient  # noqa: E402

__all__ = [
    "LLMClient",
    "LLMError",
    "LLMAuthError",
    "LLMEmptyError",
    "LLMRetryableError",
    "OpenAICompatClient",
]
