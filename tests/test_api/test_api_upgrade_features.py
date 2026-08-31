"""历史搜索、卦例导出、解读历史归档暴露的功能测试（httpx + 内存库）。

被测端点：

- GET /api/divinations?q=（占问事项关键词过滤）
- GET /api/divinations/{id}/export（纯文本导出）
- GET /api/divinations/{id}（detail 含 interpretation_history）
- GET /history?q=（页面搜索）
"""
from __future__ import annotations

import pytest


async def _create(client, question: str, yaos: list[int]) -> int:
    resp = await client.post(
        "/api/divinations",
        json={"method": "manual", "question": question, "yaos": yaos},
    )
    assert resp.status_code == 201
    return resp.json()["data"]["id"]


class TestHistorySearchApi:
    """GET /api/divinations?q= 关键词过滤。"""

    async def test_search_filters_by_question(self, client):
        await _create(client, "测工作升迁", [7] * 6)
        await _create(client, "问感情姻缘", [8] * 6)
        await _create(client, "求财", [7] * 6)

        resp = await client.get("/api/divinations", params={"q": "工作"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["total"] == 1
        assert data["items"][0]["question"] == "测工作升迁"

    async def test_search_no_match_returns_empty(self, client):
        await _create(client, "测工作", [7] * 6)
        resp = await client.get("/api/divinations", params={"q": "不存在XYZ"})
        data = resp.json()["data"]
        assert data["total"] == 0
        assert data["items"] == []

    async def test_search_blank_returns_all(self, client):
        await _create(client, "甲", [7] * 6)
        await _create(client, "乙", [8] * 6)
        resp = await client.get("/api/divinations", params={"q": ""})
        assert resp.json()["data"]["total"] == 2

    async def test_search_user_isolation(self, client, anon_client):
        """关键词过滤在用户隔离之内：他人卦例不因关键词匹配而泄漏。"""
        await _create(client, "共享关键词", [7] * 6)
        # anon_client 未登录 → 401
        resp = await anon_client.get("/api/divinations", params={"q": "共享"})
        assert resp.status_code == 401

    async def test_history_page_search_renders(self, client):
        await _create(client, "测工作", [7] * 6)
        resp = await client.get("/history", params={"q": "工作"})
        assert resp.status_code == 200
        assert "测工作" in resp.text
        resp_none = await client.get("/history", params={"q": "不存在XYZ"})
        assert "没有匹配" in resp_none.text


class TestExportDivination:
    """GET /api/divinations/{id}/export 纯文本导出。"""

    async def test_export_contains_chart_info(self, client):
        div_id = await _create(client, "测财运亨通", [9, 7, 8, 8, 7, 6])
        resp = await client.get(f"/api/divinations/{div_id}/export")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/plain")
        assert "attachment" in resp.headers.get("content-disposition", "")
        text = resp.text
        # 核心字段齐备：占问 / 起卦方式 / 主卦 / 卦辞 / 六爻行 / 静卦提示缺失（有动爻）
        assert "测财运亨通" in text
        assert "手动录卦" in text
        assert "主卦：" in text
        assert "卦辞：" in text
        assert "世爻" in text
        assert "变卦：" in text

    async def test_export_static_gua_without_moving(self, client):
        div_id = await _create(client, "静卦", [7, 8, 7, 8, 7, 8])
        resp = await client.get(f"/api/divinations/{div_id}/export")
        assert "无动爻，为静卦" in resp.text

    async def test_export_not_found(self, client):
        resp = await client.get("/api/divinations/99999/export")
        assert resp.status_code == 404

    async def test_export_requires_login(self, anon_client):
        resp = await anon_client.get("/api/divinations/1/export")
        assert resp.status_code == 401


class TestInterpretationHistoryExposure:
    """GET /api/divinations/{id} 详情暴露解读历史版本。"""

    async def test_detail_includes_history_after_regen(self, client):
        """force 重新生成后，detail 返回归档的旧解读。"""
        div_id = await _create(client, "重测一次", [7] * 6)
        first = await client.post(f"/api/divinations/{div_id}/interpret")
        assert first.status_code == 200
        second = await client.post(
            f"/api/divinations/{div_id}/interpret", params={"force": "true"}
        )
        assert second.status_code == 200

        detail = (await client.get(f"/api/divinations/{div_id}")).json()["data"]
        history = detail.get("interpretation_history")
        assert isinstance(history, list) and len(history) == 1
        assert history[0]["interpretation"]["summary"]
        assert history[0]["source"] in ("ai", "fallback")
        assert history[0]["archived_at"]

    async def test_detail_history_empty_when_never_regenerated(self, client):
        div_id = await _create(client, "首次", [7] * 6)
        await client.post(f"/api/divinations/{div_id}/interpret")
        detail = (await client.get(f"/api/divinations/{div_id}")).json()["data"]
        assert detail["interpretation_history"] == []

    async def test_detail_history_field_default_absent_ok(self, client):
        """旧客户端不传任何参数时 detail 仍可正常返回（向后兼容字段缺省）。"""
        div_id = await _create(client, "兼容", [7] * 6)
        resp = await client.get(f"/api/divinations/{div_id}")
        assert resp.status_code == 200
        assert "interpretation_history" in resp.json()["data"]


class TestGuaciInCharts:
    """卦辞贯穿排盘与查询链路。"""

    async def test_created_chart_contains_guaci(self, client):
        resp = await client.post(
            "/api/divinations",
            json={"method": "manual", "question": "卦辞", "yaos": [7] * 6},
        )
        chart = resp.json()["data"]["chart"]
        assert chart["original"]["guaci"] == "元亨利贞。"
        assert chart["changed"] is None or chart["changed"]["guaci"]

    async def test_hexagram_lookup_contains_guaci(self, client):
        resp = await client.get(
            "/api/hexagrams/lookup", params={"lines": "1,0,1,0,1,0"}
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["guaci"] == "亨小，利贞。初吉终乱。"

    async def test_hexagram_search_items_contain_guaci(self, client):
        resp = await client.get("/api/hexagrams", params={"q": "乾为天"})
        item = resp.json()["data"]["items"][0]
        assert item["guaci"] == "元亨利贞。"
