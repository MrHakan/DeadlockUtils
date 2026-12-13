"""Builds a stand-in for the Deadlock install that tools/build-mod.ps1 reads, so the Release workflow
can build the mod on a GitHub runner without the game.

  game/citadel/gameinfo.gi   empty: Find-Deadlock only checks that it exists
  game/citadel/steam.inf     the live game build, from GameTracking-Deadlock
  game/citadel/resource/localization/citadel_gc_hero_names/*.txt
  game/citadel/resource/localization/citadel_gc_mod_names/*.txt
                             hero and item names in every game language, from deadlock-api.com
                             (GameTracking-Deadlock only has the English files)
  templates/panorama/...     build-mod.ps1 copies the header blocks of a few compiled game files
                             (hud.vxml_c, hud.vcss_c, async.vts_c...). The files the latest release
                             built from them carry the same blocks, so they stand in for them. The
                             workflow packs this folder into game/citadel/pak01_dir.vpk.

    python .github/scripts/game_files.py <latest release folder with pak42_dir.vpk and pak43_dir.vpk> <out>
"""
import json
import struct
import sys
import urllib.request
from pathlib import Path

GAME = "https://raw.githubusercontent.com/SteamTracking/GameTracking-Deadlock/master/game/citadel"
ASSETS = "https://api.deadlock-api.com/v1/assets"
LANGUAGES = [
    "brazilian", "bulgarian", "czech", "danish", "dutch", "english", "finnish", "french", "german",
    "greek", "hungarian", "indonesian", "italian", "japanese", "koreana", "latam", "norwegian",
    "polish", "portuguese", "romanian", "russian", "schinese", "spanish", "swedish", "tchinese",
    "thai", "turkish", "ukrainian", "vietnamese",
]
# Game file the build reads -> (release .vpk, file built from it)
TEMPLATES = {
    "panorama/layout/hud.vxml_c": ("pak42_dir.vpk", "panorama/layout/hud.vxml_c"),
    "panorama/layout/citadel_hud_top_bar.vxml_c": ("pak42_dir.vpk", "panorama/layout/citadel_hud_top_bar.vxml_c"),
    "panorama/layout/citadel_hud_top_bar_player.vxml_c": ("pak42_dir.vpk", "panorama/layout/citadel_hud_top_bar_player.vxml_c"),
    "panorama/layout/hud_health.vxml_c": ("pak42_dir.vpk", "panorama/layout/hud_health.vxml_c"),
    "panorama/layout/hud_playerintents.vxml_c": ("pak43_dir.vpk", "panorama/layout/hud_playerintents.vxml_c"),
    "panorama/layout/citadel_hud_top_bar_team.vxml_c": ("pak42_dir.vpk", "panorama/layout/deadlock_utils_aviso.vxml_c"),
    "panorama/styles/hud.vcss_c": ("pak42_dir.vpk", "panorama/styles/deadlock_utils.vcss_c"),
    "panorama/scripts/async.vts_c": ("pak42_dir.vpk", "panorama/scripts/deadlock_utils.vts_c"),
    "panorama/images/icons/logo_deadlock_word_only_png.vtex_c": ("pak42_dir.vpk", "panorama/images/deadlock_utils/logo_png.vtex_c"),
}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "DeadlockUtils release workflow"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def read_vpk(path):
    """Files of a single-file VPK v2 (data inside the _dir.vpk, as tools/Vpk.cs packs it)."""
    data = path.read_bytes()
    signature, version, tree_size = struct.unpack_from("<III", data, 0)
    if signature != 0x55AA1234:
        raise ValueError(f"{path} is not a VPK")
    pos = 28 if version == 2 else 12
    tree_end = pos + tree_size

    def text():
        nonlocal pos
        end = data.index(b"\0", pos)
        value = data[pos:end].decode()
        pos = end + 1
        return value

    files = {}
    while ext := text():
        while folder := text():
            while name := text():
                _crc, preload, archive, offset, length = struct.unpack_from("<IHHII", data, pos)
                pos += 18
                if archive != 0x7FFF:
                    raise ValueError(f"{path}: {folder}/{name} is in a separate archive")
                head = data[pos:pos + preload]
                pos += preload
                files[f"{folder}/{name}.{ext}"] = head + data[tree_end + offset:tree_end + offset + length]
    return files


def localization(path, language, names):
    lines = [f'"{token}"\t"{name}"' for token, name in names if name and '"' not in name]
    body = '"lang"\n{\n\t"Language"\t\t"%s"\n\t"Tokens"\n\t{\n\t\t%s\n\t}\n}\n' % (language, "\n\t\t".join(lines))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8-sig")


def main(release, out):
    citadel = out / "game" / "citadel"
    citadel.mkdir(parents=True, exist_ok=True)
    (citadel / "gameinfo.gi").write_text("// Stand-in for the release build. See .github/scripts/game_files.py.\n")
    (citadel / "steam.inf").write_bytes(fetch(f"{GAME}/steam.inf"))

    texts = citadel / "resource" / "localization"
    for language in LANGUAGES:
        heroes = json.loads(fetch(f"{ASSETS}/heroes?language={language}"))
        items = json.loads(fetch(f"{ASSETS}/items/by-type/upgrade?language={language}"))
        localization(texts / "citadel_gc_hero_names" / f"citadel_gc_hero_names_{language}.txt", language,
                     [(h["class_name"], h["name"].strip()) for h in heroes])
        localization(texts / "citadel_gc_mod_names" / f"citadel_gc_mod_names_{language}.txt", language,
                     [(i["class_name"], i["name"].strip()) for i in items])
        print(f"{language}: {len(heroes)} heroes, {len(items)} items")

    packages = {name: read_vpk(release / name) for name in {vpk for vpk, _ in TEMPLATES.values()}}
    for game_path, (vpk, built) in TEMPLATES.items():
        target = out / "templates" / game_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(packages[vpk][built])
    print(f"{len(TEMPLATES)} templates from {release}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
