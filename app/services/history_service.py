"""HistoryService：历史列表与详情查询（只读编排）。

性能要点：

- ``list_history`` 只需卦名与有无变卦，故用 ``json.loads`` 轻量提取
  代替整份 ``ChartResult`` 的 Pydantic 反序列化（大 JSON 全量校验是
  历史列表页的主要瓶颈）；数据损坏仍抛 ``ValueError`` 保持 422 语义不变。
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from app.db.repository import DEFAULT_USER_ID, DivinationRepository
from app.models.schemas import (
    AIInterpretation,
    ArchivedInterpretation,
    ChartResult,
    DivinationDetail,
    HistoryItem,
)

logger = logging.getLogger(__name__)


def _parse_history_archives(raw: Optional[str]) -> list[ArchivedInterpretation]:
    """解析 interpretation_history JSON 为归档模型列表（损坏时返回空并告警）。"""
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("history 不是数组")
        return [ArchivedInterpretation.model_validate(item) for item in data]
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning("interpretation_history 损坏，详情页忽略该字段: %s", exc)
        return []


class HistoryService:
    """历史记录查询服务。"""

    def __init__(self, repo: DivinationRepository) -> None:
        self.repo = repo

    def list_history(
        self,
        limit: int = 20,
        offset: int = 0,
        user_id: int = DEFAULT_USER_ID,
        q: str = "",
    ) -> tuple[list[HistoryItem], int]:
        """按时间倒序分页查询历史卦例（可按占问事项关键词过滤）。

        Args:
            q: 占问事项关键词（子串匹配，不区分大小写由 SQLite LIKE 默认
               仅对 ASCII 生效；中文按精确子串）。空串表示不过滤。

        Returns:
            (HistoryItem 列表, 命中总条数)。

        Raises:
            ValueError: 某条存档 chart_json 损坏（路由层转 422）。
        """
        records, total = self.repo.list(user_id=user_id, limit=limit, offset=offset, q=q)
        items: list[HistoryItem] = []
        for record in records:
            # 轻量提取：仅取卦名与变卦标记，避免整份排盘快照的 Pydantic 全量校验
            try:
                chart_data = json.loads(record.chart_json)
                gua_name = chart_data["original"]["name"]
                has_changed = chart_data.get("changed") is not None
            except (json.JSONDecodeError, KeyError, TypeError) as exc:
                raise ValueError(f"存档数据损坏（id={record.id}）: {exc}") from exc
            items.append(
                HistoryItem(
                    id=record.id,
                    question=record.question,
                    gua_name=gua_name,
                    has_changed=has_changed,
                    interpretation_source=record.interpretation_source,
                    created_at=record.created_at,
                )
            )
        return items, total

    def get_detail(self, divination_id: int, user_id: int = DEFAULT_USER_ID) -> Optional[DivinationDetail]:
        """查询单条卦例详情（排盘快照 + 当前解读 + 历版解读归档）。

        Returns:
            DivinationDetail；不存在返回 None。

        Raises:
            ValueError: 存档 JSON 损坏（路由层转 422）。
        """
        record = self.repo.get_by_id(divination_id, user_id=user_id)
        if record is None:
            return None

        chart = ChartResult.model_validate_json(record.chart_json)
        interpretation: Optional[AIInterpretation] = None
        if record.interpretation_json:
            interpretation = AIInterpretation.model_validate_json(record.interpretation_json)
        return DivinationDetail(
            id=record.id,
            chart=chart,
            interpretation=interpretation,
            interpretation_history=_parse_history_archives(record.interpretation_history),
        )
