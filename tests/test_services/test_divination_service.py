"""DivinationService 业务编排测试。

被测模块：``app.services.divination_service``。

覆盖点：

- create_divination：manual（使用给定六爻）/ cast（服务端摇卦）；
- 存档完整性（chart_json 快照、yaos_json、created_at）；
- interpret_divination：不存在 → None、正常生成、幂等（不重复调用 Provider）、
  force=True 重新生成且旧解读入 history；
- Provider 委托（业务层只依赖 InterpretationProvider 协议）。
"""
from __future__ import annotations

import json

import pytest

from app.models.schemas import (
    AIInterpretation,
    CreateDivinationRequest,
    DimensionVerdict,
)
from app.services.divination_service import DivinationService
from app.db.repository import DivinationRepository


def _sample_interpretation(source: str = "ai", summary: str = "测试解读") -> AIInterpretation:
    """构造测试用解读。"""
    return AIInterpretation(
        source=source,
        summary=summary,
        yongshen_analysis="用神分析",
        wangshuai="旺相",
        dimensions=[DimensionVerdict(dimension="事业", verdict="吉")],
        advice=["建议一", "建议二"],
        degraded=(source == "fallback"),
        model="test",
    )


class FakeProvider:
    """可计数的假解读 Provider（实现 InterpretationProvider 协议）。"""

    def __init__(self, result: AIInterpretation | None = None) -> None:
        self.calls = 0
        self.result = result or _sample_interpretation()
        self.charts_seen: list = []

    async def interpret(self, chart):
        self.calls += 1
        self.charts_seen.append(chart)
        return self.result


@pytest.fixture
def repo(memory_session_factory):
    return DivinationRepository(memory_session_factory())


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def service(repo, provider):
    return DivinationService(repo=repo, provider=provider)


class TestCreateDivination:
    """起卦与存档。"""

    async def test_manual_create(self, service, repo):
        """手动录卦：使用给定六爻，chart_json 完整存档。"""
        request = CreateDivinationRequest(
            method="manual", question="测工作", yaos=[9, 7, 7, 7, 7, 7]
        )
        created = await service.create_divination(request)

        assert created.id > 0
        assert created.chart.raw_yaos == [9, 7, 7, 7, 7, 7]
        assert created.chart.original.name == "乾为天"
        assert created.chart.changed.name == "天风姤"

        record = repo.get_by_id(created.id)
        assert record is not None
        assert record.question == "测工作"
        assert record.method == "manual"
        assert json.loads(record.yaos_json) == [9, 7, 7, 7, 7, 7]
        # 快照可完整反序列化回 ChartResult
        assert "乾为天" in record.chart_json
        assert record.created_at == created.chart.meta.created_at
        assert record.interpretation_json is None

    async def test_cast_create(self, service, repo):
        """摇卦：服务端随机，六爻合法。"""
        request = CreateDivinationRequest(method="cast", question="今日运势")
        created = await service.create_divination(request)

        assert len(created.chart.raw_yaos) == 6
        assert all(v in (6, 7, 8, 9) for v in created.chart.raw_yaos)
        record = repo.get_by_id(created.id)
        assert record.method == "cast"
        assert json.loads(record.yaos_json) == created.chart.raw_yaos

    async def test_two_creates_get_distinct_ids(self, service):
        """两次起卦得到不同 id（自增主键）。"""
        r1 = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        r2 = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[8] * 6)
        )
        assert r1.id != r2.id

    async def test_snapshot_frozen(self, service, repo):
        """chart_json 为冻结快照：与再次排盘的 JSON 一致（同输入同时刻）。"""
        request = CreateDivinationRequest(
            method="manual", question="快照", yaos=[7, 8, 8, 8, 7, 7]
        )
        created = await service.create_divination(request)
        record = repo.get_by_id(created.id)
        from app.models.schemas import ChartResult

        restored = ChartResult.model_validate_json(record.chart_json)
        assert restored == created.chart


class TestInterpretDivination:
    """解读编排（生成 / 幂等 / force 重新生成）。"""

    async def test_interpret_nonexistent_returns_none(self, service):
        result = await service.interpret_divination(9999)
        assert result is None

    async def test_interpret_generates_and_persists(self, service, repo, provider):
        """首次解读：调用 Provider 并落库。"""
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        result = await service.interpret_divination(created.id)

        assert result is not None
        assert result.source == "ai"
        assert provider.calls == 1
        record = repo.get_by_id(created.id)
        assert record.interpretation_json is not None
        assert record.interpretation_source == "ai"

    async def test_interpret_idempotent(self, service, provider):
        """幂等：已有解读直接返回，不再调用 Provider。"""
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        first = await service.interpret_divination(created.id)
        assert provider.calls == 1

        second = await service.interpret_divination(created.id)
        assert provider.calls == 1, "幂等调用不应重复请求 Provider"
        assert second == first

    async def test_force_regenerates_and_archives(self, service, repo, provider):
        """force=True：旧解读入 history 后重新生成。"""
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        first = await service.interpret_divination(created.id)

        # 换一个不同的解读结果
        provider.result = _sample_interpretation(source="fallback", summary="第二次解读")
        second = await service.interpret_divination(created.id, force=True)

        assert provider.calls == 2
        assert second.summary == "第二次解读"
        assert second != first

        record = repo.get_by_id(created.id)
        history = json.loads(record.interpretation_history)
        assert len(history) == 1, "旧解读应归档一条"
        assert history[0]["interpretation"]["summary"] == first.summary
        assert history[0]["source"] == "ai"
        assert "archived_at" in history[0]
        assert record.interpretation_source == "fallback"

    async def test_force_on_uninterpreted_does_not_archive(self, service, repo):
        """未解读过的记录 force 重新生成：history 保持空数组。"""
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        await service.interpret_divination(created.id, force=True)
        record = repo.get_by_id(created.id)
        assert json.loads(record.interpretation_history) == []
        assert record.interpretation_json is not None

    async def test_provider_receives_stored_chart(self, service, provider):
        """解读使用存档的 chart 快照（而非重新排盘）。"""
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[9, 7, 7, 7, 7, 7])
        )
        await service.interpret_divination(created.id)
        chart = provider.charts_seen[0]
        assert chart.original.name == "乾为天"
        assert chart.raw_yaos == [9, 7, 7, 7, 7, 7]


class TestServiceContract:
    """业务层依赖协议（构造注入，不耦合具体实现）。"""

    async def test_service_works_with_fallback_provider(self, memory_session_factory):
        """业务层可整体替换 Provider（如 FallbackInterpreter）。"""
        from app.services.ai.fallback import FallbackInterpreter

        service = DivinationService(
            repo=DivinationRepository(memory_session_factory()),
            provider=FallbackInterpreter(),
        )
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        result = await service.interpret_divination(created.id)
        assert result.source == "fallback"
        assert result.degraded is True

    async def test_manual_without_yaos_raises(self, service):
        """manual 缺 yaos：Pydantic 已前置拦截，service 层兜底再校验。"""
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            CreateDivinationRequest(method="manual")
