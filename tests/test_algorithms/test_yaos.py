"""摇卦随机算法测试（三枚铜钱法）。

被测模块：``app.algorithms.yaos``。

覆盖点：

- 四种爻型映射（三背老阳 9 / 三字老阴 6 / 一背两字少阳 7 / 两背一字少阴 8）；
- ``yao_from_coins`` 参数化全 8 种铜钱组合；
- 固定种子注入 rng → 确定性输出（同一 seed 两次摇卦结果一致）；
- 摇卦六爻：长度恒 6、取值 ∈ {6,7,8,9}、初爻在上爻之前生成；
- 概率分布统计（大样本：老阳/老阴各 1/8、少阳/少阴各 3/8）；
- 非法输入校验（铜钱数量不为 3）。
"""
from __future__ import annotations

import random

import pytest

from app.algorithms.yaos import (
    cast_single_yao,
    cast_six_yaos,
    flip_coins,
    yao_from_coins,
)
from app.models.schemas import YaoType

# random.Random(42) 的已验证确定序列（自初爻至上爻）
_SEED42_SEQUENCE = [8, 7, 8, 8, 8, 7]


class TestYaoFromCoins:
    """三枚铜钱组合 → 爻值映射（全 8 种组合参数化）。"""

    @pytest.mark.parametrize(
        "coins,expected",
        [
            ([True, True, True], YaoType.OLD_YANG),    # 三背 → 老阳 9
            ([False, False, False], YaoType.OLD_YIN),  # 三字 → 老阴 6
            ([True, False, False], YaoType.YOUNG_YANG),   # 一背两字 → 少阳 7
            ([False, True, False], YaoType.YOUNG_YANG),
            ([False, False, True], YaoType.YOUNG_YANG),
            ([False, True, True], YaoType.YOUNG_YIN),  # 两背一字 → 少阴 8
            ([True, False, True], YaoType.YOUNG_YIN),
            ([True, True, False], YaoType.YOUNG_YIN),
        ],
        ids=[
            "三背-老阳9",
            "三字-老阴6",
            "背字字-少阳7",
            "字背字-少阳7",
            "字字背-少阳7",
            "字背背-少阴8",
            "背字背-少阴8",
            "背背字-少阴8",
        ],
    )
    def test_coin_combination_maps_to_yao(self, coins, expected):
        assert yao_from_coins(coins) == expected

    @pytest.mark.parametrize("bad_coins", [[], [True], [True, False], [True] * 4])
    def test_invalid_coin_count_raises(self, bad_coins):
        """铜钱数量不为 3 必须抛 ValueError。"""
        with pytest.raises(ValueError, match="铜钱数量"):
            yao_from_coins(bad_coins)


class TestYaoTypeSemantics:
    """爻型语义（阴阳 / 动静 / 标签）。"""

    @pytest.mark.parametrize(
        "yao_type,is_yin,is_moving,label",
        [
            (YaoType.OLD_YANG, False, True, "老阳"),
            (YaoType.YOUNG_YANG, False, False, "少阳"),
            (YaoType.OLD_YIN, True, True, "老阴"),
            (YaoType.YOUNG_YIN, True, False, "少阴"),
        ],
    )
    def test_semantics(self, yao_type, is_yin, is_moving, label):
        assert yao_type.is_yin() == is_yin
        assert yao_type.is_moving() == is_moving
        assert yao_type.label() == label

    def test_from_value_rejects_invalid(self):
        """非法爻值必须抛 ValueError。"""
        with pytest.raises(ValueError):
            YaoType.from_value(5)
        with pytest.raises(ValueError):
            YaoType.from_value(10)


class TestCastDeterminism:
    """rng 注入 → 确定性摇卦。"""

    def test_fixed_seed_gives_known_sequence(self):
        """固定种子 42 的摇卦序列必须与已验证值一致。"""
        assert cast_six_yaos(random.Random(42)) == _SEED42_SEQUENCE

    def test_same_seed_same_result(self):
        """同一种子两次摇卦结果必须一致（可复现性）。"""
        assert cast_six_yaos(random.Random(7)) == cast_six_yaos(random.Random(7))

    def test_result_shape(self):
        """摇卦结果：长度 6、取值合法、顺序自初爻至上爻。"""
        yaos = cast_six_yaos(random.Random(123))
        assert len(yaos) == 6
        assert all(v in (6, 7, 8, 9) for v in yaos)

    def test_different_seeds_can_differ(self):
        """不同种子的两次摇卦序列允许不同（随机性健全性抽查）。"""
        results = {tuple(cast_six_yaos(random.Random(s))) for s in range(50)}
        assert len(results) > 1, "50 个不同种子应产生不止一种序列"


class TestProbabilityDistribution:
    """大样本概率统计：1/8 / 1/8 / 3/8 / 3/8。"""

    N = 60_000

    def test_single_yao_distribution(self):
        """单爻 6 万次投掷，四种爻型频率应在理论值 ±1% 内。"""
        rng = random.Random(20240101)
        counts = {YaoType.OLD_YANG: 0, YaoType.OLD_YIN: 0, YaoType.YOUNG_YANG: 0, YaoType.YOUNG_YIN: 0}
        for _ in range(self.N):
            counts[cast_single_yao(rng)] += 1

        expected = {
            YaoType.OLD_YANG: 0.125,
            YaoType.OLD_YIN: 0.125,
            YaoType.YOUNG_YANG: 0.375,
            YaoType.YOUNG_YIN: 0.375,
        }
        for yao_type, prob in expected.items():
            freq = counts[yao_type] / self.N
            assert abs(freq - prob) < 0.01, (
                f"{yao_type.label()} 频率 {freq:.4f} 偏离理论值 {prob}"
            )

    def test_flip_coins_shape(self):
        """flip_coins 返回 3 个布尔（供前端动画）。"""
        coins = flip_coins(random.Random(1))
        assert len(coins) == 3
        assert all(isinstance(c, bool) for c in coins)
