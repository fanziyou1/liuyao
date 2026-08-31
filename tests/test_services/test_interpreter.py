"""AIInterpreter 状态机与 PromptBuilder 测试。

被测模块：``app.services.ai.interpreter`` / ``app.services.ai.prompt``。

七场景覆盖（架构 §5.2 状态机）：

1. 正常路径：LLM 返回合法 JSON → source=ai、degraded=False；
2. 超时重试耗尽（timeout×3）→ 降级 fallback；
3. 坏 JSON → 携修正指令重试 → 第二次成功；
4. Schema 校验失败重试耗尽 → 降级；
5. 401 认证错误 → 不重试直接降级；
6. 空内容 → 直接降级；
7. 降级引擎自身异常 → static_fallback 静态兜底。

另覆盖：markdown 围栏剥离、容忍性 JSON 提取、Prompt 内容
（用神框架 / JSON 指令 / 排盘数据 / 世应动爻标记）、重试次数上限。
"""
from __future__ import annotations

import json

import httpx
import pytest

from app.services.ai.fallback import FallbackInterpreter, static_fallback
from app.services.ai.interpreter import (
    AIInterpreter,
    extract_json_object,
    strip_code_fence,
)
from app.services.ai.prompt import SYSTEM_PROMPT, PromptBuilder
from app.services.ai.client import (
    LLMAuthError,
    LLMEmptyError,
    LLMRetryableError,
)
from tests.conftest import make_chart

# 合法的 LLM JSON 输出样本
VALID_AI_JSON = json.dumps(
    {
        "summary": "乾为天卦象刚健，问工作可得贵人相助。",
        "yongshen_analysis": "测工作以官鬼午火为用神，午火持世有力。",
        "wangshuai": "用神午火得月建扶助，旺相有力。",
        "dimensions": [
            {"dimension": "事业", "verdict": "吉，宜进取"},
            {"dimension": "财运", "verdict": "平"},
        ],
        "advice": ["宜主动争取机会", "注意团队协作"],
    },
    ensure_ascii=False,
)

# Schema 校验失败的输出（缺必填字段 summary）
INVALID_SCHEMA_JSON = json.dumps(
    {"yongshen_analysis": "x", "wangshuai": "y", "advice": ["z"]},
    ensure_ascii=False,
)


def make_interpreter(fake_llm, max_retries: int = 2, fallback=None) -> AIInterpreter:
    """构造注入 FakeLLMClient 的被测 AIInterpreter。"""
    return AIInterpreter(
        client=fake_llm,
        builder=PromptBuilder(),
        fallback=fallback if fallback is not None else FallbackInterpreter(),
        max_retries=max_retries,
        timeout=1.0,
        model_name="fake-model",
    )


class TestInterpreterHappyPath:
    """场景 1：正常路径。"""

    async def test_valid_json_returns_ai_result(self, fake_llm):
        fake_llm.responses = [VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "ai"
        assert result.degraded is False
        assert result.model == "fake-model"
        assert result.summary.startswith("乾为天")
        assert result.wangshuai.startswith("用神午火")
        assert len(result.dimensions) == 2
        assert result.dimensions[0].dimension == "事业"
        assert result.advice == ["宜主动争取机会", "注意团队协作"]

    async def test_markdown_fenced_json_accepted(self, fake_llm):
        """LLM 用 ```json 围栏包裹输出也能解析成功。"""
        fake_llm.responses = [f"```json\n{VALID_AI_JSON}\n```"]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())
        assert result.source == "ai"
        assert result.degraded is False

    async def test_json_with_leading_prose_accepted(self, fake_llm):
        """输出前后带说明文字时做容忍性提取。"""
        fake_llm.responses = [
            f"以下是分析结果：\n{VALID_AI_JSON}\n以上仅供参考。"
        ]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())
        assert result.source == "ai"

    async def test_prompt_sent_to_llm(self, fake_llm):
        """发给 LLM 的 messages 是 system + user 两条。"""
        fake_llm.responses = [VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        await interpreter.interpret(make_chart(question="测工作"))
        assert fake_llm.call_count == 1
        messages = fake_llm.calls[0]
        assert len(messages) == 2
        assert messages[0]["role"] == "system"
        assert messages[1]["role"] == "user"
        assert "测工作" in messages[1]["content"]

    async def test_empty_dimensions_normalized(self, fake_llm):
        """dimensions 为空列表时归一化为「其他」维度（不校验失败）。"""
        payload = json.loads(VALID_AI_JSON)
        payload["dimensions"] = []
        fake_llm.responses = [json.dumps(payload, ensure_ascii=False)]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())
        assert result.source == "ai"
        assert result.dimensions[0].dimension == "其他"


class TestInterpreterRetry:
    """场景 2/3：超时重试与坏 JSON 修正重试。"""

    async def test_timeout_exhausted_falls_back(self, fake_llm):
        """超时 ×（1 + max_retries=2）= 3 次尝试后降级。"""
        fake_llm.errors = [httpx.ConnectTimeout("超时")] * 3
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "fallback"
        assert result.degraded is True
        assert fake_llm.call_count == 3, "应恰好尝试 3 次（1 首试 + 2 重试）"

    async def test_timeout_then_success(self, fake_llm):
        """第一次超时、第二次成功 → 最终 AI 结果，共 2 次调用。"""
        fake_llm.errors = [httpx.ConnectTimeout("第一次超时")]
        fake_llm.responses = [VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "ai"
        assert fake_llm.call_count == 2

    async def test_bad_json_retries_with_correction_then_success(self, fake_llm):
        """场景 3：坏 JSON → 重试 Prompt 携带修正指令 → 成功。"""
        fake_llm.responses = ["这不是JSON{{{", VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "ai"
        assert fake_llm.call_count == 2
        # 第二次调用的消息应包含修正指令
        second_call = fake_llm.calls[1]
        assert any("不是合法 JSON" in m["content"] for m in second_call)

    async def test_schema_validation_failure_retries(self, fake_llm):
        """场景 4：合法 JSON 但缺字段 → 校验失败重试 → 第二次成功。"""
        fake_llm.responses = [INVALID_SCHEMA_JSON, VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "ai"
        assert fake_llm.call_count == 2

    async def test_schema_failure_exhausted_falls_back(self, fake_llm):
        """校验失败重试耗尽 → 降级。"""
        fake_llm.responses = [INVALID_SCHEMA_JSON] * 3
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "fallback"
        assert result.degraded is True
        assert fake_llm.call_count == 3

    async def test_empty_string_response_counts_as_retryable(self, fake_llm):
        """空字符串输出按校验失败处理（重试后仍空 → 降级）。"""
        fake_llm.responses = ["", "", ""]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())
        assert result.source == "fallback"
        assert fake_llm.call_count == 3

    async def test_retryable_llm_error_retries(self, fake_llm):
        """LLMRetryableError（5xx）→ 重试 → 成功。"""
        fake_llm.errors = [LLMRetryableError("HTTP 502")]
        fake_llm.responses = [VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())
        assert result.source == "ai"
        assert fake_llm.call_count == 2

    async def test_unknown_exception_treated_as_retryable(self, fake_llm):
        """未知异常按可重试处理（不崩溃）。"""
        fake_llm.errors = [RuntimeError("意外错误")]
        fake_llm.responses = [VALID_AI_JSON]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())
        assert result.source == "ai"
        assert fake_llm.call_count == 2

    async def test_max_retries_zero_single_attempt(self, fake_llm):
        """max_retries=0 → 仅 1 次尝试即降级。"""
        fake_llm.errors = [httpx.ConnectTimeout("超时")]
        interpreter = make_interpreter(fake_llm, max_retries=0)
        result = await interpreter.interpret(make_chart())
        assert result.source == "fallback"
        assert fake_llm.call_count == 1

    async def test_retry_cap_not_exceeded(self, fake_llm):
        """重试上限铁律：max_retries=2 时总调用数永不超过 3。"""
        fake_llm.errors = [httpx.ConnectTimeout("超时")] * 10
        interpreter = make_interpreter(fake_llm)
        await interpreter.interpret(make_chart())
        assert fake_llm.call_count <= 3


class TestInterpreterNoRetryDegrade:
    """场景 5/6：不可重试错误 → 立即降级。"""

    async def test_auth_error_no_retry(self, fake_llm):
        """401 认证错误：1 次调用后直接降级，不重试。"""
        fake_llm.errors = [LLMAuthError(401, "未授权")]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "fallback"
        assert result.degraded is True
        assert fake_llm.call_count == 1, "认证错误不应重试"

    async def test_empty_content_no_retry(self, fake_llm):
        """空内容错误：1 次调用后直接降级。"""
        fake_llm.errors = [LLMEmptyError("空内容")]
        interpreter = make_interpreter(fake_llm)
        result = await interpreter.interpret(make_chart())

        assert result.source == "fallback"
        assert fake_llm.call_count == 1, "空内容不应重试"


class TestInterpreterStaticFallback:
    """场景 7：降级引擎自身异常 → 静态兜底。"""

    async def test_fallback_engine_failure_returns_static(self, fake_llm):
        """降级引擎抛异常时返回 static_fallback，永不向调用方抛错。"""
        fake_llm.errors = [LLMAuthError(401)]

        class BrokenFallback:
            async def interpret(self, chart):
                raise RuntimeError("降级引擎崩溃")

        interpreter = make_interpreter(fake_llm, fallback=BrokenFallback())
        result = await interpreter.interpret(make_chart(raw_yaos=[9, 7, 7, 7, 7, 7]))

        assert result.source == "fallback"
        assert result.degraded is True
        assert result.model == "static-fallback"
        assert "乾为天" in result.summary  # 静态兜底仍带卦名


class TestJsonHelpers:
    """strip_code_fence / extract_json_object 单元测试。"""

    def test_strip_plain_json(self):
        assert strip_code_fence('{"a": 1}') == '{"a": 1}'

    def test_strip_json_fence(self):
        assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'

    def test_strip_plain_fence(self):
        assert strip_code_fence('```\n{"a": 1}\n```') == '{"a": 1}'

    def test_no_fence_unchanged(self):
        assert strip_code_fence("普通文本") == "普通文本"

    def test_extract_pure_json(self):
        assert extract_json_object('{"a": 1}') == '{"a": 1}'

    def test_extract_from_prose(self):
        text = '前缀说明 {"a": 1} 后缀说明'
        assert extract_json_object(text) == '{"a": 1}'

    def test_extract_from_fence_with_prose(self):
        text = f'说明文字\n```json\n{VALID_AI_JSON}\n```\n补充'
        extracted = extract_json_object(text)
        assert json.loads(extracted)["summary"].startswith("乾为天")

    def test_no_braces_returns_as_is(self):
        assert extract_json_object("没有大括号") == "没有大括号"


class TestPromptBuilder:
    """PromptBuilder：内容正确性。"""

    @pytest.fixture
    def builder(self):
        return PromptBuilder()

    @pytest.fixture
    def moving_chart(self):
        """带动爻的卦（乾之姤样本）。"""
        return make_chart(raw_yaos=[9, 7, 7, 7, 7, 7], question="测工作")

    @pytest.fixture
    def static_chart(self):
        return make_chart(raw_yaos=[7, 8, 8, 8, 7, 7], question="")

    def test_system_prompt_contains_framework(self):
        """System Prompt 必须含用神框架与 JSON-only 指令。"""
        for keyword in ("用神", "旺衰", "JSON"):
            assert keyword in SYSTEM_PROMPT
        assert "只输出一个 JSON 对象" in SYSTEM_PROMPT

    def test_build_returns_system_user_messages(self, builder, moving_chart):
        messages = builder.build(moving_chart)
        assert [m["role"] for m in messages] == ["system", "user"]
        assert messages[0]["content"] == SYSTEM_PROMPT

    def test_user_prompt_contains_chart_data(self, builder, moving_chart):
        """User Prompt 含占问、四柱干支、卦名卦宫。

        注：make_chart 默认 now=2024-06-15 10:30 → 甲辰年 庚午月 庚戌日。
        """
        content = builder.build(moving_chart)[1]["content"]
        assert "测工作" in content
        assert "乾为天" in content
        assert "庚戌" in content          # 日柱
        assert "甲辰" in content          # 年柱
        assert "乾" in content and "金" in content  # 卦宫与五行

    def test_user_prompt_contains_yao_details(self, builder, moving_chart):
        """六爻明细：纳甲干支 + 六神 + 世应 + 动爻标记。"""
        content = builder.build(moving_chart)[1]["content"]
        assert "甲子" in content           # 初爻纳甲
        assert "壬戌" in content           # 上爻纳甲
        assert "世" in content and "应" in content
        assert "初爻" in content and "上爻" in content

    def test_moving_chart_prompt_describes_change(self, builder, moving_chart):
        """动爻与变卦描述。"""
        content = builder.build(moving_chart)[1]["content"]
        assert "动爻" in content
        assert "天风姤" in content          # 变卦名
        assert "老阳" in content

    def test_static_chart_prompt_says_jing(self, builder, static_chart):
        """静卦：动爻处标注静卦、变卦为「无」。"""
        content = builder.build(static_chart)[1]["content"]
        assert "无动爻，为静卦" in content
        assert "变卦：无" in content

    def test_empty_question_fallback_text(self, builder, static_chart):
        """空占问事项的兜底文案。"""
        content = builder.build(static_chart)[1]["content"]
        assert "未注明" in content

    def test_yao_lines_rendered_top_down(self, builder, moving_chart):
        """六爻展示顺序：上爻在前、初爻在后。"""
        content = builder.build(moving_chart)[1]["content"]
        pos_top = content.index("上爻")
        pos_bottom = content.index("初爻")
        assert pos_top < pos_bottom


class TestAIInterpreterConstruction:
    """构造与默认值。"""

    def test_default_dependencies_created(self, fake_llm):
        """不传 builder/fallback 时使用默认实例。"""
        interpreter = AIInterpreter(client=fake_llm)
        assert isinstance(interpreter.builder, PromptBuilder)
        assert isinstance(interpreter.fallback, FallbackInterpreter)
        assert interpreter.max_retries == 2
        assert interpreter.timeout == 30.0

    def test_negative_max_retries_clamped_to_zero(self, fake_llm):
        interpreter = AIInterpreter(client=fake_llm, max_retries=-5)
        assert interpreter.max_retries == 0

    async def test_static_fallback_without_chart(self):
        """static_fallback(None) 也能返回合法解读。"""
        result = static_fallback(None)
        assert result.source == "fallback"
        assert result.degraded is True
        assert "未知卦象" in result.summary
        assert result.model == "static-fallback"
