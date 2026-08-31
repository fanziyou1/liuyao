"""pytest 全局测试基座（架构 §10.8）。

提供 fixtures：

- ``memory_db``：``sqlite:///:memory:`` + StaticPool 的 engine（已建表）；
- ``app``：create_app() + get_db 依赖覆盖为内存库；
- ``client``：httpx.AsyncClient + ASGITransport（免端口）；
- ``fake_llm``：可脚本化返回/抛错的 FakeLLMClient；
- ``rng``：random.Random(42) 固定种子。
"""
from __future__ import annotations

import os
import random
from typing import Any, Optional

import pytest
import pytest_asyncio  # noqa: F401  (asyncio_mode=auto 需要)
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# ---------------------------------------------------------------------------
# 测试环境隔离（在任何 Settings 实例化之前执行）
# - 清空 LLM 密钥：防止本地 .env 中的真实 Key 触发真实 LLM 调用；
#   空密钥 → LLMAuthError → 走降级路径，测试完全离线可复现；
# - 固定会话密钥：认证 Token 行为确定性。
# ---------------------------------------------------------------------------
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
os.environ["LLM_MODEL"] = "test-model"
os.environ["SESSION_SECRET"] = "test-session-secret"

from app.db.database import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.db_models import Base  # noqa: E402
from app.services.ai.fallback import FallbackInterpreter  # noqa: E402
from app.services.ai.interpreter import AIInterpreter  # noqa: E402
from app.services.ai.prompt import PromptBuilder  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_revoked_tokens():
    """每个测试前清空进程级登出吊销黑名单。

    ``auth_service._revoked_tokens`` 是模块级集合，跨测试不清理；
    而令牌过期时间只精确到秒，同一秒内不同测试可能签发出
    完全相同的令牌串（同 user_id + 同秒过期 + 同密钥），
    导致前一个测试吊销的令牌误伤后一个测试的合法登录态。
    """
    from app.services.auth_service import _revoked_tokens

    _revoked_tokens.clear()
    yield


@pytest.fixture
def memory_db():
    """内存 SQLite engine（StaticPool 保证多线程共享同一连接）。"""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture
def memory_session_factory(memory_db):
    """绑定内存库的 SessionFactory。"""
    return sessionmaker(bind=memory_db, autocommit=False, autoflush=False)


@pytest.fixture
def app(memory_session_factory):
    """FastAPI 应用（get_db 已覆盖为内存库）。"""
    fastapi_app = create_app()

    def override_get_db() -> Any:
        session: Session = memory_session_factory()
        try:
            yield session
        finally:
            session.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    return fastapi_app


@pytest_asyncio.fixture
async def anon_client(app):
    """未登录的 httpx AsyncClient（测试 401/重定向保护）。"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@pytest_asyncio.fixture
async def client(app):
    """已登录的 httpx AsyncClient（默认测试身份 tester/test123456）。

    注册 + 登录后携带会话 Cookie，模拟正常登录用户；
    既有 API/页面测试据此无需改动即可在登录态下运行。
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        resp = await async_client.post(
            "/api/auth/register",
            json={"username": "tester", "password": "test123456"},
        )
        assert resp.status_code == 201, f"测试用户注册失败: {resp.text}"
        yield async_client


class FakeLLMClient:
    """可脚本化的假 LLM 客户端（实现 LLMClient 协议）。

    用法::

        fake = FakeLLMClient()
        fake.responses = ['{"summary": ...}', ...]  # 依次返回
        fake.errors = [httpx.TimeoutException('...')]  # 依次抛出
    """

    def __init__(self) -> None:
        self.responses: list[Any] = []
        self.errors: list[BaseException] = []
        self.calls: list[list[dict[str, str]]] = []

    async def chat(self, messages: list[dict[str, str]], timeout: float = 30.0) -> str:
        self.calls.append(list(messages))
        if self.errors:
            raise self.errors.pop(0)
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item
        return "{}"

    @property
    def call_count(self) -> int:
        return len(self.calls)


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    """默认空脚本（返回 '{}' 触发校验失败 → 降级路径）。"""
    return FakeLLMClient()


@pytest.fixture
def fake_provider(fake_llm) -> AIInterpreter:
    """注入 FakeLLMClient 的 AIInterpreter（默认降级引擎兜底）。"""
    return AIInterpreter(
        client=fake_llm,
        builder=PromptBuilder(),
        fallback=FallbackInterpreter(),
        max_retries=2,
        timeout=1.0,
        model_name="fake-model",
    )


@pytest.fixture
def rng() -> random.Random:
    """固定种子随机源（摇卦可复现）。"""
    return random.Random(42)


@pytest.fixture
def sample_raw_yaos() -> list[int]:
    """黄金样本六爻：泽火革之泽山咸类动爻样本（含 6/9 动爻）。"""
    return [9, 7, 8, 8, 6, 7]


def make_chart(
    raw_yaos: Optional[list[int]] = None,
    question: str = "测工作",
    now=None,
):
    """便捷构造 ChartResult（供服务层测试使用）。"""
    from datetime import datetime

    from app.algorithms.paipan import assemble_chart

    if raw_yaos is None:
        raw_yaos = [7, 8, 8, 8, 7, 7]
    if now is None:
        now = datetime(2024, 6, 15, 10, 30, 0)
    return assemble_chart(raw_yaos, question=question, method="manual", now=now)
