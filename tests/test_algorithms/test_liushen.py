"""六神起排测试（按日干）。

被测模块：``app.algorithms.liushen``。

覆盖点：

- 十天干六个起点分支全参数化（甲乙青龙 / 丙丁朱雀 / 戊勾陈 /
  己螣蛇 / 庚辛白虎 / 壬癸玄武）；
- 沿固定顺序顺排六位（循环取模）；
- 非法日干抛错；
- 与排盘集成：日干来自 ganzhi（见 test_paipan / test_ganzhi）。
"""
from __future__ import annotations

import pytest

from app.algorithms.liushen import (
    DAY_STEM_START,
    LIUSHEN_ORDER,
    assign_liushen,
)

# 完整顺序（初爻 → 上爻）
_FULL_ORDER = ["青龙", "朱雀", "勾陈", "螣蛇", "白虎", "玄武"]


class TestAssignLiushen:
    """六神起排：日干定起点 + 顺排六位。"""

    @pytest.mark.parametrize(
        "day_stem,expected",
        [
            ("甲", ["青龙", "朱雀", "勾陈", "螣蛇", "白虎", "玄武"]),
            ("乙", ["青龙", "朱雀", "勾陈", "螣蛇", "白虎", "玄武"]),
            ("丙", ["朱雀", "勾陈", "螣蛇", "白虎", "玄武", "青龙"]),
            ("丁", ["朱雀", "勾陈", "螣蛇", "白虎", "玄武", "青龙"]),
            ("戊", ["勾陈", "螣蛇", "白虎", "玄武", "青龙", "朱雀"]),
            ("己", ["螣蛇", "白虎", "玄武", "青龙", "朱雀", "勾陈"]),
            ("庚", ["白虎", "玄武", "青龙", "朱雀", "勾陈", "螣蛇"]),
            ("辛", ["白虎", "玄武", "青龙", "朱雀", "勾陈", "螣蛇"]),
            ("壬", ["玄武", "青龙", "朱雀", "勾陈", "螣蛇", "白虎"]),
            ("癸", ["玄武", "青龙", "朱雀", "勾陈", "螣蛇", "白虎"]),
        ],
        ids=["甲日", "乙日", "丙日", "丁日", "戊日", "己日", "庚日", "辛日", "壬日", "癸日"],
    )
    def test_day_stem_starts(self, day_stem, expected):
        """十天干起点分支全覆盖。"""
        assert assign_liushen(day_stem) == expected

    @pytest.mark.parametrize("day_stem", list("甲乙丙丁戊己庚辛壬癸"))
    def test_result_contains_all_six(self, day_stem):
        """任一日干的六神结果都是六神的一个排列（不多不少）。"""
        result = assign_liushen(day_stem)
        assert len(result) == 6
        assert sorted(result) == sorted(_FULL_ORDER)

    @pytest.mark.parametrize("day_stem", list("甲乙丙丁戊己庚辛壬癸"))
    def test_first_yao_matches_day_stem_start(self, day_stem):
        """初爻六神必须等于 DAY_STEM_START 表指定起点。"""
        assert assign_liushen(day_stem)[0] == DAY_STEM_START[day_stem]

    @pytest.mark.parametrize(
        "bad_stem", ["", "子", "甲乙", "A", "乾", "10"],
    )
    def test_invalid_day_stem_raises(self, bad_stem):
        with pytest.raises(ValueError, match="非法日干"):
            assign_liushen(bad_stem)


class TestStaticTables:
    """静态表校验。"""

    def test_liushen_order(self):
        assert LIUSHEN_ORDER == _FULL_ORDER

    def test_day_stem_start_covers_all_ten(self):
        """十天干都必须有起排六神。"""
        assert set(DAY_STEM_START) == set("甲乙丙丁戊己庚辛壬癸")
        assert set(DAY_STEM_START.values()) == set(_FULL_ORDER)
