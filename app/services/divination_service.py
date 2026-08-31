"""DivinationService：起卦 → 排盘 → 存档 → 解读 的业务编排。

- 依赖经构造函数注入：``repo``（Repository）与 ``provider``
  （InterpretationProvider 协议，AI 或降级实现皆可）；
- ``interpret_divination`` 支持幂等（已有解读直接返回）与
  ``force=True`` 强制重新生成（旧版本入 history）。
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from app.algorithms.ganzhi import BEIJING_TZ
from app.algorithms.paipan import assemble_chart
from app.algorithms.yaos import cast_six_yaos
from app.db.repository import DEFAULT_USER_ID, DivinationRepository
from app.models.db_models import Divination
from app.models.schemas import (
    AIInterpretation,
    ChartResult,
    CreateDivinationRequest,
    DivinationCreated,
    InterpretationProvider,
)
from datetime import datetime

logger = logging.getLogger(__name__)


class DivinationService:
    """起卦与解读编排服务。"""

    def __init__(self, repo: DivinationRepository, provider: InterpretationProvider) -> None:
        self.repo = repo
        self.provider = provider

    async def create_divination(
        self, request: CreateDivinationRequest, user_id: int = DEFAULT_USER_ID
    ) -> DivinationCreated:
        """起卦并排盘存档。

        Args:
            request: method=cast 服务端摇卦；method=manual 使用 request.yaos。
            user_id: 归属用户（登录态传入，历史按用户隔离）。

        Returns:
            DivinationCreated（新记录 id + 完整排盘）。

        Raises:
            ValueError: 手动录卦数据非法（已由 Pydantic 前置校验，此处兜底）。
        """
        if request.method == "cast":
            raw_yaos = cast_six_yaos()
        else:
            if request.yaos is None:
                raise ValueError("method=manual 时 yaos 必填")
            raw_yaos = list(request.yaos)

        now = datetime.now(BEIJING_TZ)
        chart = assemble_chart(raw_yaos, question=request.question, method=request.method, now=now)

        record = Divination(
            user_id=user_id,
            question=request.question,
            method=request.method,
            yaos_json=json.dumps(raw_yaos),
            chart_json=chart.model_dump_json(),
            created_at=chart.meta.created_at,
            updated_at=chart.meta.created_at,
        )
        record = self.repo.create(record)
        logger.info("新卦例已存档 id=%s 卦=%s", record.id, chart.original.name)
        return DivinationCreated(id=record.id, chart=chart)

    async def interpret_divination(
        self, divination_id: int, force: bool = False, user_id: int = DEFAULT_USER_ID
    ) -> Optional[AIInterpretation]:
        """生成（或返回既有）解读并落库。

        Args:
            divination_id: 卦例 id。
            force: True 时忽略既有解读强制重新生成（旧版入 history）。
            user_id: 归属用户（越权访问视为不存在）。

        Returns:
            解读结果；卦例不存在返回 None。

        Raises:
            ValueError: 存档的 chart_json / interpretation_json 损坏（路由层转 422）。
        """
        record = self.repo.get_by_id(divination_id, user_id=user_id)
        if record is None:
            return None

        if record.interpretation_json and not force:
            return AIInterpretation.model_validate_json(record.interpretation_json)

        chart = ChartResult.model_validate_json(record.chart_json)
        interpretation = await self.provider.interpret(chart)
        self.repo.update_interpretation(divination_id, interpretation)
        return interpretation
