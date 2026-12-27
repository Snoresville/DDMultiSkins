"""Random looks for props, the campfire and item icons."""
import os
import tempfile

from common import FakeGame, check, finish, launcher

CURIOS = "props/shared/curios/"
CHEST, URN, CRATE = [f"{CURIOS}{n}/{n}.skel" for n in ("chest", "urn", "crate")]
GOLD, OLD, RED = [CURIOS + "chest/" + n for n in ("gold", "old", "red")]
ICON, OTHER_ICON = [f"panels/icons_equip/trinket/inv_trinket+{n}.png" for n in ("ring", "book")]
FIRE, LOG = "props/shared/campfire.png", "props/shared/campfire_log.png"

FILES = {
    "One": [GOLD + "/chest.skel", GOLD + "/chest.atlas", GOLD + "/chest.png",  # a full set
            OLD + "/chest.png",                                                # only a picture
            CURIOS + "chest/notes/readme.txt", CURIOS + "chest/wrong/box.png",  # not variants
            ICON[:-4] + "/a.png", ICON[:-4] + "/b.png", "panels/icons_equip/trinket/plain.png",
            FIRE[:-4] + "/blue.png", FIRE[:-4] + "/green.png"],
    "Two": [RED + "/chest.png", ICON[:-4] + "/c.png"],
    "Disabled": [CURIOS + "chest/off/chest.png", CURIOS + "urn/off/urn.png", OTHER_ICON[:-4] + "/off.png"],
}

with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for mod, paths in FILES.items():
        for path in paths:
            os.makedirs(os.path.dirname(f"{game_dir}/mods/{mod}/{path}"), exist_ok=True)
            open(f"{game_dir}/mods/{mod}/{path}", "w").close()
    variants = launcher.discover_variants(game_dir)
OFF = [CURIOS + "chest/off", CURIOS + "urn/off"]
check("prop variants of all mods are found", variants["props"], {CHEST: [OFF[0], GOLD, OLD, RED], URN: [OFF[1]]})
check("picture variants of all mods are found", variants["images"],
      {ICON: [ICON[:-4] + f"/{n}.png" for n in "abc"], OTHER_ICON: [OTHER_ICON[:-4] + "/off.png"],
       FIRE: [FIRE[:-4] + "/blue.png", FIRE[:-4] + "/green.png"]})

# What a prop ends up with: its skeleton file, and a folder that replaces only the texture.
LOOKS = {(GOLD + "/chest.skel", None), (CHEST, OLD + "/"), (CHEST, RED + "/")}
as_set = lambda props: {tuple(p) for p in props}

with FakeGame() as fake:
    game = fake.game
    game.add_files([CHEST, URN, CRATE, ICON, OTHER_ICON, FIRE, LOG] + FILES["One"] + FILES["Two"])
    fake.load_hook("random_variants.js")
    check("nothing changes before the launcher sent anything", game.enter_area("early", [CHEST]), [[CHEST, None]])
    fake.post_variants(variants)

    # ---- props
    room = game.enter_area("room", [CHEST] * 60 + [URN, CRATE])
    check("each chest gets one of the variants, and never the original", as_set(room[:60]), LOOKS)
    check("props without a variant in an enabled mod stay original", room[60:], [[URN, None], [CRATE, None]])
    corridor = game.enter_area("corridor", [CHEST] * 60)
    check("another area has its own picks", [corridor != room[:60], as_set(corridor)], [True, LOOKS])
    check("props look the same when the party comes back", game.enter_area("room", [CHEST] * 60 + [URN, CRATE]), room)
    check("a path with a prefix works too", as_set(game.enter_area("prefix", ["data/" + CHEST] * 60)) - LOOKS, {("data/" + CHEST, OLD + "/"), ("data/" + CHEST, RED + "/")})

    check("every file the game asks for is logged once, with or without variants",
          sorted((m["payload"]["file"], m["payload"]["variants"]) for m in fake.messages if m.get("payload", {}).get("m") == "propFile"),
          [(CHEST, 0), (CRATE, 0), (URN, 1)])  # the first chest came before the variants

    # ---- campfire and icons
    asked = [game.load_picture(FIRE) for _ in range(40)]
    check("the campfire is picked for every raid", set(asked), set(variants["images"][FIRE]))
    check("a campfire log without variants stays original", game.load_picture(LOG), LOG)
    check("the area the party is in keeps its looks when the raid screen loads",
          game.enter_area("prefix", ["data/" + CHEST] * 60) and game.enter_area("corridor", [CHEST] * 60) != corridor)
    here = game.enter_area("corridor", [CHEST] * 60)
    game.load_picture(FIRE)
    check("... and the current one is kept", game.enter_area("corridor", [CHEST] * 60), here)

    seen = set()
    for _ in range(40):
        first, other = game.load_item_icons([ICON, OTHER_ICON])
        seen.add(first)
        assert other == OTHER_ICON and all(game.load_picture(ICON) == first for _ in range(5)), "icon changed while in use"
    check("an icon changes only when the icons are loaded again", seen, set(variants["images"][ICON]))

    # ---- another save, with the mods disabled
    game.remove_files(FILES["One"] + FILES["Two"])
    check("remembered looks of a mod that is now disabled are not used",
          as_set(game.enter_area("corridor", [CHEST] * 60)), {(CHEST, None)})
    check("the same for pictures", [game.load_picture(ICON), game.load_picture(FIRE)], [ICON, FIRE])
finish()
