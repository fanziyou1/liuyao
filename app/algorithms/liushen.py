"""六神起排：按起卦当日天干定初爻六神，沿固定顺序顺排六位。

规则（PRD §8 / 架构 §4.5）：

- 甲乙日起青龙
- 丙丁日起朱雀
- 戊日起勾陈
- 己日起螣蛇
- 庚辛日起白虎
- 壬癸日起玄武

顺序：青龙、朱雀、勾陈、螣蛇、白虎、玄武（初爻 → 上爻循环顺排）。
"""
from __future__ import annotations

# 初爻 → 上爻固定顺序
LIUSHEN_ORDER: list[str] = ["青龙", "朱雀", "勾陈", "螣蛇", "白虎", "玄武"]

# 日干 → 初爻六神
DAY_STEM_START: dict[str, str] = {
    "甲": "青龙", "乙": "青龙",
    "丙": "朱雀", "丁": "朱雀",
    "戊": "勾陈",
    "己": "螣蛇",
    "庚": "白虎", "辛": "白虎",
    "壬": "玄武", "癸": "玄武",
}


def assign_liushen(day_stem: str) -> list[str]:
    """按日干起排六神。

    Args:
        day_stem: 日柱天干（单字，如 "甲"）。

    Returns:
        长度 6 的六神列表，index 0 = 初爻。

    Raises:
        ValueError: 天干非法。
    """
    if day_stem not in DAY_STEM_START:
        raise ValueError(f"非法日干: {day_stem!r}")
    start = LIUSHEN_ORDER.index(DAY_STEM_START[day_stem])
    return [LIUSHEN_ORDER[(start + i) % 6] for i in range(6)]
