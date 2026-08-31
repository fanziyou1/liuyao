"""AI 解读端点测试：POST /api/divinations/{id}/interpret。

被测模块：``app.routes.api``（interpret 端点）。

覆盖点：

- 正常 AI 路径（注入 FakeLLM 返回合法 JSON）→ 200 + source=ai；
- LLM 失败（超时/坏 JSON 重试耗尽）→ 200 + 降级解读（degraded=true，
  **永不 5xx** 铁律）；
- 404：卦例不存在；
- force=true 重新生成；
- 幂等：已有解读直接返回（LLM 不再被调用）。
"""
from __future__ import annotations

import json

import httpx
import pytest


VALID_AI_JSON = json.dumps(
    {
        "summary": "乾为天卦象刚健有力。",
        "yongshen_analysis": "以官鬼午火为用神。",
        "wangshuai": "用神旺相。",
        "dimensions": [{"dimension": "事业", "verdict": "吉"}],
        "advice": ["宜进取", "宜守正"],
    },
    ensure_ascii=False,
)


async def _create_one(client) -> int:
    resp = await client.post(
        "/api/divinations",
        json={"method": "manual", "question": "测工作", "yaos": [9, 7, 7, 7, 7, 7]},
    )
    assert resp.status_code == 201
    return resp.json()["data"]["id"]


@pytest.fixture
def provider_app(app, fake_llm):
    """provider 替换为注入 FakeLLMClient 的 AIInterpreter。"""
    from app.services.ai.fallback import FallbackInterpreter
    from app.services.ai.interpreter import AIInterpreter
    from app.services.ai.prompt import PromptBuilder

    app.state.interpretation_provider = AIInterpreter(
        client=fake_llm,
        builder=PromptBuilder(),
        fallback=FallbackInterpreter(),
        max_retries=2,
        timeout=1.0,
        model_name="fake-model",
    )
    return app


@pytest.fixture
async def provider_client(provider_app):
    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=provider_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        # 业务端点已加登录保护：先注册并登录测试用户
        resp = await c.post(
            "/api/auth/register", json={"username": "tester", "password": "test123456"}
        )
        assert resp.status_code in (201, 409), f"测试用户注册失败: {resp.text}"
        yield c


class TestInterpretHappyPath:
    """正常 AI 解读。"""

    async def test_interpret_success(self, provider_client, fake_llm):
        fake_llm.responses = [VALID_AI_JSON]
        div_id = await _create_one(provider_client)

        resp = await provider_client.post(f"/api/divinations/{div_id}/interpret")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0

        interp = body["data"]["interpretation"]
        assert interp["source"] == "ai"
        assert interp["degraded"] is False
        assert interp["model"] == "fake-model"
        assert interp["dimensions"][0]["dimension"] == "事业"

    async def test_interpret_persists_result(self, provider_client, fake_llm):
        """解读落库：详情接口可读回。"""
        fake_llm.responses = [VALID_AI_JSON]
        div_id = await _create_one(provider_client)

        await provider_client.post(f"/api/divinations/{div_id}/interpret")
        detail = (
            await provider_client.get(f"/api/divinations/{div_id}")
        ).json()["data"]
        assert detail["interpretation"] is not None
        assert detail["interpretation"]["source"] == "ai"

    async def test_interpret_idempotent(self, provider_client, fake_llm):
        """幂等：已有解读直接返回，LLM 不再被调用。"""
        fake_llm.responses = [VALID_AI_JSON]
        div_id = await _create_one(provider_client)

        first = await provider_client.post(f"/api/divinations/{div_id}/interpret")
        assert fake_llm.call_count == 1

        second = await provider_client.post(f"/api/divinations/{div_id}/interpret")
        assert fake_llm.call_count == 1, "幂等调用不应重复请求 LLM"
        assert (
            first.json()["data"]["interpretation"]
            == second.json()["data"]["interpretation"]
        )


class TestInterpretDegradation:
    """降级路径：任何失败最终 200 + degraded=true，永不 5xx。"""

    async def test_timeout_exhausted_degrades(self, provider_client, fake_llm):
        """超时重试耗尽 → 规则引擎降级。"""
        fake_llm.errors = [httpx.ConnectTimeout("超时")] * 5
        div_id = await _create_one(provider_client)

        resp = await provider_client.post(f"/api/divinations/{div_id}/interpret")
        assert resp.status_code == 200
        interp = resp.json()["data"]["interpretation"]
        assert interp["source"] == "fallback"
        assert interp["degraded"] is True
        assert fake_llm.call_count == 3  # 1 + 2 次重试

    async def test_auth_error_degrades_without_retry(self, provider_client, fake_llm):
        """401 认证错误：不重试直接降级。"""
        from app.services.ai.client import LLMAuthError

        fake_llm.errors = [LLMAuthError(401, "未授权")]
        div_id = await _create_one(provider_client)

        resp = await provider_client.post(f"/api/divinations/{div_id}/interpret")
        assert resp.status_code == 200
        interp = resp.json()["data"]["interpretation"]
        assert interp["degraded"] is True
        assert fake_llm.call_count == 1

    async def test_bad_json_then_recovered(self, provider_client, fake_llm):
        """坏 JSON → 修正重试 → 第二次成功。"""
        fake_llm.responses = ["不是JSON", VALID_AI_JSON]
        div_id = await _create_one(provider_client)

        resp = await provider_client.post(f"/api/divinations/{div_id}/interpret")
        assert resp.status_code == 200
        interp = resp.json()["data"]["interpretation"]
        assert interp["source"] == "ai"
        assert fake_llm.call_count == 2


class TestInterpretForce:
    """force 重新生成。"""

    async def test_force_regenerates(self, provider_client, fake_llm):
        fake_llm.responses = [VALID_AI_JSON]
        div_id = await _create_one(provider_client)

        await provider_client.post(f"/api/divinations/{div_id}/interpret")

        fake_llm.responses = [
            json.dumps(
                {
                    "summary": "重新生成的解读。",
                    "yongshen_analysis": "用神为官鬼。",
                    "wangshuai": "中和。",
                    "dimensions": [],
                    "advice": ["静观其变"],
                },
                ensure_ascii=False,
            )
        ]
        resp = await provider_client.post(
            f"/api/divinations/{div_id}/interpret", params={"force": "true"}
        )
        assert resp.status_code == 200
        interp = resp.json()["data"]["interpretation"]
        assert interp["summary"] == "重新生成的解读。"
        assert fake_llm.call_count == 2


class TestInterpretErrors:
    """错误路径。"""

    async def test_interpret_nonexistent_404(self, provider_client):
        resp = await provider_client.post("/api/divinations/9999/interpret")
        assert resp.status_code == 404

    async def test_interpret_invalid_id_422(self, provider_client):
        resp = await provider_client.post("/api/divinations/xyz/interpret")
        assert resp.status_code == 422


class TestInterpretWithDefaultProvider:
    """默认 Provider（未配置密钥）链路也能工作：降级而非 5xx。"""

    async def test_default_provider_never_5xx(self, client):
        """app fixture 的默认 Provider（空密钥→LLMAuthError→降级）。"""
        div_id = await _create_one(client)
        resp = await client.post(f"/api/divinations/{div_id}/interpret")
        assert resp.status_code == 200
        interp = resp.json()["data"]["interpretation"]
        assert interp["source"] == "fallback"
        assert interp["degraded"] is True


class TestInterpretRouteSafetyNet:
    """路由层最后防线：任何残余异常 → 200 + 静态兜底，永不 5xx。"""

    async def test_provider_unexpected_exception_returns_static(self, app, client):
        """Provider 本身抛未知异常（穿透 service 层）→ 静态兜底解读。"""

        class ExplodingProvider:
            async def interpret(self, chart):
                raise RuntimeError("Provider 彻底崩溃")

        app.state.interpretation_provider = ExplodingProvider()
        div_id = await _create_one(client)

        resp = await client.post(f"/api/divinations/{div_id}/interpret")
        assert resp.status_code == 200  # 铁律：永不 5xx
        body = resp.json()
        assert body["code"] == 0
        interp = body["data"]["interpretation"]
        assert interp["source"] == "fallback"
        assert interp["degraded"] is True
        assert interp["model"] == "static-fallback"


class TestCorruptedArchive422:
    """存档数据损坏 → 422（架构 §3.2 约定，而非 500）。"""

    def _inject_corrupted(self, memory_session_factory) -> int:
        """直接向内存库写入一条 chart_json 损坏的记录。"""
        from app.models.db_models import Divination

        session = memory_session_factory()
        record = Divination(
            question="坏档",
            method="manual",
            yaos_json="[7,7,7,7,7,7]",
            chart_json="{不是合法JSON",
            created_at="2024-01-01T00:00:00+08:00",
            updated_at="2024-01-01T00:00:00+08:00",
        )
        session.add(record)
        session.commit()
        bad_id = record.id  # 在关闭 Session 前取值（避免 detached 刷新）
        session.close()
        return bad_id

    async def test_corrupted_archive_detail_422(self, client, memory_session_factory):
        """详情接口读取损坏存档 → 422。"""
        bad_id = self._inject_corrupted(memory_session_factory)
        resp = await client.get(f"/api/divinations/{bad_id}")
        assert resp.status_code == 422
        assert "损坏" in resp.json()["detail"]

    async def test_corrupted_archive_list_422(self, client, memory_session_factory):
        """列表接口读取损坏存档 → 422。"""
        self._inject_corrupted(memory_session_factory)
        resp = await client.get("/api/divinations")
        assert resp.status_code == 422

    async def test_corrupted_archive_interpret_422(self, client, memory_session_factory):
        """解读接口读取损坏存档 → 422。"""
        bad_id = self._inject_corrupted(memory_session_factory)
        resp = await client.post(f"/api/divinations/{bad_id}/interpret")
        assert resp.status_code == 422

    async def test_corrupted_archive_chart_page_422(self, client, memory_session_factory):
        """卦象页读取损坏存档 → 422。"""
        bad_id = self._inject_corrupted(memory_session_factory)
        resp = await client.get(f"/divinations/{bad_id}")
        assert resp.status_code == 422
