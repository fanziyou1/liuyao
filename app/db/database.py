"""数据库 engine / SessionLocal / get_db 依赖。

- 惰性初始化：首次访问时按 ``Settings.database_url`` 建 engine；
- ``init_engine`` 可显式重建（测试换内存库时使用）；
- ``get_db`` 为 FastAPI 依赖，逐请求开合 Session。
"""
from __future__ import annotations

from typing import Iterator, Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker] = None


def _build_engine(database_url: str) -> Engine:
    """按连接串构造 engine（SQLite 需关闭同线程检查）。"""
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args)


def init_engine(database_url: Optional[str] = None) -> Engine:
    """（重）初始化全局 engine 与 SessionLocal。

    Args:
        database_url: 连接串；None 时取 Settings.database_url。
    """
    global _engine, _session_factory
    url = database_url or get_settings().database_url
    _engine = _build_engine(url)
    _session_factory = sessionmaker(bind=_engine, autocommit=False, autoflush=False)
    return _engine


def get_engine() -> Engine:
    """取全局 engine（惰性初始化）。"""
    if _engine is None:
        init_engine()
    return _engine  # type: ignore[return-value]


def get_session_factory() -> sessionmaker:
    """取全局 SessionFactory（惰性初始化）。"""
    get_engine()
    assert _session_factory is not None
    return _session_factory


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：提供请求级 Session，用毕关闭。"""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
