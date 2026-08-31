"""六十四卦查询服务：卦名搜索 + 手画六爻查询 + 卦序号查询。

纯查询（无状态、零 IO），复用 ``build_gua`` 完成纳甲/六亲/世应装卦：
查询到的卦不涉及动爻，爻属性固定为少阳（1）/少阴（0）；
六神依日干起排、与查询时点无关，故详情中六神留空。

性能设计（静态数据一次性物化）：

- 六十四卦的摘要与详情均为**不可变静态数据**，模块导入时一次性构建并缓存；
  ``search_hexagrams`` 仅做内存过滤，``lookup_by_lines`` / ``get_by_kingwen_no``
  走 O(1) 索引——消除原先「每次请求重建 64 个 Pydantic 对象 + O(64) 线性扫描」
  的重复开销。缓存对象视为只读，调用方不得原地修改。
"""
from __future__ import annotations

from app.algorithms.guaci import GUACI
from app.algorithms.kingwen import HEXAGRAMS, TRIGRAMS
from app.algorithms.paipan import build_gua
from app.algorithms.shiying import ying_pos_of
from app.models.schemas import HexagramDetail, HexagramSummary, YaoType

__all__ = ["search_hexagrams", "lookup_by_lines", "get_by_kingwen_no"]


def _lines_of(gua_key: int) -> list[int]:
    """卦体键 → 爻阴阳列表（阳=1，index0=初爻）。"""
    return [(gua_key >> i) & 1 for i in range(6)]


def _trigram_name(lines: list[int], start: int) -> str:
    """取某一经卦名：start=0 下卦 / start=3 上卦。

    八经卦键约定：key = bottom<<2 | middle<<1 | top（见 kingwen.TRIGRAMS）。
    """
    key = lines[start] << 2 | lines[start + 1] << 1 | lines[start + 2]
    return TRIGRAMS[key].name


def _to_summary(gua_key: int) -> HexagramSummary:
    """由卦体键构建查询摘要条目（含卦辞）。"""
    entry = HEXAGRAMS[gua_key]
    lines = _lines_of(gua_key)
    return HexagramSummary(
        kingwen_no=entry.kingwen_no,
        name=entry.name,
        palace=entry.palace,
        palace_element=entry.palace_element,
        shi_pos=entry.shi_pos,
        ying_pos=ying_pos_of(entry.shi_pos),
        lines=lines,
        upper_trigram=_trigram_name(lines, 3),
        lower_trigram=_trigram_name(lines, 0),
        guaci=GUACI.get(entry.kingwen_no, ""),
    )


def _build_detail(gua_key: int) -> HexagramDetail:
    """由卦体键构建完整详情（装卦六爻 + 卦辞）。"""
    yao_types = [YaoType.YOUNG_YANG if bit else YaoType.YOUNG_YIN for bit in _lines_of(gua_key)]
    gua = build_gua(yao_types, day_stem="")
    summary = _to_summary(gua_key)
    return HexagramDetail(**summary.model_dump(), yaos=gua.yaos)


# ---- 静态物化：一次性构建全部摘要 / 详情 / 索引（导入期执行，视为只读缓存） ----
_ALL_SUMMARIES: list[HexagramSummary] = [
    _to_summary(gua_key)
    for gua_key, _ in sorted(HEXAGRAMS.items(), key=lambda kv: kv[1].kingwen_no)
]
_GUA_KEY_BY_NO: dict[int, int] = {
    entry.kingwen_no: gua_key for gua_key, entry in HEXAGRAMS.items()
}
_DETAIL_BY_KEY: dict[int, HexagramDetail] = {
    gua_key: _build_detail(gua_key) for gua_key in HEXAGRAMS
}


def search_hexagrams(query: str) -> list[HexagramSummary]:
    """按卦名搜索六十四卦（子串匹配）。

    Args:
        query: 卦名关键词（如 "乾"、"大有"、"天风"）；空白则返回全部 64 卦。

    Returns:
        摘要列表，按《周易》卦序号升序；无匹配返回空列表。
    """
    keyword = (query or "").strip()
    if not keyword:
        return list(_ALL_SUMMARIES)
    return [item for item in _ALL_SUMMARIES if keyword in item.name]


def lookup_by_lines(lines: list[int]) -> HexagramDetail:
    """按手画的六爻阴阳查询卦象详情（含纳甲/六亲/世应装卦 + 卦辞）。

    Args:
        lines: 长度 6 的 0/1 列表，index0=初爻（阳=1、阴=0）。

    Returns:
        HexagramDetail（缓存实例，调用方只读）。

    Raises:
        ValueError: 长度非 6 或爻值不为 0/1。
    """
    if len(lines) != 6:
        raise ValueError(f"六爻长度必须为 6（index0=初爻），收到 {len(lines)}")
    for item in lines:
        if item not in (0, 1):
            raise ValueError(f"非法爻值: {item!r}，必须为 0（阴）/1（阳）")

    gua_key = sum(bit << i for i, bit in enumerate(lines))
    return _DETAIL_BY_KEY[gua_key]


def get_by_kingwen_no(kingwen_no: int) -> HexagramDetail | None:
    """按《周易》卦序号（1~64）查询卦象详情（O(1) 索引）。

    Returns:
        HexagramDetail（缓存实例，调用方只读）；序号越界返回 None。
    """
    gua_key = _GUA_KEY_BY_NO.get(kingwen_no)
    if gua_key is None:
        return None
    return _DETAIL_BY_KEY[gua_key]
