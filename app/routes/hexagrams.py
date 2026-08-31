"""REST API 路由：/api/hexagrams*（六十四卦查询）。

- ``GET /api/hexagrams?q=``        卦名搜索（q 为空返回全部 64 卦）
- ``GET /api/hexagrams/lookup?lines=0,1,...``  手画六爻查询（index0=初爻，阳=1）
- ``GET /api/hexagrams/{kingwen_no}``          按《周易》卦序号查询详情

统一响应包裹 ``{code, data, message}``；参数非法 422、序号越界 404。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.models.db_models import User
from app.models.schemas import ApiResponse
from app.routes.auth import require_user
from app.services.hexagram_service import (
    get_by_kingwen_no,
    lookup_by_lines,
    search_hexagrams,
)

router = APIRouter(prefix="/api/hexagrams", tags=["hexagrams"])


@router.get("", response_model=ApiResponse, summary="六十四卦列表 / 按卦名搜索")
async def list_hexagrams(
    q: str = Query(default="", max_length=20, description="卦名关键词，如 乾 / 大有 / 天风"),
    user: User = Depends(require_user),
) -> ApiResponse:
    """GET /api/hexagrams?q=乾：子串匹配卦名；q 为空白返回全部 64 卦（按卦序升序）。"""
    items = search_hexagrams(q)
    return ApiResponse(
        data={"items": [item.model_dump() for item in items], "total": len(items)}
    )


@router.get("/lookup", response_model=ApiResponse, summary="按手画六爻查询卦象")
async def lookup_hexagram(
    lines: str = Query(
        description="六个 0/1 逗号分隔（index0=初爻，阳=1、阴=0），如 1,0,1,0,1,0",
        pattern=r"^[01](,[01]){5}$",
    ),
    user: User = Depends(require_user),
) -> ApiResponse:
    """GET /api/hexagrams/lookup?lines=1,1,1,1,1,1 → 乾为天（含纳甲/六亲/世应）。"""
    parsed = [int(part) for part in lines.split(",")]
    try:
        detail = lookup_by_lines(parsed)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ApiResponse(data=detail.model_dump())


@router.get("/{kingwen_no}", response_model=ApiResponse, summary="按卦序号查询卦象详情")
async def get_hexagram(
    kingwen_no: int,
    user: User = Depends(require_user),
) -> ApiResponse:
    """GET /api/hexagrams/1 → 乾为天详情；序号越界 404。"""
    if not 1 <= kingwen_no <= 64:
        raise HTTPException(status_code=404, detail=f"卦序号必须在 1~64，收到 {kingwen_no}")
    detail = get_by_kingwen_no(kingwen_no)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"卦序号 {kingwen_no} 不存在")
    return ApiResponse(data=detail.model_dump())
