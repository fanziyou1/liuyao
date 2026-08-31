"""六十四卦查询服务测试：搜索 / 画爻查询 / 卦序号查询。

黄金样本对照《周易》《增删卜易》：
- 全阳六画 → 乾为天（第 1 卦，乾宫金，世 6 应 3，纳甲甲子/甲寅/甲辰/壬午/壬申/壬戌）
- 全阴六画 → 坤为地（第 2 卦）
- 自下而上 101010 → 水火既济（第 63 卦，坎宫水，上坎下离）
"""
from __future__ import annotations

import pytest

from app.services.hexagram_service import (
    get_by_kingwen_no,
    lookup_by_lines,
    search_hexagrams,
)


class TestSearchHexagrams:
    """卦名搜索。"""

    def test_empty_query_returns_all_64_sorted(self):
        items = search_hexagrams("")
        assert len(items) == 64
        nos = [item.kingwen_no for item in items]
        assert nos == sorted(nos)
        assert nos[0] == 1 and nos[-1] == 64

    def test_whitespace_query_returns_all(self):
        assert len(search_hexagrams("   ")) == 64

    def test_search_by_full_name(self):
        items = search_hexagrams("乾为天")
        assert len(items) == 1
        assert items[0].name == "乾为天"
        assert items[0].palace == "乾"

    def test_search_by_partial_keyword(self):
        # "大有" 命中 火天大有；"乾" 命中 乾为天
        assert [i.name for i in search_hexagrams("大有")] == ["火天大有"]
        names = [i.name for i in search_hexagrams("乾")]
        all_with_qian = [i.name for i in search_hexagrams("") if "乾" in i.name]
        assert names == all_with_qian == ["乾为天"]

    def test_search_by_trigram_pair(self):
        # "天风" 命中 天风姤
        assert [i.name for i in search_hexagrams("天风")] == ["天风姤"]

    def test_search_no_match_returns_empty(self):
        assert search_hexagrams("不存在XYZ") == []

    def test_summary_fields_complete(self):
        item = search_hexagrams("乾为天")[0]
        assert item.kingwen_no == 1
        assert item.palace == "乾"
        assert item.palace_element == "金"
        assert item.shi_pos == 6
        assert item.ying_pos == 3
        assert item.lines == [1, 1, 1, 1, 1, 1]
        assert item.upper_trigram == "乾"
        assert item.lower_trigram == "乾"

    @pytest.mark.parametrize("keyword", ["坤", "既济", "未济", "归妹", "小过"])
    def test_typical_keywords_have_hits(self, keyword):
        assert len(search_hexagrams(keyword)) >= 1


class TestLookupByLines:
    """手画六爻查询。"""

    def test_all_yang_is_qian(self):
        detail = lookup_by_lines([1, 1, 1, 1, 1, 1])
        assert detail.name == "乾为天"
        assert detail.kingwen_no == 1

    def test_all_yin_is_kun(self):
        detail = lookup_by_lines([0, 0, 0, 0, 0, 0])
        assert detail.name == "坤为地"
        assert detail.kingwen_no == 2

    def test_jiji_pattern(self):
        # 自下而上 101010 → 水火既济（上坎下离，坎宫水）
        detail = lookup_by_lines([1, 0, 1, 0, 1, 0])
        assert detail.name == "水火既济"
        assert detail.kingwen_no == 63
        assert detail.upper_trigram == "坎"
        assert detail.lower_trigram == "离"

    def test_qian_najia_golden_sample(self):
        detail = lookup_by_lines([1, 1, 1, 1, 1, 1])
        # 乾为天纳甲（自初爻至上爻）：甲子/甲寅/甲辰/壬午/壬申/壬戌
        assert [y.stem + y.branch for y in detail.yaos] == [
            "甲子", "甲寅", "甲辰", "壬午", "壬申", "壬戌",
        ]

    def test_qian_liuqin_golden_sample(self):
        detail = lookup_by_lines([1, 1, 1, 1, 1, 1])
        # 乾宫金：子水子孙/寅木妻财/辰土父母/午火官鬼/申金兄弟/戌土父母
        assert [y.liuqin for y in detail.yaos] == [
            "子孙", "妻财", "父母", "官鬼", "兄弟", "父母",
        ]

    def test_shi_ying_marks(self):
        detail = lookup_by_lines([1, 1, 1, 1, 1, 1])
        shi = [y.is_shi for y in detail.yaos]
        ying = [y.is_ying for y in detail.yaos]
        assert shi == [False, False, False, False, False, True]  # 世 6
        assert ying == [False, False, True, False, False, False]  # 应 3

    def test_liushen_empty_for_lookup(self):
        detail = lookup_by_lines([1, 0, 1, 0, 1, 0])
        assert all(y.liushen == "" for y in detail.yaos)

    def test_yao_types_are_static(self):
        detail = lookup_by_lines([1, 0, 1, 0, 1, 0])
        # 查询卦不含动爻：阳=少阳7、阴=少阴8
        assert [int(y.yao_type) for y in detail.yaos] == [7, 8, 7, 8, 7, 8]

    def test_invalid_length_raises(self):
        with pytest.raises(ValueError, match="长度"):
            lookup_by_lines([1, 0, 1])
        with pytest.raises(ValueError, match="长度"):
            lookup_by_lines([1] * 7)

    def test_invalid_value_raises(self):
        with pytest.raises(ValueError, match="非法爻值"):
            lookup_by_lines([1, 0, 2, 0, 1, 0])
        with pytest.raises(ValueError, match="非法爻值"):
            lookup_by_lines([1, 0, 7, 0, 1, 0])

    @pytest.mark.parametrize("gua_key", range(64))
    def test_all_64_keys_roundtrip(self, gua_key):
        """遍历 64 种阴阳组合：lines → 查询 → lines 回读一致且装卦完整。"""
        lines = [(gua_key >> i) & 1 for i in range(6)]
        detail = lookup_by_lines(lines)
        assert detail.lines == lines
        assert len(detail.yaos) == 6
        assert all(y.liuqin for y in detail.yaos)
        assert any(y.is_shi for y in detail.yaos)
        assert any(y.is_ying for y in detail.yaos)


class TestGetByKingwenNo:
    """按《周易》卦序号查询。"""

    def test_no_1_is_qian(self):
        detail = get_by_kingwen_no(1)
        assert detail is not None
        assert detail.name == "乾为天"

    def test_no_64_is_weiji(self):
        detail = get_by_kingwen_no(64)
        assert detail is not None
        assert detail.name == "火水未济"

    def test_out_of_range_returns_none(self):
        assert get_by_kingwen_no(0) is None
        assert get_by_kingwen_no(65) is None
        assert get_by_kingwen_no(-1) is None

    @pytest.mark.parametrize("no", [1, 2, 29, 44, 63, 64])
    def test_lookup_and_search_agree(self, no):
        """同一卦经两种入口查询，卦名/卦宫/世应一致。"""
        by_no = get_by_kingwen_no(no)
        assert by_no is not None
        by_lines = lookup_by_lines(by_no.lines)
        assert by_lines.name == by_no.name
        assert by_lines.palace == by_no.palace
        assert by_lines.shi_pos == by_no.shi_pos
