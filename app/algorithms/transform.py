"""变卦生成：动爻（老阳/老阴）阴阳互换，静爻不变。

- 老阳（9）→ 少阴（8）
- 老阴（6）→ 少阳（7）
- 少阳（7）/ 少阴（8）不变

无动爻（六爻全为 7/8）即为静卦，调用方应置 ``changed = None``。
"""
from __future__ import annotations

from app.models.schemas import VALID_YAO_VALUES, YaoType

# 动爻 → 变后的爻值
_MOVING_TRANSFORM: dict[int, int] = {
    int(YaoType.OLD_YANG): int(YaoType.YOUNG_YIN),  # 9 → 8
    int(YaoType.OLD_YIN): int(YaoType.YOUNG_YANG),  # 6 → 7
}


def to_changed_yaos(raw_yaos: list[int]) -> list[int]:
    """由原始六爻推变卦六爻。

    Args:
        raw_yaos: 长度 6 的爻值列表，index 0 = 初爻，取值 ∈ {6,7,8,9}。

    Returns:
        新的六爻列表（不修改入参）。

    Raises:
        ValueError: 长度或取值非法。
    """
    if len(raw_yaos) != 6:
        raise ValueError(f"六爻长度必须为 6，收到 {len(raw_yaos)}")
    for value in raw_yaos:
        if value not in VALID_YAO_VALUES:
            raise ValueError(f"非法爻值: {value!r}")
    return [_MOVING_TRANSFORM.get(value, value) for value in raw_yaos]


def has_moving_yao(raw_yaos: list[int]) -> bool:
    """判断是否含动爻（老阳/老阴）。"""
    return any(value in _MOVING_TRANSFORM for value in raw_yaos)
