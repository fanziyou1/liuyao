"""世应定位。

世爻位直接取 ``kingwen.HEXAGRAMS[key].shi_pos``（静态表录入）；
应爻与世爻相隔三位（隔二爻）：1↔4、2↔5、3↔6。
"""
from __future__ import annotations

from app.algorithms.kingwen import HEXAGRAMS


def ying_pos_of(shi_pos: int) -> int:
    """由世爻位推应爻位（世应相隔三位）。

    Args:
        shi_pos: 世爻位 1~6。

    Returns:
        应爻位 1~6。

    Raises:
        ValueError: 世爻位越界。
    """
    if not 1 <= shi_pos <= 6:
        raise ValueError(f"世爻位必须在 1~6，收到 {shi_pos}")
    return shi_pos + 3 if shi_pos <= 3 else shi_pos - 3


def shi_ying_of(gua_key: int) -> tuple[int, int]:
    """查表得某卦的 (世爻位, 应爻位)。

    Args:
        gua_key: 初爻为最低位的 6 位二进制卦体（0~63）。

    Raises:
        ValueError: 卦键越界。
    """
    if not 0 <= gua_key <= 63:
        raise ValueError(f"gua_key 必须在 0~63 之间，收到 {gua_key}")
    shi = HEXAGRAMS[gua_key].shi_pos
    return shi, ying_pos_of(shi)
