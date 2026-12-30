"""Small compatibility profiles for catalog recomps that ship no manifest yet.

Keep this list deliberately tiny: the release's own recomplauncher.json and the
catalog's launcher/ours profiles always win. These entries only describe how a
known multi-game release can be installed and kept separate per game.
"""

from __future__ import annotations

import copy


BUILTIN_PROFILES: dict[str, dict] = {
    "gsrecomp": {
        "format": 1,
        "name": "GSRecomp",
        "repo": "Shmargus/GSRecomp",
        "inputs": [
            {
                "id": "brokenseal",
                "label": "Golden Sun: The Broken Seal ROM (.gba)",
                "role": "game",
                "formats": [{"type": "file", "extensions": ["gba", "zip"]}],
                "destination": "ROMs/The Broken Seal.gba",
            },
            {
                "id": "lostage",
                "label": "Golden Sun: The Lost Age ROM (.gba)",
                "role": "game",
                "formats": [{"type": "file", "extensions": ["gba", "zip"]}],
                "destination": "ROMs/The Lost Age.gba",
            },
        ],
        "games": [
            {
                "id": "brokenseal",
                "name": "Golden Sun: The Broken Seal",
                "inputs": ["brokenseal"],
            },
            {
                "id": "lostage",
                "name": "Golden Sun: The Lost Age",
                "inputs": ["lostage"],
            },
        ],
        "start": {"program": ["GoldenSunLauncher", "GoldenSunLauncher.exe"]},
        "saves": ["{install}/Saves"],
    },
}


def profile_for(entry: dict) -> dict | None:
    if not isinstance(entry, dict):
        return None
    app_id = str(entry.get("id") or "")
    repo = str(entry.get("repo") or "").lower()
    for key in (app_id, repo):
        if key and key in BUILTIN_PROFILES:
            return copy.deepcopy(BUILTIN_PROFILES[key])
    return None
