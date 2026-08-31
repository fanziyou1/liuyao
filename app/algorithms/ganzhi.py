"""干支四柱换算（年柱/月柱/日柱）。

## 算法说明

- **日柱**：以 1949-10-01（甲子日）为锚点，按公历日期差对 60 取模；
  **北京时间 hour ≥ 23 时按次日计算日柱**（子时换日，客户已确认）。
  该锚点与标准儒略日公式 ``(JDN + 49) % 60`` 互相印证（2000-01-01 = 戊午日）。
- **年柱**：以 1984（甲子年）为锚点；**立春前（公历 2 月 4 日近似边界）算上一年**
  （架构假设 A1，误差仅在立春当天数小时，仅影响年柱参考信息）。
- **月柱**：按十二节近似日期表换月（架构假设 A2，月柱仅供 AI Prompt 旺衰参考）；
  月干按「五虎遁」由年干推起（甲己之年丙作首）。

全部为纯函数；时间统一按北京时间（naive 输入视为北京时间，aware 输入转换）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

# 北京时区 UTC+8
BEIJING_TZ = timezone(timedelta(hours=8))

STEMS: tuple[str, ...] = ("甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸")
BRANCHES: tuple[str, ...] = ("子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥")

# 日柱锚点：1949-10-01 为甲子日（开国大典日，万年历公知事实）
_DAY_ANCHOR_DATE = date(1949, 10, 1)
_DAY_ANCHOR_INDEX = 0  # 甲子在六十甲子中的序号

# 年柱锚点：1984 年为甲子年
_YEAR_ANCHOR = 1984

# 立春近似边界（架构假设 A1）：2 月 4 日前算上一年
_LICHUN_MONTH, _LICHUN_DAY = 2, 4

# 十二节近似日期表（架构假设 A2）：公历 (月, 日) → 月建地支
# 依次为：小寒(丑)、立春(寅)、惊蛰(卯)、清明(辰)、立夏(巳)、芒种(午)、
#         小暑(未)、立秋(申)、白露(酉)、寒露(戌)、立冬(亥)、大雪(子)
SOLAR_TERMS: list[tuple[int, int, str]] = [
    (1, 6, "丑"),
    (2, 4, "寅"),
    (3, 6, "卯"),
    (4, 5, "辰"),
    (5, 6, "巳"),
    (6, 6, "午"),
    (7, 7, "未"),
    (8, 8, "申"),
    (9, 8, "酉"),
    (10, 8, "戌"),
    (11, 7, "亥"),
    (12, 7, "子"),
]

# 月支相对寅月的偏移：寅=0 … 丑=11
_BRANCH_OFFSET_FROM_YIN: dict[str, int] = {
    "寅": 0, "卯": 1, "辰": 2, "巳": 3, "午": 4, "未": 5,
    "申": 6, "酉": 7, "戌": 8, "亥": 9, "子": 10, "丑": 11,
}


@dataclass(frozen=True)
class FourPillars:
    """年/月/日三柱干支（时柱不在本项目范围）。"""

    year_ganzhi: str
    month_ganzhi: str
    day_ganzhi: str
    day_stem: str
    day_branch: str
    month_branch: str


def _to_beijing(dt: datetime) -> datetime:
    """规范化为北京时间（naive 视为北京时间，aware 做时区转换）。"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=BEIJING_TZ)
    return dt.astimezone(BEIJING_TZ)


def _ganzhi_name(index: int) -> str:
    """六十甲子序号（0=甲子）→ 干支名。"""
    index %= 60
    return f"{STEMS[index % 10]}{BRANCHES[index % 12]}"


def day_ganzhi_of(dt: datetime) -> str:
    """日柱干支（含 23 点子时换日）。

    Args:
        dt: 起卦时间（naive 视为北京时间）。

    Returns:
        两位干支字符串，如 "甲子"。
    """
    beijing = _to_beijing(dt)
    day = beijing.date()
    if beijing.hour >= 23:
        day = day + timedelta(days=1)  # 晚子时换日
    index = (_DAY_ANCHOR_INDEX + (day - _DAY_ANCHOR_DATE).days) % 60
    return _ganzhi_name(index)


def year_ganzhi_of(dt: datetime) -> str:
    """年柱干支（立春前算上一年）。

    Args:
        dt: 起卦时间。

    Returns:
        两位干支字符串，如 "甲辰"。
    """
    beijing = _to_beijing(dt)
    year = beijing.year
    if (beijing.month, beijing.day) < (_LICHUN_MONTH, _LICHUN_DAY):
        year -= 1
    index = (year - _YEAR_ANCHOR) % 60
    return _ganzhi_name(index)


def _month_branch_of(beijing: datetime) -> str:
    """由近似节令表推月建地支。"""
    key = (beijing.month, beijing.day)
    if key < (1, 6):
        # 1 月 6 日小寒前：仍属上一年的子月
        return "子"
    for month, day, branch in reversed(SOLAR_TERMS):
        if key >= (month, day):
            return branch
    return "寅"  # 理论不可达，防御性兜底


def month_ganzhi_of(dt: datetime) -> str:
    """月柱干支（十二节近似换月 + 五虎遁起月干）。

    Args:
        dt: 起卦时间。

    Returns:
        两位干支字符串，如 "丙寅"。
    """
    beijing = _to_beijing(dt)

    # 月柱归属的干支年：立春前算上一年（子月/丑月跨年归属同一年）
    year = beijing.year
    if (beijing.month, beijing.day) < (_LICHUN_MONTH, _LICHUN_DAY):
        year -= 1
    year_stem_index = ((year - _YEAR_ANCHOR) % 60) % 10

    # 五虎遁：年干 → 寅月天干（甲己→丙、乙庚→戊、丙辛→庚、丁壬→壬、戊癸→甲）
    yin_month_stem = (year_stem_index % 5) * 2 + 2

    branch = _month_branch_of(beijing)
    offset = _BRANCH_OFFSET_FROM_YIN[branch]
    stem_index = (yin_month_stem + offset) % 10
    return f"{STEMS[stem_index]}{branch}"


def ganzhi_of(dt: datetime) -> FourPillars:
    """一次性计算年/月/日三柱干支。

    Args:
        dt: 起卦时间（naive 视为北京时间，aware 自动转换）。

    Returns:
        FourPillars（含日干、日支、月支便捷字段，供六神起排与旺衰分析）。
    """
    day = day_ganzhi_of(dt)
    month = month_ganzhi_of(dt)
    return FourPillars(
        year_ganzhi=year_ganzhi_of(dt),
        month_ganzhi=month,
        day_ganzhi=day,
        day_stem=day[0],
        day_branch=day[1],
        month_branch=month[1],
    )
