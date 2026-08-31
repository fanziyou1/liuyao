"""LLM 客户端测试（OpenAICompatClient + 错误分类）。

被测模块：``app.services.ai.client``。

策略：注入 ``httpx.MockTransport``（无需真实网络），逐一验证错误分类：

- 未配置 API Key → ``LLMAuthError``；
- 401 / 403 / 429 → ``LLMAuthError``（不重试，直接降级）；
- 5xx → ``LLMRetryableError``（可重试）；
- 空内容 / 纯空白 → ``LLMEmptyError``；
- 响应结构异常（坏 JSON / 缺 choices）→ ``LLMRetryableError``；
- 正常 200 → 返回 content 文本；
- 请求载荷（model / messages / Authorization 头）正确性；
- 超时由 httpx 抛出并向上传播（由 interpreter 捕获重试）。
"""
from __future__ import annotations

import json

import httpx
import pytest

from app.services.ai.client import (
    LLMAuthError,
    LLMEmptyError,
    LLMRetryableError,
    OpenAICompatClient,
)


def _ok_response(content: str) -> httpx.Response:
    """构造正常的 /chat/completions 响应。"""
    body = {"choices": [{"message": {"content": content}}]}
    return httpx.Response(200, json=body)


def make_client(handler, api_key: str = "test-key") -> OpenAICompatClient:
    """用 MockTransport 构造被测客户端。"""
    return OpenAICompatClient(
        base_url="https://llm.example.com/v1",
        api_key=api_key,
        model="test-model",
        transport=httpx.MockTransport(handler),
    )


class TestChatSuccess:
    """正常路径。"""

    async def test_returns_content_text(self):
        client = make_client(lambda request: _ok_response("解读结果文本"))
        result = await client.chat([{"role": "user", "content": "hi"}])
        assert result == "解读结果文本"

    async def test_request_payload_and_headers(self):
        """请求体含 model/messages，头含 Bearer 密钥，URL 正确拼接。"""
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["auth"] = request.headers.get("Authorization")
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return _ok_response("ok")

        client = make_client(handler)
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        await client.chat(messages, timeout=5.0)

        assert captured["url"] == "https://llm.example.com/v1/chat/completions"
        assert captured["auth"] == "Bearer test-key"
        assert captured["body"]["model"] == "test-model"
        assert captured["body"]["messages"] == messages

    async def test_base_url_trailing_slash_normalized(self):
        """base_url 末尾斜杠应被去除。"""
        client = OpenAICompatClient(
            base_url="https://llm.example.com/v1/",
            api_key="k",
            model="m",
            transport=httpx.MockTransport(lambda request: _ok_response("x")),
        )
        assert await client.chat([]) == "x"


class TestAuthErrors:
    """认证 / 限流错误：不重试、直接降级的分类。"""

    @pytest.mark.parametrize("status_code", [401, 403, 429])
    async def test_http_auth_errors(self, status_code):
        client = make_client(lambda request: httpx.Response(status_code, json={}))
        with pytest.raises(LLMAuthError) as exc_info:
            await client.chat([])
        assert exc_info.value.status_code == status_code

    async def test_missing_api_key_raises_auth_error(self):
        """未配置密钥（空串）→ LLMAuthError（401），且不发起任何网络请求。"""
        client = make_client(lambda request: _ok_response("x"), api_key="")
        with pytest.raises(LLMAuthError, match="LLM_API_KEY"):
            await client.chat([])


class TestRetryableErrors:
    """可重试错误分类。"""

    @pytest.mark.parametrize("status_code", [500, 502, 503, 404, 418])
    async def test_other_http_errors_retryable(self, status_code):
        client = make_client(lambda request: httpx.Response(status_code, json={}))
        with pytest.raises(LLMRetryableError, match=f"HTTP {status_code}"):
            await client.chat([])

    async def test_malformed_json_body_retryable(self):
        """响应体不是合法 JSON → LLMRetryableError。"""
        client = make_client(
            lambda request: httpx.Response(200, text="not-json{{")
        )
        with pytest.raises(LLMRetryableError, match="响应结构异常"):
            await client.chat([])

    @pytest.mark.parametrize(
        "body",
        [
            {},                                      # 缺 choices
            {"choices": []},                        # 空 choices
            {"choices": [{}]},                      # 缺 message
            {"choices": [{"message": {}}]},         # 缺 content
        ],
        ids=["缺choices", "空choices", "缺message", "缺content"],
    )
    async def test_structurally_invalid_response_retryable(self, body):
        client = make_client(lambda request: httpx.Response(200, json=body))
        with pytest.raises(LLMRetryableError):
            await client.chat([])

    async def test_non_string_content_classified_as_empty(self):
        """content 为非字符串（如数字）→ 归入 LLMEmptyError（终态错误）。"""
        client = make_client(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": 1}}]}
            )
        )
        with pytest.raises(LLMEmptyError):
            await client.chat([])


class TestEmptyContent:
    """空内容分类。"""

    @pytest.mark.parametrize("content", ["", "   ", "\n\t"])
    async def test_empty_content_raises(self, content):
        client = make_client(lambda request: _ok_response(content))
        with pytest.raises(LLMEmptyError, match="空"):
            await client.chat([])


class TestTransportErrorsPropagate:
    """网络层异常向上传播（由 AIInterpreter 捕获重试）。"""

    async def test_timeout_propagates(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("连接超时")

        client = make_client(handler)
        with pytest.raises(httpx.TimeoutException):
            await client.chat([])

    async def test_connect_error_propagates(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("无法连接")

        client = make_client(handler)
        with pytest.raises(httpx.TransportError):
            await client.chat([])


class TestErrorHierarchy:
    """错误类型层级。"""

    def test_all_errors_share_base(self):
        """三类错误均继承 LLMError，便于统一捕获。"""
        from app.services.ai.client import LLMError

        assert issubclass(LLMAuthError, LLMError)
        assert issubclass(LLMEmptyError, LLMError)
        assert issubclass(LLMRetryableError, LLMError)
