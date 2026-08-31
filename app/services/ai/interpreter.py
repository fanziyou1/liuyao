"""AIInterpreter：超时 / 重试 / 校验 / 降级 状态机（实现 InterpretationProvider）。

状态机（架构 §5.2）：

1. 构建 Prompt → 循环至多 ``1 + max_retries`` 次：
   - ``LLMAuthError``（401/403/429/未配密钥）→ **立即降级**；
   - ``LLMEmptyError``（空内容）→ 立即降级；
   - ``httpx.TimeoutException`` / ``TransportError`` / ``LLMRetryableError`` → 重试；
   - 正常返回 → strip markdown 围栏 → ``json.loads`` → Pydantic 校验：
     - ``JSONDecodeError`` / ``ValidationError`` → 携修正指令重试；
     - 通过 → 标记 source="ai", degraded=False 返回。
2. 重试耗尽或不可重试错误 → 委托 ``FallbackInterpreter``；
3. 降级引擎自身异常 → ``static_fallback`` 静态兜底（永不抛 5xx）。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

import httpx
from pydantic import ValidationError

from app.models.schemas import (
    AIInterpretation,
    ChartResult,
    LLMClient,
    LLMInterpretationPayload,
)
from app.services.ai.client import (
    LLMAuthError,
    LLMEmptyError,
    LLMRetryableError,
)
from app.services.ai.fallback import FallbackInterpreter, static_fallback
from app.services.ai.prompt import PromptBuilder

logger = logging.getLogger(__name__)

# 匹配 ```json ... ``` 或 ``` ... ``` 围栏
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)

# 重试时附加的修正指令
_JSON_CORRECTION_MESSAGE = (
    "你上一次的输出不是合法 JSON 或不符合 Schema 要求。"
    "请重新输出，且只输出一个符合以下 Schema 的 JSON 对象，"
    "不要包含任何 markdown 代码块标记、注释或额外文字：\n"
    '{"summary": "string", "yongshen_analysis": "string", "wangshuai": "string",'
    ' "dimensions": [{"dimension": "string", "verdict": "string"}],'
    ' "advice": ["string"]}'
)


def strip_code_fence(text: str) -> str:
    """剥离 markdown 代码围栏（```json ... ```）。"""
    match = _CODE_FENCE_RE.match(text)
    return match.group(1) if match else text


def extract_json_object(text: str) -> str:
    """容忍性提取：优先整体，失败则取首个 { 到最后一个 } 之间的片段。"""
    stripped = strip_code_fence(text).strip()
    try:
        json.loads(stripped)
        return stripped
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start != -1 and end > start:
            return stripped[start : end + 1]
        return stripped


class AIInterpreter:
    """AI 解读编排器（超时/重试/校验/降级状态机）。"""

    def __init__(
        self,
        client: LLMClient,
        builder: Optional[PromptBuilder] = None,
        fallback: Optional[FallbackInterpreter] = None,
        max_retries: int = 2,
        timeout: float = 30.0,
        model_name: str = "",
    ) -> None:
        """构造函数注入全部依赖（测试可替换任意一环）。

        Args:
            client: LLMClient 协议实现（真实 httpx 客户端或 Fake）。
            builder: Prompt 构建器，默认 PromptBuilder()。
            fallback: 降级引擎，默认 FallbackInterpreter()。
            max_retries: 最大重试次数（不含首次尝试）。
            timeout: 单次 LLM 调用超时秒数。
            model_name: 记录进解读结果的模型名（client 协议不暴露 model 字段）。
        """
        self.client = client
        self.builder = builder or PromptBuilder()
        self.fallback = fallback or FallbackInterpreter()
        self.max_retries = max(0, int(max_retries))
        self.timeout = float(timeout)
        self.model_name = model_name

    async def interpret(self, chart: ChartResult) -> AIInterpretation:
        """主入口：生成结构化解读，任何异常路径最终都返回可用结果。"""
        messages = self.builder.build(chart)
        correction: list[dict[str, str]] = []

        for _attempt in range(1 + self.max_retries):
            try:
                raw = await self.client.chat(messages + correction, timeout=self.timeout)
            except (LLMAuthError, LLMEmptyError) as exc:
                # 认证/限流/空内容：不可重试，立即降级
                logger.warning("LLM 不可重试错误，直接降级: %s", exc)
                break
            except (httpx.TimeoutException, httpx.TransportError, LLMRetryableError) as exc:
                # 超时/网络/5xx：可重试
                logger.warning("LLM 可重试错误（超时/网络/5xx）: %s", exc)
                continue
            except Exception as exc:  # noqa: BLE001 - 未知异常按可重试处理
                logger.warning("LLM 调用出现未知异常（按可重试处理）: %s", exc)
                continue

            try:
                return self._validate(raw)
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                logger.warning("LLM 输出校验失败（第 %d 次尝试）: %s", _attempt + 1, exc)
                correction = [{"role": "user", "content": _JSON_CORRECTION_MESSAGE}]

        return await self._safe_fallback(chart)

    # ------------------------------------------------------------------
    # 内部步骤
    # ------------------------------------------------------------------

    def _validate(self, raw: str) -> AIInterpretation:
        """校验 LLM 原始输出并装配 AIInterpretation。

        Raises:
            json.JSONDecodeError: JSON 解析失败。
            pydantic.ValidationError: Schema 校验失败。
        """
        if raw is None or not raw.strip():
            raise ValueError("LLM 输出为空")
        data = json.loads(extract_json_object(raw))
        payload = LLMInterpretationPayload.model_validate(data)
        return AIInterpretation(
            source="ai",
            degraded=False,
            model=self.model_name,
            **payload.model_dump(),
        )

    async def _safe_fallback(self, chart: ChartResult) -> AIInterpretation:
        """降级 + 静态兜底双保险，任何情况下不抛异常。"""
        try:
            return await self.fallback.interpret(chart)
        except Exception:  # noqa: BLE001 - 降级引擎自身异常 → 静态兜底
            logger.exception("降级引擎异常，返回静态兜底解读")
            return static_fallback(chart)
