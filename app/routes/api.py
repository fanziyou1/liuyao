"""REST API 路由：/api/divinations*。

统一响应包裹 ``{code, data, message}``（code=0 成功）；
HTTP 状态码语义化（201/200/404/422）。

AI 解读端点铁律：任何异常最终都返回 200 + 降级解读，永不 5xx。
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.repository import DivinationRepository
from app.models.db_models import User
from app.models.schemas import (
    ApiResponse,
    CreateDivinationRequest,
    DivinationCreated,
    DivinationDetail,
    InterpretationProvider,
)
from app.routes.auth import require_user
from app.services.divination_service import DivinationService
from app.services.history_service import HistoryService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["divinations"])


def get_provider(request: Request) -> InterpretationProvider:
    """从 app.state 取解读 Provider（测试可整体替换）。"""
    return request.app.state.interpretation_provider


def _build_service(
    session: Session, provider: InterpretationProvider
) -> DivinationService:
    return DivinationService(DivinationRepository(session), provider)


@router.post(
    "/divinations",
    response_model=ApiResponse,
    status_code=status.HTTP_201_CREATED,
    summary="起卦：摇卦（服务端随机）或手动录卦 → 排盘并存档",
)
async def create_divination(
    request: CreateDivinationRequest,
    session: Session = Depends(get_db),
    provider: InterpretationProvider = Depends(get_provider),
    user: User = Depends(require_user),
) -> ApiResponse:
    """POST /api/divinations：method=cast 时服务端摇卦；manual 需带 yaos。"""
    service = _build_service(session, provider)
    try:
        created: DivinationCreated = await service.create_divination(request, user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ApiResponse(data=created.model_dump())


@router.get("/divinations", response_model=ApiResponse, summary="历史列表（分页，可按占问事项搜索）")
async def list_divinations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    q: str = Query(default="", max_length=100, description="占问事项关键词（子串匹配）"),
    session: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> ApiResponse:
    """GET /api/divinations?limit=20&offset=0&q=工作。"""
    service = HistoryService(DivinationRepository(session))
    try:
        items, total = service.list_history(user_id=user.id, limit=limit, offset=offset, q=q)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"存档数据损坏: {exc}") from exc
    return ApiResponse(
        data={
            "items": [item.model_dump() for item in items],
            "total": total,
        }
    )


@router.get("/divinations/{divination_id}", response_model=ApiResponse, summary="卦例详情")
async def get_divination(
    divination_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> ApiResponse:
    """GET /api/divinations/{id}：排盘快照 + 当前解读。"""
    service = HistoryService(DivinationRepository(session))
    try:
        detail: DivinationDetail | None = service.get_detail(divination_id, user_id=user.id)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"存档数据损坏: {exc}") from exc
    if detail is None:
        raise HTTPException(status_code=404, detail=f"卦例 {divination_id} 不存在")
    return ApiResponse(data=detail.model_dump())


@router.post(
    "/divinations/{divination_id}/interpret",
    response_model=ApiResponse,
    summary="生成/重新生成 AI 解读（永不 5xx）",
)
async def interpret_divination(
    divination_id: int,
    force: bool = Query(default=False, description="True 时旧解读入 history 后重新生成"),
    session: Session = Depends(get_db),
    provider: InterpretationProvider = Depends(get_provider),
    user: User = Depends(require_user),
) -> ApiResponse:
    """POST /api/divinations/{id}/interpret?force=false。

    AI 全链路（超时/重试/校验/降级）已在 service 层兜底；
    本端点对任何残余异常再做一层保险，返回降级解读而非 5xx。
    """
    service = _build_service(session, provider)
    try:
        interpretation = await service.interpret_divination(
            divination_id, force=force, user_id=user.id
        )
    except (ValueError, ValidationError) as exc:
        # 存档数据损坏属数据错误，返回 422（架构 §3.2 约定）
        raise HTTPException(status_code=422, detail=f"存档数据损坏: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - AI 永不 5xx 的最后防线
        logger.exception("interpret 端点出现未预期异常（id=%s）", divination_id)
        from app.services.ai.fallback import static_fallback

        return ApiResponse(
            message="解读服务异常，已返回静态兜底解读",
            data={"interpretation": static_fallback(None).model_dump()},
        )

    if interpretation is None:
        raise HTTPException(status_code=404, detail=f"卦例 {divination_id} 不存在")
    return ApiResponse(data={"interpretation": interpretation.model_dump()})


# ---------------------------------------------------------------------------
# 卦例导出（纯文本，供下载/分享）
# ---------------------------------------------------------------------------

_YAO_POSITION_NAMES = ["初爻", "二爻", "三爻", "四爻", "五爻", "上爻"]
_METHOD_LABELS = {"cast": "摇卦", "manual": "手动录卦"}


def _render_gua_text(gua, marks: bool = True) -> list[str]:
    """把一卦六爻渲染为文本行（自上爻至初爻）。"""
    lines: list[str] = []
    for i in range(5, -1, -1):
        yao = gua.yaos[i]
        symbol = "▅▅ ▅▅" if yao.yao_type.is_yin() else "▅▅▅▅▅"
        parts = [
            _YAO_POSITION_NAMES[i],
            yao.liushen or "　",
            yao.liuqin or "　",
            f"{yao.stem}{yao.branch}",
            "世" if yao.is_shi else ("应" if yao.is_ying else "　"),
            symbol,
        ]
        if marks and yao.is_moving:
            parts.append("○动" if yao.yao_type == 9 else "✕动")
        lines.append("  " + "  ".join(parts))
    return lines


def _render_export_text(detail: DivinationDetail) -> str:
    """把卦例详情渲染为纯文本（导出格式；旧存档缺卦辞时按卦序号回填）。"""
    from app.algorithms.guaci import guaci_of

    chart = detail.chart
    meta = chart.meta
    original = chart.original
    lines: list[str] = []
    lines.append(f"六爻卦例 #{detail.id}")
    lines.append("=" * 40)
    if meta.question:
        lines.append(f"占问事项：{meta.question}")
    lines.append(f"起卦方式：{_METHOD_LABELS.get(meta.method, meta.method)}")
    lines.append(f"起卦时间：{meta.created_at}")
    lines.append(f"四柱干支：{meta.year_ganzhi}年 {meta.month_ganzhi}月 {meta.day_ganzhi}日")
    lines.append("")
    lines.append(
        f"主卦：{original.name}（{original.palace}宫·{original.palace_element}，"
        f"世爻{original.shi_pos} 应爻{original.ying_pos}）"
    )
    original_guaci = original.guaci or guaci_of(original.kingwen_no)
    if original_guaci:
        lines.append(f"卦辞：{original_guaci}")
    lines.extend(_render_gua_text(original))
    if chart.changed:
        changed = chart.changed
        lines.append("")
        lines.append(f"变卦：{changed.name}（{changed.palace}宫·{changed.palace_element}）")
        changed_guaci = changed.guaci or guaci_of(changed.kingwen_no)
        if changed_guaci:
            lines.append(f"卦辞：{changed_guaci}")
        lines.extend(_render_gua_text(changed, marks=False))
    else:
        lines.append("")
        lines.append("无动爻，为静卦。")
    if detail.interpretation:
        interp = detail.interpretation
        source_label = "AI 解读" if interp.source == "ai" else "规则引擎降级解读"
        lines.append("")
        lines.append(f"解读（{source_label}）：")
        lines.append(f"  卦象总述：{interp.summary}")
        lines.append(f"  用神分析：{interp.yongshen_analysis}")
        lines.append(f"  旺衰判断：{interp.wangshuai}")
        for d in interp.dimensions:
            lines.append(f"  [{d.dimension}] {d.verdict}")
        for j, advice in enumerate(interp.advice, 1):
            lines.append(f"  建议{j}：{advice}")
    lines.append("")
    lines.append("—— 由六爻占卜 Web 应用导出 ——")
    return "\n".join(lines)


@router.get(
    "/divinations/{divination_id}/export",
    response_class=PlainTextResponse,
    summary="导出卦例为纯文本（下载）",
)
async def export_divination(
    divination_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> PlainTextResponse:
    """GET /api/divinations/{id}/export → text/plain（Content-Disposition 附件下载）。"""
    service = HistoryService(DivinationRepository(session))
    try:
        detail = service.get_detail(divination_id, user_id=user.id)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"存档数据损坏: {exc}") from exc
    if detail is None:
        raise HTTPException(status_code=404, detail=f"卦例 {divination_id} 不存在")
    return PlainTextResponse(
        content=_render_export_text(detail),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="liuyao-{divination_id}.txt"'
        },
    )
