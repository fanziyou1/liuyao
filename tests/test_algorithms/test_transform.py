"""变卦生成测试（动爻阴阳互换）。

被测模块：``app.algorithms.transform``。

覆盖点：

- 老阳 9 → 少阴 8、老阴 6 → 少阳 7、静爻 7/8 不变（参数化）；
- 混合动爻卦的完整变卦六爻；
- 不修改入参（纯函数副作用检查）；
- 静卦判定 ``has_moving_yao``；
- 非法输入（长度 / 取值）抛错。
"""
from __future__ import annotations

import pytest

from app.algorithms.transform import has_moving_yao, to_changed_yaos


class TestToChangedYaos:
    """动爻变爻映射。"""

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ([9, 9, 9, 9, 9, 9], [8, 8, 8, 8, 8, 8]),  # 全老阳 → 全少阴（乾之坤）
            ([6, 6, 6, 6, 6, 6], [7, 7, 7, 7, 7, 7]),  # 全老阴 → 全少阳
            ([7, 7, 7, 7, 7, 7], [7, 7, 7, 7, 7, 7]),  # 静卦不变
            ([8, 8, 8, 8, 8, 8], [8, 8, 8, 8, 8, 8]),  # 静卦不变
            ([9, 7, 7, 7, 7, 7], [8, 7, 7, 7, 7, 7]),  # 初爻老阳动（乾之姤）
            ([7, 7, 7, 7, 7, 9], [7, 7, 7, 7, 7, 8]),  # 上爻老阳动
            ([6, 7, 8, 9, 6, 7], [7, 7, 8, 8, 7, 7]),  # 混合动爻
            ([9, 6, 9, 6, 9, 6], [8, 7, 8, 7, 8, 7]),  # 动静交替
        ],
        ids=[
            "全老阳", "全老阴", "全少阳静卦", "全少阴静卦",
            "初爻老阳动", "上爻老阳动", "混合动爻", "老阳老阴交替",
        ],
    )
    def test_transform(self, raw, expected):
        assert to_changed_yaos(raw) == expected

    def test_input_not_mutated(self):
        """纯函数：不修改入参列表。"""
        raw = [9, 7, 8, 6, 7, 8]
        original = list(raw)
        to_changed_yaos(raw)
        assert raw == original

    @pytest.mark.parametrize(
        "bad_raw",
        [[], [9, 9, 9], [7] * 5, [7] * 7, [6, 7, 8, 9, 5, 7], [6, 7, 8, 9, 10, 7]],
        ids=["空", "长度3", "长度5", "长度7", "含非法值5", "含非法值10"],
    )
    def test_invalid_input_raises(self, bad_raw):
        with pytest.raises(ValueError):
            to_changed_yaos(bad_raw)


class TestHasMovingYao:
    """动爻判定。"""

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ([7, 8, 8, 7, 8, 7], False),   # 静卦
            ([8, 8, 8, 8, 8, 8], False),   # 全静
            ([9, 8, 8, 7, 8, 7], True),   # 单老阳
            ([6, 8, 8, 7, 8, 7], True),   # 单老阴
            ([9, 6, 7, 8, 9, 6], True),   # 多动爻
            ([9, 9, 9, 9, 9, 9], True),   # 全动
        ],
    )
    def test_has_moving(self, raw, expected):
        assert has_moving_yao(raw) is expected
