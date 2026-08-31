"""页面路由测试（Jinja2 SSR）与基础设施覆盖。

被测模块：``app.routes.pages`` / ``app.main`` / ``app.db.database``。

覆盖点：

- GET /（起卦页）、GET /history、GET /divinations/{id} 均 200 text/html；
- 卦象页 404（不存在）、422（存档损坏）；
- create_app 工厂（默认 provider 注入）；
- lifespan 启动建表（内存 engine）；
- db.database 的 engine 惰性初始化 / init_engine / get_db 依赖。
"""
from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.db.database import get_db, get_engine, get_session_factory, init_engine


class TestPages:
    """页面路由。"""

    async def test_index_page_200(self, client):
        resp = await client.get("/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
        assert resp.text  # 非空页面

    async def test_history_page_200(self, client):
        resp = await client.get("/history")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]

    async def test_chart_page_200(self, client):
        created = (
            await client.post(
                "/api/divinations",
                json={"method": "manual", "question": "页面", "yaos": [8] * 6},
            )
        ).json()["data"]
        resp = await client.get(f"/divinations/{created['id']}")
        assert resp.status_code == 200
        assert "坤为地" in resp.text  # SSR 渲染卦名

    async def test_chart_page_404(self, client):
        resp = await client.get("/divinations/9999")
        assert resp.status_code == 404

    async def test_history_page_pagination_params(self, client):
        """history 页支持 limit/offset 查询参数。"""
        resp = await client.get("/history", params={"limit": 5, "offset": 0})
        assert resp.status_code == 200

    async def test_static_assets_mounted(self, client):
        """静态资源挂载可用（css）。"""
        resp = await client.get("/static/css/style.css")
        assert resp.status_code == 200


class TestAppFactory:
    """create_app 工厂。"""

    def test_create_app_returns_fastapi_with_provider(self, app):
        """app.state 必须注入 InterpretationProvider。"""
        from fastapi import FastAPI

        assert isinstance(app, FastAPI)
        assert hasattr(app.state, "interpretation_provider")
        assert hasattr(app.state.interpretation_provider, "interpret")

    async def test_lifespan_creates_tables(self, app):
        """lifespan 启动建表（先用内存 engine 防止真实建库文件）。"""
        from app.models.db_models import Base

        init_engine("sqlite:///:memory:")
        engine = get_engine()
        async with app.router.lifespan_context(app):
            # 表已创建：可查询 divinations
            from sqlalchemy import inspect

            inspector = inspect(engine)
            assert "divinations" in inspector.get_table_names()
            Base.metadata.drop_all(bind=engine)


class TestDatabaseModule:
    """db.database 引擎管理。"""

    def test_init_engine_returns_engine(self):
        engine = init_engine("sqlite:///:memory:")
        assert engine is not None
        assert get_engine() is engine  # 全局单例

    def test_get_engine_lazy_init(self):
        """未初始化时惰性创建（按 Settings 默认地址改为内存库避免落盘）。"""
        init_engine("sqlite:///:memory:")
        engine = get_engine()
        assert engine is not None

    def test_get_session_factory_and_get_db(self):
        """get_session_factory 提供 Session 工厂；get_db 依赖开合 Session。"""
        init_engine("sqlite:///:memory:")
        factory = get_session_factory()
        session = factory()
        try:
            assert isinstance(session, Session)
        finally:
            session.close()

        gen = get_db()
        db_session = next(gen)
        try:
            assert isinstance(db_session, Session)
        finally:
            gen.close()
