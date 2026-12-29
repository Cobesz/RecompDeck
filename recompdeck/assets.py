"""Pick the right release asset for Linux x64.

Adapted from RecompLauncher's `assets.rs` (GPL-3.0); see NOTICE.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Iterable, Optional

OS_WORDS = [
    ("windows", ["windows", "win", "win64", "win32", "win10", "msvc", "pc"]),
    ("linux", ["linux", "appimage", "ubuntu", "debian", "steamdeck", "deck", "x86_64"]),
    ("macos", ["macos", "mac", "osx", "darwin", "apple", "dmg", "universal"]),
]
ARM64 = ["arm64", "aarch64", "arm"]
ARM32 = ["armhf", "armhfp", "armel", "armv6", "armv7", "armv7l", "armv7hl"]
X64 = ["x64", "x86_64", "amd64", "win64", "64bit"]
PLATFORM_TAGS = [
    "switch", "switch2", "nx", "nsp", "xci", "nro", "android", "apk", "aab",
    "ios", "ipa", "ps4", "ps5", "vita", "psp", "3ds", "wiiu", "wii", "xbox", "vpk",
]
PLATFORM_ENDS = [".apk", ".ipa", ".nro", ".vpk", ".pkg"]


def wild(pattern: str, name: str) -> bool:
    p, n = pattern.lower(), name.lower()
    pi = ni = 0
    star = -1
    mark = 0
    while ni < len(n):
        if pi < len(p) and (p[pi] == "?" or p[pi] == n[ni]):
            pi += 1
            ni += 1
        elif pi < len(p) and p[pi] == "*":
            star = pi
            mark = ni
            pi += 1
        elif star >= 0:
            pi = star + 1
            mark += 1
            ni = mark
        else:
            return False
    while pi < len(p) and p[pi] == "*":
        pi += 1
    return pi == len(p)


def words(name: str) -> list[str]:
    return [
        w
        for w in re.split(r"[^a-z0-9]+", name.lower().replace("x86_64", "x64").replace("x86-64", "x64"))
        if w
    ]


def kind(name: str) -> Optional[str]:
    n = name.lower()
    for end, k in [
        (".tar.gz", "tar.gz"), (".tgz", "tar.gz"), (".tar.xz", "tar.xz"), (".txz", "tar.xz"),
        (".tar.zst", "tar.zst"), (".tzst", "tar.zst"), (".zip", "zip"), (".7z", "7z"),
        (".rar", "rar"), (".appimage", "appimage"), (".exe", "exe"), (".msi", "msi"), (".dmg", "dmg"),
    ]:
        if n.endswith(end):
            return k
    return None


def _usable(os_name: str, k: str) -> bool:
    if os_name == "windows":
        return k in ("zip", "7z", "rar", "exe", "msi")
    if os_name == "linux":
        return k in ("appimage", "tar.gz", "tar.xz", "tar.zst", "zip", "7z", "rar")
    if os_name == "macos":
        return k in ("zip", "dmg", "rar", "7z")
    return False


def _usable_file(os_name: str, name: str) -> bool:
    k = kind(name)
    if k and _usable(os_name, k):
        return True
    if k in ("tar.gz", "tar.xz", "tar.zst") and os_name == "windows":
        return any(w in ("windows", "win", "win64", "win32") for w in words(name))
    return False


def _dependency(n: str, w: list[str]) -> bool:
    tools = [
        "llvm-mingw", "mingw-w64", "msys2-", "w64devkit", "vulkansdk", "vulkan-sdk",
        "fidelityfx-sdk", "dxsdk", "winlibs-", "clang+llvm-",
    ]

    def versioned(tool: str) -> bool:
        if not n.startswith(tool):
            return False
        rest = n[len(tool) :]
        return bool(rest) and rest[0].isdigit()

    ninja = n.startswith("ninja-") and any(
        n[len("ninja-") :].startswith(s) for s in ("linux", "win", "mac")
    )
    return (
        any(n.startswith(p) for p in tools)
        or versioned("llvm-")
        or versioned("cmake-")
        or ninja
        or n in ("cmake.zip", "ninja.zip")
        or any(x in ("devel", "toolchain", "toolchains") for x in w)
    )


def _not_a_build(name: str) -> bool:
    w = words(name)
    n = name.lower()
    return (
        n.endswith((".sha256", ".sig", ".asc", ".pdb"))
        or any(x in ("symbols", "debugsymbols", "debugsyms", "pdb", "debug", "dbg", "source", "sources", "src") for x in w)
        or _dependency(n, w)
    )


def _tool_build(name: str, assets: list[dict]) -> bool:
    builds = [words(a["name"]) for a in assets if kind(a["name"]) and not _not_a_build(a["name"])]
    if not builds:
        return False
    shared = lambda w: all(w in b for b in builds)
    tool_words = {
        "server", "dedicated", "relay", "tool", "tools", "patcher", "extractor",
        "converter", "dumper", "packer", "shader", "translator", "compiler",
        "config", "settings", "options", "sdk",
    }
    for w in words(name):
        if w == "sdk":
            if not shared(w):
                return True
        elif w in tool_words and not shared(w):
            return True
    # Tool words may also appear at the end of a CamelCase program name.
    for token in re.findall(r"[A-Z][a-z]+", name):
        low = token.lower()
        if low in tool_words and not shared(low):
            return True
    return False


def _guessable(assets: list[dict]) -> list[dict]:
    return [a for a in assets if not _tool_build(a["name"], assets)]


def _named(assets: list[dict], pattern: str) -> list[dict]:
    all_matches = _matching(assets, pattern)
    games = [a for a in all_matches if not _tool_build(a["name"], assets)]
    return games if games else all_matches


def _for_other_platform(name: str) -> bool:
    n = name.lower()
    if any(n.endswith(e) for e in PLATFORM_ENDS):
        return True
    if n.endswith((".nsp", ".xci", ".xcz", ".nsz", ".nup")):
        return True
    m = re.search(r"(?:^|[^a-z0-9])v?\d+(?:\.\d+)+|(?:^|[^a-z0-9])v\d+", n)
    if not m:
        return False
    return any(w in PLATFORM_TAGS for w in words(n[m.end() :]))


def _other_arch(name: str, arch: str) -> bool:
    w = words(name)
    has = lambda lst: any(x in lst for x in w)
    if has(ARM32):
        return True
    if arch == "arm64":
        return has(X64) and not has(ARM64)
    return has(ARM64) and not has(X64)


def _other_os(name: str, os_name: str) -> bool:
    w = words(name)
    other = any(
        o != os_name and any(x in list for x in w if not (o == "linux" and x == "x86_64"))
        for o, list in OS_WORDS
    )
    mine = any(o == os_name and any(x in lst for x in w) for o, lst in OS_WORDS)
    return other and not mine


def _score(name: str, os_name: str, arch: str) -> int:
    k = kind(name)
    if not k or not _usable_file(os_name, name):
        return -10**9
    if _not_a_build(name) or _other_arch(name, arch) or _other_os(name, os_name) or _for_other_platform(name):
        return -10**9
    w = words(name)
    s = 0
    for o, lst in OS_WORDS:
        if o == os_name and any(x in lst for x in w):
            s += 50
    mine = ARM64 if arch == "arm64" else X64
    if any(x in mine for x in w):
        s += 20
    if "flatpak" in w:
        s -= 40
    if any(x in ("setup", "installer", "install") for x in w):
        s -= 15
    if "playtest" in w:
        s -= 5
    s += {
        ("windows", "zip"): 12,
        ("windows", "7z"): 10,
        ("windows", "exe"): 6,
        ("windows", "msi"): 2,
        ("linux", "appimage"): 14,
        ("linux", "tar.gz"): 12,
        ("linux", "tar.xz"): 12,
        ("linux", "tar.zst"): 12,
        ("linux", "zip"): 8,
        ("macos", "zip"): 12,
        ("macos", "dmg"): -20,
    }.get((os_name, k), 4)
    if any(x in ("server", "dedicated", "srv", "editor", "tools", "toolkit", "sdk", "modkit", "devkit") for x in w):
        s -= 60
    return s + 1000


def _is_version(part: str) -> bool:
    p = part.lstrip("vV")
    return bool(p) and any(c.isdigit() for c in p) and all(c.isdigit() or c == "." for c in p)


def _names_a_version(name: str) -> bool:
    return any(_is_version(p) for p in re.split(r"[-_ ]", name))


def _unversioned(name: str) -> str:
    return "-".join(p for p in re.split(r"[-_ ]", name) if not _is_version(p)).lower()


def _same_file(a: dict, b: dict) -> bool:
    da, db = a.get("digest"), b.get("digest")
    if da and db:
        return da == db
    return (
        a.get("size", 0) == b.get("size", 0)
        and _names_a_version(a["name"]) != _names_a_version(b["name"])
        and _unversioned(a["name"]) == _unversioned(b["name"])
    )


def _without_copies(items: list[dict]) -> list[dict]:
    out: list[dict] = []
    for a in items:
        idx = next((i for i, b in enumerate(out) if _same_file(a, b)), None)
        if idx is None:
            out.append(a)
        elif len(a["name"]) > len(out[idx]["name"]):
            out[idx] = a
    return out


def _matching(assets: list[dict], pattern: str) -> list[dict]:
    exact = [a for a in assets if wild(pattern, a["name"])]
    if exact:
        return exact

    def seps(s: str) -> str:
        return "".join("-" if c in "._ " else c for c in s)

    loose = [a for a in assets if wild(seps(pattern), seps(a["name"]))]
    if loose or any(c in pattern for c in "*?") or not any(c.isdigit() for c in pattern):
        return loose

    def shape(s: str) -> list[tuple[bool, str]]:
        parts: list[tuple[bool, str]] = []
        for c in s.lower():
            is_digit = c.isdigit()
            if parts and parts[-1][0] == is_digit:
                parts[-1] = (is_digit, parts[-1][1] + c)
            else:
                parts.append((is_digit, c))
        return parts

    target = shape(pattern)
    return [
        a
        for a in assets
        if (cur := shape(a["name"])) and len(cur) == len(target)
        and all(dx == dy and (dx or tx == ty) for (dx, tx), (dy, ty) in zip(target, cur))
    ]


def _best_by(items: list[dict], key: Callable[[dict], int]) -> Optional[dict]:
    if not items:
        return None
    top = max(key(a) for a in items)
    tied = _without_copies([a for a in items if key(a) == top])
    return tied[-1] if tied else None


def pick(
    assets: Iterable[dict],
    os_name: str = "linux",
    arch: str = "x64",
    pattern: Optional[str] = None,
) -> Optional[dict]:
    assets = list(assets)

    def usable_filter(a: dict) -> bool:
        n = a.get("name", "")
        return (
            not _other_arch(n, arch)
            and not _not_a_build(n)
            and not _for_other_platform(n)
            and _usable_file(os_name, n)
            and not _other_os(n, os_name)
        )

    if pattern and pattern.strip():
        named = _named(assets, pattern)
        usable = [a for a in named if usable_filter(a)]
        best = _best_by(usable, lambda a: max(0, _score(a["name"], os_name, arch)))
        if best is not None:
            return best
        if not named:
            return None
    builds = [a for a in _guessable(assets) if _score(a["name"], os_name, arch) > 0]
    return _best_by(builds, lambda a: _score(a["name"], os_name, arch))
