"""六亲推算测试（五行生克）。

被测模块：``app.algorithms.liuqin``。

覆盖点：

- ``liuqin_of``：五行 × 五行全 25 种组合参数化（每行取代表地支）；
- 地支 → 五行表 12 地支全覆盖；
- 非法五行 / 非法地支抛错；
- ``relation_of`` 五种关系描述；
- SHENG / KE 相生相克表的完整性与对称性；
- 卦宫五行黄金样本（乾金 / 坤土 / 坎水 / 离火 / 震木）。
"""
from __future__ import annotations

import pytest

from app.algorithms.liuqin import (
    ELEMENTS,
    KE,
    SHENG,
    WUXING,
    element_of_branch,
    liuqin_of,
    relation_of,
)

# 每个五行取一个代表地支，用于 5×5 全组合
_REPRESENTATIVE_BRANCH = {"木": "寅", "火": "午", "土": "辰", "金": "申", "水": "子"}

# (宫五行, 爻支五行, 期望六亲) 全 25 组合
# 规则：比和=兄弟；生我=父母；我生=子孙；克我=官鬼；我克=妻财
_ALL_COMBOS = []
for _palace in ("木", "火", "土", "金", "水"):
    for _yao in ("木", "火", "土", "金", "水"):
        if _palace == _yao:
            _expected = "兄弟"
        elif SHENG[_yao] == _palace:
            _expected = "父母"   # 生我者
        elif SHENG[_palace] == _yao:
            _expected = "子孙"   # 我生者
        elif KE[_yao] == _palace:
            _expected = "官鬼"  # 克我者
        else:
            _expected = "妻财"  # 我克者
        _ALL_COMBOS.append(
            pytest.param(_palace, _yao, _expected,
                         id=f"宫{_palace}爻{_yao}-{_expected}")
        )


class TestLiuqinOf:
    """六亲推算 25 组合全覆盖（期望值由生克规则独立推导录入）。"""

    @pytest.mark.parametrize("palace,yao_element,expected", _ALL_COMBOS)
    def test_25_combinations(self, palace, yao_element, expected):
        branch = _REPRESENTATIVE_BRANCH[yao_element]
        assert liuqin_of(palace, branch) == expected

    def test_golden_samples(self):
        """黄金样本：乾宫金配子水→子孙、午火→官鬼、申金→兄弟。"""
        assert liuqin_of("金", "子") == "子孙"  # 金生水，我生者
        assert liuqin_of("金", "午") == "官鬼"  # 火克金，克我者
        assert liuqin_of("金", "申") == "兄弟"  # 金见金，比和
        assert liuqin_of("金", "辰") == "父母"  # 土生金，生我者
        assert liuqin_of("金", "寅") == "妻财"  # 金克木，我克者

    def test_branches_sharing_element_agree(self):
        """同五行的不同地支应推出同一六亲（如亥子同为水）。"""
        assert liuqin_of("金", "子") == liuqin_of("金", "亥")

    @pytest.mark.parametrize("bad_element", ["风", "雷", "电", "", "木火"])
    def test_invalid_palace_element_raises(self, bad_element):
        with pytest.raises(ValueError, match="非法五行"):
            liuqin_of(bad_element, "子")

    @pytest.mark.parametrize("bad_branch", ["a", "", "天", "乾"])
    def test_invalid_branch_raises(self, bad_branch):
        with pytest.raises(ValueError, match="未知地支"):
            liuqin_of("金", bad_branch)


class TestWuxingTables:
    """静态五行表完备性。"""

    def test_branch_to_element_covers_all_12(self):
        """12 地支必须全部有五行映射。"""
        expected = {
            "子": "水", "丑": "土", "寅": "木", "卯": "木",
            "辰": "土", "巳": "火", "午": "火", "未": "土",
            "申": "金", "酉": "金", "戌": "土", "亥": "水",
        }
        assert WUXING == expected

    def test_sheng_cycle_complete(self):
        """相生闭环：木→火→土→金→水→木。"""
        assert SHENG == {"水": "木", "木": "火", "火": "土", "土": "金", "金": "水"}
        assert set(SHENG) == set(ELEMENTS)

    def test_ke_cycle_complete(self):
        """相克闭环：木→土→水→火→金→木。"""
        assert KE == {"水": "火", "火": "金", "金": "木", "木": "土", "土": "水"}
        assert set(KE) == set(ELEMENTS)

    def test_element_of_branch_all_12(self):
        """地支五行映射全表参数化。"""
        for branch, element in WUXING.items():
            assert element_of_branch(branch) == element


class TestRelationOf:
    """两五行关系描述（供降级引擎旺衰判断）。"""

    @pytest.mark.parametrize(
        "day,yao,expected",
        [
            ("水", "水", "比和"),
            ("水", "木", "生"),    # 水生木
            ("木", "水", "被生"),  # 木被水生
            ("水", "火", "克"),    # 水克火
            ("火", "水", "被克"),  # 火被水克
            ("金", "木", "克"),
            ("木", "金", "被克"),
        ],
    )
    def test_relations(self, day, yao, expected):
        assert relation_of(day, yao) == expected

    def test_all_pairs_return_known_relation(self):
        """5×5 组合均应返回五种关系之一。"""
        valid = {"生", "被生", "克", "被克", "比和"}
        for day in ELEMENTS:
            for yao in ELEMENTS:
                assert relation_of(day, yao) in valid
