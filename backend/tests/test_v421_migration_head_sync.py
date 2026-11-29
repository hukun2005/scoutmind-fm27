"""V4.2.1：迁移链 head 守卫。

历史往返测试（``test_v332_07`` / ``test_v332_08``）用常量写明 ``upgrade head`` 的落点。
新增迁移后 head 会前移；若只改某一条测试，另一条会以难以理解的
``assert 'c4d5e6f7a8b9' == 'c7d2f8a41b60'`` 失败。本测试把“常量必须等于真实 head”
变成一条显式断言，让漂移的根因一眼可见，同时保证迁移链仍为单头且每步都可回滚。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROUNDTRIP_TESTS = (
    "test_v332_07_migration_roundtrip.py",
    "test_v332_08_migration_roundtrip.py",
)


def _script() -> ScriptDirectory:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return ScriptDirectory.from_config(config)


def _head_revision_constant(filename: str) -> str:
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(f"_v421_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.HEAD_REVISION


def test_roundtrip_test_constants_match_real_head() -> None:
    heads = _script().get_heads()
    assert len(heads) == 1, f"迁移链必须只有一个 head，实际为 {heads}"
    for filename in ROUNDTRIP_TESTS:
        assert _head_revision_constant(filename) == heads[0], (
            f"{filename} 的 HEAD_REVISION 已过期：常量={_head_revision_constant(filename)} "
            f"真实 head={heads[0]}。请确认新迁移的 upgrade/downgrade 成对后同步常量。"
        )


def test_every_revision_has_downgrade() -> None:
    """往返测试要求每步都能回滚；缺少 downgrade 的迁移会让 downgrade 静默失败。"""
    for revision in _script().walk_revisions():
        module = revision.module
        assert callable(getattr(module, "downgrade", None)), f"{revision.revision} 缺少 downgrade()"
