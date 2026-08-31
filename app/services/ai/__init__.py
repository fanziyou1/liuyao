"""AI 解读模块包。

- ``client``：LLMClient 协议 + OpenAICompatClient（httpx 直连）
- ``prompt``：结构化 Prompt 模板
- ``interpreter``：AIInterpreter 状态机（超时/重试/校验/降级）
- ``fallback``：FallbackInterpreter 规则引擎降级
"""
from __future__ import annotations

from app.config import Settings
from app.models.schemas import InterpretationProvider
from app.services.ai.client import (
    LLMAuthError,
    LLMEmptyError,
    LLMError,
    LLMRetryableError,
    OpenAICompatClient,
)
from app.services.ai.fallback import FallbackInterpreter, static_fallback
from app.services.ai.interpreter import AIInterpreter
from app.services.ai.prompt import PromptBuilder

__all__ = [
    "LLMAuthError",
    "LLMEmptyError",
    "LLMError",
    "LLMRetryableError",
    "OpenAICompatClient",
    "FallbackInterpreter",
    "static_fallback",
    "AIInterpreter",
    "PromptBuilder",
    "create_default_provider",
]


def create_default_provider(settings: Settings) -> InterpretationProvider:
    """按配置组装默认解读 Provider（AIInterpreter + 全链路降级）。

    业务层只依赖 InterpretationProvider 协议；测试时可整体替换
    ``app.state.interpretation_provider``。
    """
    client = OpenAICompatClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
    )
    return AIInterpreter(
        client=client,
        builder=PromptBuilder(),
        fallback=FallbackInterpreter(),
        max_retries=settings.llm_max_retries,
        timeout=settings.llm_timeout,
        model_name=settings.llm_model,
    )
