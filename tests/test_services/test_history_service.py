"""HistoryService 历史查询测试。

被测模块：``app.services.history_service``。

覆盖点：

- 空库返回空列表与 total=0；
- 按创建时间倒序排列；
- 分页（limit / offset）与 total 统计；
- 详情查询（含 / 不含解读）；
- 不存在 id → None；
- chart_json 损坏 → ValueError（路由层转 422）。
"""
from __future__ import annotations

import pytest

from app.db.repository import DivinationRepository
from app.models.db_models import Divination
from app.models.schemas import ChartResult
from app.services.divination_service import DivinationService
from app.services.history_service import HistoryService
from app.models.schemas import CreateDivinationRequest
from tests.conftest import make_chart


@pytest.fixture
def repo(memory_session_factory):
    return DivinationRepository(memory_session_factory())


@pytest.fixture
def history_service(repo):
    return HistoryService(repo=repo)


async def _create_many(service: DivinationService, count: int, questions=None) -> list[int]:
    """批量创建卦例并返回 id 列表。"""
    ids = []
    for i in range(count):
        question = questions[i] if questions else f"问题{i}"
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", question=question, yaos=[7] * 6)
        )
        ids.append(created.id)
    return ids


class TestListHistory:
    """列表查询。"""

    async def test_empty_history(self, history_service):
        items, total = history_service.list_history()
        assert items == []
        assert total == 0

    async def test_list_returns_items_in_reverse_order(self, memory_session_factory, repo):
        """后创建的排前面（按 created_at 倒序）。"""
        service = DivinationService(
            repo=repo, provider=_NullProvider()
        )
        await _create_many(service, 3, questions=["甲", "乙", "丙"])

        items, total = history_service_list(repo)
        assert total == 3
        assert [item.question for item in items] == ["丙", "乙", "甲"]

    async def test_list_item_fields(self, memory_session_factory, repo):
        """列表条目为轻量字段（无完整排盘）。"""
        service = DivinationService(repo=repo, provider=_NullProvider())
        created = await service.create_divination(
            CreateDivinationRequest(
                method="manual", question="测工作", yaos=[9, 7, 7, 7, 7, 7]
            )
        )
        items, _ = history_service_list(repo)
        item = items[0]
        assert item.id == created.id
        assert item.question == "测工作"
        assert item.gua_name == "乾为天"
        assert item.has_changed is True
        assert item.interpretation_source is None
        assert item.created_at

    async def test_pagination(self, memory_session_factory, repo):
        """分页：limit / offset 与 total。"""
        service = DivinationService(repo=repo, provider=_NullProvider())
        await _create_many(service, 5)

        page1, total = history_service_list(repo, limit=2, offset=0)
        page2, _ = history_service_list(repo, limit=2, offset=2)
        page3, _ = history_service_list(repo, limit=2, offset=4)

        assert total == 5
        assert len(page1) == 2 and len(page2) == 2 and len(page3) == 1
        ids = [i.id for i in page1] + [i.id for i in page2] + [i.id for i in page3]
        assert len(set(ids)) == 5  # 无重叠

    async def test_has_changed_false_for_static(self, memory_session_factory, repo):
        """静卦 has_changed=False。"""
        service = DivinationService(repo=repo, provider=_NullProvider())
        await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7, 8, 8, 8, 7, 7])
        )
        items, _ = history_service_list(repo)
        assert items[0].has_changed is False


class _NullProvider:
    """不起作用的 Provider（列表测试无需解读）。"""

    async def interpret(self, chart):
        raise AssertionError("不应被调用")


class TestGetDetail:
    """详情查询。"""

    async def test_nonexistent_returns_none(self, history_service):
        assert history_service.get_detail(4242) is None

    async def test_detail_without_interpretation(self, memory_session_factory, repo):
        service = DivinationService(repo=repo, provider=_NullProvider())
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", question="详情", yaos=[8] * 6)
        )
        history = HistoryService(repo=repo)
        detail = history.get_detail(created.id)
        assert detail is not None
        assert detail.id == created.id
        assert detail.chart.original.name == "坤为地"  # 全少阴
        assert detail.interpretation is None

    async def test_detail_with_interpretation(self, memory_session_factory, repo):
        """含解读的详情：interpretation 字段完整返回。"""
        from app.services.ai.fallback import FallbackInterpreter

        service = DivinationService(repo=repo, provider=FallbackInterpreter())
        created = await service.create_divination(
            CreateDivinationRequest(method="manual", yaos=[7] * 6)
        )
        await service.interpret_divination(created.id)

        detail = HistoryService(repo=repo).get_detail(created.id)
        assert detail is not None
        assert detail.interpretation is not None
        assert detail.interpretation.source == "fallback"
        assert detail.interpretation.degraded is True


class TestCorruptedArchive:
    """存档损坏路径（路由层转 422）。"""

    async def test_corrupted_chart_json_raises_value_error(self, repo, history_service):
        """chart_json 损坏 → ValueError。"""
        repo.create(
            Divination(
                question="坏档",
                method="manual",
                yaos_json="[7,7,7,7,7,7]",
                chart_json="{不是合法JSON",
                created_at="2024-01-01T00:00:00",
                updated_at="2024-01-01T00:00:00",
            )
        )
        with pytest.raises(ValueError):
            history_service.list_history()
        with pytest.raises(ValueError):
            history_service.get_detail(1)

    async def test_chart_json_missing_fields_raises(self, repo, history_service):
        """chart_json 合法 JSON 但缺字段 → ValidationError（ValueError 子类）。"""
        repo.create(
            Divination(
                question="缺字段",
                method="manual",
                yaos_json="[7,7,7,7,7,7]",
                chart_json='{"original": {}}',
                created_at="2024-01-01T00:00:00",
                updated_at="2024-01-01T00:00:00",
            )
        )
        with pytest.raises(ValueError):
            history_service.list_history()


class TestChartRoundTrip:
    """存档往返一致性。"""

    async def test_chart_snapshot_restores(self, repo):
        """chart_json 快照可无损还原 ChartResult。"""
        chart = make_chart(question="往返", raw_yaos=[9, 7, 8, 8, 6, 7])
        repo.create(
            Divination(
                question="往返",
                method="manual",
                yaos_json=str(chart.raw_yaos),
                chart_json=chart.model_dump_json(),
                created_at=chart.meta.created_at,
                updated_at=chart.meta.created_at,
            )
        )
        record = repo.get_by_id(1)
        restored = ChartResult.model_validate_json(record.chart_json)
        assert restored == chart


def history_service_list(repo, limit=20, offset=0):
    """便捷构造 HistoryService 并查询列表。"""
    return HistoryService(repo=repo).list_history(limit=limit, offset=offset)
