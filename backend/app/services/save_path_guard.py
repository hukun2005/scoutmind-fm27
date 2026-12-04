"""V4.5.7 P0：绑定存档文件路径安全守卫。

正式 API **不再接受客户端传入的任意本地路径**。后端只用服务端可信来源
（进程环境变量、存档发现结果）解析当前绑定存档，并在读取前做完整校验：

* 必须是绝对路径、已存在的普通文件；
* 拒绝包含 ``..`` 的路径穿越；
* 拒绝符号链接/目录联接越权（先解析再校验是否仍在允许目录内）；
* 只允许 FM27 存档目录（``Sports Interactive/Football Manager */games`` 等）；
* 文件主名必须与当前绑定存档身份一致；
* 错误信息只返回稳定错误码与通用文案，绝不回显服务器路径。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

#: 只接受 Football Manager 存档后缀。
ALLOWED_SAVE_SUFFIXES = (".fm",)


class SavePathSecurityError(Exception):
    """安全的路径错误：``public_message`` 不包含任何服务器路径。"""

    def __init__(self, code: str, public_message: str) -> None:
        self.code = code
        self.public_message = public_message
        super().__init__(public_message)


def _norm(value: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(value)))


def default_allowed_save_roots() -> list[Path]:
    """服务端允许读取的 FM27 存档根目录（不含任何客户端输入）。"""
    roots: list[Path] = []
    for variable in ("SCOUTMIND_SAVE_DIRS", "SCOUTMIND_FM_SAVE_DIR"):
        configured = os.environ.get(variable, "")
        roots.extend(Path(item) for item in configured.split(";") if item.strip())

    home = Path.home()
    profile = Path(os.environ.get("USERPROFILE", str(home)))
    documents_roots = {home / "Documents", profile / "Documents"}
    onedrive = os.environ.get("OneDrive", "")
    if onedrive:
        documents_roots.add(Path(onedrive) / "Documents")
    for documents in documents_roots:
        for folder in ("Football Manager 27", "Football Manager 26"):
            roots.append(documents / "Sports Interactive" / folder / "games")

    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        for folder in ("Football Manager 27", "Football Manager 26"):
            roots.append(
                Path(local) / "Sports Interactive" / folder / "cloud" / "games"
            )
    return roots


def _is_within(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath([_norm(path), _norm(root)]) == _norm(root)
    except ValueError:  # 不同盘符：必然不在根目录内
        return False


def _name_matches(path: Path, expected_name: str | None) -> bool:
    if not expected_name:
        return True
    expected = expected_name.strip().lower()
    stem = path.stem.strip().lower()
    return stem == expected or path.name.strip().lower() == expected


def validate_save_path(
    raw: str | Path | None,
    *,
    allowed_roots: Iterable[str | Path] | None = None,
    expected_name: str | None = None,
) -> Path:
    """校验并返回规范化后的存档绝对路径；任何不安全输入都抛 :class:`SavePathSecurityError`。"""
    if raw is None or not str(raw).strip():
        raise SavePathSecurityError("save_path_missing", "当前存档路径不可用")

    candidate = Path(str(raw).strip()).expanduser()
    if not candidate.is_absolute():
        raise SavePathSecurityError("save_path_not_absolute", "当前存档路径不可用")
    if ".." in candidate.parts:
        raise SavePathSecurityError("save_path_traversal", "存档路径不合法")

    # 先拒绝叶子符号链接，再解析（junction/symlink 都会被 resolve 跟随）。
    if candidate.is_symlink():
        raise SavePathSecurityError("save_path_symlink", "存档路径不合法")
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise SavePathSecurityError("save_path_unresolvable", "当前存档路径不可用") from exc

    if not resolved.exists():
        raise SavePathSecurityError("save_path_not_found", "当前存档不存在")
    if resolved.is_dir():
        raise SavePathSecurityError("save_path_is_directory", "存档路径必须指向文件")
    if not resolved.is_file():
        raise SavePathSecurityError("save_path_not_file", "存档路径必须指向文件")
    if resolved.suffix.lower() not in ALLOWED_SAVE_SUFFIXES:
        raise SavePathSecurityError("save_path_invalid_extension", "存档文件类型不受支持")

    roots = [Path(item).expanduser().resolve(strict=False) for item in (allowed_roots or default_allowed_save_roots())]
    if not roots:
        raise SavePathSecurityError("save_path_outside_allowed", "存档不在允许的 FM27 存档目录内")
    if not any(_is_within(resolved, root) for root in roots):
        raise SavePathSecurityError("save_path_outside_allowed", "存档不在允许的 FM27 存档目录内")

    if not os.access(resolved, os.R_OK):
        raise SavePathSecurityError("save_path_unreadable", "存档文件不可读取")

    if not _name_matches(resolved, expected_name):
        raise SavePathSecurityError("save_identity_mismatch", "该存档不属于当前绑定存档")

    return resolved


def _discovered_candidates(expected_name: str) -> list[Path]:
    """从存档发现结果中按存档身份挑选候选（服务端来源，不接受请求参数）。"""
    try:
        from .save_discovery import SaveDiscoveryService

        result = SaveDiscoveryService().discover()
    except Exception:  # noqa: BLE001 - 发现失败等价于路径不可用
        return []
    wanted = expected_name.strip().lower()
    matches: list[Path] = []
    for item in result.candidates:
        name = (item.save_name or item.path.stem or "").strip().lower()
        if name == wanted:
            matches.append(item.path)
    return matches


def resolve_active_save_path(
    save: object,
    *,
    allowed_roots: Iterable[str | Path] | None = None,
) -> Path:
    """解析当前绑定存档的真实路径。

    只使用服务端来源：``SCOUTMIND_ACTIVE_SAVE`` 环境变量、存档发现结果。
    找不到可用路径时抛 :class:`SavePathSecurityError`。
    """
    expected_name = str(getattr(save, "name", "") or "")
    candidates: list[str | Path] = []
    env_path = os.environ.get("SCOUTMIND_ACTIVE_SAVE")
    if env_path:
        candidates.append(env_path)
    candidates.extend(_discovered_candidates(expected_name))

    if not candidates:
        raise SavePathSecurityError(
            "save_path_unavailable", "当前存档路径不可用：请先在 ScoutMind 中绑定 FM27 存档"
        )

    last_error: SavePathSecurityError | None = None
    for raw in candidates:
        try:
            return validate_save_path(
                raw, allowed_roots=allowed_roots, expected_name=expected_name
            )
        except SavePathSecurityError as exc:
            last_error = exc
            continue
    raise SavePathSecurityError(
        last_error.code if last_error else "save_path_unavailable",
        "当前存档路径不可用",
    )


__all__ = [
    "ALLOWED_SAVE_SUFFIXES",
    "SavePathSecurityError",
    "default_allowed_save_roots",
    "resolve_active_save_path",
    "validate_save_path",
]
