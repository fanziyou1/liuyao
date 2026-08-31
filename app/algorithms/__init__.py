"""排盘算法包（零 IO、零全局状态的纯函数集合）。

依赖铁律：本包只允许 import ``app.models``（类型/模型），
禁止 import services / db / routes。
"""
from app.algorithms.ganzhi import FourPillars, ganzhi_of
from app.algorithms.kingwen import HEXAGRAMS, TRIGRAMS
from app.algorithms.liuqin import KE, SHENG, WUXING, liuqin_of, relation_of
from app.algorithms.liushen import assign_liushen
from app.algorithms.najia import assign
from app.algorithms.paipan import assemble_chart, build_gua, gua_key_of
from app.algorithms.shiying import shi_ying_of, ying_pos_of
from app.algorithms.transform import has_moving_yao, to_changed_yaos
from app.algorithms.yaos import cast_six_yaos, cast_single_yao, flip_coins, yao_from_coins

__all__ = [
    "FourPillars",
    "ganzhi_of",
    "HEXAGRAMS",
    "TRIGRAMS",
    "KE",
    "SHENG",
    "WUXING",
    "liuqin_of",
    "relation_of",
    "assign_liushen",
    "assign",
    "assemble_chart",
    "build_gua",
    "gua_key_of",
    "shi_ying_of",
    "ying_pos_of",
    "has_moving_yao",
    "to_changed_yaos",
    "cast_six_yaos",
    "cast_single_yao",
    "flip_coins",
    "yao_from_coins",
]
