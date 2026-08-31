"""Jinja2 页面路由（SSR）：登录页 / 起卦页 / 卦象页 / 历史列表页。

- ``/login`` 登录/注册页（唯一无需登录的页面）；
- ``/`` 起卦页：纯静态模板，交互由 app.js 完成；
- ``/divinations/{id}`` 卦象页：服务端渲染排盘 + 嵌入 JSON 供 JS 做 AI 解读；
- ``/history`` 历史列表页：服务端渲染列表。

除 /login 与 /api/auth/* 外的所有页面均要求登录（未登录重定向 /login）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.algorithms.guaci import guaci_of
from app.db.database import get_db
from app.db.repository import DivinationRepository
from app.models.db_models import User
from app.routes.auth import get_current_user
from app.services.history_service import HistoryService

router = APIRouter(tags=["pages"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# 登录后回跳地址 Cookie 名
_LOGIN_NEXT = "login_next"


def _redirect_to_login(request: Request) -> RedirectResponse:
    """重定向到登录页，并记住原始地址以便登录后回跳。"""
    response = RedirectResponse(url="/login", status_code=307)
    path = request.url.path
    if path not in ("/", "/login"):
        response.set_cookie(_LOGIN_NEXT, path, max_age=600, httponly=True, samesite="lax")
    return response


@router.get("/login", response_class=HTMLResponse, summary="登录/注册页")
async def login_page(request: Request) -> HTMLResponse:
    """登录 + 注册双 Tab 页面（已登录访问则直接回首页）。"""
    return templates.TemplateResponse(request=request, name="login.html", context={})


@router.get("/", response_class=HTMLResponse, summary="起卦页")
async def index(
    request: Request,
    user: Optional[User] = Depends(get_current_user),
) -> HTMLResponse:
    """首页：摇卦动画 + 手动录卦表单。"""
    if user is None:
        return _redirect_to_login(request)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"current_user": user},
    )


@router.get("/divinations/{divination_id}", response_class=HTMLResponse, summary="卦象展示页")
async def chart_page(
    request: Request,
    divination_id: int,
    session: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user),
) -> HTMLResponse:
    """卦象页：主变卦对照 + AI 解读区（含已有解读则直接渲染）。"""
    if user is None:
        return _redirect_to_login(request)
    service = HistoryService(DivinationRepository(session))
    try:
        detail = service.get_detail(divination_id, user_id=user.id)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"存档数据损坏: {exc}") from exc
    if detail is None:
        raise HTTPException(status_code=404, detail=f"卦例 {divination_id} 不存在")

    return templates.TemplateResponse(
        request=request,
        name="chart.html",
        context={
            "detail": detail,
            "detail_json": detail.model_dump_json(),
            "divination_id": divination_id,
            "current_user": user,
            # 旧存档快照（升级前创建）无卦辞字段 → 按卦序号实时回填展示
            "original_guaci": detail.chart.original.guaci
            or guaci_of(detail.chart.original.kingwen_no),
            "changed_guaci": (
                detail.chart.changed.guaci
                or guaci_of(detail.chart.changed.kingwen_no)
            ) if detail.chart.changed else "",
        },
    )


@router.get("/hexagrams", response_class=HTMLResponse, summary="六十四卦查询页")
async def hexagrams_page(
    request: Request,
    user: Optional[User] = Depends(get_current_user),
) -> HTMLResponse:
    """六十四卦查询页：卦名搜索 + 手画六爻查询（交互由 app.js 完成）。"""
    if user is None:
        return _redirect_to_login(request)
    return templates.TemplateResponse(
        request=request,
        name="hexagrams.html",
        context={"current_user": user},
    )


@router.get("/history", response_class=HTMLResponse, summary="历史记录列表页")
async def history_page(
    request: Request,
    limit: int = 20,
    offset: int = 0,
    q: str = "",
    session: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user),
) -> HTMLResponse:
    """历史列表页：按时间倒序（仅当前登录用户的卦例，可按占问事项搜索）。"""
    if user is None:
        return _redirect_to_login(request)
    service = HistoryService(DivinationRepository(session))
    try:
        items, total = service.list_history(user_id=user.id, limit=limit, offset=offset, q=q)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"存档数据损坏: {exc}") from exc
    return templates.TemplateResponse(
        request=request,
        name="history.html",
        context={
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "q": q,
            "current_user": user,
        },
    )
