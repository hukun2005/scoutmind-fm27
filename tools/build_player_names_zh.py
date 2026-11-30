"""Build the offline official Chinese player-name dictionary for ScoutMind.

Sources (installed Football Manager 27, read-only):
  1. <FM install>/shared/data/database/db/<ver>/<ver>_fm/lang_db.dat -> component dictionary
  2. <user data>/ Sports Interactive/Football Manager 27/**/*.{rec,pkm,scm,apm}
     -> game-rendered localized full names (ground truth for both components)
  3. <user data>/Sports Interactive/Football Manager 27/games/*.fm
     -> in-save name cache: every person record stores the English name fields
        followed by the exact Chinese full name + surname the game renders.

Output: backend/app/localization/data/player_names_zh.json.gz (overridable).

The rule is deliberately conservative:
  * full name: only when the sources give a clean, single candidate;
  * component: only when every observed game rendering agrees (>=2 samples)
    or, failing any observation, when the official dictionary has exactly one
    translation. Ambiguous names are omitted so the UI can stay English-only.
  * when the save cache and the recordings disagree, the save cache wins.

Portability: no absolute developer path is baked in. Install and user-data
directories are auto-detected, and every path can be overridden with a flag.
A failed build never overwrites the previous dictionary (temp file + replace).
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "backend" / "app" / "localization" / "data" / "player_names_zh.json.gz"
LANG_CACHE_NAME = "lang_db_2700.bin"


def _steam_libraries() -> list[Path]:
    """Return Steam library roots discovered from the default Steam install."""
    roots: list[Path] = []
    steam_candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam",
    ]
    for steam in steam_candidates:
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if not vdf.is_file():
            continue
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in re.finditer(r'"path"\s*"([^"]+)"', text):
            roots.append(Path(match.group(1).replace("\\\\", "\\")))
        roots.append(steam)
    return roots


def detect_fm_install(explicit: str | None) -> Path:
    """Locate the Football Manager 27 install directory or fail with a clear message."""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_dir():
            raise SystemExit(f"--fm-install-dir 不存在：{path}")
        return path
    env = os.environ.get("SCOUTMIND_FM27_DIR")
    if env:
        path = Path(env).expanduser()
        if path.is_dir():
            return path
    candidates: list[Path] = []
    for library in _steam_libraries():
        candidates.append(library / "steamapps" / "common" / "Football Manager 27")
    for drive in ("C", "D", "E", "F"):
        candidates.append(Path(f"{drive}:\\steam\\steamapps\\common\\Football Manager 27"))
        candidates.append(Path(f"{drive}:\\SteamLibrary\\steamapps\\common\\Football Manager 27"))
    for path in candidates:
        if path.is_dir():
            return path
    raise SystemExit(
        "未找到 Football Manager 27 安装目录。请用 --fm-install-dir 指定，"
        "或设置环境变量 SCOUTMIND_FM27_DIR。"
    )


def user_data_dirs(explicit: str | None) -> list[Path]:
    """Return every existing FM27 user-data directory to scan.

    存档/录制可能同时存在于 Documents 与 LocalAppData 两套目录；只扫其中一套会
    明显降低中文姓名覆盖率，因此默认把存在的目录全部纳入（用户显式指定时只扫指定目录）。
    """
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_dir():
            raise SystemExit(f"--user-data-dir 不存在：{path}")
        return [path]
    home = Path.home()
    candidates = [
        home / "Documents" / "Sports Interactive" / "Football Manager 27",
        Path(os.environ.get("OneDrive", home / "OneDrive")) / "Documents" / "Sports Interactive" / "Football Manager 27",
        Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")) / "Sports Interactive" / "Football Manager 27",
    ]
    found: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        if path.is_dir():
            found.append(path)
    if not found:
        raise SystemExit(
            "未找到 FM27 用户数据目录。请用 --user-data-dir 指定（通常包含 games/ 与录制文件）。"
        )
    return found


def detect_lang_db(install: Path) -> Path:
    """Pick the newest lang_db.dat under the install's database directory."""
    base = install / "shared" / "data" / "database" / "db"
    matches = sorted(base.glob("*/*_fm/lang_db.dat"), reverse=True)
    if not matches:
        raise SystemExit(f"安装目录里没有 lang_db.dat：{base}")
    return matches[0]


def normalize(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().split())


def decompress_lang_db(path: Path, cache: Path | None = None) -> bytes:
    if cache is not None and cache.exists():
        return cache.read_bytes()
    import zstandard as zstd

    with path.open("rb") as handle:
        head = handle.read(4096)
    offset = head.find(b"\x28\xb5\x2f\xfd")
    if offset < 0:
        raise SystemExit(f"{path}: zstd frame not found")
    chunks: list[bytes] = []
    dctx = zstd.ZstdDecompressor()
    with path.open("rb") as handle:
        handle.seek(offset)
        reader = dctx.stream_reader(handle, read_across_frames=True)
        try:
            while True:
                block = reader.read(8 << 20)
                if not block:
                    break
                chunks.append(block)
        except Exception:
            pass
    return b"".join(chunks)



def is_cjk(text: str) -> bool:
    return all("\u3000" <= ch <= "\u9fff" or ch in "·-.'’ " for ch in text)


def read_lang_pairs(data: bytes) -> dict[str, Counter]:
    def u32(index: int) -> int:
        return int.from_bytes(data[index:index + 4], "little")

    pairs: dict[str, Counter] = defaultdict(Counter)
    index = 0
    size = len(data)
    while index < size - 12:
        zh_len = u32(index)
        if 2 <= zh_len <= 80 and index + 4 + zh_len + 4 <= size:
            try:
                zh = data[index + 4:index + 4 + zh_len].decode("utf-8")
            except UnicodeDecodeError:
                zh = ""
            if zh and " " not in zh and is_cjk(zh):
                cursor = index + 4 + zh_len
                limit = min(cursor + 9, size)
                while cursor < limit and data[cursor] == 0:
                    cursor += 1
                if cursor + 4 <= size:
                    en_len = u32(cursor)
                    if 1 <= en_len <= 40:
                        try:
                            en = data[cursor + 4:cursor + 4 + en_len].decode("ascii")
                        except UnicodeDecodeError:
                            en = ""
                        core = en.replace(" ", "").replace("-", "").replace("'", "").replace(".", "")
                        if en and " " not in en and core.isalpha():
                            pairs[en.lower()][zh] += 1
        index += 1
    return pairs


def read_recordings(roots: list[Path]) -> dict[str, set[tuple[str, str]]]:
    """Return normalized English full name -> {(zh full, zh last)}."""
    files: list[str] = []
    for root in roots:
        for directory, _, names in os.walk(root):
            for name in names:
                if name.lower().endswith((".rec", ".pkm", ".scm", ".apm")):
                    files.append(os.path.join(directory, name))

    def u32(data: bytes, index: int) -> int:
        return int.from_bytes(data[index:index + 4], "little")

    def cjk(value: bytes) -> str | None:
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
        return text if text and is_cjk(text) else None

    def latin(value: bytes) -> str | None:
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if text and all(ch.isalpha() or ch in " -.'’" for ch in text):
            return text
        return None

    result: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for path in files:
        try:
            data = open(path, "rb").read()
        except OSError:
            continue
        size = len(data)
        zh_blocks: dict[int, tuple[str, str]] = {}
        index = 4
        while index < size - 8:
            first_len = u32(data, index)
            if 2 <= first_len <= 120 and index + 4 + first_len + 4 <= size:
                full = cjk(data[index + 4:index + 4 + first_len])
                if full:
                    second_at = index + 4 + first_len
                    second_len = u32(data, second_at)
                    if 2 <= second_len <= 120 and second_at + 4 + second_len <= size:
                        last = cjk(data[second_at + 4:second_at + 4 + second_len])
                        if last:
                            person_id = u32(data, index - 4)
                            if person_id >= 0x1000:
                                zh_blocks.setdefault(person_id, (full, last))
            index += 1
        index = 4
        while index < size - 12:
            first_len = u32(data, index)
            if 1 <= first_len <= 40:
                first = latin(data[index + 4:index + 4 + first_len])
                if first and " " not in first:
                    second_at = index + 4 + first_len
                    second_len = u32(data, second_at)
                    if 1 <= second_len <= 40:
                        last = latin(data[second_at + 4:second_at + 4 + second_len])
                        if last and " " not in last:
                            end = second_at + 4 + second_len
                            for probe in range(end, min(end + 64, size - 4)):
                                person_id = u32(data, probe)
                                if person_id in zh_blocks:
                                    full, zh_last = zh_blocks[person_id]
                                    if full.endswith(zh_last):
                                        result[normalize(f"{first} {last}")].add((full, zh_last))
                                    break
            index += 1
    return result


def read_saves(roots: list[Path]) -> dict[str, set[tuple[str, str]]]:
    """Return normalized English full name -> {(zh full, zh last)} from saves.

    A Football Manager 27 ``.fm`` save is a header followed by many zstd frames.
    Inside the decompressed payload every person record stores the English name
    fields followed by the Chinese full name and surname that the game renders,
    so the pairing here is what the game itself displays (ground truth).
    """
    import zstandard as zstd

    saves: list[str] = []
    for root in roots:
        games = root / "games"
        if not os.path.isdir(games):
            continue
        for name in os.listdir(games):
            if name.lower().endswith(".fm"):
                saves.append(os.path.join(games, name))

    magic = b"\x28\xb5\x2f\xfd"
    cjk_run = re.compile(rb"(?:(?:[\xe3-\xe9][\x80-\xbf][\x80-\xbf])|(?:\xc2\xb7)){2,}")
    chunk_size = 4 << 20
    cap = 128 << 20

    def decompress(path: str) -> bytes:
        raw = open(path, "rb").read()
        view = memoryview(raw)
        size = len(raw)
        parts: list[bytes] = []
        cursor = 0
        while cursor < size:
            start = raw.find(magic, cursor)
            if start < 0:
                break
            obj = zstd.ZstdDecompressor().decompressobj()
            pos = start
            budget = 0
            done = False
            while pos < size and budget < cap:
                block = view[pos:pos + chunk_size]
                try:
                    out = obj.decompress(block)
                except Exception:
                    break
                if out:
                    parts.append(out)
                budget += len(block)
                pos += len(block)
                if obj.eof:
                    done = True
                    break
            cursor = start + budget - len(obj.unused_data) if done else start + 1
        return b"".join(parts)

    def latin(value: bytes) -> str | None:
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if not text:
            return None
        core = text
        for ch in (" ", "-", "'", ".", "\u2019"):
            core = core.replace(ch, "")
        if core and all(unicodedata.category(ch).startswith("L") for ch in core):
            return text
        return None

    result: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for path in saves:
        try:
            data = decompress(path)
        except OSError:
            continue
        total = len(data)
        for match in cjk_run.finditer(data):
            start, end = match.span()
            length = end - start
            if not (4 <= length <= 90) or start < 4:
                continue
            if int.from_bytes(data[start - 4:start], "little") != length:
                continue
            try:
                full = data[start:end].decode("utf-8")
            except UnicodeDecodeError:
                continue
            if "\u00b7" not in full:
                continue
            at = end
            if at + 8 > total:
                continue
            last_len = int.from_bytes(data[at:at + 4], "little")
            if not (2 <= last_len <= 60) or at + 4 + last_len > total:
                continue
            try:
                last = data[at + 4:at + 4 + last_len].decode("utf-8")
            except UnicodeDecodeError:
                continue
            if not full.endswith(last):
                continue
            window = data[max(0, start - 400):start]
            tokens: list[tuple[int, int, str]] = []
            index = 0
            limit = len(window)
            while index < limit - 4:
                token_len = int.from_bytes(window[index:index + 4], "little")
                if 1 <= token_len <= 48 and index + 4 + token_len <= limit:
                    text = latin(window[index + 4:index + 4 + token_len])
                    if text:
                        tokens.append((index, token_len, text))
                        index += 4 + token_len
                        continue
                index += 1
            if len(tokens) < 2:
                continue
            second, first = tokens[-1], tokens[-2]
            if first[0] + 4 + first[1] != second[0]:
                continue
            result[normalize(f"{first[2]} {second[2]}")].add((full, last))
        del data
    return result


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the offline official Chinese player-name dictionary from a local FM27 install.",
    )
    parser.add_argument("--fm-install-dir", help="FM27 安装目录（自动探测常见 Steam 路径）")
    parser.add_argument("--user-data-dir", help="Sports Interactive/Football Manager 27 用户数据目录")
    parser.add_argument(
        "--input",
        action="append",
        default=[],
        help="额外的只读扫描目录（可重复），用于 .fm 存档与 .rec/.pkm/.scm/.apm 录制",
    )
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出词典路径（.json.gz）")
    parser.add_argument("--audit-output", help="审计 JSON 输出路径（默认与输出同目录）")
    parser.add_argument("--lang-db", help="显式指定 lang_db.dat")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写任何文件")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    install = detect_fm_install(args.fm_install_dir)
    user_dirs = user_data_dirs(args.user_data_dir)
    lang_db = Path(args.lang_db) if args.lang_db else detect_lang_db(install)
    if not lang_db.is_file():
        raise SystemExit(f"lang_db.dat 不存在：{lang_db}")
    roots = list(user_dirs) + [Path(item).expanduser() for item in args.input]

    print(f"install     : {install}")
    print(f"user data   : {[str(item) for item in user_dirs]}")
    print(f"lang_db     : {lang_db}")
    print(f"extra inputs: {[str(item) for item in roots[len(user_dirs):]] or '无'}")

    cache = Path(os.environ.get("TEMP", os.environ.get("TMP", str(Path.home())))) / LANG_CACHE_NAME
    lang = read_lang_pairs(decompress_lang_db(lang_db, cache))
    save_pairs = read_saves(roots)
    recordings = read_recordings(roots)

    exact: dict[str, str] = {}
    first_evidence: dict[str, Counter] = defaultdict(Counter)
    last_evidence: dict[str, Counter] = defaultdict(Counter)
    conflicts: dict[str, list[str]] = {}
    observed_names: set[str] = set()
    cache_names: set[str] = set()
    recording_names: set[str] = set()

    def ingest(source: dict[str, set[tuple[str, str]]], trusted: bool) -> None:
        for english, candidates in source.items():
            tokens = english.split()
            if len(tokens) < 2:
                continue
            # 录制/存档缓存里会混入俱乐部名、赛事名等非球员标签（有时“英文键”本身就是中文）；
            # 这些条目一律不进入球员姓名词典，避免把俱乐部名显示成球员名。
            if re.search(r"[\u4e00-\u9fff]", english):
                continue
            observed_names.add(english)
            if trusted:
                cache_names.add(english)
            else:
                recording_names.add(english)
            known_last = set(lang.get(tokens[-1], set()))
            if trusted:
                # 存档缓存的配对即游戏渲染结果，但若官方词表明确给出该姓氏的其它译法，
                # 说明这条配对串到了别的实体（俱乐部/另一名球员），保守丢弃。
                clean = {
                    (full, last)
                    for full, last in candidates
                    if full.endswith(last) and (not known_last or last in known_last)
                }
            else:
                clean = {
                    (full, last)
                    for full, last in candidates
                    if full.endswith(last) and (full == last or not known_last or last in known_last)
                }
                if len(clean) > 1:
                    preferred = [pair for pair in clean if pair[1] in known_last]
                    clean = set(preferred) if len(preferred) == 1 else clean
            if len(clean) != 1:
                if len(clean) > 1 and english not in conflicts:
                    conflicts[english] = sorted({full for full, _ in clean})
                continue
            full, last = next(iter(clean))
            exact.setdefault(english, full)
            # Only two-part names give an unambiguous token alignment; multi-part
            # names would attach a compound string to a single token and poison
            # the component dictionary.
            parts = full.split("\u00b7")
            if len(parts) == 2 and len(tokens) == 2:
                first_evidence[tokens[0]][parts[0]] += 1
                last_evidence[tokens[-1]][parts[1]] += 1

    # The save cache is the more faithful rendering, so it is ingested first and
    # wins on conflicts via ``exact.setdefault``.
    ingest(save_pairs, trusted=True)
    ingest(recordings, trusted=False)

    # 同一中文名对应多个英文名，说明存档缓存里至少有一条串到了别的实体（俱乐部/另一名球员）。
    # 只保留同时被录制文件佐证的英文名；没有佐证时整组丢弃：宁可回退英文，也不显示错名。
    grouped: dict[str, list[str]] = defaultdict(list)
    for english, chinese in exact.items():
        grouped[chinese].append(english)
    ambiguous_removed = 0
    for chinese, english_names in grouped.items():
        if len(english_names) <= 1:
            continue
        corroborated = {english for english in english_names if english in recording_names}
        for english in english_names:
            if english not in corroborated:
                exact.pop(english, None)
                ambiguous_removed += 1

    def merge(evidence: dict[str, Counter]) -> dict[str, str]:
        merged: dict[str, str] = {}
        for token in set(evidence) | set(lang):
            observed = evidence.get(token)
            if observed and sum(observed.values()) >= 2:
                if len(observed) == 1:
                    merged[token] = next(iter(observed))
                continue  # conflicting game renderings -> leave unresolved
            candidates = lang.get(token)
            if candidates and len(candidates) == 1:
                merged[token] = next(iter(candidates))
        return merged

    first_map = merge(first_evidence)
    last_map = merge(last_evidence)

    # 词典是游戏数据的累积知识：旧版本里已被证实的姓名，不应因为玩家删除/覆盖存档而消失。
    # 仅当旧条目与新词表对姓氏的译法一致时才继承，避免把历史错误条目永久保留。
    carried_over = 0
    previous = Path(args.output)
    if previous.exists():
        try:
            with gzip.open(previous, "rt", encoding="utf-8") as handle:
                old_payload = json.load(handle)
        except (OSError, ValueError):
            old_payload = {}
        for english, chinese in (old_payload.get("exact") or {}).items():
            if english in exact or re.search(r"[\u4e00-\u9fff]", english):
                continue
            tokens = english.split()
            if len(tokens) < 2:
                continue
            expected_last = last_map.get(tokens[-1]) or first_map.get(tokens[-1])
            if expected_last and chinese.endswith(expected_last):
                exact[english] = chinese
                carried_over += 1
    # 绝大多数词条在「名/姓」两个位置译法一致，合并成一张表可显著减小发布包体积；
    # 只有译法确实不同的词条才保留在 first / last 覆盖表中。
    shared: dict[str, str] = {}
    first_only: dict[str, str] = {}
    last_only: dict[str, str] = {}
    for token in set(first_map) | set(last_map):
        first_value = first_map.get(token)
        last_value = last_map.get(token)
        if first_value and last_value and first_value == last_value:
            shared[token] = first_value
        elif first_value and last_value:
            first_only[token] = first_value
            last_only[token] = last_value
        elif first_value:
            first_only[token] = first_value
        elif last_value:
            last_only[token] = last_value

    payload = {
        "version": 1,
        "source": "FM27 lang_db.dat + game match recordings",
        "exact": dict(sorted(exact.items())),
        "shared": dict(sorted(shared.items())),
        "first": dict(sorted(first_only.items())),
        "last": dict(sorted(last_only.items())),
    }
    observed_exact = sum(1 for english in exact if english in observed_names)
    coverage = (observed_exact / len(observed_names)) if observed_names else 0.0
    by_chinese: dict[str, list[str]] = defaultdict(list)
    for english, chinese in exact.items():
        by_chinese[chinese].append(english)
    duplicate_chinese = {name: sorted(names) for name, names in by_chinese.items() if len(names) > 1}
    cjk_pattern = re.compile(r"[\u4e00-\u9fff]")
    empty_exact = sorted(name for name, chinese in exact.items() if not chinese.strip())
    non_cjk_exact = sorted({chinese for chinese in exact.values() if not cjk_pattern.search(chinese)})
    audit = {
        "generated_by": "tools/build_player_names_zh.py",
        "sources": {
            "install": str(install),
            "user_data": [str(item) for item in user_dirs],
            "lang_db": str(lang_db),
            "extra_inputs": [str(item) for item in roots[len(user_dirs):]],
            "save_files": sum(1 for root in roots for name in (
                os.listdir(root / "games") if (root / "games").is_dir() else []
            ) if name.lower().endswith(".fm")),
        },
        "observed_full_names": len(observed_names),
        "exact_full_names": len(exact),
        "observed_exact_matches": observed_exact,
        "exact_coverage": round(coverage, 4),
        "conflicts_omitted": len(conflicts),
        "conflict_samples": [{"name": key, "candidates": value} for key, value in list(conflicts.items())[:20]],
        "ambiguous_chinese_removed": ambiguous_removed,
        "carried_over_entries": carried_over,
        "duplicate_chinese_names": len(duplicate_chinese),
        "duplicate_chinese_samples": [
            {"chinese": name, "english": names} for name, names in list(duplicate_chinese.items())[:20]
        ],
        "empty_chinese_values": len(empty_exact),
        "empty_samples": empty_exact[:20],
        "non_cjk_chinese_values": len(non_cjk_exact),
        "non_cjk_samples": non_cjk_exact[:20],
        "dictionary": {
            "exact": len(exact),
            "shared": len(shared),
            "first": len(first_only),
            "last": len(last_only),
        },
    }
    audit_path = Path(args.audit_output) if args.audit_output else Path(args.output).with_suffix(".audit.json")
    print(json.dumps(audit["dictionary"], ensure_ascii=False))
    print(f"exact_coverage={audit['exact_coverage']:.2%} conflicts_omitted={audit['conflicts_omitted']}")
    print(
        f"duplicate_chinese={audit['duplicate_chinese_names']} "
        f"empty={audit['empty_chinese_values']} non_cjk={audit['non_cjk_chinese_values']} "
        f"ambiguous_removed={audit['ambiguous_chinese_removed']} "
        f"carried_over={audit['carried_over_entries']}"
    )
    if args.dry_run:
        print("dry-run：未写入任何文件")
        return

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    backup = out.with_suffix(out.suffix + ".bak")
    if out.exists():
        backup.write_bytes(out.read_bytes())
    # 先写临时文件再原子替换：构建中途失败不会破坏上一版词典。
    temp = out.with_suffix(out.suffix + ".tmp")
    with gzip.open(temp, "wt", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(temp, out)
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print("exact", len(payload["exact"]), "shared", len(payload["shared"]),
          "first", len(payload["first"]), "last", len(payload["last"]))
    print("bytes", out.stat().st_size)
    print(f"audit: {audit_path}")


if __name__ == "__main__":
    main()
