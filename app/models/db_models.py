"""SQLAlchemy ORM 模型：users + divinations。

设计要点：

- ``chart_json`` 为排盘结果冻结快照（算法升级不影响历史回看）；
- ``interpretation_history`` 为 JSON 数组，重新生成解读时旧版本 append 保留；
- ``user_id`` 关联 users 表，历史记录按登录用户隔离；
- ``users.password_hash`` 存储 PBKDF2-SHA256 摘要（``salt$hex`` 格式），绝不存明文。
"""
from __future__ import annotations

from sqlalchemy import CheckConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """ORM 声明基类。"""


class User(Base):
    """用户表（登录功能）。"""

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username", name="uq_users_username"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default="")

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<User id={self.id} username={self.username!r}>"


class Divination(Base):
    """卦例存档表。"""

    __tablename__ = "divinations"
    __table_args__ = (
        CheckConstraint("method IN ('cast', 'manual')", name="ck_divinations_method"),
        Index("idx_divinations_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    question: Mapped[str] = mapped_column(Text, nullable=False, default="")
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    yaos_json: Mapped[str] = mapped_column(Text, nullable=False)
    chart_json: Mapped[str] = mapped_column(Text, nullable=False)
    interpretation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    interpretation_source: Mapped[str | None] = mapped_column(String(16), nullable=True)
    interpretation_history: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(Text, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Divination id={self.id} method={self.method} question={self.question!r}>"
