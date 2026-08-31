"""干支四柱换算测试（年柱 / 月柱 / 日柱）。

被测模块：``app.algorithms.ganzhi``。

黄金样本（已对照标准万年历验证）：

- 2024-01-01 12:00 → 癸卯年 甲子月 甲子日；
- 23 点子时换日：2024-01-01 23:30 与 2024-01-02 00:30 日柱同为乙丑；
- 立春边界（2 月 4 日近似）：2024-02-03 → 癸卯年，2024-02-04 → 甲辰年。

覆盖点：日柱黄金样本、子时换日边界（22:59/23:00/23:30/次日 00:30）、
年柱立春边界、月柱十二节换月、五虎遁起月干、aware 时间自动转北京时间、
``ganzhi_of`` 汇总字段。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.algorithms.ganzhi import (
    BEIJING_TZ,
    STEMS,
    BRANCHES,
    day_ganzhi_of,
    ganzhi_of,
    month_ganzhi_of,
    year_ganzhi_of,
)

UTC = timezone.utc


class TestDayGanzhi:
    """日柱换算黄金样本。"""

    @pytest.mark.parametrize(
        "dt,expected",
        [
            (datetime(2024, 1, 1, 12, 0), "甲子"),
            (datetime(2024, 6, 15, 10, 30), "庚戌"),
            (datetime(2024, 2, 4, 12, 0), "戊戌"),
            (datetime(1984, 6, 1, 12, 0), "丙寅"),
            (datetime(2000, 1, 1, 12, 0), "戊午"),  # 儒略日公式印证的锚点样本
        ],
        ids=["2024-01-01", "2024-06-15", "2024-02-04", "1984-06-01", "2000-01-01"],
    )
    def test_golden_day_ganzhi(self, dt, expected):
        assert day_ganzhi_of(dt) == expected

    def test_sixty_cycle_continuity(self):
        """相邻两日日柱干支序号恰差一（60 甲子循环连续性）。"""
        base = datetime(2024, 3, 1, 12, 0)
        stems = STEMS
        branches = BRANCHES
        for i in range(30):
            gz = day_ganzhi_of(base + timedelta(days=i))
            assert stems.index(gz[0]) == (stems.index(day_ganzhi_of(base)[0]) + i) % 10
            assert branches.index(gz[1]) == (branches.index(day_ganzhi_of(base)[1]) + i) % 12


class TestZiHourDaySwitch:
    """23 点（晚子时）换日边界。"""

    def test_2259_still_same_day(self):
        """22:59 仍属当日：甲子。"""
        assert day_ganzhi_of(datetime(2024, 1, 1, 22, 59)) == "甲子"

    def test_2300_switches_to_next_day(self):
        """23:00 起按次日计算：乙丑。"""
        assert day_ganzhi_of(datetime(2024, 1, 1, 23, 0)) == "乙丑"

    def test_2330_equals_next_day_0030(self):
        """晚子时 23:30 与次日 00:30 的日柱相同（子时换日核心断言）。"""
        late_zi = day_ganzhi_of(datetime(2024, 1, 1, 23, 30))
        next_morning = day_ganzhi_of(datetime(2024, 1, 2, 0, 30))
        assert late_zi == "乙丑"
        assert late_zi == next_morning

    def test_before_2300_equals_midnight_same_day(self):
        """22:59 与当日 00:01 同为甲子（对照断言）。"""
        assert day_ganzhi_of(datetime(2024, 1, 1, 0, 1)) == "甲子"


class TestYearGanzhi:
    """年柱换算（立春前算上一年）。"""

    @pytest.mark.parametrize(
        "dt,expected",
        [
            (datetime(2024, 1, 1, 12, 0), "癸卯"),   # 立春前 → 上一年
            (datetime(2024, 2, 3, 12, 0), "癸卯"),  # 2 月 3 日仍属癸卯
            (datetime(2024, 2, 4, 12, 0), "甲辰"),   # 2 月 4 日立春换年
            (datetime(2024, 6, 15, 12, 0), "甲辰"),
            (datetime(1984, 6, 1, 12, 0), "甲子"),   # 锚点：1984 甲子年
            (datetime(1985, 1, 15, 12, 0), "甲子"),  # 立春前仍属甲子年
            (datetime(1985, 2, 4, 12, 0), "乙丑"),
        ],
    )
    def test_golden_year_ganzhi(self, dt, expected):
        assert year_ganzhi_of(dt) == expected


class TestMonthGanzhi:
    """月柱换算（十二节近似换月 + 五虎遁）。"""

    @pytest.mark.parametrize(
        "dt,expected",
        [
            (datetime(2024, 1, 1, 12, 0), "甲子"),   # 小寒前属子月，癸年甲子? 见下方验证
            (datetime(2024, 2, 4, 12, 0), "丙寅"),   # 甲辰年立春 → 丙寅月（五虎遁甲己→丙）
            (datetime(2024, 6, 15, 10, 30), "庚午"),  # 芒种后午月
            (datetime(2024, 2, 3, 12, 0), "乙丑"),   # 立春前仍属丑月（癸卯年）
            (datetime(2024, 12, 21, 12, 0), "丙子"),  # 大雪后子月
        ],
        ids=["小寒前子月", "立春寅月", "芒种午月", "立春前丑月", "大雪子月"],
    )
    def test_golden_month_ganzhi(self, dt, expected):
        assert month_ganzhi_of(dt) == expected

    def test_month_branch_follows_solar_terms(self):
        """逐月抽查月支：2024 年各节气后月支正确轮转。"""
        samples = [
            (datetime(2024, 3, 6, 12, 0), "卯"),  # 惊蛰后卯月
            (datetime(2024, 4, 5, 12, 0), "辰"),  # 清明后辰月
            (datetime(2024, 5, 6, 12, 0), "巳"),  # 立夏后巳月
            (datetime(2024, 7, 7, 12, 0), "未"),  # 小暑后未月
            (datetime(2024, 8, 8, 12, 0), "申"),  # 立秋后申月
            (datetime(2024, 9, 8, 12, 0), "酉"),  # 白露后酉月
            (datetime(2024, 10, 8, 12, 0), "戌"),  # 寒露后戌月
            (datetime(2024, 11, 7, 12, 0), "亥"),  # 立冬后亥月
        ]
        for dt, expected_branch in samples:
            assert month_ganzhi_of(dt)[1] == expected_branch, f"{dt} 月支错误"


class TestTimezoneConversion:
    """aware 时间自动转换北京时间。"""

    def test_utc_datetime_converted_to_beijing(self):
        """2024-01-01 04:00 UTC = 12:00 北京 → 甲子日。"""
        assert day_ganzhi_of(datetime(2024, 1, 1, 4, 0, tzinfo=UTC)) == "甲子"

    def test_utc_2359_is_next_beijing_day(self):
        """UTC 15:30 = 北京 23:30 → 换日为乙丑。"""
        assert day_ganzhi_of(datetime(2024, 1, 1, 15, 30, tzinfo=UTC)) == "乙丑"

    def test_beijing_tz_definition(self):
        """北京时区常量必须为 UTC+8。"""
        assert BEIJING_TZ.utcoffset(None) == timedelta(hours=8)


class TestGanzhiOf:
    """ganzhi_of 汇总。"""

    def test_four_pillars_golden_sample(self):
        """2024-01-01 12:00：癸卯年 / 甲子月 / 甲子日。"""
        pillars = ganzhi_of(datetime(2024, 1, 1, 12, 0))
        assert pillars.year_ganzhi == "癸卯"
        assert pillars.month_ganzhi == "甲子"
        assert pillars.day_ganzhi == "甲子"
        assert pillars.day_stem == "甲"
        assert pillars.day_branch == "子"
        assert pillars.month_branch == "子"

    def test_fields_consistent_with_pillars(self):
        """便捷字段（day_stem 等）与三柱字符串一致。"""
        pillars = ganzhi_of(datetime(2024, 6, 15, 10, 30))
        assert pillars.day_stem == pillars.day_ganzhi[0]
        assert pillars.day_branch == pillars.day_ganzhi[1]
        assert pillars.month_branch == pillars.month_ganzhi[1]
        assert pillars.month_ganzhi == "庚午"
        assert pillars.day_ganzhi == "庚戌"
        assert pillars.year_ganzhi == "甲辰"
