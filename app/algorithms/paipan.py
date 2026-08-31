"""排盘总编排：assemble_chart() 纯函数总入口。

流程：校验六爻 → 查主卦 → 纳甲装卦 → 六亲推装 → 世应定位 →
六神起排（按日干）→ 动爻变卦 → 组装 ChartResult。

可测试性：``now`` 参数可注入，「给定六爻 + 给定时间 → 确定排盘结果」。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.algorithms import ganzhi, najia, shiying
from app.algorithms.ganzhi import BEIJING_TZ
from app.algorithms.guaci import guaci_of
from app.algorithms.kingwen import HEXAGRAMS
from app.algorithms.liuqin import liuqin_of
from app.algorithms.liushen import assign_liushen
from app.algorithms.transform import has_moving_yao, to_changed_yaos
from app.models.schemas import (
    ChartMeta,
    ChartResult,
    Gua,
    Yao,
    YaoType,
)

__all__ = ["assemble_chart", "gua_key_of", "build_gua"]


def _validate_raw_yaos(raw_yaos: list[int]) -> list[YaoType]:
    """校验并转换原始六爻为 YaoType 列表（index0=初爻）。"""
    if len(raw_yaos) != 6:
        raise ValueError(f"六爻长度必须为 6（index0=初爻），收到 {len(raw_yaos)}")
    return [YaoType.from_value(v) for v in raw_yaos]


def gua_key_of(yao_types: list[YaoType]) -> int:
    """六爻 → 6 位二进制卦体键（阳=1，初爻=最低位）。"""
    if len(yao_types) != 6:
        raise ValueError(f"六爻长度必须为 6，收到 {len(yao_types)}")
    return sum((0 if t.is_yin() else 1) << i for i, t in enumerate(yao_types))


def build_gua(yao_types: list[YaoType], day_stem: str) -> Gua:
    """由六爻属性构建完整一卦（查表 + 纳甲 + 六亲 + 世应 + 六神）。

    Args:
        yao_types: 长度 6 的 YaoType 列表，index 0 = 初爻。
        day_stem: 起卦日干（用于六神起排；传空串则六神留空）。

    Returns:
        完整装卦的 Gua。
    """
    if len(yao_types) != 6:
        raise ValueError(f"六爻长度必须为 6，收到 {len(yao_types)}")
    gua_key = gua_key_of(yao_types)
    entry = HEXAGRAMS[gua_key]
    pairs = najia.assign(gua_key)
    shi, ying = shiying.shi_ying_of(gua_key)
    liushen = assign_liushen(day_stem) if day_stem else [""] * 6

    yaos: list[Yao] = []
    for i in range(6):
        stem, branch = pairs[i]
        yaos.append(
            Yao(
                position=i + 1,
                yao_type=yao_types[i],
                stem=stem,
                branch=branch,
                liuqin=liuqin_of(entry.palace_element, branch),
                liushen=liushen[i],
                is_shi=(i + 1 == shi),
                is_ying=(i + 1 == ying),
            )
        )
    return Gua(
        kingwen_no=entry.kingwen_no,
        name=entry.name,
        palace=entry.palace,
        palace_element=entry.palace_element,
        yaos=yaos,
        shi_pos=shi,
        ying_pos=ying,
        guaci=guaci_of(entry.kingwen_no),
    )


def assemble_chart(
    raw_yaos: list[int],
    question: str = "",
    method: str = "cast",
    now: Optional[datetime] = None,
) -> ChartResult:
    """排盘总入口（纯函数）。

    Args:
        raw_yaos: 长度 6 爻值列表，index 0 = 初爻，取值 ∈ {6,7,8,9}。
        question: 占问事项（可空）。
        method: "cast"（摇卦）或 "manual"（手动）。
        now: 起卦时间；None 则取当前北京时间。测试注入固定时间即得确定结果。

    Returns:
        ChartResult：主卦 + 变卦（静卦为 None）+ 元信息 + 原始六爻。

    Raises:
        ValueError: 六爻长度或取值非法、method 非法。
    """
    if method not in ("cast", "manual"):
        raise ValueError(f"method 必须为 cast/manual，收到 {method!r}")

    yao_types = _validate_raw_yaos(raw_yaos)

    if now is None:
        now = datetime.now(BEIJING_TZ)
    pillars = ganzhi.ganzhi_of(now)

    original = build_gua(yao_types, day_stem=pillars.day_stem)

    changed: Optional[Gua] = None
    if has_moving_yao(raw_yaos):
        changed_types = [YaoType.from_value(v) for v in to_changed_yaos(raw_yaos)]
        # 变卦六神与主卦相同（传统排盘习惯：六神不随变卦重排），此处留空由前端仅展示主卦六神
        changed = build_gua(changed_types, day_stem="")

    meta = ChartMeta(
        question=question,
        method=method,  # type: ignore[arg-type]
        created_at=now.isoformat(),
        day_ganzhi=pillars.day_ganzhi,
        month_ganzhi=pillars.month_ganzhi,
        year_ganzhi=pillars.year_ganzhi,
    )
    return ChartResult(
        original=original,
        changed=changed,
        meta=meta,
        raw_yaos=list(raw_yaos),
    )
