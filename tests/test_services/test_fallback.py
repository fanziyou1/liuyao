"""规则引擎降级解读测试（FallbackInterpreter）。

被测模块：``app.services.ai.fallback``。

覆盖点：

- 输出与 AI 解读同一 ``AIInterpretation`` Schema（source=fallback、
  degraded=True、model=rule-engine-v1），前端无感切换；
- 用神关键词选取（财→妻财 / 工作→官鬼 / 无匹配→世爻）；
- 旺衰判断包含日辰 / 月建的生克描述；
- 四维度断语（事业 / 感情 / 财运 / 健康）与建议非空；
- 静卦 / 动卦描述正确；
- ``static_fallback`` 静态兜底（含 / 不含 chart）；
- 降级引擎自身异常 → 静态兜底。
"""
from __future__ import annotations

import pytest

from app.models.schemas import AIInterpretation
from app.services.ai.fallback import (
    FALLBACK_MODEL_VERSION,
    FallbackInterpreter,
    static_fallback,
)
from tests.conftest import make_chart


class TestFallbackSchema:
    """同一 Schema 输出。"""

    async def test_output_is_valid_ai_interpretation(self):
        """降级输出必须能通过 AIInterpretation 校验（与 AI 同构）。"""
        result = await FallbackInterpreter().interpret(make_chart())
        # 二次校验：模型已构造成功，再显式 round-trip 一次
        again = AIInterpretation.model_validate(result.model_dump())
        assert again == result

    async def test_source_and_degraded_flags(self):
        result = await FallbackInterpreter().interpret(make_chart())
        assert result.source == "fallback"
        assert result.degraded is True
        assert result.model == FALLBACK_MODEL_VERSION == "rule-engine-v1"

    async def test_all_text_fields_non_empty(self):
        result = await FallbackInterpreter().interpret(make_chart())
        assert result.summary
        assert result.yongshen_analysis
        assert result.wangshuai
        assert result.dimensions
        assert len(result.advice) >= 2


class TestYongshenSelection:
    """用神关键词选取规则。"""

    @pytest.mark.parametrize(
        "question,expected_liuqin",
        [
            ("今年财运如何", "妻财"),
            ("这笔生意能成吗", "妻财"),
            ("最近缺钱，何时好转", "妻财"),
            ("测工作升迁", "官鬼"),
            ("面试能过吗", "官鬼"),
            ("事业前景如何", "官鬼"),
            ("身体健康如何", "官鬼"),
            ("感情复合有望吗", "官鬼"),
            ("父母近况如何", "父母"),
            ("购房合适吗", "父母"),
        ],
        ids=["财运", "生意", "缺钱", "工作", "面试", "事业", "健康", "感情", "父母", "购房"],
    )
    async def test_keyword_selects_yongshen(self, question, expected_liuqin):
        """关键词命中的六亲应出现在用神分析文本中。"""
        chart = make_chart(question=question)
        result = await FallbackInterpreter().interpret(chart)
        assert f"「{expected_liuqin}」" in result.yongshen_analysis

    async def test_no_keyword_defaults_to_shi_yao(self):
        """无关键词匹配 → 默认取世爻。"""
        chart = make_chart(question="今天天气如何")
        result = await FallbackInterpreter().interpret(chart)
        assert "「世爻」" in result.yongshen_analysis

    async def test_yongshen_analysis_contains_yao_position(self):
        """用神分析给出具体爻位与干支。"""
        chart = make_chart(question="测财运")
        result = await FallbackInterpreter().interpret(chart)
        assert "爻" in result.yongshen_analysis
        # 至少含一个地支（干支描述）
        assert any(b in result.yongshen_analysis for b in "子丑寅卯辰巳午未申酉戌亥")


class TestWangshuaiAndVerdicts:
    """旺衰判断与维度断语。"""

    async def test_wangshuai_mentions_day_and_month(self):
        """旺衰文本必须同时提及日辰与月建的作用。"""
        chart = make_chart(question="测财运")
        result = await FallbackInterpreter().interpret(chart)
        assert "日辰" in result.wangshuai
        assert "月建" in result.wangshuai
        assert "综合判断" in result.wangshuai

    async def test_dimensions_cover_four_areas(self):
        """四个维度：事业 / 感情 / 财运 / 健康。"""
        result = await FallbackInterpreter().interpret(make_chart())
        dims = {d.dimension for d in result.dimensions}
        assert dims == {"事业", "感情", "财运", "健康"}

    async def test_verdicts_are_substantive(self):
        """每条断语文本非空且为两种模板之一（有六亲：维度方面…；无六亲：信息不明显）。"""
        result = await FallbackInterpreter().interpret(make_chart())
        for verdict in result.dimensions:
            assert verdict.verdict
            assert verdict.verdict.startswith(f"{verdict.dimension}方面") or (
                "信息不明显" in verdict.verdict
            )


class TestFallbackChartRendering:
    """卦象信息渲染。"""

    async def test_moving_chart_summary(self):
        """动卦总述含卦名、宫五行、动爻数。"""
        chart = make_chart(raw_yaos=[9, 7, 8, 8, 6, 7], question="测事")
        result = await FallbackInterpreter().interpret(chart)
        assert chart.original.name in result.summary
        assert "2 个动爻" in result.summary
        assert "发动" in result.summary

    async def test_static_chart_summary(self):
        """静卦总述明确标注静卦。"""
        chart = make_chart(raw_yaos=[7, 8, 8, 8, 7, 7])
        result = await FallbackInterpreter().interpret(chart)
        assert "静卦" in result.summary

    async def test_summary_contains_ganzhi(self):
        chart = make_chart()
        result = await FallbackInterpreter().interpret(chart)
        assert chart.meta.year_ganzhi in result.summary
        assert chart.meta.day_ganzhi in result.summary

    async def test_advice_mentions_degraded_nature(self):
        """建议中说明这是降级结果并提示重新生成。"""
        result = await FallbackInterpreter().interpret(make_chart())
        assert any("重新生成" in a for a in result.advice)


class TestStaticFallback:
    """静态兜底。"""

    async def test_static_fallback_with_chart(self):
        chart = make_chart(raw_yaos=[9, 7, 7, 7, 7, 7])
        result = static_fallback(chart)
        assert result.source == "fallback"
        assert result.degraded is True
        assert result.model == "static-fallback"
        assert "乾为天" in result.summary
        assert result.dimensions
        assert len(result.advice) == 2

    async def test_static_fallback_without_chart(self):
        result = static_fallback(None)
        assert "未知卦象" in result.summary
        assert result.degraded is True

    async def test_rule_engine_internal_error_static_fallback(self):
        """规则引擎内部异常 → 静态兜底（interpret 永不抛错）。"""
        class BrokenRules(FallbackInterpreter):
            def _rule_interpret(self, chart):
                raise RuntimeError("规则引擎内部错误")

        result = await BrokenRules().interpret(make_chart())
        assert result.model == "static-fallback"
        assert result.degraded is True
