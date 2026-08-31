"""世应定位测试。

被测模块：``app.algorithms.shiying``。

覆盖点：

- ``ying_pos_of``：世应相隔三位（1↔4、2↔5、3↔6）全 6 位置参数化；
- 八纯卦世 6、一世卦世 1、游魂卦世 4、归魂卦世 3 黄金样本；
- 64 卦遍历：世应位恒在 1~6 且相隔三位；
- 越界参数抛错。
"""
from __future__ import annotations

import pytest

from app.algorithms.kingwen import HEXAGRAMS
from app.algorithms.shiying import shi_ying_of, ying_pos_of

# (gua_key, 卦名, 世, 应)
_GOLDEN = [
    pytest.param(63, "乾为天", 6, 3, id="乾为天-本宫世6"),
    pytest.param(0, "坤为地", 6, 3, id="坤为地-本宫世6"),
    pytest.param(1, "地雷复", 1, 4, id="地雷复-一世世1"),
    pytest.param(40, "火地晋", 4, 1, id="火地晋-游魂世4"),
    pytest.param(47, "火天大有", 3, 6, id="火天大有-归魂世3"),
    pytest.param(21, "水火既济", 3, 6, id="水火既济-归魂世3"),
    pytest.param(29, "泽火革", 4, 1, id="泽火革-游魂世4"),
    pytest.param(19, "水泽节", 1, 4, id="水泽节-一世世1"),
]


class TestYingPosOf:
    """应爻 = 世爻 ± 3。"""

    @pytest.mark.parametrize(
        "shi,expected_ying",
        [(1, 4), (2, 5), (3, 6), (4, 1), (5, 2), (6, 3)],
        ids=["世1应4", "世2应5", "世3应6", "世4应1", "世5应2", "世6应3"],
    )
    def test_ying_pos(self, shi, expected_ying):
        assert ying_pos_of(shi) == expected_ying

    @pytest.mark.parametrize("bad_shi", [0, -1, 7, 100])
    def test_invalid_shi_pos_raises(self, bad_shi):
        with pytest.raises(ValueError, match="1~6"):
            ying_pos_of(bad_shi)


class TestShiYingOf:
    """查表世应（黄金样本 + 64 卦遍历）。"""

    @pytest.mark.parametrize("gua_key,name,shi,ying", _GOLDEN)
    def test_golden_shiying(self, gua_key, name, shi, ying):
        assert shi_ying_of(gua_key) == (shi, ying), f"{name} 世应错误"

    @pytest.mark.parametrize("gua_key", list(range(64)))
    def test_all_64_shi_ying_three_apart(self, gua_key):
        """64 卦遍历：世应均合法且相隔三位。"""
        shi, ying = shi_ying_of(gua_key)
        assert 1 <= shi <= 6
        assert 1 <= ying <= 6
        assert abs(shi - ying) == 3, f"gua_key={gua_key} 世应未相隔三位: {shi}/{ying}"

    @pytest.mark.parametrize("gua_key", list(range(64)))
    def test_matches_static_table(self, gua_key):
        """查表结果与 HEXAGRAMS 静态表录入一致。"""
        shi, ying = shi_ying_of(gua_key)
        assert shi == HEXAGRAMS[gua_key].shi_pos

    @pytest.mark.parametrize("bad_key", [-1, 64, 1000])
    def test_invalid_gua_key_raises(self, bad_key):
        with pytest.raises(ValueError, match="0~63"):
            shi_ying_of(bad_key)


class TestPureHexagrams:
    """八纯卦：世在 6 应在 3，且卦宫为自身。"""

    @pytest.mark.parametrize(
        "gua_key,name",
        [(63, "乾为天"), (0, "坤为地"), (18, "坎为水"), (45, "离为火"),
         (9, "震为雷"), (54, "巽为风"), (36, "艮为山"), (27, "兑为泽")],
    )
    def test_pure_hexagram_shiying(self, gua_key, name):
        shi, ying = shi_ying_of(gua_key)
        assert (shi, ying) == (6, 3)
        entry = HEXAGRAMS[gua_key]
        assert entry.palace in name, f"{name} 卦宫与卦名不符"
