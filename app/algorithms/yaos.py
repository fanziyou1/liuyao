"""摇卦随机算法（三枚铜钱法）。

规则（PRD §8）：

- 三背 = 老阳（9，动爻），概率 1/8
- 三字 = 老阴（6，动爻），概率 1/8
- 一背两字 = 少阳（7），概率 3/8
- 两背一字 = 少阴（8），概率 3/8

可测试性：``rng`` 显式注入 ``random.Random``，固定种子即得确定序列；
不注入时使用 ``random.SystemRandom``（密码学随机）。
"""
from __future__ import annotations

import random
from typing import Optional

from app.models.schemas import YaoType

# 默认随机源：SystemRandom（非确定，适合真实摇卦）
_DEFAULT_RNG = random.SystemRandom()


def cast_single_yao(rng: Optional[random.Random] = None) -> YaoType:
    """掷三枚铜钱得一爻。

    每枚铜钱独立 50% 概率出现「背」（阳面）；按背面枚数映射爻值：

    - 3 背 → 老阳 9
    - 0 背（三字）→ 老阴 6
    - 1 背 → 少阳 7
    - 2 背 → 少阴 8

    Args:
        rng: 可注入的随机源（测试时用 ``random.Random(seed)`` 复现）。

    Returns:
        该爻的 YaoType。
    """
    generator = rng if rng is not None else _DEFAULT_RNG
    backs = sum(1 for _ in range(3) if generator.random() < 0.5)
    if backs == 3:
        return YaoType.OLD_YANG
    if backs == 0:
        return YaoType.OLD_YIN
    if backs == 1:
        return YaoType.YOUNG_YANG
    return YaoType.YOUNG_YIN


def cast_six_yaos(rng: Optional[random.Random] = None) -> list[int]:
    """摇六次得完整六爻（初爻 → 上爻）。

    Args:
        rng: 可注入随机源；为 None 时用 SystemRandom。

    Returns:
        长度 6 的爻值列表，index 0 = 初爻，取值 ∈ {6,7,8,9}。
    """
    return [int(cast_single_yao(rng)) for _ in range(6)]


def flip_coins(rng: Optional[random.Random] = None) -> list[bool]:
    """掷三枚铜钱的原始结果（供前端动画展示用）。

    Returns:
        长度 3 的布尔列表，True = 背（阳面）。
    """
    generator = rng if rng is not None else _DEFAULT_RNG
    return [generator.random() < 0.5 for _ in range(3)]


def yao_from_coins(coins: list[bool]) -> YaoType:
    """由三枚铜钱正反结果推爻值。

    Args:
        coins: 长度 3 的布尔列表，True = 背。

    Raises:
        ValueError: 铜钱数量不为 3。
    """
    if len(coins) != 3:
        raise ValueError(f"铜钱数量必须为 3，收到 {len(coins)}")
    backs = sum(1 for c in coins if c)
    if backs == 3:
        return YaoType.OLD_YANG
    if backs == 0:
        return YaoType.OLD_YIN
    if backs == 1:
        return YaoType.YOUNG_YANG
    return YaoType.YOUNG_YIN
