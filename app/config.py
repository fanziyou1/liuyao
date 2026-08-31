"""应用配置：pydantic-settings 强类型 Settings。

环境变量（可通过 .env 或进程环境注入）：

- ``LLM_BASE_URL``   OpenAI 兼容接口地址（如 https://api.deepseek.com/v1）
- ``LLM_API_KEY``    API 密钥
- ``LLM_MODEL``      模型名
- ``LLM_TIMEOUT``    单次调用超时秒数（默认 30）
- ``LLM_MAX_RETRIES`` 校验/网络失败最大重试次数（默认 2）
- ``DATABASE_URL``   SQLAlchemy 连接串（默认锚定项目根的 liuyao.db 绝对路径）
- ``SESSION_SECRET`` 登录会话签名密钥（生产环境务必覆盖默认值）
- ``SESSION_EXPIRE_DAYS`` 会话有效期天数（默认 7）
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（app/ 的上一级），数据库默认锚定于此，
# 保证「无论从哪个工作目录启动 uvicorn，都读写同一个 liuyao.db」。
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """全局配置模型，字段与环境变量一一对应。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_timeout: float = 30.0
    llm_max_retries: int = 2

    # 注意：使用 posix 路径分隔符，兼容 sqlite:/// URL 解析（修复历史记录随启动目录漂移的 Bug）
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'liuyao.db').as_posix()}"

    session_secret: str = "liuyao-insecure-default-secret-change-me"
    session_expire_days: int = 7


@lru_cache
def get_settings() -> Settings:
    """返回进程级单例 Settings（lru_cache 保证只读一次环境）。"""
    return Settings()
