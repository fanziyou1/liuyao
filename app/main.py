"""FastAPI 应用工厂：挂路由、静态资源、Jinja2、lifespan 建表。

依赖注入要点：

- ``app.state.interpretation_provider``：InterpretationProvider 协议实现，
  默认为「OpenAI 兼容客户端 + AIInterpreter 状态机」，测试时可整体替换。
- 数据库会话经 ``app.db.database.get_db`` 依赖注入，测试通过
  ``app.dependency_overrides`` 换成内存库。
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from app.db.database import get_engine
from app.models.db_models import Base
from app.routes import api, auth, hexagrams, pages

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
TEMPLATES_DIR = APP_DIR / "templates"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """启动时按 ORM 元数据建表（单机单表，幂等 create_all）；停机时释放 LLM 连接池。"""
    Base.metadata.create_all(bind=get_engine())
    logger.info("数据库表已就绪")
    yield
    # 释放 Provider 内部的 httpx 长连接池（若存在且可关闭）
    provider = getattr(app.state, "interpretation_provider", None)
    aclose = getattr(getattr(provider, "client", None), "aclose", None)
    if aclose is not None:
        try:
            await aclose()
        except Exception:  # noqa: BLE001 - 停机清理失败不应阻断退出
            logger.warning("关闭 LLM 连接池时出现异常（忽略）")


def create_app() -> FastAPI:
    """构造 FastAPI 应用实例（工厂模式，便于测试与多环境）。"""
    app = FastAPI(
        title="六爻占卜",
        description="摇卦/手动起卦、六爻排盘、AI 结构化解读、历史存档",
        version="0.1.0",
        lifespan=lifespan,
    )

    # GZip 压缩：HTML/JSON 响应（尤其含大量中文与排盘 JSON）传输体积显著降低
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(auth.router)
    app.include_router(api.router)
    app.include_router(hexagrams.router)
    app.include_router(pages.router)

    # AI 解读 Provider：默认注入真实 OpenAI 兼容实现（含降级链路）
    from app.config import get_settings
    from app.services.ai import create_default_provider

    settings = get_settings()
    app.state.interpretation_provider = create_default_provider(settings)

    return app


app = create_app()
