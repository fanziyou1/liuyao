"""领域模型（Pydantic）与抽象协议。

本模块是全项目的「类型中枢」：

- 算法层（algorithms/）只允许 import 本模块的类型与模型；
- 业务层（services/）通过 ``InterpretationProvider`` 协议依赖倒置；
- AI 层（services/ai/）通过 ``LLMClient`` 协议解耦真实 HTTP 客户端。

全链路顺序约定：任何 ``list[int]`` / ``list[Yao]`` 长度恒为 6，
**index 0 = 初爻，index 5 = 上爻**，爻值 ∈ {6,7,8,9}。
"""
from __future__ import annotations

from enum import IntEnum
from typing import Any, Literal, Optional, Protocol, runtime_checkable

from pydantic import BaseModel, Field, field_validator, model_validator

# 合法爻值
VALID_YAO_VALUES = frozenset({6, 7, 8, 9})

Method = Literal["cast", "manual"]


class YaoType(IntEnum):
    """爻的四种状态（铜钱法）。

    - 三背 = 老阳（9，动爻）
    - 三字 = 老阴（6，动爻）
    - 一背两字 = 少阳（7）
    - 两背一字 = 少阴（8）
    """

    OLD_YANG = 9
    YOUNG_YANG = 7
    OLD_YIN = 6
    YOUNG_YIN = 8

    def is_yin(self) -> bool:
        """是否阴爻。"""
        return self in (YaoType.OLD_YIN, YaoType.YOUNG_YIN)

    def is_moving(self) -> bool:
        """是否动爻（老阴/老阳）。"""
        return self in (YaoType.OLD_YIN, YaoType.OLD_YANG)

    def label(self) -> str:
        """中文标签：老阳/少阳/老阴/少阴。"""
        return {
            YaoType.OLD_YANG: "老阳",
            YaoType.YOUNG_YANG: "少阳",
            YaoType.OLD_YIN: "老阴",
            YaoType.YOUNG_YIN: "少阴",
        }[self]

    @classmethod
    def from_value(cls, value: int) -> "YaoType":
        """按 6/7/8/9 取枚举，非法值抛 ValueError。"""
        try:
            return cls(value)
        except ValueError as exc:
            raise ValueError(f"非法爻值: {value!r}，必须属于 {{6,7,8,9}}") from exc


class Yao(BaseModel):
    """单爻：位置、属性、纳甲干支、六亲、六神、世应标记。"""

    position: int = Field(ge=1, le=6, description="1=初爻 … 6=上爻")
    yao_type: YaoType
    stem: str = Field(default="", description="天干（纳甲）")
    branch: str = Field(default="", description="地支（纳甲）")
    liuqin: str = Field(default="", description="六亲")
    liushen: str = Field(default="", description="六神")
    is_shi: bool = Field(default=False, description="是否世爻")
    is_ying: bool = Field(default=False, description="是否应爻")

    @property
    def is_moving(self) -> bool:
        """是否动爻。"""
        return self.yao_type.is_moving()


class Gua(BaseModel):
    """一卦（主卦或变卦）：卦名、卦宫、六爻全息。"""

    kingwen_no: int = Field(ge=1, le=64, description="《周易》卦序号")
    name: str = Field(description="卦名，如 乾为天")
    palace: str = Field(description="卦宫，如 乾")
    palace_element: str = Field(description="宫五行，如 金")
    yaos: list[Yao] = Field(description="index0=初爻 … index5=上爻")
    shi_pos: int = Field(ge=1, le=6, description="世爻位（1~6）")
    ying_pos: int = Field(ge=1, le=6, description="应爻位（1~6）")
    guaci: str = Field(default="", description="《周易》卦辞原文（旧存档无此字段时为空串）")

    @field_validator("yaos")
    @classmethod
    def _validate_yaos(cls, v: list[Yao]) -> list[Yao]:
        if len(v) != 6:
            raise ValueError("卦必须恰好六爻")
        return v


class ChartMeta(BaseModel):
    """起卦元信息：占问、方式、时间与当日四柱干支。"""

    question: str = Field(default="", description="占问事项")
    method: Method = Field(default="cast", description="cast=摇卦 manual=手动")
    created_at: str = Field(description="ISO8601 北京时间（+08:00）")
    day_ganzhi: str = Field(description="日柱干支，如 甲子")
    month_ganzhi: str = Field(description="月柱干支，如 丙寅")
    year_ganzhi: str = Field(description="年柱干支，如 甲辰")


class ChartResult(BaseModel):
    """排盘总结果：主卦 + 变卦 + 元信息 + 原始六爻。"""

    original: Gua = Field(description="主卦")
    changed: Optional[Gua] = Field(default=None, description="变卦（静卦为 None）")
    meta: ChartMeta
    raw_yaos: list[int] = Field(description="[9,7,8,8,6,7]，index0=初爻")

    @field_validator("raw_yaos")
    @classmethod
    def _validate_raw(cls, v: list[int]) -> list[int]:
        if len(v) != 6:
            raise ValueError("raw_yaos 长度必须为 6")
        for item in v:
            if item not in VALID_YAO_VALUES:
                raise ValueError(f"非法爻值: {item!r}")
        return v


class DimensionVerdict(BaseModel):
    """分维度断语（事业/感情/财运/健康…）。"""

    dimension: str
    verdict: str


class AIInterpretation(BaseModel):
    """解读结果（AI 与规则引擎降级共用同一 Schema）。"""

    source: Literal["ai", "fallback"] = Field(description='"ai" 或 "fallback"')
    summary: str = Field(description="卦象总述")
    yongshen_analysis: str = Field(description="用神选取与分析")
    wangshuai: str = Field(description="用神旺衰判断")
    dimensions: list[DimensionVerdict] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)
    degraded: bool = Field(default=False, description="是否降级解读")
    model: str = Field(default="", description="模型名 / 规则引擎版本")


class LLMInterpretationPayload(BaseModel):
    """LLM 原始 JSON 输出的严格校验模型（不含 source/degraded 等内部字段）。"""

    summary: str = Field(min_length=1)
    yongshen_analysis: str = Field(min_length=1)
    wangshuai: str = Field(min_length=1)
    dimensions: list[DimensionVerdict] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list, min_length=1)

    @model_validator(mode="after")
    def _normalize(self) -> "LLMInterpretationPayload":
        if not self.dimensions:
            self.dimensions = [DimensionVerdict(dimension="其他", verdict="信息不足，暂无法给出维度断语。")]
        if not self.advice:
            self.advice = ["建议结合自身实际情况谨慎参考本解读。"]
        return self


# ---------------------------------------------------------------------------
# 请求 / 响应 DTO
# ---------------------------------------------------------------------------

class CreateDivinationRequest(BaseModel):
    """POST /api/divinations 请求体。"""

    method: Method = Field(description='"cast"=摇卦（服务端随机），"manual"=手动录卦')
    question: str = Field(default="", max_length=200, description="占问事项（可选）")
    yaos: Optional[list[int]] = Field(default=None, description="手动模式必填，index0=初爻")

    @field_validator("yaos")
    @classmethod
    def _validate_yaos(cls, v: Optional[list[int]]) -> Optional[list[int]]:
        if v is None:
            return v
        if len(v) != 6:
            raise ValueError("yaos 长度必须为 6（index0=初爻）")
        for item in v:
            if item not in VALID_YAO_VALUES:
                raise ValueError(f"非法爻值: {item!r}，必须属于 {{6,7,8,9}}")
        return v

    @model_validator(mode="after")
    def _require_yaos_for_manual(self) -> "CreateDivinationRequest":
        if self.method == "manual" and self.yaos is None:
            raise ValueError("method=manual 时 yaos 必填")
        return self


class DivinationCreated(BaseModel):
    """创建成功的返回：新记录 id + 完整排盘。"""

    id: int
    chart: ChartResult


class ArchivedInterpretation(BaseModel):
    """解读历史版本（重新生成时归档的旧解读）。"""

    interpretation: AIInterpretation
    source: Optional[str] = Field(default=None, description="归档时的解读来源 ai/fallback")
    archived_at: str = Field(default="", description="归档时间（ISO8601 北京时间）")


class DivinationDetail(BaseModel):
    """历史详情：排盘快照 + 当前解读（可能尚未生成）+ 历版解读归档。"""

    id: int
    chart: ChartResult
    interpretation: Optional[AIInterpretation] = None
    interpretation_history: list[ArchivedInterpretation] = Field(
        default_factory=list, description="历次重新生成前的旧解读（时间倒序展示由前端处理）"
    )


class HistoryItem(BaseModel):
    """历史列表条目（轻量，不含完整排盘）。"""

    id: int
    question: str
    gua_name: str
    has_changed: bool
    interpretation_source: Optional[str] = None
    created_at: str


class ApiResponse(BaseModel):
    """统一响应包裹：{code, data, message}，code=0 成功。"""

    code: int = 0
    message: str = "ok"
    data: Any = None


# ---------------------------------------------------------------------------
# 认证（登录）DTO
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    """POST /api/auth/register 请求体。"""

    username: str = Field(min_length=2, max_length=64, description="用户名（2~64 字符）")
    password: str = Field(min_length=6, max_length=128, description="密码（6~128 字符）")


class LoginRequest(BaseModel):
    """POST /api/auth/login 请求体。"""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserPublic(BaseModel):
    """对外暴露的用户信息（不含密码摘要）。"""

    id: int
    username: str


# ---------------------------------------------------------------------------
# 六十四卦查询 DTO
# ---------------------------------------------------------------------------

class HexagramSummary(BaseModel):
    """六十四卦查询条目（轻量，用于列表/搜索结果）。"""

    kingwen_no: int = Field(ge=1, le=64, description="《周易》卦序号")
    name: str = Field(description="卦名，如 乾为天")
    palace: str = Field(description="卦宫，如 乾")
    palace_element: str = Field(description="宫五行，如 金")
    shi_pos: int = Field(ge=1, le=6, description="世爻位 1~6")
    ying_pos: int = Field(ge=1, le=6, description="应爻位 1~6")
    lines: list[int] = Field(description="爻阴阳 0/1 列表，index0=初爻（阳=1）")
    upper_trigram: str = Field(description="上卦（外卦）经卦名，如 乾")
    lower_trigram: str = Field(description="下卦（内卦）经卦名，如 巽")
    guaci: str = Field(default="", description="《周易》卦辞原文")

    @field_validator("lines")
    @classmethod
    def _validate_lines(cls, v: list[int]) -> list[int]:
        if len(v) != 6:
            raise ValueError("lines 长度必须为 6")
        for item in v:
            if item not in (0, 1):
                raise ValueError(f"非法爻值: {item!r}，必须为 0（阴）/1（阳）")
        return v


class HexagramDetail(HexagramSummary):
    """六十四卦详情：在摘要基础上附完整装卦六爻。

    爻属性固定为少阳/少阴（查询卦不涉及动爻）；
    六神依日干起排、与查询时点无关，故留空。
    """

    yaos: list[Yao] = Field(description="纳甲干支、六亲、世应俱全的六爻（index0=初爻）")


# ---------------------------------------------------------------------------
# 抽象协议（依赖倒置：业务只依赖接口）
# ---------------------------------------------------------------------------

@runtime_checkable
class LLMClient(Protocol):
    """LLM 客户端协议：输入 messages，返回原始文本。"""

    async def chat(self, messages: list[dict[str, str]], timeout: float = 30.0) -> str:
        """发送对话消息并返回模型输出文本。"""
        ...


@runtime_checkable
class InterpretationProvider(Protocol):
    """解读提供方协议：AIInterpreter 与 FallbackInterpreter 均实现。"""

    async def interpret(self, chart: ChartResult) -> AIInterpretation:
        """对给定排盘生成结构化解读。"""
        ...
