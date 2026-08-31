"""纳甲装卦测试（八经卦内外卦查表）。

被测模块：``app.algorithms.najia``。

覆盖点：

- 黄金样本：乾为天 / 坤为地 / 坎为水 / 水火既济 / 天风姤 全卦干支；
- 内卦（初~三爻）取内卦干 + 内卦支、外卦（四~上爻）取外卦干 + 外卦支；
- 64 卦遍历：干支六元组无非法字符、地支阴阳属性与爻位一致性抽查；
- ``trigram_key_of`` 编码与非法输入；
- ``assign`` 越界参数。
"""
from __future__ import annotations

import pytest

from app.algorithms.kingwen import TRIGRAMS
from app.algorithms.najia import assign, trigram_key_of

# 黄金样本（自初爻至上爻的 (干, 支) 序列）
GOLDEN_NAJIA = [
    pytest.param(63, "乾为天",
                  [("甲", "子"), ("甲", "寅"), ("甲", "辰"),
                   ("壬", "午"), ("壬", "申"), ("壬", "戌")], id="乾为天"),
    pytest.param(0, "坤为地",
                  [("乙", "未"), ("乙", "巳"), ("乙", "卯"),
                   ("癸", "丑"), ("癸", "亥"), ("癸", "酉")], id="坤为地"),
    pytest.param(18, "坎为水",
                  [("戊", "寅"), ("戊", "辰"), ("戊", "午"),
                   ("戊", "申"), ("戊", "戌"), ("戊", "子")], id="坎为水"),
    pytest.param(21, "水火既济",
                  [("己", "卯"), ("己", "丑"), ("己", "亥"),
                   ("戊", "申"), ("戊", "戌"), ("戊", "子")], id="水火既济"),
    pytest.param(62, "天风姤",
                  [("辛", "丑"), ("辛", "亥"), ("辛", "酉"),
                   ("壬", "午"), ("壬", "申"), ("壬", "戌")], id="天风姤"),
    pytest.param(45, "离为火",
                  [("己", "卯"), ("己", "丑"), ("己", "亥"),
                   ("己", "酉"), ("己", "未"), ("己", "巳")], id="离为火"),
]

_STEMS = set("甲乙丙丁戊己庚辛壬癸")
_BRANCHES = set("子丑寅卯辰巳午未申酉戌亥")


class TestAssignGolden:
    """黄金卦例纳甲（参数化）。"""

    @pytest.mark.parametrize("gua_key,name,expected", GOLDEN_NAJIA)
    def test_golden_najia(self, gua_key, name, expected):
        """全卦六爻干支必须与权威纳甲表一致。"""
        result = assign(gua_key)
        assert result == expected, f"{name} 纳甲错误"


class TestAssignTableWalk:
    """64 卦全表遍历校验（结构性不变量）。"""

    @pytest.mark.parametrize("gua_key", list(range(64)))
    def test_all_64_return_valid_stem_branch(self, gua_key):
        """64 卦逐一装卦：长度 6、干支字符合法。"""
        pairs = assign(gua_key)
        assert len(pairs) == 6
        for stem, branch in pairs:
            assert stem in _STEMS, f"gua_key={gua_key} 非法天干 {stem!r}"
            assert branch in _BRANCHES, f"gua_key={gua_key} 非法地支 {branch!r}"

    @pytest.mark.parametrize("gua_key", list(range(64)))
    def test_branch_gender_matches_trigram_gender(self, gua_key):
        """纳甲通例：阳经卦（乾震坎艮）配阳支、阴经卦（坤巽离兑）配阴支。"""
        _YANG_BRANCHES = {"子", "寅", "辰", "午", "申", "戌"}
        _YANG_TRIGRAMS = {"乾", "震", "坎", "艮"}
        pairs = assign(gua_key)
        bits = [(gua_key >> i) & 1 for i in range(6)]
        for start, table_key in ((0, 0), (3, 1)):
            trigram = TRIGRAMS[trigram_key_of(bits[start : start + 3])]
            expect_yang = trigram.name in _YANG_TRIGRAMS
            for i in range(3):
                branch = pairs[start + i][1]
                assert (branch in _YANG_BRANCHES) == expect_yang, (
                    f"gua_key={gua_key} 经卦 {trigram.name} 支 {branch} 阴阳不匹配"
                )

    def test_inner_outer_use_distinct_tables(self):
        """内卦三爻必须取内卦干支、外卦三爻取外卦干支（下乾上乾内外干不同）。"""
        pairs = assign(63)  # 乾为天：内甲外壬
        assert [p[0] for p in pairs] == ["甲", "甲", "甲", "壬", "壬", "壬"]

    @pytest.mark.parametrize("gua_key", [63, 0, 18])
    def test_assign_matches_trigram_tables(self, gua_key):
        """装卦结果与 TRIGRAMS 表的内外卦字段逐一对应。"""
        bits = [(gua_key >> i) & 1 for i in range(6)]
        lower = TRIGRAMS[trigram_key_of(bits[0:3])]
        upper = TRIGRAMS[trigram_key_of(bits[3:6])]
        pairs = assign(gua_key)
        for i in range(3):
            assert pairs[i] == (lower.stem_inner, lower.branches_inner[i])
            assert pairs[i + 3] == (upper.stem_outer, upper.branches_outer[i])


class TestAssignValidation:
    """非法输入校验。"""

    @pytest.mark.parametrize("bad_key", [-1, 64, 100, -100])
    def test_gua_key_out_of_range_raises(self, bad_key):
        with pytest.raises(ValueError, match="0~63"):
            assign(bad_key)


class TestTrigramKeyOf:
    """八经卦键编码。"""

    @pytest.mark.parametrize(
        "lines,expected_key",
        [
            ([1, 1, 1], 0b111),  # 乾
            ([0, 0, 0], 0b000),  # 坤
            ([0, 1, 0], 0b010),  # 坎（底爻为最高位）
            ([1, 0, 0], 0b100),  # 震
            ([0, 0, 1], 0b001),  # 艮
            ([1, 0, 1], 0b101),  # 离
            ([0, 1, 1], 0b011),  # 巽
            ([1, 1, 0], 0b110),  # 兑
        ],
    )
    def test_key_encoding(self, lines, expected_key):
        """键 = bottom<<2 | middle<<1 | top。"""
        assert trigram_key_of(lines) == expected_key

    @pytest.mark.parametrize("bad_lines", [[], [1], [1, 0], [1, 0, 1, 0]])
    def test_wrong_length_raises(self, bad_lines):
        with pytest.raises(ValueError, match="3 爻"):
            trigram_key_of(bad_lines)

    @pytest.mark.parametrize("bad_lines", [[2, 0, 1], [1, -1, 0], ["1", 0, 1]])
    def test_non_binary_bit_raises(self, bad_lines):
        with pytest.raises(ValueError, match="0/1"):
            trigram_key_of(bad_lines)
