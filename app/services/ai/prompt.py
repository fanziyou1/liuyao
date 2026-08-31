"""结构化 Prompt 模板构建（纯函数，可单测）。

System Prompt 固定：六爻分析框架（用神选取 → 旺衰生克 → 动爻分析 →
分维度断语 → 建议）+ 严格 JSON 输出指令。

User Prompt：占问事项 + 起卦时间（四柱干支）+ 主卦信息 + 六爻明细 +
动爻描述 + 变卦信息。
"""
from __future__ import annotations

from app.models.schemas import ChartResult

SYSTEM_PROMPT = """你是精通六爻纳甲筮法的资深易学分析师。你将收到一个完整的六爻排盘结果，必须按传统六爻分析框架进行解读。分析必须遵循以下步骤：
1. 选定用神：根据占问事项类别选取用神六亲（测父母长辈/文书用父母爻；测财运用妻财爻；测婚姻感情女占用官鬼、男占用妻财；测事业官运用官鬼爻；测子女/晚辈/宠物用子孙爻…）
2. 旺衰判断：结合用神爻的五行、月建日辰生克（月建日辰信息已提供）、动爻生克，判断用神旺相休囚。
3. 动爻分析：动爻六亲与变爻的生克冲合含义。
4. 分维度断语：对事业、感情、财运、健康等维度给出吉凶倾向判断。
5. 建议：给出 2~4 条具体可操作建议。

你必须只输出一个 JSON 对象，不要输出任何其他文字、markdown 代码块标记或解释。
JSON Schema 如下：
{
  "summary": "string, 卦象总述(80~150字)",
  "yongshen_analysis": "string, 用神选取与分析",
  "wangshuai": "string, 用神旺衰判断结论",
  "dimensions": [
    {"dimension": "string, 事业|感情|财运|健康|其他", "verdict": "string, 断语"}
  ],
  "advice": ["string", "string", ...]
}"""


def _yao_line(index: int, chart: ChartResult) -> str:
    """渲染一爻的 User Prompt 文本行（自下而上第 index+1 爻）。"""
    yao = chart.original.yaos[index]
    parts = [
        f"{yao.liuqin} {yao.stem}{yao.branch}",
        yao.liushen,
        "阴爻" if yao.yao_type.is_yin() else "阳爻",
        yao.yao_type.label(),
    ]
    if yao.is_moving:
        parts.append("动爻")
    if yao.is_shi:
        parts.append("世")
    elif yao.is_ying:
        parts.append("应")
    return "  ".join(parts)


class PromptBuilder:
    """排盘 → OpenAI messages 构建器。"""

    def build(self, chart: ChartResult) -> list[dict[str, str]]:
        """构建 system + user 两条消息。

        Args:
            chart: 完整排盘结果。

        Returns:
            OpenAI 格式 messages 列表。
        """
        meta = chart.meta
        original = chart.original
        question = meta.question.strip() or "（未注明，请按综合运势解读）"

        lines = [_yao_line(i, chart) for i in range(6)]
        # 自下而上展示：上爻在最前
        line_labels = ["初爻", "二爻", "三爻", "四爻", "五爻", "上爻"]
        yao_text = "\n".join(
            f"  {line_labels[i]}：{lines[i]}" for i in range(5, -1, -1)
        )

        moving = [y for y in original.yaos if y.is_moving]
        if moving:
            moving_desc = "、".join(
                f"{'初二三四五上'[y.position - 1]}爻{y.liuqin}{y.stem}{y.branch}"
                f"（{'老阳' if not y.yao_type.is_yin() else '老阴'}发动）"
                for y in moving
            )
        else:
            moving_desc = "无动爻，为静卦"

        changed_desc = chart.changed.name if chart.changed is not None else "无"

        user_prompt = (
            f"占问事项：{question}\n"
            f"起卦时间：{meta.created_at}"
            f"（{meta.year_ganzhi}年 {meta.month_ganzhi}月 {meta.day_ganzhi}日）\n"
            f"主卦：{original.name}（{original.palace}宫，属{original.palace_element}）\n"
            f"六爻（自下而上）：\n{yao_text}\n"
            f"动爻：{moving_desc}\n"
            f"变卦：{changed_desc}"
        )

        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
