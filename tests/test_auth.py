"""认证（登录/注册/会话）与用户数据隔离测试。

覆盖：
- 密码哈希纯函数（哈希/校验/盐随机性/损坏摘要）；
- 会话 Token 纯函数（签发/验证/伪造/过期/格式错误）；
- AuthService（注册重名、登录成功/密码错/用户不存在）；
- API 端点（注册/登录/登出/me、401/409 路径、Cookie 属性）；
- 页面保护（未登录重定向 /login，登录后可访问）；
- 历史记录按用户隔离（A 看不到 B 的卦例）。
"""
from __future__ import annotations

import time

import pytest

from app.services.auth_service import (
    SESSION_COOKIE,
    AuthService,
    UserRepository,
    create_token,
    hash_password,
    verify_password,
    verify_token,
)

SECRET = "test-secret"
NOW = 1_000_000.0


# ---------------------------------------------------------------------------
# 密码哈希纯函数
# ---------------------------------------------------------------------------

class TestPasswordHash:
    def test_hash_and_verify_roundtrip(self):
        stored = hash_password("s3cret-pass")
        assert "$" in stored
        assert verify_password("s3cret-pass", stored)

    def test_wrong_password_rejected(self):
        stored = hash_password("s3cret-pass")
        assert not verify_password("wrong-pass", stored)

    def test_salt_is_random(self):
        assert hash_password("same") != hash_password("same")

    def test_fixed_salt_deterministic(self):
        assert hash_password("p", salt="ab") == hash_password("p", salt="ab")

    def test_malformed_stored_hash_rejected(self):
        assert not verify_password("p", "no-dollar-sign")
        assert not verify_password("p", "")


# ---------------------------------------------------------------------------
# 会话 Token 纯函数
# ---------------------------------------------------------------------------

class TestSessionToken:
    def test_create_and_verify(self):
        token = create_token(7, SECRET, expires_at=NOW + 100)
        assert verify_token(token, SECRET, now=NOW) == 7

    def test_expired_token_rejected(self):
        token = create_token(7, SECRET, expires_at=NOW - 1)
        assert verify_token(token, SECRET, now=NOW) is None

    def test_forged_signature_rejected(self):
        token = create_token(7, SECRET, expires_at=NOW + 100)
        uid, exp, _sig = token.split(".")
        forged = f"{uid}.{exp}.{'0' * 64}"
        assert verify_token(forged, SECRET, now=NOW) is None

    def test_wrong_secret_rejected(self):
        token = create_token(7, SECRET, expires_at=NOW + 100)
        assert verify_token(token, "other-secret", now=NOW) is None

    @pytest.mark.parametrize("bad", ["", "1.2", "1.2.3.4", "a.b.3", "1.b.3"])
    def test_malformed_tokens_rejected(self, bad):
        assert verify_token(bad, SECRET, now=NOW) is None


# ---------------------------------------------------------------------------
# AuthService（基于内存库）
# ---------------------------------------------------------------------------

class TestAuthService:
    @pytest.fixture
    def service(self, memory_session_factory):
        return AuthService(UserRepository(memory_session_factory()), secret=SECRET, expire_days=1)

    def test_register_and_authenticate(self, service):
        user = service.register("alice", "pass123", created_at="2026-01-01T00:00:00+08:00")
        assert user.id == 1
        found = service.authenticate("alice", "pass123")
        assert found is not None and found.username == "alice"

    def test_register_duplicate_username(self, service):
        service.register("alice", "pass123", created_at="t")
        with pytest.raises(ValueError, match="已被占用"):
            service.register("alice", "other456", created_at="t")

    def test_authenticate_wrong_password(self, service):
        service.register("alice", "pass123", created_at="t")
        assert service.authenticate("alice", "nope12") is None

    def test_authenticate_unknown_user(self, service):
        assert service.authenticate("ghost", "pass123") is None

    def test_issue_and_resolve_token(self, service):
        user = service.register("alice", "pass123", created_at="t")
        token = service.issue_token(user.id, now=NOW)
        resolved = service.resolve_token(token, now=NOW + 10)
        assert resolved is not None and resolved.id == user.id

    def test_resolve_expired_token(self, service):
        user = service.register("alice", "pass123", created_at="t")
        token = service.issue_token(user.id, now=NOW)  # 1 天后过期
        assert service.resolve_token(token, now=NOW + 2 * 86400) is None

    def test_resolve_none_token(self, service):
        assert service.resolve_token(None) is None


# ---------------------------------------------------------------------------
# API 端点
# ---------------------------------------------------------------------------

class TestAuthAPI:
    async def test_register_sets_cookie_and_autologin(self, anon_client):
        resp = await anon_client.post(
            "/api/auth/register", json={"username": "newuser", "password": "pass123456"}
        )
        assert resp.status_code == 201
        assert resp.json()["code"] == 0
        assert SESSION_COOKIE in resp.cookies
        me = await anon_client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["data"]["username"] == "newuser"

    async def test_register_duplicate_conflict(self, anon_client):
        payload = {"username": "dup", "password": "pass123456"}
        assert (await anon_client.post("/api/auth/register", json=payload)).status_code == 201
        resp = await anon_client.post("/api/auth/register", json=payload)
        assert resp.status_code == 409

    async def test_register_validation_422(self, anon_client):
        resp = await anon_client.post(
            "/api/auth/register", json={"username": "a", "password": "123"}
        )
        assert resp.status_code == 422

    async def test_login_success(self, anon_client):
        await anon_client.post(
            "/api/auth/register", json={"username": "bob", "password": "pass123456"}
        )
        resp = await anon_client.post(
            "/api/auth/login", json={"username": "bob", "password": "pass123456"}
        )
        assert resp.status_code == 200
        assert SESSION_COOKIE in resp.cookies

    async def test_login_wrong_password_401(self, anon_client):
        await anon_client.post(
            "/api/auth/register", json={"username": "bob", "password": "pass123456"}
        )
        resp = await anon_client.post(
            "/api/auth/login", json={"username": "bob", "password": "wrongpass"}
        )
        assert resp.status_code == 401

    async def test_login_unknown_user_401(self, anon_client):
        resp = await anon_client.post(
            "/api/auth/login", json={"username": "ghost", "password": "whatever1"}
        )
        assert resp.status_code == 401

    async def test_logout_clears_session(self, client):
        resp = await client.post("/api/auth/logout")
        assert resp.status_code == 200
        me = await client.get("/api/auth/me")
        assert me.status_code == 401

    async def test_logout_revokes_token_server_side(self, client):
        """登出后即便客户端保留旧 Token，也应立即失效（服务端吊销）。"""
        token = client.cookies.get(SESSION_COOKIE)
        assert token
        await client.post("/api/auth/logout")
        # 手动把旧 Token 塞回去（模拟恶意客户端）
        client.cookies.set(SESSION_COOKIE, token)
        assert (await client.get("/api/auth/me")).status_code == 401
        assert (await client.get("/api/divinations")).status_code == 401

    async def test_me_requires_login(self, anon_client):
        assert (await anon_client.get("/api/auth/me")).status_code == 401

    async def test_cookie_is_httponly(self, anon_client):
        resp = await anon_client.post(
            "/api/auth/register", json={"username": "carol", "password": "pass123456"}
        )
        set_cookie = resp.headers.get("set-cookie", "")
        assert "httponly" in set_cookie.lower()
        assert "samesite=lax" in set_cookie.lower()


# ---------------------------------------------------------------------------
# 页面与 API 的登录保护
# ---------------------------------------------------------------------------

class TestLoginProtection:
    @pytest.mark.parametrize("path", ["/", "/history", "/divinations/1"])
    async def test_pages_redirect_to_login(self, anon_client, path):
        resp = await anon_client.get(path, follow_redirects=False)
        assert resp.status_code == 307
        assert resp.headers["location"] == "/login"

    async def test_login_page_public(self, anon_client):
        assert (await anon_client.get("/login")).status_code == 200

    @pytest.mark.parametrize(
        "method,path",
        [
            ("POST", "/api/divinations"),
            ("GET", "/api/divinations"),
            ("GET", "/api/divinations/1"),
            ("POST", "/api/divinations/1/interpret"),
        ],
    )
    async def test_api_requires_login_401(self, anon_client, method, path):
        resp = await anon_client.request(method, path, json={"method": "cast"} if method == "POST" else None)
        assert resp.status_code == 401

    async def test_logged_in_pages_accessible(self, client):
        assert (await client.get("/")).status_code == 200
        assert (await client.get("/history")).status_code == 200


# ---------------------------------------------------------------------------
# 历史记录按用户隔离
# ---------------------------------------------------------------------------

class TestUserIsolation:
    @pytest.fixture
    async def user_b(self, anon_client):
        """第二个用户（独立登录态）。"""
        resp = await anon_client.post(
            "/api/auth/register", json={"username": "mallory", "password": "pass123456"}
        )
        assert resp.status_code == 201
        return anon_client

    async def test_user_b_cannot_see_user_a_history(self, client, user_b):
        # 用户 A（client）创建卦例
        resp = await client.post(
            "/api/divinations",
            json={"method": "manual", "question": "A的卦", "yaos": [7, 8, 8, 8, 7, 7]},
        )
        assert resp.status_code == 201
        div_id = resp.json()["data"]["id"]

        # 用户 B（user_b）列表为空、看不到详情
        listing = await user_b.get("/api/divinations")
        assert listing.json()["data"]["total"] == 0
        assert (await user_b.get(f"/api/divinations/{div_id}")).status_code == 404
        detail_page = await user_b.get(f"/divinations/{div_id}", follow_redirects=False)
        assert detail_page.status_code == 404

        # 用户 A 自己可见
        assert (await client.get(f"/api/divinations/{div_id}")).status_code == 200

    async def test_user_b_cannot_interpret_others(self, client, user_b):
        resp = await client.post(
            "/api/divinations",
            json={"method": "manual", "question": "A的卦", "yaos": [9, 7, 8, 8, 7, 6]},
        )
        div_id = resp.json()["data"]["id"]
        resp_b = await user_b.post(f"/api/divinations/{div_id}/interpret")
        assert resp_b.status_code == 404

    async def test_histories_are_independent(self, client, user_b):
        for _ in range(2):
            await client.post(
                "/api/divinations",
                json={"method": "manual", "question": "A", "yaos": [7, 8, 8, 8, 7, 7]},
            )
        await user_b.post(
            "/api/divinations",
            json={"method": "manual", "question": "B", "yaos": [9, 9, 9, 9, 9, 9]},
        )
        a_total = (await client.get("/api/divinations")).json()["data"]["total"]
        b_total = (await user_b.get("/api/divinations")).json()["data"]["total"]
        assert a_total == 2
        assert b_total == 1


# ---------------------------------------------------------------------------
# 数据库路径 Bug 修复（历史记录随启动目录漂移）
# ---------------------------------------------------------------------------

class TestDatabasePathFix:
    def test_default_database_url_is_absolute(self):
        from app.config import PROJECT_ROOT, Settings

        url = Settings().database_url
        assert url.startswith("sqlite:///")
        assert "liuyao.db" in url
        # 锚定项目根（绝对路径），不随 cwd 漂移
        assert PROJECT_ROOT.as_posix() in url

    def test_env_override_still_works(self, monkeypatch):
        from app.config import Settings

        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
        assert Settings().database_url == "sqlite:///:memory:"

    def test_explicit_relative_url_not_default(self):
        """默认值不得再是 ./liuyao.db 相对路径（回归防线）。"""
        from app.config import Settings

        assert Settings().database_url != "sqlite:///./liuyao.db"
