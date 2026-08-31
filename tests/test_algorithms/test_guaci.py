"""《周易》六十四卦卦辞静态表测试。

覆盖点：

- 表完备性：64 条、卦序 1~64 全覆盖；
- 黄金样本：乾（元亨利贞）、坤、水火既济等代表性卦辞开头断言；
- ``guaci_of``：正常取值 / 越界返回空串（不抛异常）。
"""
from __future__ import annotations

import pytest

from app.algorithms.guaci import GUACI, guaci_of


class TestGuaciTable:
    """卦辞表完备性与内容。"""

    def test_table_has_64_entries(self):
        assert len(GUACI) == 64

    def test_keys_cover_1_to_64_exactly(self):
        assert set(GUACI) == set(range(1, 65))

    @pytest.mark.parametrize("kingwen_no", list(range(1, 65)))
    def test_every_guaci_nonempty(self, kingwen_no: int):
        """每条卦辞非空。"""
        assert GUACI[kingwen_no].strip()

    def test_qian_guaci(self):
        """乾：元亨利贞。"""
        assert GUACI[1] == "元亨利贞。"

    def test_kun_guaci_starts_with(self):
        """坤：元亨，利牝马之贞……"""
        assert GUACI[2].startswith("元亨，利牝马之贞")

    def test_jiji_guaci(self):
        """既济：亨小，利贞。初吉终乱。"""
        assert GUACI[63] == "亨小，利贞。初吉终乱。"

    def test_weiji_guaci(self):
        """未济：亨。小狐汔济……"""
        assert GUACI[64].startswith("亨。小狐汔济")


class TestGuaciOf:
    """guaci_of 取值行为。"""

    @pytest.mark.parametrize("kingwen_no", [1, 14, 32, 64])
    def test_valid_no_returns_text(self, kingwen_no: int):
        assert guaci_of(kingwen_no) == GUACI[kingwen_no]

    @pytest.mark.parametrize("kingwen_no", [0, -1, 65, 100])
    def test_out_of_range_returns_empty(self, kingwen_no: int):
        """越界返回空串而非抛异常（调用方无需防御）。"""
        assert guaci_of(kingwen_no) == ""
