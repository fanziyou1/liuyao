"""DivinationRepository CRUD 与解读归档测试。

被测模块：``app.db.repository``（内存 SQLite）。

覆盖点：

- create / get_by_id 往返；不存在 → None；
- update_interpretation：首次落库、二次归档入 history、id 不存在 → None；
- interpretation_history 损坏 JSON → 重建为数组；
- list：倒序、分页、total；
- user_id 隔离（多用户预留）。
"""
from __future__ import annotations

import json

import pytest

from app.db.repository import DEFAULT_USER_ID, DivinationRepository
from app.models.db_models import Divination
from app.models.schemas import AIInterpretation, DimensionVerdict


def make_record(**overrides) -> Divination:
    """构造测试用卦例记录。"""
    defaults = dict(
        user_id=DEFAULT_USER_ID,
        question="测试问题",
        method="manual",
        yaos_json="[7,7,7,7,7,7]",
        chart_json="{}",
        created_at="2024-01-01T00:00:00+08:00",
        updated_at="2024-01-01T00:00:00+08:00",
    )
    defaults.update(overrides)
    return Divination(**defaults)


def make_interp(source: str = "ai", summary: str = "解读") -> AIInterpretation:
    return AIInterpretation(
        source=source,
        summary=summary,
        yongshen_analysis="用神",
        wangshuai="旺",
        dimensions=[DimensionVerdict(dimension="事业", verdict="吉")],
        advice=["建议"],
        degraded=(source == "fallback"),
        model="test-model",
    )


@pytest.fixture
def repo(memory_session_factory):
    return DivinationRepository(memory_session_factory())


class TestCreateAndGet:
    """create / get_by_id。"""

    def test_create_assigns_id(self, repo):
        record = repo.create(make_record())
        assert record.id is not None and record.id > 0

    def test_get_by_id_round_trip(self, repo):
        created = repo.create(make_record(question="往返"))
        fetched = repo.get_by_id(created.id)
        assert fetched is not None
        assert fetched.id == created.id
        assert fetched.question == "往返"
        assert fetched.method == "manual"
        assert json.loads(fetched.yaos_json) == [7, 7, 7, 7, 7, 7]

    def test_get_by_id_nonexistent_returns_none(self, repo):
        assert repo.get_by_id(99999) is None

    def test_user_id_isolation(self, repo):
        """user_id=2 的记录对默认用户不可见（多用户预留）。"""
        repo.create(make_record(user_id=2, question="他人卦例"))
        assert repo.get_by_id(1) is None
        assert repo.get_by_id(1, user_id=2) is not None


class TestUpdateInterpretation:
    """解读更新与归档。"""

    def test_first_update_persists_without_history(self, repo):
        record = repo.create(make_record())
        result = repo.update_interpretation(record.id, make_interp(summary="第一版"))

        assert result is not None
        assert result.interpretation_json is not None
        assert result.interpretation_source == "ai"
        # 首次解读：history 仍为空数组
        assert json.loads(result.interpretation_history) == []
        # updated_at 被刷新
        assert result.updated_at >= record.updated_at

    def test_second_update_archives_old_version(self, repo):
        """二次更新：旧解读 append 进 history（含 source 与归档时间）。"""
        record = repo.create(make_record())
        repo.update_interpretation(record.id, make_interp(source="ai", summary="旧版"))

        result = repo.update_interpretation(
            record.id, make_interp(source="fallback", summary="新版")
        )
        history = json.loads(result.interpretation_history)
        assert len(history) == 1
        assert history[0]["interpretation"]["summary"] == "旧版"
        assert history[0]["source"] == "ai"
        assert history[0]["archived_at"]

        # 当前解读为新版
        assert json.loads(result.interpretation_json)["summary"] == "新版"
        assert result.interpretation_source == "fallback"

    def test_third_update_accumulates_history(self, repo):
        """多次重新生成：history 逐条累积。"""
        record = repo.create(make_record())
        for i in range(3):
            repo.update_interpretation(record.id, make_interp(summary=f"第{i}版"))

        fetched = repo.get_by_id(record.id)
        history = json.loads(fetched.interpretation_history)
        assert len(history) == 2
        assert [h["interpretation"]["summary"] for h in history] == ["第0版", "第1版"]

    def test_update_nonexistent_returns_none(self, repo):
        assert repo.update_interpretation(99999, make_interp()) is None

    def test_corrupted_history_rebuilt_as_array(self, repo):
        """history 列损坏 JSON：更新时重建为数组而不崩溃。"""
        record = repo.create(make_record())
        # 手动注入损坏的历史与已有解读
        record.interpretation_json = make_interp(summary="旧").model_dump_json()
        record.interpretation_source = "ai"
        record.interpretation_history = "{损坏的JSON"
        repo.session.commit()

        result = repo.update_interpretation(record.id, make_interp(summary="新"))
        history = json.loads(result.interpretation_history)
        assert isinstance(history, list)
        assert history[0]["interpretation"]["summary"] == "旧"


class TestList:
    """列表查询。"""

    def _seed(self, repo, count: int) -> list[int]:
        ids = []
        for i in range(count):
            created = repo.create(
                make_record(
                    question=f"卦例{i}",
                    created_at=f"2024-01-{i + 1:02d}T00:00:00+08:00",
                )
            )
            ids.append(created.id)
        return ids

    def test_empty_list(self, repo):
        records, total = repo.list()
        assert records == []
        assert total == 0

    def test_list_descending_by_created_at(self, repo):
        self._seed(repo, 3)
        records, total = repo.list()
        assert total == 3
        assert [r.question for r in records] == ["卦例2", "卦例1", "卦例0"]

    def test_list_pagination(self, repo):
        self._seed(repo, 5)
        page1, total = repo.list(limit=2, offset=0)
        page2, _ = repo.list(limit=2, offset=2)
        assert total == 5
        assert len(page1) == 2 and len(page2) == 2
        assert page1[0].id != page2[0].id

    def test_list_offset_beyond_end_returns_empty(self, repo):
        self._seed(repo, 2)
        records, total = repo.list(limit=20, offset=10)
        assert records == []
        assert total == 2

    def test_list_user_isolation(self, repo):
        """list 只返回当前用户的记录。"""
        repo.create(make_record(question="我的"))
        repo.create(make_record(user_id=2, question="别人的"))
        records, total = repo.list(user_id=DEFAULT_USER_ID)
        assert total == 1
        assert records[0].question == "我的"
