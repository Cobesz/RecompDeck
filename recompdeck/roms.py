"""ROM helpers adapted from RecompLauncher's scanner rules.

The matching rules mirror `roms.rs` in RecompLauncher (GPL-3.0); see NOTICE.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterable, Optional

ROM_EXTENSIONS = {
    "n64": {"z64", "n64", "v64"},
    "gc": {"gcm", "rvz"},
    "wii": {"wbfs"},
    "wiiu": {"wua", "wux", "wud"},
    "switch": {"xci", "nsp", "xcz", "nsz"},
    "switch2": {"nup"},
    "3ds": {"3ds", "cci", "cia", "cxi"},
    "ds": {"nds"},
    "gb": {"gb"},
    "gbc": {"gbc"},
    "gba": {"gba"},
    "nes": {"nes", "fds", "unf"},
    "snes": {"sfc", "smc"},
    "vb": {"vb", "vboy"},
    "genesis": {"gen", "smd"},
    "s32x": {"32x"},
    "gg": {"gg"},
    "sms": {"sms"},
    "atari2600": {"a26"},
    "amiga": {"adf", "hdf", "ipf", "lha"},
    "psp": {"iso"},
}
DISC_EXTENSIONS = {"iso", "gcm", "rvz", "wia", "wbfs", "ciso", "chd", "cue", "gdi", "m3u"}
SHEET_EXTENSIONS = {"cue", "gdi", "m3u"}
CART_ORIGINS = [
    "n64", "snes", "nes", "atari2600", "gb", "gbc", "gba", "ds", "3ds", "vb",
    "genesis", "s32x", "switch", "switch2", "amiga",
]
CONSOLE_FOLDERS = [
    ("n64", ["n64"]), ("snes", ["snes"]), ("nes", ["nes"]), ("atari2600", ["atari2600"]),
    ("gb", ["gb"]), ("gbc", ["gbc"]), ("gba", ["gba"]), ("ds", ["nds"]), ("3ds", ["n3ds"]),
    ("vb", ["virtualboy"]), ("gc", ["gc", "gamecube", "ngc"]), ("wii", ["wii"]),
    ("wiiu", ["wiiu", "wii u"]), ("switch", ["switch"]), ("switch2", ["switch2", "switch 2"]),
    ("ps1", ["psx", "ps1", "playstation"]), ("ps2", ["ps2", "playstation 2"]),
    ("ps3", ["ps3", "playstation 3"]), ("ps4", ["ps4"]), ("ps5", ["ps5"]),
    ("psp", ["psp"]), ("xbox", ["xbox"]), ("x360", ["xbox360", "xbox 360"]),
    ("genesis", ["genesis"]), ("s32x", ["sega32x"]), ("gg", ["gamegear"]), ("sms", ["mastersystem"]),
    ("saturn", ["saturn"]), ("dc", ["dreamcast"]), ("amiga", ["amiga"]), ("arcade", ["arcade"]),
]
NOISE = {"the", "of", "a", "and", "usa", "us", "europe", "rev", "v1"}
ROMAN = [
    "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii",
    "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx",
]
NUMBERED = ["disc", "disk", "cd", "part", "track", "side", "vol", "volume", "rev", "ver", "version", "of"]
SWITCH_FOLDER_NAMES = {"switch2": "switch2", "switch 2": "switch2", "switch": "switch"}


def outside_brackets(text: str) -> str:
    s = text.lower().replace("'", "").replace("\u2019", "")
    out: list[str] = []
    depth = 0
    for c in s:
        if c in "([":
            depth += 1
        elif c in ")]":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(c)
    return "".join(out)


def display_title(value: str) -> str:
    """Return a user-facing title without common ROM filename tags."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    cleaned = raw
    while True:
        updated = re.sub(r"\([^()]*\)|\[[^\[\]]*\]", " ", cleaned)
        if updated == cleaned:
            break
        cleaned = updated
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"[\s._-]+$", "", cleaned).strip()
    return cleaned or raw


def words(text: str) -> list[str]:
    clean = outside_brackets(text)
    return [w for w in re.split(r"[^a-z0-9]+", clean) if w and w not in NOISE]


def is_sequel_number(word: str) -> bool:
    if word in ROMAN:
        return True
    if word and len(word) <= 4 and word.isdigit() and word != "1":
        return bool(word.lstrip("0"))
    return False


def names_a_sequel(name: str, want: list[str]) -> bool:
    clean = outside_brackets(name)
    parts = [p.strip(".") for p in re.split(r"[^a-z0-9.]+", clean) if p.strip(".")]
    for i, part in enumerate(parts):
        if not is_sequel_number(part) or part in want:
            continue
        after_label = i > 0 and parts[i - 1] in NUMBERED
        if not after_label:
            return True
    return False


def identity_word_sets(rom: dict) -> list[set[str]]:
    """Word sets that identify a ROM, dropping a filename that contradicts its title."""
    title = str(rom.get("title") or "")
    stem = Path(str(rom.get("path") or "")).stem
    title_words = words(title)
    path_words = words(stem)
    out: list[set[str]] = []
    if title_words:
        out.append(set(title_words))
    # A RomM entry can carry a title that differs from its file name. Both are
    # useful when they describe the same game, but when they share no words at
    # all the metadata title wins and the stray file name must not match a
    # different game (for example a mislabelled multi-track disc).
    if path_words and (not title_words or set(path_words) & set(title_words)):
        path_set = set(path_words)
        if path_set not in out:
            out.append(path_set)
    return out


def matches(game: str, rom: dict) -> bool:
    want = words(game)
    if not want:
        return False
    variants = [want]
    # Publisher/brand possessives such as "Disney's Aladdin" or
    # "Sid Meier's Civilization" are often omitted from ROM file names.
    prefix = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9'\u2019-]*['\u2019]s)\s+", str(game or ""))
    if prefix and len(want) > 1:
        prefix_words = words(prefix.group(1))
        if prefix_words and want[: len(prefix_words)] == prefix_words:
            rest = want[len(prefix_words) :]
            if rest and rest not in variants:
                variants.append(rest)
    title = str(rom.get("title") or "")
    stem = Path(str(rom.get("path") or "")).stem
    title_words = words(title)
    path_words = words(stem)
    pools: list[tuple[list[str], str]] = []
    if title_words:
        pools.append((title_words, title))
    if path_words and (not title_words or set(path_words) & set(title_words)):
        if not pools or path_words != title_words:
            pools.append((path_words, stem))
    hit = lambda w, h: h == w or (len(w) > 4 and h.startswith(w) and len(h) - len(w) <= 2)

    def all_match(pool: list[str], target: list[str]) -> bool:
        return bool(pool) and all(any(hit(w, h) for h in pool) for w in target) and (
            sum(1 for h in pool if any(hit(w, h) for w in target)) * 2 >= len(pool)
        )

    for pool, text in pools:
        for target in variants:
            if all_match(pool, target) and not names_a_sequel(text, target):
                return True
    return False


def _folder_kind(path: Path) -> str:
    parts = [p.lower().replace("_", " ").replace("-", " ") for p in path.parts[:-1]]
    for part in reversed(parts):
        tokens = part.split()
        for origin, names in CONSOLE_FOLDERS:
            for name in names:
                if name in tokens or name == part:
                    return origin
    return ""


def system_for_ext(ext: str) -> str:
    for system, exts in ROM_EXTENSIONS.items():
        if ext in exts:
            if system in ("psp",) or ext == "iso":
                return ""
            return system
    if ext in ("md",):
        return "genesis"
    if ext == "bin":
        return ""
    return ""


def fits(rom: dict, origin: str) -> bool:
    path = Path(str(rom.get("path") or ""))
    system = str(rom.get("system") or "")
    ext = path.suffix.lower().lstrip(".")
    if ext == "nup" and system == "switch2":
        return origin in ("switch", "switch2")
    if system in ("ps3", "ps5", "switch2"):
        return origin == system
    if origin in ("", "other", "arcade"):
        return True
    if not system:
        if ext in DISC_EXTENSIONS:
            system = _folder_kind(path)
        else:
            system = system_for_ext(ext)
    if not system:
        return origin not in CART_ORIGINS
    if system == "xdvdfs":
        return origin in ("xbox", "x360")
    if system == "playstation":
        return origin in ("ps1", "ps2")
    return system == origin or (system, origin) in (("gb", "gbc"), ("gbc", "gb"), ("switch", "switch2"), ("switch2", "switch"))


def part_of(name: str) -> dict:
    low = name.lower()
    tokens = re.split(r"[^a-z0-9]+", low)

    def word(w: str) -> bool:
        return w in tokens

    title_match = re.search(r"(?<![0-9a-f])((?:01|04)[0-9a-f]{14})(?![0-9a-f])", low)
    tid_tail = title_match.group(1)[-3:] if title_match else None
    if tid_tail == "800":
        kind = "update"
    elif tid_tail and tid_tail != "000":
        kind = "dlc"
    elif word("upd") or word("update") or "title update" in low or low.startswith("tu_") or word("patch"):
        kind = "update"
    elif word("dlc") or "add-on" in low or word("addon"):
        kind = "dlc"
    else:
        kind = "game"
    disc = None
    if kind == "game":
        m = re.search(r"(?:^|[^a-z0-9])(?:disc|disk|cd)[\s_-]*(\d+)", low)
        if m:
            disc = int(m.group(1))
    return {"kind": kind, "disc": disc}


def part_of_file(path: Path) -> dict:
    return part_of(path.name)


def is_extra_package(rom: dict) -> bool:
    path = Path(str(rom.get("path") or ""))
    return str(rom.get("system") or "") == "x360" and part_of_file(path)["kind"] != "game"


def _game_code(raw: bytes) -> Optional[str]:
    if len(raw) < 4 or not all(chr(b).isalnum() for b in raw[:4]):
        return None
    return raw[:4].decode("ascii").upper()


def _normalise_n64_header(head: bytes) -> Optional[bytes]:
    if len(head) < 0x40:
        return None
    magic = head[:4]
    if magic == b"\x80\x37\x12\x40":
        return head
    if magic == b"\x37\x80\x40\x12":
        b = bytearray(head)
        for i in range(0, len(b), 2):
            b[i : i + 2] = reversed(b[i : i + 2])
        return bytes(b)
    if magic == b"\x40\x12\x37\x80":
        b = bytearray(head)
        for i in range(0, len(b), 4):
            b[i : i + 4] = reversed(b[i : i + 4])
        return bytes(b)
    return None


def read_n64_info(path: Path) -> Optional[tuple[str, str, str]]:
    try:
        with open(path, "rb") as f:
            head = f.read(0x40)
    except OSError:
        return None
    norm = _normalise_n64_header(head)
    if not norm:
        return None
    title = "".join(chr(b) if (32 <= b < 127) else " " for b in norm[0x20:0x34]).strip()
    region = "US" if norm[0x3E] in (ord("E"), ord("N")) else "Europe" if norm[0x3E] in b"PDFISUXY" else "Japan" if norm[0x3E] == ord("J") else ""
    code = _game_code(norm[0x3B:0x3F]) or ""
    return title, region, code


def copy_ids(app: dict) -> list[str]:
    value = app.get("copy_ids")
    items: list[str] = []
    if isinstance(value, list):
        items = [x for x in value if isinstance(x, str)]
    elif isinstance(value, str):
        items = [value]
    keys = []
    for item in items:
        key = re.sub(r"[^A-Za-z0-9]", "", item).upper()
        if len(key) >= 3:
            keys.append(key)
    return keys


def copy_id(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    ext = path.suffix.lower().lstrip(".")
    try:
        if ext == "n64" or ext in ("z64", "v64"):
            info = read_n64_info(path)
            return info[2] if info and info[2] else None
        if ext in ("xci", "xcz", "nsp", "nsz", "nup"):
            m = re.search(r"\[((?:01|04)[0-9A-Fa-f]{14})\]", path.name)
            return m.group(1).upper() if m else None
        with open(path, "rb") as f:
            head = f.read(0x200)
        if ext == "gba" and len(head) > 0xAC:
            return _game_code(head[0xAC:0xB0])
        if ext == "nds" and len(head) > 0x0C:
            return _game_code(head[0x0C:0x10])
        if ext in ("gcm", "rvz", "iso") and len(head) >= 6:
            maybe = head[:6]
            if all(48 <= b <= 57 or 65 <= b <= 90 for b in maybe):
                return maybe.decode("ascii")
        if ext in ("wbfs", "wia", "ciso") and len(head) >= 6:
            maybe = head[:6]
            if all(48 <= b <= 57 or 65 <= b <= 90 for b in maybe):
                return maybe.decode("ascii")
    except OSError:
        return None
    return None


def fits_copy_ids(app: dict, path: Path) -> tuple[bool, Optional[str]]:
    want = copy_ids(app)
    if not want:
        return True, None
    got = copy_id(path)
    if got and not any(got.startswith(w) for w in want):
        return False, got
    return True, got


def files_of(app: dict, roms: Iterable[dict]) -> list[dict]:
    game = str(app.get("game") or "")
    origin = str(app.get("origin") or "")
    if not game:
        return []
    out = []
    for rom in roms:
        path = Path(str(rom.get("path") or ""))
        if not fits(rom, origin):
            continue
        if not matches(game, rom):
            continue
        ok, _ = fits_copy_ids(app, path)
        if not ok:
            continue
        out.append(rom)
    return out


def match_best(app: dict, roms: Iterable[dict]) -> Optional[tuple[dict, list[dict]]]:
    """Return the best main copy and all matching files (main first)."""
    found = files_of(app, roms)
    if not found:
        return None
    copies = [r for r in found if not is_extra_package(r)]
    if not copies:
        return None

    def sort_key(rom: dict) -> tuple:
        path = Path(str(rom.get("path") or ""))
        part = part_of_file(path)
        return (
            part["kind"] == "game",
            part["disc"] == 1 or part["disc"] is None,
            (not str(rom.get("system") or "")) or fits(rom, str(app.get("origin") or "")),
            str(rom.get("region") or "") == "US",
        )

    copies.sort(key=sort_key, reverse=True)
    main = copies[0]
    extras = [r for r in found if r is not main and not is_extra_package(r)]
    return main, [main] + extras


def _detect_system(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    if ext in ("z64", "n64", "v64"):
        return "n64"
    if ext in ("gcm", "rvz"):
        return "gc"
    if ext == "wbfs":
        return "wii"
    if ext in ("wua", "wux", "wud"):
        return "wiiu"
    if ext in ("xci", "nsp", "xcz", "nsz"):
        return "switch"
    if ext == "nup":
        return "switch2"
    for system, exts in ROM_EXTENSIONS.items():
        if ext in exts and system != "psp":
            return system
    if ext in DISC_EXTENSIONS:
        return _folder_kind(path)
    return ""


def find_aux_key_files(dirs: Iterable[str], *, max_depth: int = 5, max_entries: int = 50_000) -> list[dict]:
    """Find small key files in the configured ROM folders without reading their contents."""
    out: list[dict] = []
    seen: set[str] = set()
    count = 0
    pending = [(Path(d), 0) for d in dirs if str(d).strip()]
    while pending:
        directory, depth = pending.pop()
        if depth > max_depth:
            continue
        try:
            real = str(directory.resolve())
        except OSError:
            real = str(directory)
        if real in seen or not directory.is_dir():
            continue
        seen.add(real)
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            count += 1
            if count > max_entries:
                return out
            name = entry.name
            low = name.lower()
            try:
                if entry.is_dir(follow_symlinks=True):
                    if name.startswith(".") or low in ("node_modules", "windows", "system volume information"):
                        continue
                    pending.append((Path(entry.path), depth + 1))
                    continue
                if not entry.is_file():
                    continue
            except OSError:
                continue
            if not (low == "keys.txt" or low in ("prod.keys", "title.keys") or low.endswith((".keys", ".key")) or ("key" in low and low.endswith(".txt"))):
                continue
            try:
                stat = entry.stat(follow_symlinks=True)
            except OSError:
                continue
            if stat.st_size > 2 * 1024 * 1024:
                continue
            out.append({"path": entry.path, "name": name, "size": stat.st_size})
    out.sort(key=lambda item: (0 if item["name"].lower() == "prod.keys" else 1, item["name"].lower(), item["path"]))
    return out


def scan_basic(dirs: Iterable[str], *, max_files: int = 200_000) -> list[dict]:
    """Lightweight fallback scan; RecompLauncher's own cached scan is preferred."""
    out: list[dict] = []
    seen: set[str] = set()
    count = 0
    pending = [Path(d) for d in reversed(list(dirs)) if str(d).strip()]
    while pending:
        directory = pending.pop()
        try:
            real = str(directory.resolve())
        except OSError:
            real = str(directory)
        if real in seen:
            continue
        seen.add(real)
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            count += 1
            if count > max_files:
                return out
            name = entry.name
            try:
                is_dir = entry.is_dir(follow_symlinks=True)
            except OSError:
                continue
            if is_dir:
                if name.startswith(".") or name.lower() in ("node_modules", "windows"):
                    continue
                pending.append(Path(entry.path))
                continue
            if not entry.is_file():
                continue
            path = Path(entry.path)
            ext = path.suffix.lower().lstrip(".")
            if ext not in DISC_EXTENSIONS and ext not in ("md", "gen", "smd", "bin", "rom") and not any(ext in s for s in ROM_EXTENSIONS.values()):
                continue
            system = _detect_system(path)
            title = display_title(path.stem)
            region = ""
            if ext in ("z64", "n64", "v64"):
                info = read_n64_info(path)
                if info:
                    title, region, _code = info
                    title = display_title(title)
            if ext == "md":
                try:
                    with open(path, "rb") as f:
                        head = f.read(0x110)
                    if b"SEGA" not in head[0x100:0x110]:
                        continue
                    system = "genesis"
                except OSError:
                    continue
            if ext in ("bin", "rom"):
                folder = _folder_kind(path)
                if not folder:
                    continue
                system = folder
            if not system:
                continue
            try:
                size = entry.stat(follow_symlinks=True).st_size
            except OSError:
                size = 0
            out.append({"path": str(path), "system": system, "title": title, "region": region, "size": size})
    return out
