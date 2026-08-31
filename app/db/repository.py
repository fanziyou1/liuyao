"""DivinationRepository：divinations 表 CRUD 收口（业务层不写裸 ORM 查询）。"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.db_models import Divination
from app.models.schemas import AIInterpretation

logger = logging.getLogger(__name__)

# 当前单用户 ID（P2 多用户预留）
DEFAULT_USER_ID = 1

# 北京时区（db 层不依赖 algorithms，本地定义）
_BEIJING_TZ = timezone(timedelta(hours=8))


def _now_iso() -> str:
    """当前 ISO8601 北京时间字符串。"""
    return datetime.now(_BEIJING_TZ).isoformat()


class DivinationRepository:
    """卦例仓储。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # 写
    # ------------------------------------------------------------------

    def create(self, record: Divination) -> Divination:
        """插入一条卦例并返回（含自增 id）。"""
        self.session.add(record)
        self.session.commit()
        self.session.refresh(record)
        return record

    def update_interpretation(self, divination_id: int, interp: AIInterpretation) -> Optional[Divination]:
        """更新某卦例的解读；旧版本 append 进 interpretation_history。

        Args:
            divination_id: 卦例 id。
            interp: 新解读。

        Returns:
            更新后的记录；id 不存在返回 None。
        """
        record = self.get_by_id(divination_id)
        if record is None:
            return None

        if record.interpretation_json:
            try:
                history = json.loads(record.interpretation_history or "[]")
            except json.JSONDecodeError:
                logger.warning("interpretation_history 损坏（id=%s），重建为数组", divination_id)
                history = []
            history.append(
                {
                    "interpretation": json.loads(record.interpretation_json),
                    "source": record.interpretation_source,
                    "archived_at": _now_iso(),
                }
            )
            record.interpretation_history = json.dumps(history, ensure_ascii=False)

        record.interpretation_json = interp.model_dump_json()
        record.interpretation_source = interp.source
        record.updated_at = _now_iso()
        self.session.commit()
        self.session.refresh(record)
        return record

    # ------------------------------------------------------------------
    # 读
    # ------------------------------------------------------------------

    def get_by_id(self, divination_id: int, user_id: int = DEFAULT_USER_ID) -> Optional[Divination]:
        """按 id（+user_id 隔离）取单条记录。"""
        stmt = select(Divination).where(
            Divination.id == divination_id,
            Divination.user_id == user_id,
        )
        return self.session.scalar(stmt)

    def list(
        self,
        user_id: int = DEFAULT_USER_ID,
        limit: int = 20,
        offset: int = 0,
        q: str = "",
    ) -> tuple[list[Divination], int]:
        """按创建时间倒序分页查询（可按占问事项关键词过滤）。

        Args:
            user_id: 归属用户。
            limit / offset: 分页参数。
            q: 占问事项关键词（子串包含匹配）；空串不过滤。

        Returns:
            (记录列表, 命中总条数)。
        """
        conditions = [Divination.user_id == user_id]
        keyword = (q or "").strip()
        if keyword:
            conditions.append(Divination.question.contains(keyword))
        stmt = (
            select(Divination)
            .where(*conditions)
            .order_by(Divination.created_at.desc(), Divination.id.desc())
            .limit(limit)
            .offset(offset)
        )
        records = list(self.session.scalars(stmt))
        count_stmt = select(func.count()).select_from(Divination).where(*conditions)
        total = int(self.session.scalar(count_stmt) or 0)
        return records, total
