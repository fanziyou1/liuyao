"""REST API 测试：POST/GET /api/divinations（httpx AsyncClient + 内存库）。

被测模块：``app.routes.api``（create / list / detail 三个端点）。

覆盖点：

- POST 摇卦 / 手动录卦 → 201 + {code, data, message} 契约；
- 422 校验失败（yaos 长度 / 取值 / method 非法 / question 超长）；
- GET 列表：分页、total、轻量字段；
- GET 详情：200 / 404；
- 统一响应契约：code=0、message、data 结构。
"""
from __future__ import annotations

import pytest


class TestResponseContract:
    """统一 {code, data, message} 响应包裹。"""

    async def test_create_response_shape(self, client):
        resp = await client.post(
            "/api/divinations",
            json={"method": "manual", "question": "契约", "yaos": [7] * 6},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["code"] == 0
        assert body["message"] == "ok"
        assert body["data"]["id"] > 0
        assert body["data"]["chart"]["original"]["name"]

    async def test_list_response_shape(self, client):
        await client.post(
            "/api/divinations", json={"method": "manual", "yaos": [7] * 6}
        )
        resp = await client.get("/api/divinations")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert isinstance(body["data"]["items"], list)
        assert isinstance(body["data"]["total"], int)


class TestCreateDivination:
    """POST /api/divinations。"""

    async def test_create_manual_201(self, client):
        """手动录卦：完整排盘返回。"""
        resp = await client.post(
            "/api/divinations",
            json={"method": "manual", "question": "测工作", "yaos": [9, 7, 7, 7, 7, 7]},
        )
        assert resp.status_code == 201
        data = resp.json()["data"]
        assert data["chart"]["original"]["name"] == "乾为天"
        assert data["chart"]["changed"]["name"] == "天风姤"
        assert data["chart"]["raw_yaos"] == [9, 7, 7, 7, 7, 7]

    async def test_create_cast_201(self, client):
        """摇卦：服务端随机六爻。"""
        resp = await client.post(
            "/api/divinations", json={"method": "cast", "question": "今日运势"}
        )
        assert resp.status_code == 201
        raw = resp.json()["data"]["chart"]["raw_yaos"]
        assert len(raw) == 6
        assert all(v in (6, 7, 8, 9) for v in raw)

    async def test_create_cast_without_question(self, client):
        """question 可选：省略也能创建。"""
        resp = await client.post("/api/divinations", json={"method": "cast"})
        assert resp.status_code == 201

    @pytest.mark.parametrize(
        "payload,status",
        [
            # manual 缺 yaos
            ({"method": "manual"}, 422),
            # yaos 长度非法
            ({"method": "manual", "yaos": [7] * 5}, 422),
            ({"method": "manual", "yaos": [7] * 7}, 422),
            ({"method": "manual", "yaos": []}, 422),
            # yaos 取值非法
            ({"method": "manual", "yaos": [7, 7, 7, 7, 7, 5]}, 422),
            ({"method": "manual", "yaos": [7, 7, 7, 7, 7, 10]}, 422),
            ({"method": "manual", "yaos": [7, 7, 7, 7, 7, "x"]}, 422),
            # method 非法
            ({"method": "random", "yaos": [7] * 6}, 422),
            ({"method": "", "yaos": [7] * 6}, 422),
            # question 超长
            ({"method": "cast", "question": "长" * 201}, 422),
        ],
        ids=[
            "manual缺yaos", "长度5", "长度7", "空数组",
            "含非法值5", "含非法值10", "含字符串", "method非法", "method空串", "question超长",
        ],
    )
    async def test_validation_errors_422(self, client, payload, status):
        """参数校验失败统一 422。"""
        resp = await client.post("/api/divinations", json=payload)
        assert resp.status_code == status

    async def test_missing_body_422(self, client):
        """空请求体 → 422。"""
        resp = await client.post("/api/divinations")
        assert resp.status_code == 422


class TestListDivinations:
    """GET /api/divinations。"""

    async def _create(self, client, yaos=None, question="问题"):
        payload = {"method": "manual", "question": question}
        if yaos:
            payload["yaos"] = yaos
        resp = await client.post("/api/divinations", json=payload)
        assert resp.status_code == 201
        return resp.json()["data"]["id"]

    async def test_empty_list(self, client):
        resp = await client.get("/api/divinations")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["items"] == []
        assert data["total"] == 0

    async def test_list_pagination(self, client):
        """创建 3 条，limit=2 分页。"""
        for i in range(3):
            await self._create(client, yaos=[7] * 6, question=f"问题{i}")

        page1 = (await client.get("/api/divinations", params={"limit": 2})).json()
        assert page1["data"]["total"] == 3
        assert len(page1["data"]["items"]) == 2

        page2 = (
            await client.get("/api/divinations", params={"limit": 2, "offset": 2})
        ).json()
        assert len(page2["data"]["items"]) == 1
        # 两页无重叠
        ids1 = {i["id"] for i in page1["data"]["items"]}
        ids2 = {i["id"] for i in page2["data"]["items"]}
        assert not (ids1 & ids2)

    async def test_list_item_lightweight_fields(self, client):
        """列表条目字段：无完整 chart（轻量）。"""
        await self._create(client, yaos=[9, 7, 7, 7, 7, 7], question="轻量")
        data = (await client.get("/api/divinations")).json()["data"]
        item = data["items"][0]
        assert set(item) == {
            "id", "question", "gua_name", "has_changed",
            "interpretation_source", "created_at",
        }
        assert item["gua_name"] == "乾为天"
        assert item["has_changed"] is True
        assert item["interpretation_source"] is None

    async def test_list_rejects_invalid_query_params(self, client):
        """limit/offset 越界 → 422。"""
        assert (
            await client.get("/api/divinations", params={"limit": 0})
        ).status_code == 422
        assert (
            await client.get("/api/divinations", params={"limit": 101})
        ).status_code == 422
        assert (
            await client.get("/api/divinations", params={"offset": -1})
        ).status_code == 422


class TestGetDivination:
    """GET /api/divinations/{id}。"""

    async def test_get_detail_200(self, client):
        created = (
            await client.post(
                "/api/divinations",
                json={"method": "manual", "question": "详情", "yaos": [8] * 6},
            )
        ).json()["data"]

        resp = await client.get(f"/api/divinations/{created['id']}")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["id"] == created["id"]
        assert data["chart"]["original"]["name"] == "坤为地"  # 全少阴
        assert data["interpretation"] is None  # 尚未解读

    async def test_get_detail_404(self, client):
        resp = await client.get("/api/divinations/9999")
        assert resp.status_code == 404
        assert "9999" in resp.json()["detail"]

    async def test_get_detail_invalid_id_422(self, client):
        """路径参数非整数 → 422。"""
        resp = await client.get("/api/divinations/abc")
        assert resp.status_code == 422
