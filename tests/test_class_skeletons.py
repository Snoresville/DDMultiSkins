"""Mods that replace a class's skeletons: every skin keeps the one it was drawn for."""
import os
import tempfile

from common import FakeGame, check, finish, launcher

HERO = "heroes/vestal/"
POSES = ["idle", "walk", "combat"]
SKELS = [HERO + f"anim/vestal.sprite.{p}.skel" for p in POSES]
VANILLA, NEW, THIRD = (200, 100), (150, 400), (64, 64)
NEW_MOD, OLD_MOD, ADDON, BROKEN = "mods/New/", "mods/Old/", "../../workshop/content/262060/123/", "mods/Broken/"
DLC = "dlc/580100_crimson_court/features/flagellant/"
FLAG = "heroes/flagellant/anim/flagellant.sprite.idle.skel"

files = {}  # path from the game's folder -> picture size


def skeletons(root, cls="vestal", poses=POSES, size=VANILLA):
    for pose in poses:
        for end in ("skel", "atlas"):
            files[f"{root}heroes/{cls}/anim/{cls}.sprite.{pose}.{end}"] = size


def skin(root, name, size, cls="vestal", poses=POSES):
    for pose in poses:
        files[f"{root}heroes/{cls}/{name}/anim/{cls}.sprite.{pose}.png"] = size


skeletons("")
skin("", "vestal_A", VANILLA)
skeletons(NEW_MOD, size=NEW, poses=["idle", "walk", "combat", "dead"])  # a pose the game does not have
skin(NEW_MOD, "vestal_E", NEW, poses=POSES + ["dead"])
skin(NEW_MOD, "vestal_B", NEW)
skin(OLD_MOD, "vestal_B", VANILLA)   # the same folder name as in the new mod
skin(OLD_MOD, "vestal_F", (100, 50))  # rescaled
skin(ADDON, "vestal_G", NEW)         # drawn for the new mod, without its skeletons
skin(BROKEN, "vestal_H", THIRD)      # fits nothing
skeletons(DLC, "flagellant", ["idle"])
skin(DLC, "flagellant_A", VANILLA, "flagellant", ["idle"])
skeletons(NEW_MOD, "flagellant", ["idle"], NEW)

with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for path, size in files.items():
        real = f"{game_dir}/{path}"
        os.makedirs(os.path.dirname(real), exist_ok=True)
        with open(real, "wb") as f:
            if path.endswith(".png"):
                f.write(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + size[0].to_bytes(4, "big") + size[1].to_bytes(4, "big"))
            elif path.endswith(".atlas"):
                f.write(f"\nx.png\nsize: {size[0]},{size[1]}\n".encode())
    sources = launcher.discover_skeleton_sources(game_dir)
check("picture sizes tell whose skeletons a skin needs",
      {k: v for k, v in sources["vestal"].items() if k.split("/")[0] != "New"},
      {"Old/vestal_B": "", "Old/vestal_F": "", "123/vestal_G": "New"})

ALL = [NEW_MOD, OLD_MOD, ADDON, BROKEN, DLC]
SKINS = ["vestal_" + c for c in "ABEFGH"]
own = lambda root, skels=SKELS: [">" + root + s for s in skels]


def run(mods, source=sources):
    """What each skin of the class is drawn with, on the hero and in the panel."""
    with FakeGame() as fake:
        game = fake.game
        game.add_files(list(files))
        game.enable_mods(mods)
        classes = SKELS + ([HERO + "anim/vestal.sprite.dead.skel"] if NEW_MOD in mods else [])
        game.make_class("vestal", classes, [], [HERO + s + "/" for s in SKINS])
        game.make_class("flagellant", [FLAG], [], ["heroes/flagellant/flagellant_A/"])
        game.set_hero_classes(["vestal", "flagellant"])
        fake.load_hook("hero_inplace_skins.js")
        fake.scripts[-1].post({"type": "skeletons", "payload": source})
        lookups = [game.look_up(p) for p in (SKELS[0], ">" + SKELS[0])]
        game.make_hero("hero", "vestal")
        game.dress_hero("hero", classes, False)
        game.make_hero("panel", "vestal")
        game.dress_hero("panel", SKELS[:1], False)
        looks, panel = {}, {}
        for i, name in list(enumerate(SKINS)) * 2:  # twice: also when changing back
            game.set_colour("hero", i)
            looks[name] = game.look("hero", "Actor.sprite")
            game.override_textures("panel", HERO + name + "/anim/")
            panel[name] = game.look("panel", "Actor.sprite")[0]
        game.make_hero("flag", "flagellant")
        game.dress_hero("flag", [FLAG], False)
        game.set_colour("flag", 0)
        return looks, panel, lookups, game.look("flag", "Actor.sprite")


looks, panel, lookups, flag = run(ALL)
DEAD = HERO + "anim/vestal.sprite.dead.skel"
check("the game's lookup asks the mods first", lookups[0], [True, [NEW_MOD + SKELS[0]]])
check("... and only its own files after a >", lookups[1], [True, [SKELS[0]]])
check("the game's own skin gets the game's skeletons", looks["vestal_A"], own("") + [DEAD])
check("so does another mod's skin that was drawn for them", looks["vestal_F"], own("") + [DEAD])
check("the mod's own skins are left alone", [looks["vestal_E"], looks["vestal_B"]], [SKELS + [DEAD]] * 2)
check("an add-on for that mod uses its skeletons", looks["vestal_G"], SKELS + [DEAD])
check("a skin that fits nothing is left alone", looks["vestal_H"], SKELS + [DEAD])
check("the character panel shows the same", panel, {k: v[0] for k, v in looks.items()})
check("a DLC hero gets the DLC's skeleton back", flag, [">" + DLC + FLAG])

looks, panel, lookups, flag = run([DLC, OLD_MOD, NEW_MOD])
check("a folder without the file is passed over", lookups[0], [True, [DLC + SKELS[0], OLD_MOD + SKELS[0], NEW_MOD + SKELS[0]]])
check("a DLC that already comes first is left alone", flag, [FLAG])
check("a folder both mods have belongs to the first one", looks["vestal_B"][:3], own(""))
looks, panel, _, flag = run([DLC, OLD_MOD, ADDON])
check("without the mod nothing changes", [looks[k] for k in ("vestal_A", "vestal_F", "vestal_G")] + [flag], [SKELS] * 3 + [[FLAG]])
looks, panel, _, flag = run(ALL, {})
check("a skin nothing is known about is left alone", looks["vestal_F"], SKELS + [DEAD])
finish()
