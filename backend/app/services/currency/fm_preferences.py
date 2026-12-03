"""FM27 偏好文件中的货币设置（只读、被动、可追溯）。

已定位的真实数据源（本机 FM27，Windows）：

``%LOCALAPPDATA%\\Sports Interactive\\Football Manager 27\\Preferences\\version N\\``

* ``selected_currency.xml``：`<integer id="value" value="7"/>`（整数索引）
* ``currency.xml``：整数索引
* ``negative_currency_format.xml``：整数（负数金额格式，不是币种）
* ``last_saved_game.xml``：最近载入的存档路径（用于区分存档归属）

限制（必须显式说明）：整数索引到 ISO 代码的映射只使用 ``calibration`` 中
**有真实证据**的校准记录，并且必须匹配存档构建；构建未知或索引未校准时
``detected_iso`` 保持 ``None``。这样既不会伪造自动识别结果，也能在游戏内切换
货币时可靠地检测到变化。
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import calibration

#: 允许外部显式指定偏好目录（测试/便携环境）。
ENV_PREFERENCES_DIR = "SCOUTMIND_FM27_PREFERENCES_DIR"

GAME_FOLDER_NAMES: tuple[str, ...] = (
    "Football Manager 27",
    "Football Manager 26",
)

#: 索引 → ISO 的已验证映射（来自真实校准，禁止猜测）。
CURRENCY_INDEX_TO_ISO: dict[int, str] = {
    item.index: item.iso
    for item in calibration.BUILTIN_CALIBRATIONS
    if item.verification == calibration.MAPPING_VERIFIED and item.iso
}

MAPPING_UNRESOLVED = "UNRESOLVED"
MAPPING_VERIFIED = "VERIFIED"

_INTEGER_VALUE = re.compile(r'<integer[^>]*\bid="value"[^>]*\bvalue="(-?\d+)"')
_STRING_VALUE = re.compile(r'<string[^>]*\bid="value"[^>]*>([^<]*)</string>')


@dataclass(frozen=True)
class CurrencyPreferenceSnapshot:
    """一次读取结果（不写任何文件）。"""

    available: bool
    directory: str | None
    selected_currency_index: int | None
    currency_index: int | None
    negative_currency_format_index: int | None
    last_saved_game: str | None
    modified_at: str | None
    fingerprint: str | None
    mapping_status: str
    mapping_reason: str | None
    detected_iso: str | None
    mapping_resolution: dict[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _read_int(path: Path) -> int | None:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = _INTEGER_VALUE.search(text)
    return int(match.group(1)) if match else None


def _read_string(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = _STRING_VALUE.search(text)
    return match.group(1).strip() or None if match else None


def _version_key(path: Path) -> int:
    match = re.search(r"(\d+)", path.name)
    return int(match.group(1)) if match else 0


def candidate_directories() -> list[Path]:
    """候选偏好目录：环境变量优先，其次 LocalAppData 下的 FM 目录。"""
    candidates: list[Path] = []
    override = os.environ.get(ENV_PREFERENCES_DIR)
    if override:
        candidates.append(Path(override))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        for game in GAME_FOLDER_NAMES:
            root = Path(local) / "Sports Interactive" / game / "Preferences"
            if root.is_dir():
                candidates.extend(
                    sorted(
                        (p for p in root.iterdir() if p.is_dir()),
                        key=_version_key,
                        reverse=True,
                    )
                )
    return candidates


def _choose_directory() -> Path | None:
    for directory in candidate_directories():
        if (directory / "selected_currency.xml").is_file() or (
            directory / "currency.xml"
        ).is_file():
            return directory
    return None


def _fingerprint(
    directory: Path,
    files: list[Path],
    selected: int | None,
    currency: int | None,
) -> str:
    stamps: list[str] = []
    for path in files:
        try:
            stat = path.stat()
        except OSError:
            continue
        stamps.append(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}")
    basis = "|".join([directory.as_posix(), *stamps, str(selected), str(currency)])
    return "curpref:v1:" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


def read_currency_preference(
    *, game_build: str | None = None, db: object | None = None
) -> CurrencyPreferenceSnapshot:
    """读取 FM27 偏好中的货币索引；不修改任何文件，也不猜测币种。

    ``game_build`` 用于校验校准记录是否适用于当前存档；只有构建匹配且
    ``VERIFIED_MAPPING`` 的索引才会返回 ``detected_iso``。
    """
    directory = _choose_directory()
    if directory is None:
        return CurrencyPreferenceSnapshot(
            available=False,
            directory=None,
            selected_currency_index=None,
            currency_index=None,
            negative_currency_format_index=None,
            last_saved_game=None,
            modified_at=None,
            fingerprint=None,
            mapping_status=MAPPING_UNRESOLVED,
            mapping_reason="未找到 FM27 偏好目录（selected_currency.xml / currency.xml）",
            detected_iso=None,
        )

    selected_path = directory / "selected_currency.xml"
    currency_path = directory / "currency.xml"
    negative_path = directory / "negative_currency_format.xml"
    last_saved_path = directory / "last_saved_game.xml"

    selected = _read_int(selected_path)
    currency = _read_int(currency_path)
    negative = _read_int(negative_path)
    last_saved = _read_string(last_saved_path)

    mtimes = []
    for path in (selected_path, currency_path, last_saved_path):
        try:
            mtimes.append(path.stat().st_mtime)
        except OSError:
            continue
    modified_at = (
        datetime.fromtimestamp(max(mtimes), tz=timezone.utc).isoformat()
        if mtimes
        else None
    )

    index = selected if selected is not None else currency
    resolution = calibration.resolve_index(index, game_build=game_build, db=db)
    detected = resolution.iso if resolution.verified else None
    if resolution.verified:
        mapping_status = MAPPING_VERIFIED
        mapping_reason = None
    else:
        mapping_status = MAPPING_UNRESOLVED
        mapping_reason = resolution.reason

    return CurrencyPreferenceSnapshot(
        available=True,
        directory=directory.as_posix(),
        selected_currency_index=selected,
        currency_index=currency,
        negative_currency_format_index=negative,
        last_saved_game=last_saved,
        modified_at=modified_at,
        fingerprint=_fingerprint(
            directory, [selected_path, currency_path, last_saved_path], selected, currency
        ),
        mapping_status=mapping_status,
        mapping_reason=mapping_reason,
        detected_iso=detected,
        mapping_resolution=resolution.to_dict(),
    )


__all__ = [
    "CURRENCY_INDEX_TO_ISO",
    "CurrencyPreferenceSnapshot",
    "ENV_PREFERENCES_DIR",
    "MAPPING_UNRESOLVED",
    "MAPPING_VERIFIED",
    "read_currency_preference",
]
