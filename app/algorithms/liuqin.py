"""六亲推算：按卦宫五行（我）与爻支五行的生克关系。

规则（PRD §8）：

- 生我者 → 父母
- 我生者 → 子孙
- 克我者 → 官鬼
- 我克者 → 妻财
- 比和者 → 兄弟
"""
from __future__ import annotations

# 地支 → 五行
WUXING: dict[str, str] = {
    "子": "水", "丑": "土", "寅": "木", "卯": "木",
    "辰": "土", "巳": "火", "午": "火", "未": "土",
    "申": "金", "酉": "金", "戌": "土", "亥": "水",
}

# 五行相生：A 生 SHENG[A]
SHENG: dict[str, str] = {"水": "木", "木": "火", "火": "土", "土": "金", "金": "水"}

# 五行相克：A 克 KE[A]
KE: dict[str, str] = {"水": "火", "火": "金", "金": "木", "木": "土", "土": "水"}

# 五行旺相于哪些地支（季节旺相，供降级引擎粗判）
ELEMENTS: tuple[str, ...] = ("木", "火", "土", "金", "水")


def element_of_branch(branch: str) -> str:
    """地支 → 五行。

    Raises:
        ValueError: 未知地支。
    """
    try:
        return WUXING[branch]
    except KeyError as exc:
        raise ValueError(f"未知地支: {branch!r}") from exc


def liuqin_of(palace_element: str, branch: str) -> str:
    """六亲推算（纯函数，5×5=25 种组合全覆盖可测）。

    Args:
        palace_element: 卦宫五行（"我"）。
        branch: 爻的地支。

    Returns:
        六亲名："父母" / "兄弟" / "子孙" / "妻财" / "官鬼"。

    Raises:
        ValueError: 五行或地支非法。
    """
    if palace_element not in ELEMENTS:
        raise ValueError(f"非法五行: {palace_element!r}")
    yao_element = element_of_branch(branch)

    if yao_element == palace_element:
        return "兄弟"
    if SHENG[yao_element] == palace_element:
        return "父母"   # 生我者
    if SHENG[palace_element] == yao_element:
        return "子孙"   # 我生者
    if KE[yao_element] == palace_element:
        return "官鬼"   # 克我者
    return "妻财"       # 我克者


def relation_of(day_element: str, yao_element: str) -> str:
    """两五行关系描述（供旺衰一句话判断）。

    Returns:
        ``"生"`` / ``"被生"`` / ``"克"`` / ``"被克"`` / ``"比和"``，
        均以 day_element 作用于 yao_element 的视角表述。
    """
    if day_element == yao_element:
        return "比和"
    if SHENG[day_element] == yao_element:
        return "生"
    if SHENG[yao_element] == day_element:
        return "被生"
    if KE[day_element] == yao_element:
        return "克"
    return "被克"
