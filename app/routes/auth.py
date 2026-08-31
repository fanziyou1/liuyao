"""REST API 路由：/api/auth/* + 当前用户依赖注入。

- ``POST /api/auth/register`` 注册并自动登录（201）；
- ``POST /api/auth/login`` 登录（200，失败 401）；
- ``POST /api/auth/logout`` 登出（清除 Cookie）；
- ``GET  /api/auth/me`` 当前登录用户（未登录 401）。

依赖注入：

- ``get_current_user``：从 Cookie 解析会话，未登录返回 None；
- ``require_user``：业务端点统一使用，未登录抛 401。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.database import get_db
from app.models.db_models import User
from app.models.schemas import ApiResponse, LoginRequest, RegisterRequest, UserPublic
from app.services.auth_service import (
    SESSION_COOKIE,
    AuthService,
    UserRepository,
    revoke_token,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _now_iso() -> str:
    """当前 ISO8601 北京时间字符串（本地定义，避免跨模块私有引用）。"""
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone(timedelta(hours=8))).isoformat()


def _auth_service(session: Session) -> AuthService:
    """按当前配置构造 AuthService。"""
    settings = get_settings()
    return AuthService(
        UserRepository(session),
        secret=settings.session_secret,
        expire_days=settings.session_expire_days,
    )


def get_current_user(request: Request, session: Session = Depends(get_db)) -> Optional[User]:
    """解析会话 Cookie → 当前用户（未登录返回 None，不抛错）。"""
    service = _auth_service(session)
    return service.resolve_token(request.cookies.get(SESSION_COOKIE))


def require_user(user: Optional[User] = Depends(get_current_user)) -> User:
    """业务端点依赖：要求已登录，否则 401。"""
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return user


def _set_session_cookie(response: Response, token: str) -> None:
    """写入会话 Cookie（HttpOnly + SameSite=Lax）。"""
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_expire_days * 86400,
        httponly=True,
        samesite="lax",
    )


@router.post("/register", response_model=ApiResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    response: Response,
    session: Session = Depends(get_db),
) -> ApiResponse:
    """注册新用户并自动登录。"""
    service = _auth_service(session)
    try:
        user = service.register(body.username, body.password, created_at=_now_iso())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    _set_session_cookie(response, service.issue_token(user.id))
    return ApiResponse(message="注册成功", data=UserPublic(id=user.id, username=user.username).model_dump())


@router.post("/login", response_model=ApiResponse)
async def login(
    body: LoginRequest,
    response: Response,
    session: Session = Depends(get_db),
) -> ApiResponse:
    """用户名 + 密码登录。"""
    service = _auth_service(session)
    user = service.authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    _set_session_cookie(response, service.issue_token(user.id))
    return ApiResponse(message="登录成功", data=UserPublic(id=user.id, username=user.username).model_dump())


@router.post("/logout", response_model=ApiResponse)
async def logout(request: Request, response: Response) -> ApiResponse:
    """登出：吊销当前会话 Token 并清除 Cookie。"""
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        revoke_token(token)
    response.delete_cookie(SESSION_COOKIE)
    return ApiResponse(message="已登出")


@router.get("/me", response_model=ApiResponse)
async def me(user: User = Depends(require_user)) -> ApiResponse:
    """当前登录用户信息。"""
    return ApiResponse(data=UserPublic(id=user.id, username=user.username).model_dump())
