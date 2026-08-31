"""AuthService：用户注册 / 登录校验 / 会话 Token 签发与验证。

安全设计（零第三方依赖，标准库实现）：

- 密码存储：PBKDF2-SHA256，随机 16 字节盐，100,000 轮迭代，
  落库格式 ``salt_hex$hash_hex``，绝不存明文；
- 会话 Token：无状态 HMAC-SHA256 签名串 ``uid.exp.signature``，
  密钥来自 Settings.session_secret；验证使用 ``hmac.compare_digest``
  防时序攻击；exp 过期即失效；
- 所有函数均为纯逻辑（时间经参数可注入），便于测试。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db_models import User

# PBKDF2 参数
_PBKDF2_ITERATIONS = 100_000
_SALT_BYTES = 16

# 会话 Cookie 名
SESSION_COOKIE = "session"

# 已吊销 Token 集合（进程级内存黑名单）。
# 无状态 HMAC Token 本身无法"作废"，登出时将其加入黑名单实现即时吊销；
# 局限：服务重启后黑名单清空（未过期 Token 恢复可用）——单机应用可接受，
# 多实例部署需换成 Redis 等共享存储。
_revoked_tokens: set[str] = set()


def revoke_token(token: str, now: Optional[float] = None) -> None:
    """吊销一个会话 Token（登出时调用），顺手清理已过期的黑名单条目。"""
    _revoked_tokens.add(token)
    if now is None:
        now = time.time()
    expired = [t for t in _revoked_tokens if t.count(".") == 2 and float(t.split(".")[1]) < now]
    for item in expired:
        _revoked_tokens.discard(item)


def is_token_revoked(token: str) -> bool:
    """Token 是否已被吊销。"""
    return token in _revoked_tokens


# ---------------------------------------------------------------------------
# 密码哈希（纯函数）
# ---------------------------------------------------------------------------

def hash_password(password: str, salt: Optional[str] = None) -> str:
    """生成 PBKDF2-SHA256 密码摘要。

    Args:
        password: 明文密码。
        salt: 十六进制盐（测试时可固定）；None 时随机生成。

    Returns:
        ``salt_hex$hash_hex`` 格式字符串。
    """
    if salt is None:
        salt = secrets.token_hex(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS
    )
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验明文密码与落库摘要是否一致（恒定时间比较）。"""
    try:
        salt, expected_hex = stored.split("$", 1)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS
    )
    return hmac.compare_digest(digest.hex(), expected_hex)


# ---------------------------------------------------------------------------
# 会话 Token（纯函数）
# ---------------------------------------------------------------------------

def create_token(user_id: int, secret: str, expires_at: float) -> str:
    """签发会话 Token：``uid.exp.signature``（HMAC-SHA256）。"""
    payload = f"{user_id}.{int(expires_at)}"
    signature = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_token(token: str, secret: str, now: Optional[float] = None) -> Optional[int]:
    """验证会话 Token，返回 user_id；无效/过期/伪造返回 None。"""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    uid_str, exp_str, signature = parts
    payload = f"{uid_str}.{exp_str}"
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        user_id = int(uid_str)
        expires_at = float(exp_str)
    except ValueError:
        return None
    if now is None:
        now = time.time()
    if expires_at < now:
        return None
    return user_id


# ---------------------------------------------------------------------------
# 用户仓储 + 认证服务
# ---------------------------------------------------------------------------

class UserRepository:
    """users 表仓储。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_username(self, username: str) -> Optional[User]:
        """按用户名查用户（唯一约束）。"""
        stmt = select(User).where(User.username == username)
        return self.session.scalar(stmt)

    def get_by_id(self, user_id: int) -> Optional[User]:
        """按 id 查用户。"""
        return self.session.get(User, user_id)

    def create(self, username: str, password_hash: str, created_at: str) -> User:
        """插入用户并返回（含自增 id）。"""
        user = User(username=username, password_hash=password_hash, created_at=created_at)
        self.session.add(user)
        self.session.commit()
        self.session.refresh(user)
        return user


class AuthService:
    """注册 / 登录 / Token 编排服务。"""

    def __init__(
        self,
        repo: UserRepository,
        secret: str,
        expire_days: int = 7,
    ) -> None:
        self.repo = repo
        self.secret = secret
        self.expire_seconds = expire_days * 86400

    def register(self, username: str, password: str, created_at: str) -> User:
        """注册新用户。

        Raises:
            ValueError: 用户名已被占用。
        """
        if self.repo.get_by_username(username) is not None:
            raise ValueError(f"用户名 {username!r} 已被占用")
        return self.repo.create(username, hash_password(password), created_at)

    def authenticate(self, username: str, password: str) -> Optional[User]:
        """用户名 + 密码校验；成功返回 User，失败返回 None。"""
        user = self.repo.get_by_username(username)
        if user is None:
            # 仍执行一次哈希以拉平时序（不暴露"用户不存在"）
            verify_password(password, f"{'00' * _SALT_BYTES}${'00' * 32}")
            return None
        if not verify_password(password, user.password_hash):
            return None
        return user

    def issue_token(self, user_id: int, now: Optional[float] = None) -> str:
        """为用户签发会话 Token。"""
        if now is None:
            now = time.time()
        return create_token(user_id, self.secret, expires_at=now + self.expire_seconds)

    def resolve_token(self, token: Optional[str], now: Optional[float] = None) -> Optional[User]:
        """Token → User（验证签名、吊销状态与过期，并回查用户存在性）。"""
        if not token:
            return None
        if is_token_revoked(token):
            return None
        user_id = verify_token(token, self.secret, now=now)
        if user_id is None:
            return None
        return self.repo.get_by_id(user_id)
