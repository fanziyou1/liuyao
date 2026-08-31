"""64 卦静态表完备性与黄金卦例查表测试。

被测模块：``app.algorithms.kingwen``。

覆盖点：

- HEXAGRAMS 完备性：64 条、键覆盖 0~63 无重复、每宫恰 8 卦；
- 卦序号 1~64 无重复；卦名唯一性；
- 典型卦查表（乾 / 坤 / 既济 / 未济 / 复 / 革 等黄金样本）；
- 八纯卦世爻恒为 6 且卦宫为自身；
- 世爻位分布符合京房八宫规律（本宫 6 / 一~五世 1~5 / 游魂 4 / 归魂 3）；
- TRIGRAMS 八经卦表与 PALACE_ELEMENTS 八宫五行表完备性。
"""
from __future__ import annotations

import pytest

from app.algorithms.kingwen import HEXAGRAMS, PALACE_ELEMENTS, TRIGRAMS

# ---------------------------------------------------------------------------
# 黄金样本：(gua_key, 卦名, 卦宫, 宫五行, 世爻位, 卦序)
# 数据来源：京房八宫卦序 + 《周易》卦序（已对照权威排盘资料录入）
# ---------------------------------------------------------------------------
GOLDEN_HEXAGRAMS = [
    (63, "乾为天", "乾", "金", 6, 1),
    (0, "坤为地", "坤", "土", 6, 2),
    (21, "水火既济", "坎", "水", 3, 63),
    (42, "火水未济", "离", "火", 3, 64),
    (1, "地雷复", "坤", "土", 1, 24),
    (29, "泽火革", "坎", "水", 4, 49),
    (18, "坎为水", "坎", "水", 6, 29),
    (45, "离为火", "离", "火", 6, 30),
    (9, "震为雷", "震", "木", 6, 51),
    (54, "巽为风", "巽", "木", 6, 57),
    (36, "艮为山", "艮", "土", 6, 52),
    (27, "兑为泽", "兑", "金", 6, 58),
    (40, "火地晋", "乾", "金", 4, 35),   # 游魂卦，世 4
    (47, "火天大有", "乾", "金", 3, 14),  # 归魂卦，世 3
    (16, "水地比", "坤", "土", 3, 8),     # 归魂卦，世 3
]


class TestHexagramsTable:
    """HEXAGRAMS 静态表完备性。"""

    def test_table_has_64_entries(self):
        """表必须恰好 64 条记录。"""
        assert len(HEXAGRAMS) == 64, f"64 卦表应有 64 条，实际 {len(HEXAGRAMS)}"

    def test_keys_cover_0_to_63_without_duplicate(self):
        """键必须恰好覆盖 0~63（无重复、无遗漏）。"""
        assert set(HEXAGRAMS.keys()) == set(range(64))

    def test_kingwen_numbers_unique_and_complete(self):
        """卦序号必须覆盖 1~64 且无重复。"""
        numbers = sorted(entry.kingwen_no for entry in HEXAGRAMS.values())
        assert numbers == list(range(1, 65))

    def test_hexagram_names_unique(self):
        """64 个卦名必须互不相同（查表按卦体键，但卦名重复属数据录入错误）。"""
        names = [entry.name for entry in HEXAGRAMS.values()]
        assert len(set(names)) == 64, "存在重复卦名"

    def test_every_palace_has_exactly_8_hexagrams(self):
        """每个卦宫必须恰好 8 卦（八宫各 8）。"""
        counts: dict[str, int] = {}
        for entry in HEXAGRAMS.values():
            counts[entry.palace] = counts.get(entry.palace, 0) + 1
        assert set(counts) == set(PALACE_ELEMENTS)
        assert all(c == 8 for c in counts.values()), f"每宫应 8 卦，实际 {counts}"

    def test_palace_element_consistent_with_palace(self):
        """每条记录的宫五行必须与 PALACE_ELEMENTS 八宫五行表一致。"""
        for key, entry in HEXAGRAMS.items():
            assert entry.palace_element == PALACE_ELEMENTS[entry.palace], (
                f"key={key}（{entry.name}）宫五行不一致"
            )

    def test_shi_pos_distribution_follows_bajing_rule(self):
        """世爻位分布符合八宫规律：世6/世1/世2/世5 各 8 卦，世3/世4 各 16 卦。"""
        distribution: dict[int, int] = {}
        for entry in HEXAGRAMS.values():
            distribution[entry.shi_pos] = distribution.get(entry.shi_pos, 0) + 1
        assert distribution == {1: 8, 2: 8, 3: 16, 4: 16, 5: 8, 6: 8}

    def test_all_shi_pos_within_range(self):
        """所有世爻位必须在 1~6。"""
        for entry in HEXAGRAMS.values():
            assert 1 <= entry.shi_pos <= 6, f"{entry.name} 世爻位非法: {entry.shi_pos}"


class TestGoldenHexagrams:
    """黄金卦例查表（参数化）。"""

    @pytest.mark.parametrize(
        "gua_key,name,palace,element,shi,kingwen_no",
        GOLDEN_HEXAGRAMS,
        ids=[item[1] for item in GOLDEN_HEXAGRAMS],
    )
    def test_golden_entry(self, gua_key, name, palace, element, shi, kingwen_no):
        """黄金样本逐条断言：卦名 / 卦宫 / 宫五行 / 世爻位 / 卦序。"""
        entry = HEXAGRAMS[gua_key]
        assert entry.name == name
        assert entry.palace == palace
        assert entry.palace_element == element
        assert entry.shi_pos == shi
        assert entry.kingwen_no == kingwen_no


class TestTrigramsTable:
    """八经卦表与八宫五行表。"""

    def test_trigrams_has_8_entries(self):
        """八经卦键必须覆盖 0~7。"""
        assert set(TRIGRAMS.keys()) == set(range(8))

    @pytest.mark.parametrize(
        "key,name,stem_inner,stem_outer",
        [
            (0b111, "乾", "甲", "壬"),
            (0b000, "坤", "乙", "癸"),
            (0b100, "震", "庚", "庚"),
            (0b001, "艮", "丙", "丙"),
            (0b010, "坎", "戊", "戊"),
            (0b101, "离", "己", "己"),
            (0b011, "巽", "辛", "辛"),
            (0b110, "兑", "丁", "丁"),
        ],
    )
    def test_trigram_stems(self, key, name, stem_inner, stem_outer):
        """八经卦纳干黄金样本（乾纳甲壬、坤纳乙癸……）。"""
        info = TRIGRAMS[key]
        assert info.name == name
        assert info.stem_inner == stem_inner
        assert info.stem_outer == stem_outer

    @pytest.mark.parametrize(
        "key,inner,outer",
        [
            (0b111, ["子", "寅", "辰"], ["午", "申", "戌"]),
            (0b000, ["未", "巳", "卯"], ["丑", "亥", "酉"]),
            (0b010, ["寅", "辰", "午"], ["申", "戌", "子"]),
        ],
        ids=["乾", "坤", "坎"],
    )
    def test_trigram_branches(self, key, inner, outer):
        """八经卦地支（自下而上）黄金样本。"""
        info = TRIGRAMS[key]
        assert info.branches_inner == inner
        assert info.branches_outer == outer

    def test_palace_elements_complete(self):
        """八宫五行表必须恰 8 宫。"""
        assert len(PALACE_ELEMENTS) == 8
        assert set(PALACE_ELEMENTS.values()) == {"金", "木", "水", "火", "土"}
