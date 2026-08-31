"""规则引擎降级解读：FallbackInterpreter（实现 InterpretationProvider 协议）。

不调用 LLM，基于排盘数据的模板化生成（架构 §5.3）：

- 用神：按 question 关键词匹配六亲，默认取世爻；
- 旺衰：日辰/月建五行 vs 用神爻支五行 的生克一句话判断；
- 维度断语：吉/平/凶 × 事业/感情/财运/健康；
- 输出与 AI 解读同一 ``AIInterpretation`` Schema（source="fallback"，
  degraded=True），前端无感切换渲染。

任何内部异常由 ``static_fallback`` 提供常量兜底文案，永不失败。
"""
from __future__ import annotations

import logging

from app.algorithms.liuqin import element_of_branch, relation_of
from app.models.schemas import (
    AIInterpretation,
    ChartResult,
    DimensionVerdict,
    Yao,
)

logger = logging.getLogger(__name__)

FALLBACK_MODEL_VERSION = "rule-engine-v1"

# 关键词 → 用神六亲（按优先级从上到下匹配）
_QUESTION_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("财", "钱", "生意", "投资", "赚", "利", "股份"), "妻财"),
    (("工作", "升迁", "考试", "官", "事业", "求职", "面试", "面试", "单位"), "官鬼"),
    (("病", "健康", "身体", "疾", "医"), "官鬼"),
    (("婚", "感情", "恋", "爱", "姻", "复合", "相亲"), "官鬼"),
    (("子", "女", "晚辈", "宠物", "怀孕", "生育"), "子孙"),
    (("父", "母", "长辈", "文书", "合同", "房", "车", "学"), "父母"),
]

# 六亲 → 关注维度
_LIUQIN_DIMENSIONS: dict[str, str] = {
    "官鬼": "事业",
    "妻财": "财运",
    "父母": "文书",
    "子孙": "福德",
    "兄弟": "人际",
}

_STRENGTH_TEXT = {
    "旺": "旺相有力，事体易成",
    "中": "中和平稳，成败在人事",
    "弱": "偏弱受制，宜守不宜攻",
}


def _pick_yongshen_liuqin(question: str) -> str | None:
    """按问题关键词匹配用神六亲；无匹配返回 None（用世爻）。"""
    for keywords, liuqin in _QUESTION_KEYWORDS:
        if any(kw in question for kw in keywords):
            return liuqin
    return None


def _find_yongshen_yao(chart: ChartResult, liuqin: str | None) -> Yao:
    """在主卦中定位用神爻：优先指定六亲，否则取世爻。"""
    yaos = chart.original.yaos
    if liuqin is not None:
        for yao in yaos:
            if yao.liuqin == liuqin:
                return yao
    for yao in yaos:
        if yao.is_shi:
            return yao
    return yaos[0]


def _strength_of(yao: Yao, day_branch: str, month_branch: str) -> str:
    """粗判用神旺衰：日辰/月建对用神爻支的生克 → 旺/中/弱。"""
    yao_element = element_of_branch(yao.branch)
    day_relation = relation_of(element_of_branch(day_branch), yao_element)
    month_relation = relation_of(element_of_branch(month_branch), yao_element)

    score = 0
    for relation in (day_relation, month_relation):
        if relation in ("生", "比和"):
            score += 1
        elif relation in ("克", "被克"):
            score -= 1
    if score >= 1:
        return "旺"
    if score <= -1:
        return "弱"
    return "中"


def _relation_phrase(branch: str, yao_element: str, label: str) -> str:
    """生成「得日辰亥水相生」式短语。"""
    relation = relation_of(element_of_branch(branch), yao_element)
    phrase_map = {
        "生": f"得{label}{branch}（{element_of_branch(branch)}）相生",
        "被生": f"生{label}{branch}（{element_of_branch(branch)}）而泄气",
        "克": f"受{label}{branch}（{element_of_branch(branch)}）克制",
        "被克": f"克{label}{branch}（{element_of_branch(branch)}）而耗力",
        "比和": f"与{label}{branch}（{element_of_branch(branch)}）比和",
    }
    return phrase_map[relation]


def static_fallback(chart: ChartResult | None = None) -> AIInterpretation:
    """静态最小兜底解读（常量文案，任何情况下不抛异常）。"""
    gua_name = chart.original.name if chart is not None else "未知卦象"
    return AIInterpretation(
        source="fallback",
        summary=f"{gua_name}：当前解读服务暂时不可用，以上为系统降级提示。卦象排盘数据完整无误，可稍后重试 AI 解读。",
        yongshen_analysis="解读服务不可用，暂无法自动选取用神。可参考卦宫五行与世爻自行分析。",
        wangshuai="解读服务不可用，暂无法给出旺衰判断。",
        dimensions=[DimensionVerdict(dimension="其他", verdict="暂无法给出维度断语，建议稍后重试 AI 解读。")],
        advice=[
            "可点击「重新生成」再次尝试 AI 解读。",
            "排盘数据（纳甲、六亲、世应、六神）完整准确，可对照典籍自行分析。",
        ],
        degraded=True,
        model="static-fallback",
    )


class FallbackInterpreter:
    """规则引擎降级解读（实现 InterpretationProvider 协议）。"""

    async def interpret(self, chart: ChartResult) -> AIInterpretation:
        """基于规则模板生成降级解读。"""
        try:
            return self._rule_interpret(chart)
        except Exception:  # noqa: BLE001 - 降级引擎自身异常必须兜底
            logger.exception("规则引擎降级解读出现异常，返回静态兜底文案")
            return static_fallback(chart)

    # ------------------------------------------------------------------
    # 内部规则实现
    # ------------------------------------------------------------------

    def _rule_interpret(self, chart: ChartResult) -> AIInterpretation:
        meta = chart.meta
        original = chart.original
        question = meta.question.strip() or "未注明事项"

        moving = [y for y in original.yaos if y.is_moving]
        if moving:
            moving_desc = "、".join(
                f"{'初二三四五上'[y.position - 1]}爻{y.liuqin}发动" for y in moving
            )
            moving_count_text = f"{len(moving)} 个动爻（{moving_desc}）"
        else:
            moving_count_text = "无动爻，为静卦"

        summary = (
            f"{original.name}（{original.palace}宫，属{original.palace_element}），"
            f"{moving_count_text}。"
            f"占问：{question}。"
            f"起卦于{meta.year_ganzhi}年{meta.month_ganzhi}月{meta.day_ganzhi}日。"
            "当前为规则引擎降级解读，仅供参考。"
        )

        yongshen_liuqin = _pick_yongshen_liuqin(meta.question)
        yongshen = _find_yongshen_yao(chart, yongshen_liuqin)
        chosen = yongshen_liuqin if yongshen_liuqin is not None else "世爻"
        yongshen_analysis = (
            f"按占问事项「{question}」选取用神为「{chosen}」，"
            f"取{'初二三四五上'[yongshen.position - 1]}爻"
            f"{yongshen.liuqin}{yongshen.stem}{yongshen.branch}。"
        )

        yao_element = element_of_branch(yongshen.branch)
        strength = _strength_of(yongshen, meta.day_ganzhi[1], meta.month_ganzhi[1])
        wangshuai = (
            f"用神{yongshen.liuqin}属{yao_element}，"
            f"{_relation_phrase(meta.day_ganzhi[1], yao_element, '日辰')}，"
            f"{_relation_phrase(meta.month_ganzhi[1], yao_element, '月建')}，"
            f"综合判断：{_STRENGTH_TEXT[strength]}。"
        )

        dimensions = self._rule_verdicts(chart, strength)

        advice = [
            "本解读为规则引擎降级结果，建议点击「重新生成」获取更深入的 AI 分析。",
            "动爻为事态变化之机，可重点关注动爻六亲与变卦的关系。",
            "重大决策请结合现实情况综合判断，占卜仅供参考。",
        ]

        return AIInterpretation(
            source="fallback",
            summary=summary,
            yongshen_analysis=yongshen_analysis,
            wangshuai=wangshuai,
            dimensions=dimensions,
            advice=advice,
            degraded=True,
            model=FALLBACK_MODEL_VERSION,
        )

    def _rule_verdicts(self, chart: ChartResult, yongshen_strength: str) -> list[DimensionVerdict]:
        """四个固定维度的模板断语（吉/平/凶 × 事业/感情/财运/健康）。"""
        original = chart.original
        verdicts: list[DimensionVerdict] = []

        dimension_liuqin = {
            "事业": "官鬼",
            "财运": "妻财",
            "感情": "妻财",
            "健康": "官鬼",
        }

        for dimension, liuqin in dimension_liuqin.items():
            target = next(
                (y for y in original.yaos if y.liuqin == liuqin),
                None,
            )
            if target is None:
                verdicts.append(
                    DimensionVerdict(dimension=dimension, verdict="卦中无对应六亲，此维度信息不明显，宜顺其自然。")
                )
                continue

            target_element = element_of_branch(target.branch)
            target_strength = _strength_of(target, chart.meta.day_ganzhi[1], chart.meta.month_ganzhi[1])
            moving_mark = "（发动，变化之机）" if target.is_moving else ""

            if target_strength == "旺":
                verdict = (
                    f"{dimension}方面：{liuqin}{target.branch}属{target_element}旺相{moving_mark}，"
                    f"倾向吉利，可积极进取。"
                )
            elif target_strength == "弱":
                verdict = (
                    f"{dimension}方面：{liuqin}{target.branch}属{target_element}偏弱{moving_mark}，"
                    f"宜谨慎守成，暂缓大动作。"
                )
            else:
                verdict = (
                    f"{dimension}方面：{liuqin}{target.branch}属{target_element}中和{moving_mark}，"
                    f"平稳之象，成败取决于自身努力。"
                )
            verdicts.append(DimensionVerdict(dimension=dimension, verdict=verdict))

        return verdicts
