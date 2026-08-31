"""纳甲装卦：按八经卦（内卦/外卦）查表配天干地支。

算法：每卦 = 下卦（bit0~bit2）+ 上卦（bit3~bit5），分别查
``kingwen.TRIGRAMS`` 表取天干与自下而上的地支序列。

黄金样本：乾为天六爻自下而上应为
甲子 / 甲寅 / 甲辰 / 壬午 / 壬申 / 壬戌。
"""
from __future__ import annotations

from app.algorithms.kingwen import TRIGRAMS


def trigram_key_of(lines: list[int]) -> int:
    """由 3 个爻的阴阳 bit（index0=底爻）计算八经卦键。

    键约定（与 kingwen.TRIGRAMS 一致）：
    ``key = bottom << 2 | middle << 1 | top``。

    Args:
        lines: 长度 3 的 0/1 列表，index 0 = 底爻。

    Raises:
        ValueError: 长度不为 3 或取值非 0/1。
    """
    if len(lines) != 3:
        raise ValueError(f"经卦必须 3 爻，收到 {len(lines)}")
    for bit in lines:
        if bit not in (0, 1):
            raise ValueError(f"爻 bit 必须为 0/1，收到 {bit!r}")
    return (lines[0] << 2) | (lines[1] << 1) | lines[2]


def assign(gua_key: int) -> list[tuple[str, str]]:
    """对 6 位二进制卦体执行纳甲装卦。

    Args:
        gua_key: 初爻为最低位的 6 位二进制整数（0~63）。

    Returns:
        长度 6 的 ``(stem, branch)`` 列表，index 0 = 初爻。
        例：乾卦（63）→ [("甲","子"), ("甲","寅"), ("甲","辰"),
                          ("壬","午"), ("壬","申"), ("壬","戌")]。

    Raises:
        ValueError: gua_key 越界。
    """
    if not 0 <= gua_key <= 63:
        raise ValueError(f"gua_key 必须在 0~63 之间，收到 {gua_key}")

    bits = [(gua_key >> i) & 1 for i in range(6)]  # index0=初爻
    lower_key = trigram_key_of(bits[0:3])
    upper_key = trigram_key_of(bits[3:6])

    lower = TRIGRAMS[lower_key]
    upper = TRIGRAMS[upper_key]

    result: list[tuple[str, str]] = []
    # 内卦三爻（初、二、三）：干取内卦干，支自下而上
    for i in range(3):
        result.append((lower.stem_inner, lower.branches_inner[i]))
    # 外卦三爻（四、五、上）：干取外卦干，支自下而上
    for i in range(3):
        result.append((upper.stem_outer, upper.branches_outer[i]))
    return result
