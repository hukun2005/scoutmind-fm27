"""Build the offline official Chinese player-name dictionary for ScoutMind.

Sources (installed Football Manager 27, read-only):
  1. shared/data/database/db/2700/2700_fm/lang_db.dat  -> component dictionary
  2. Documents/Sports Interactive/Football Manager 27/**/*.{rec,pkm,scm,apm}
     -> game-rendered localized full names (ground truth for both components)
  3. Documents/Sports Interactive/Football Manager 27/games/*.fm
     -> in-save name cache: every person record stores the English name fields
        followed by the exact Chinese full name + surname the game renders.

Output: backend/app/localization/data/player_names_zh.json.gz

The rule is deliberately conservative:
  * full name: only when the sources give a clean, single candidate;
  * component: only when every observed game rendering agrees (>=2 samples)
    or, failing any observation, when the official dictionary has exactly one
    translation. Ambiguous names are omitted so the UI can stay English-only.
  * when the save cache and the recordings disagree, the save cache wins.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

LANG_DB = r"D:\steam\steamapps\common\Football Manager 27\shared\data\database\db\2700\2700_fm\lang_db.dat"
LANG_CACHE = r"C:\Users\hukun\AppData\Local\Temp\lang_db_2700.bin"
FM_ROOTS = [
    r"C:\Users\hukun\Documents\Sports Interactive\Football Manager 27",
    r"C:\Users\hukun\AppData\Local\Sports Interactive\Football Manager 27",
]
OUT = r"C:\Users\hukun\Desktop\FM27-v4-2\backend\app\localization\data\player_names_zh.json.gz"


def normalize(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().split())


def decompress_lang_db() -> bytes:
    if os.path.exists(LANG_CACHE):
        return open(LANG_CACHE, "rb").read()
    import zstandard as zstd

    with open(LANG_DB, "rb") as handle:
        head = handle.read(4096)
    offset = head.find(b"\x28\xb5\x2f\xfd")
    if offset < 0:
        raise SystemExit("lang_db.dat: zstd frame not found")
    chunks: list[bytes] = []
    dctx = zstd.ZstdDecompressor()
    with open(LANG_DB, "rb") as handle:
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


def read_recordings() -> dict[str, set[tuple[str, str]]]:
    """Return normalized English full name -> {(zh full, zh last)}."""
    files: list[str] = []
    for root in FM_ROOTS:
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


def read_saves() -> dict[str, set[tuple[str, str]]]:
    """Return normalized English full name -> {(zh full, zh last)} from saves.

    A Football Manager 27 ``.fm`` save is a header followed by many zstd frames.
    Inside the decompressed payload every person record stores the English name
    fields followed by the Chinese full name and surname that the game renders,
    so the pairing here is what the game itself displays (ground truth).
    """
    import zstandard as zstd

    saves: list[str] = []
    for root in FM_ROOTS:
        games = os.path.join(root, "games")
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


def main() -> None:
    lang = read_lang_pairs(decompress_lang_db())
    save_pairs = read_saves()
    recordings = read_recordings()

    exact: dict[str, str] = {}
    first_evidence: dict[str, Counter] = defaultdict(Counter)
    last_evidence: dict[str, Counter] = defaultdict(Counter)

    def ingest(source: dict[str, set[tuple[str, str]]], trusted: bool) -> None:
        for english, candidates in source.items():
            tokens = english.split()
            if len(tokens) < 2:
                continue
            if trusted:
                # Save cache: the pairing is exactly what the game renders, so the
                # language dictionary must not second-guess the surname.
                clean = {(full, last) for full, last in candidates if full.endswith(last)}
            else:
                known_last = set(lang.get(tokens[-1], {}))
                clean = {
                    (full, last)
                    for full, last in candidates
                    if full.endswith(last) and (full == last or not known_last or last in known_last)
                }
                if len(clean) > 1:
                    preferred = [pair for pair in clean if pair[1] in known_last]
                    clean = set(preferred) if len(preferred) == 1 else clean
            if len(clean) != 1:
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
        "exact": exact,
        "shared": shared,
        "first": first_only,
        "last": last_only,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
    print("exact", len(payload["exact"]), "shared", len(payload["shared"]),
          "first", len(payload["first"]), "last", len(payload["last"]))
    print("bytes", os.path.getsize(OUT))


if __name__ == "__main__":
    main()
