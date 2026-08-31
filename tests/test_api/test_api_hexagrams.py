"""六十四卦查询 API 集成测试（httpx AsyncClient + 内存库）。

覆盖：
- GET /api/hexagrams（列表/搜索/无匹配/未登录 401）
- GET /api/hexagrams/lookup（黄金样本/格式非法 422）
- GET /api/hexagrams/{kingwen_no}（正常/越界 404/非整数 422）
- 页面 GET /hexagrams（登录 200 / 未登录 307 重定向）
"""
from __future__ import annotations


class TestListHexagrams:
    """GET /api/hexagrams?q=。"""

    async def test_list_all_without_query(self, client):
        resp = await client.get("/api/hexagrams")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["total"] == 64
        assert body["data"]["items"][0]["name"] == "乾为天"
        assert body["data"]["items"][0]["kingwen_no"] == 1

    async def test_list_all_with_empty_query(self, client):
        resp = await client.get("/api/hexagrams", params={"q": ""})
        assert resp.status_code == 200
        assert resp.json()["data"]["total"] == 64

    async def test_search_by_keyword(self, client):
        resp = await client.get("/api/hexagrams", params={"q": "大有"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["total"] == 1
        assert data["items"][0]["name"] == "火天大有"

    async def test_search_no_match(self, client):
        resp = await client.get("/api/hexagrams", params={"q": "不存在的卦"})
        assert resp.status_code == 200
        assert resp.json()["data"]["total"] == 0
        assert resp.json()["data"]["items"] == []

    async def test_search_query_too_long_422(self, client):
        resp = await client.get("/api/hexagrams", params={"q": "长" * 21})
        assert resp.status_code == 422

    async def test_requires_login(self, anon_client):
        resp = await anon_client.get("/api/hexagrams")
        assert resp.status_code == 401


class TestLookupHexagram:
    """GET /api/hexagrams/lookup?lines=。"""

    async def test_lookup_all_yang(self, client):
        resp = await client.get("/api/hexagrams/lookup", params={"lines": "1,1,1,1,1,1"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["name"] == "乾为天"
        assert data["lines"] == [1, 1, 1, 1, 1, 1]
        assert [y["stem"] + y["branch"] for y in data["yaos"]] == [
            "甲子", "甲寅", "甲辰", "壬午", "壬申", "壬戌",
        ]

    async def test_lookup_jiji(self, client):
        resp = await client.get("/api/hexagrams/lookup", params={"lines": "1,0,1,0,1,0"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["name"] == "水火既济"
        assert data["upper_trigram"] == "坎"
        assert data["lower_trigram"] == "离"

    async def test_lookup_bad_format_422(self, client):
        # 长度不足
        resp = await client.get("/api/hexagrams/lookup", params={"lines": "1,0,1"})
        assert resp.status_code == 422
        # 非法值
        resp = await client.get("/api/hexagrams/lookup", params={"lines": "1,0,2,0,1,0"})
        assert resp.status_code == 422
        # 含非法字符
        resp = await client.get("/api/hexagrams/lookup", params={"lines": "1,0,x,0,1,0"})
        assert resp.status_code == 422

    async def test_lookup_missing_param_422(self, client):
        resp = await client.get("/api/hexagrams/lookup")
        assert resp.status_code == 422

    async def test_requires_login(self, anon_client):
        resp = await anon_client.get("/api/hexagrams/lookup", params={"lines": "1,1,1,1,1,1"})
        assert resp.status_code == 401


class TestGetHexagramByNo:
    """GET /api/hexagrams/{kingwen_no}。"""

    async def test_get_no_1(self, client):
        resp = await client.get("/api/hexagrams/1")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["name"] == "乾为天"
        assert len(data["yaos"]) == 6

    async def test_get_no_63(self, client):
        resp = await client.get("/api/hexagrams/63")
        assert resp.status_code == 200
        assert resp.json()["data"]["name"] == "水火既济"

    async def test_out_of_range_404(self, client):
        assert (await client.get("/api/hexagrams/0")).status_code == 404
        assert (await client.get("/api/hexagrams/65")).status_code == 404

    async def test_non_integer_422(self, client):
        # "lookup" 已被具体路由先行匹配；此用其他非整数路径
        resp = await client.get("/api/hexagrams/abc")
        assert resp.status_code == 422

    async def test_requires_login(self, anon_client):
        resp = await anon_client.get("/api/hexagrams/1")
        assert resp.status_code == 401


class TestHexagramsPage:
    """页面路由。"""

    async def test_page_ok_when_logged_in(self, client):
        resp = await client.get("/hexagrams")
        assert resp.status_code == 200
        assert "六十四卦查询" in resp.text
        assert 'id="hexa-query"' in resp.text
        assert 'id="draw-yaos"' in resp.text

    async def test_page_redirects_when_anonymous(self, anon_client):
        resp = await anon_client.get("/hexagrams", follow_redirects=False)
        assert resp.status_code == 307
        assert resp.headers["location"].endswith("/login")

    async def test_nav_link_present(self, client):
        resp = await client.get("/hexagrams")
        assert 'href="/hexagrams"' in resp.text
