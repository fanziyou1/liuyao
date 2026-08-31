"""64 卦静态表（八宫卦序）与八经卦纳甲基础表。

## 卦体编码约定

- 爻阴阳用 bit 表示：阳=1、阴=0；**初爻为最低位（bit0）**。
- ``gua_key = sum(bit_i << i for i in range(6))``，乾=63、坤=0、复=1。
- 下卦（内卦）= bit0~bit2，上卦（外卦）= bit3~bit5。

## 八经卦键约定（TRIGRAMS）

3 位键按「底爻为最高位」书写，即
``key = bottom_line << 2 | middle_line << 1 | top_line``，
与《易经》八卦二进制惯用书写一致（震 ☳ = 0b100）。

## 数据来源

- 64 卦八宫归属与世爻位：按京房八宫卦序（本宫→一世→二世→三世→四世→五世→游魂→归魂）推演录入；
- 纳甲干支：对照《京房易传》/《增删卜易》录入。

模块导入时执行完备性自检（64 条、键覆盖 0~63 无重复、每宫 8 卦）。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HexagramEntry:
    """一条 64 卦静态记录。"""

    kingwen_no: int   # 《周易》卦序号 1~64
    name: str         # 卦名，如 "乾为天"
    palace: str       # 卦宫，如 "乾"
    palace_element: str  # 宫五行，如 "金"
    shi_pos: int      # 世爻位 1~6


@dataclass(frozen=True)
class TrigramInfo:
    """八经卦纳甲信息（对照《增删卜易》录入）。

    branches_inner / branches_outer 均为自下而上 3 个地支。
    """

    name: str
    stem_inner: str
    stem_outer: str
    branches_inner: list[str]
    branches_outer: list[str]


# ---------------------------------------------------------------------------
# 八经卦表：key = bottom<<2 | middle<<1 | top
# ---------------------------------------------------------------------------
TRIGRAMS: dict[int, TrigramInfo] = {
    0b111: TrigramInfo("乾", "甲", "壬", ["子", "寅", "辰"], ["午", "申", "戌"]),
    0b000: TrigramInfo("坤", "乙", "癸", ["未", "巳", "卯"], ["丑", "亥", "酉"]),
    0b100: TrigramInfo("震", "庚", "庚", ["子", "寅", "辰"], ["午", "申", "戌"]),
    0b001: TrigramInfo("艮", "丙", "丙", ["辰", "午", "申"], ["戌", "子", "寅"]),
    0b010: TrigramInfo("坎", "戊", "戊", ["寅", "辰", "午"], ["申", "戌", "子"]),
    0b101: TrigramInfo("离", "己", "己", ["卯", "丑", "亥"], ["酉", "未", "巳"]),
    0b011: TrigramInfo("巽", "辛", "辛", ["丑", "亥", "酉"], ["未", "巳", "卯"]),
    0b110: TrigramInfo("兑", "丁", "丁", ["巳", "卯", "丑"], ["亥", "酉", "未"]),
}

# 八宫五行
PALACE_ELEMENTS: dict[str, str] = {
    "乾": "金",
    "坎": "水",
    "艮": "土",
    "震": "木",
    "巽": "木",
    "离": "火",
    "坤": "土",
    "兑": "金",
}

# ---------------------------------------------------------------------------
# 64 卦表：key = 初爻最低位的 6 位二进制整数
# 世爻位：本宫卦世 6；一~五世卦世 1~5；游魂卦世 4；归魂卦世 3。
# ---------------------------------------------------------------------------
HEXAGRAMS: dict[int, HexagramEntry] = {
    # ---- 乾宫（金）----
    63: HexagramEntry(1, "乾为天", "乾", "金", 6),
    62: HexagramEntry(44, "天风姤", "乾", "金", 1),
    60: HexagramEntry(33, "天山遁", "乾", "金", 2),
    56: HexagramEntry(12, "天地否", "乾", "金", 3),
    48: HexagramEntry(20, "风地观", "乾", "金", 4),
    32: HexagramEntry(23, "山地剥", "乾", "金", 5),
    40: HexagramEntry(35, "火地晋", "乾", "金", 4),
    47: HexagramEntry(14, "火天大有", "乾", "金", 3),
    # ---- 坎宫（水）----
    18: HexagramEntry(29, "坎为水", "坎", "水", 6),
    19: HexagramEntry(60, "水泽节", "坎", "水", 1),
    17: HexagramEntry(3, "水雷屯", "坎", "水", 2),
    21: HexagramEntry(63, "水火既济", "坎", "水", 3),
    29: HexagramEntry(49, "泽火革", "坎", "水", 4),
    13: HexagramEntry(55, "雷火丰", "坎", "水", 5),
    5: HexagramEntry(36, "地火明夷", "坎", "水", 4),
    2: HexagramEntry(7, "地水师", "坎", "水", 3),
    # ---- 艮宫（土）----
    36: HexagramEntry(52, "艮为山", "艮", "土", 6),
    37: HexagramEntry(22, "山火贲", "艮", "土", 1),
    39: HexagramEntry(26, "山天大畜", "艮", "土", 2),
    35: HexagramEntry(41, "山泽损", "艮", "土", 3),
    43: HexagramEntry(38, "火泽睽", "艮", "土", 4),
    59: HexagramEntry(10, "天泽履", "艮", "土", 5),
    51: HexagramEntry(61, "风泽中孚", "艮", "土", 4),
    52: HexagramEntry(53, "风山渐", "艮", "土", 3),
    # ---- 震宫（木）----
    9: HexagramEntry(51, "震为雷", "震", "木", 6),
    8: HexagramEntry(16, "雷地豫", "震", "木", 1),
    10: HexagramEntry(40, "雷水解", "震", "木", 2),
    14: HexagramEntry(32, "雷风恒", "震", "木", 3),
    6: HexagramEntry(46, "地风升", "震", "木", 4),
    22: HexagramEntry(48, "水风井", "震", "木", 5),
    30: HexagramEntry(28, "泽风大过", "震", "木", 4),
    25: HexagramEntry(17, "泽雷随", "震", "木", 3),
    # ---- 巽宫（木）----
    54: HexagramEntry(57, "巽为风", "巽", "木", 6),
    55: HexagramEntry(9, "风天小畜", "巽", "木", 1),
    53: HexagramEntry(37, "风火家人", "巽", "木", 2),
    49: HexagramEntry(42, "风雷益", "巽", "木", 3),
    57: HexagramEntry(25, "天雷无妄", "巽", "木", 4),
    41: HexagramEntry(21, "火雷噬嗑", "巽", "木", 5),
    33: HexagramEntry(27, "山雷颐", "巽", "木", 4),
    38: HexagramEntry(18, "山风蛊", "巽", "木", 3),
    # ---- 离宫（火）----
    45: HexagramEntry(30, "离为火", "离", "火", 6),
    44: HexagramEntry(56, "火山旅", "离", "火", 1),
    46: HexagramEntry(50, "火风鼎", "离", "火", 2),
    42: HexagramEntry(64, "火水未济", "离", "火", 3),
    34: HexagramEntry(4, "山水蒙", "离", "火", 4),
    50: HexagramEntry(59, "风水涣", "离", "火", 5),
    58: HexagramEntry(6, "天水讼", "离", "火", 4),
    61: HexagramEntry(13, "天火同人", "离", "火", 3),
    # ---- 坤宫（土）----
    0: HexagramEntry(2, "坤为地", "坤", "土", 6),
    1: HexagramEntry(24, "地雷复", "坤", "土", 1),
    3: HexagramEntry(19, "地泽临", "坤", "土", 2),
    7: HexagramEntry(11, "地天泰", "坤", "土", 3),
    15: HexagramEntry(34, "雷天大壮", "坤", "土", 4),
    31: HexagramEntry(43, "泽天夬", "坤", "土", 5),
    23: HexagramEntry(5, "水天需", "坤", "土", 4),
    16: HexagramEntry(8, "水地比", "坤", "土", 3),
    # ---- 兑宫（金）----
    27: HexagramEntry(58, "兑为泽", "兑", "金", 6),
    26: HexagramEntry(47, "泽水困", "兑", "金", 1),
    24: HexagramEntry(45, "泽地萃", "兑", "金", 2),
    28: HexagramEntry(31, "泽山咸", "兑", "金", 3),
    20: HexagramEntry(39, "水山蹇", "兑", "金", 4),
    4: HexagramEntry(15, "地山谦", "兑", "金", 5),
    12: HexagramEntry(62, "雷山小过", "兑", "金", 4),
    11: HexagramEntry(54, "雷泽归妹", "兑", "金", 3),
}


def _self_check() -> None:
    """导入期完备性自检：64 卦、键 0~63 全覆盖、每宫恰 8 卦。"""
    assert len(HEXAGRAMS) == 64, f"64 卦表条目数应为 64，实际 {len(HEXAGRAMS)}"
    assert set(HEXAGRAMS.keys()) == set(range(64)), "64 卦键必须恰好覆盖 0~63 且无重复"
    palace_counts: dict[str, int] = {}
    for entry in HEXAGRAMS.values():
        assert entry.palace in PALACE_ELEMENTS, f"未知卦宫: {entry.palace}"
        assert entry.palace_element == PALACE_ELEMENTS[entry.palace], (
            f"{entry.name} 宫五行不一致"
        )
        assert 1 <= entry.shi_pos <= 6, f"{entry.name} 世爻位非法"
        palace_counts[entry.palace] = palace_counts.get(entry.palace, 0) + 1
    assert all(count == 8 for count in palace_counts.values()) and len(palace_counts) == 8, (
        f"每宫应恰 8 卦，实际 {palace_counts}"
    )
    kingwen_numbers = [entry.kingwen_no for entry in HEXAGRAMS.values()]
    assert sorted(kingwen_numbers) == list(range(1, 65)), "卦序号必须覆盖 1~64 无重复"
    assert set(TRIGRAMS.keys()) == set(range(8)), "八经卦键必须覆盖 0~7"


_self_check()
