"""排盘端到端测试：assemble_chart 纯函数总入口。

被测模块：``app.algorithms.paipan``。

核心断言策略：**now 注入固定时间 → 排盘结果完全确定**，可对黄金卦例
做全字段断言（卦名 / 纳甲 / 六亲 / 世应 / 六神 / 变卦 / 四柱干支）。

黄金卦例：

1. 乾之姤：[9,7,7,7,7,7] @ 2024-01-01 12:00（甲子日，青龙起六神）
   —— 初爻老阳发动，乾为天变天风姤；
2. 静卦：[7,8,8,8,7,7] @ 2024-06-15 10:30（庚戌日，白虎起六神）
   —— 风雷益，无变卦。
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.algorithms.paipan import assemble_chart, build_gua, gua_key_of
from app.models.schemas import YaoType

# 黄金时间点
T_QIAN = datetime(2024, 1, 1, 12, 0)     # 甲子日（甲日起青龙）
T_STATIC = datetime(2024, 6, 15, 10, 30)  # 庚戌日（庚日起白虎）


class TestAssembleChartGoldenQian:
    """黄金卦例一：乾之姤（全字段断言）。"""

    @pytest.fixture
    def qian_chart(self):
        return assemble_chart(
            [9, 7, 7, 7, 7, 7], question="测工作", method="manual", now=T_QIAN
        )

    def test_original_gua_identity(self, qian_chart):
        """主卦：乾为天，乾宫金，卦序 1，世 6 应 3。"""
        original = qian_chart.original
        assert original.name == "乾为天"
        assert original.kingwen_no == 1
        assert original.palace == "乾"
        assert original.palace_element == "金"
        assert original.shi_pos == 6
        assert original.ying_pos == 3

    def test_original_najia_liuqin(self, qian_chart):
        """主卦六爻纳甲 + 六亲黄金样本（自初爻至上爻）。"""
        yaos = qian_chart.original.yaos
        expected = [
            (1, 9, "甲", "子", "子孙", "青龙"),
            (2, 7, "甲", "寅", "妻财", "朱雀"),
            (3, 7, "甲", "辰", "父母", "勾陈"),
            (4, 7, "壬", "午", "官鬼", "螣蛇"),
            (5, 7, "壬", "申", "兄弟", "白虎"),
            (6, 7, "壬", "戌", "父母", "玄武"),
        ]
        for yao, (pos, value, stem, branch, liuqin, liushen) in zip(yaos, expected):
            assert yao.position == pos
            assert yao.yao_type.value == value
            assert yao.stem == stem
            assert yao.branch == branch
            assert yao.liuqin == liuqin
            assert yao.liushen == liushen

    def test_shi_ying_marks(self, qian_chart):
        """世应标记：上爻为世、三爻为应，其余皆非。"""
        yaos = qian_chart.original.yaos
        assert yaos[5].is_shi is True
        assert yaos[2].is_ying is True
        assert sum(y.is_shi for y in yaos) == 1
        assert sum(y.is_ying for y in yaos) == 1
        assert not any(y.is_shi and y.is_ying for y in yaos)

    def test_moving_yao_marks(self, qian_chart):
        """动爻标记：仅初爻（老阳）发动。"""
        yaos = qian_chart.original.yaos
        assert yaos[0].is_moving is True
        assert [y.is_moving for y in yaos[1:]] == [False] * 5

    def test_changed_gua(self, qian_chart):
        """变卦：乾之姤（初爻老阳动变阴）。"""
        changed = qian_chart.changed
        assert changed is not None
        assert changed.name == "天风姤"
        assert changed.kingwen_no == 44
        assert changed.shi_pos == 1
        assert changed.ying_pos == 4
        # 变卦初爻为少阴 8（老阳 9 变来）
        assert changed.yaos[0].yao_type == YaoType.YOUNG_YIN
        # 其余爻保持阳
        assert all(
            changed.yaos[i].yao_type == YaoType.YOUNG_YANG for i in range(1, 6)
        )

    def test_changed_gua_najia(self, qian_chart):
        """变卦纳甲：下巽（辛丑/辛亥/辛酉）+ 上乾（壬午/壬申/壬戌）。"""
        changed = qian_chart.changed
        pairs = [(y.stem, y.branch) for y in changed.yaos]
        assert pairs == [
            ("辛", "丑"), ("辛", "亥"), ("辛", "酉"),
            ("壬", "午"), ("壬", "申"), ("壬", "戌"),
        ]

    def test_meta(self, qian_chart):
        """元信息：占问 / 方式 / 时间 / 四柱干支。"""
        meta = qian_chart.meta
        assert meta.question == "测工作"
        assert meta.method == "manual"
        assert meta.created_at == "2024-01-01T12:00:00"
        assert meta.day_ganzhi == "甲子"
        assert meta.month_ganzhi == "甲子"
        assert meta.year_ganzhi == "癸卯"

    def test_raw_yaos_preserved(self, qian_chart):
        """原始六爻完整保留。"""
        assert qian_chart.raw_yaos == [9, 7, 7, 7, 7, 7]


class TestAssembleChartStatic:
    """黄金卦例二：静卦（无变卦）。"""

    @pytest.fixture
    def static_chart(self):
        return assemble_chart(
            [7, 8, 8, 8, 7, 7], question="静问", method="cast", now=T_STATIC
        )

    def test_static_gua_no_changed(self, static_chart):
        """静卦：changed 为 None。"""
        assert static_chart.original.name == "风雷益"
        assert static_chart.original.palace == "巽"
        assert static_chart.original.palace_element == "木"
        assert static_chart.changed is None

    def test_static_liushen_starts_baihu(self, static_chart):
        """庚戌日（庚日起白虎）：初爻六神为白虎。"""
        yaos = static_chart.original.yaos
        assert [y.liushen for y in yaos] == [
            "白虎", "玄武", "青龙", "朱雀", "勾陈", "螣蛇"
        ]

    def test_static_meta(self, static_chart):
        meta = static_chart.meta
        assert meta.method == "cast"
        assert meta.question == "静问"
        assert meta.day_ganzhi == "庚戌"
        assert meta.month_ganzhi == "庚午"
        assert meta.year_ganzhi == "甲辰"


class TestAssembleChartDeterminism:
    """确定性 / 等价性。"""

    def test_same_input_same_output(self):
        """相同输入 → 完全相同的排盘结果（模型级相等）。"""
        args = dict(raw_yaos=[9, 7, 8, 8, 6, 7], question="q", method="manual", now=T_QIAN)
        assert assemble_chart(**args) == assemble_chart(**args)

    def test_moving_positions_do_not_change_gua(self):
        """爻值动静不影响卦体：[9,7,7,7,7,7] 与 [7,7,7,7,7,7] 主卦同为乾。"""
        a = assemble_chart([9, 7, 7, 7, 7, 7], now=T_QIAN)
        b = assemble_chart([7, 7, 7, 7, 7, 7], now=T_QIAN)
        assert a.original.name == b.original.name == "乾为天"
        assert a.changed is not None
        assert b.changed is None

    def test_all_yin_yang_combinations_produce_valid_gua(self):
        """遍历若干卦体组合，排盘均可完成且卦序合法。"""
        for value in (6, 7, 8, 9):
            chart = assemble_chart([value] * 6, now=T_QIAN)
            assert 1 <= chart.original.kingwen_no <= 64


class TestAssembleChartValidation:
    """非法输入。"""

    @pytest.mark.parametrize(
        "bad_yaos",
        [[], [7] * 5, [7] * 7, [7, 7, 7, 7, 7, 5], [7, 7, 7, 7, 7, 10]],
        ids=["空", "长度5", "长度7", "含5", "含10"],
    )
    def test_invalid_yaos_raises(self, bad_yaos):
        with pytest.raises(ValueError):
            assemble_chart(bad_yaos, now=T_QIAN)

    @pytest.mark.parametrize("bad_method", ["random", "", "CAST", "Manual"])
    def test_invalid_method_raises(self, bad_method):
        with pytest.raises(ValueError, match="cast/manual"):
            assemble_chart([7] * 6, method=bad_method, now=T_QIAN)


class TestGuaKeyAndBuildGua:
    """辅助函数 gua_key_of / build_gua。"""

    def test_gua_key_of(self):
        """卦体键：阳=1、初爻为最低位。"""
        assert gua_key_of([YaoType.YOUNG_YANG] * 6) == 63  # 乾
        assert gua_key_of([YaoType.YOUNG_YIN] * 6) == 0    # 坤
        assert gua_key_of(
            [YaoType.OLD_YANG, YaoType.YOUNG_YIN, YaoType.YOUNG_YIN,
             YaoType.YOUNG_YIN, YaoType.YOUNG_YIN, YaoType.YOUNG_YIN]
        ) == 1  # 复卦（仅初爻阳）

    def test_gua_key_of_wrong_length_raises(self):
        with pytest.raises(ValueError):
            gua_key_of([YaoType.YOUNG_YANG] * 5)

    def test_build_gua_without_day_stem_leaves_liushen_empty(self):
        """day_stem 传空串 → 六神留空（变卦排盘路径）。"""
        gua = build_gua([YaoType.YOUNG_YANG] * 6, day_stem="")
        assert gua.name == "乾为天"
        assert all(y.liushen == "" for y in gua.yaos)

    def test_build_gua_wrong_length_raises(self):
        with pytest.raises(ValueError):
            build_gua([YaoType.YOUNG_YANG] * 5, day_stem="甲")
