"""Mods that replace a class's skeletons: every skin keeps the one it was drawn for."""
import os
import tempfile
import time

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

# Files of the class that skins share: two effects and an icon.
FX = [HERO + f"fx/vestal.sprite.{n}.skel" for n in ("smite", "heal")]
ICON, HEADER = HERO + "icons_equip/eqp_weapon_0.png", HERO + "vestal_guild_header.png"
FX_ONLY = "mods/Pure/"  # an effect and an icon for everyone, without skins
for root in ("", NEW_MOD):
    files.update({f[:-4] + end: VANILLA for f in FX for end in ("skel", "atlas", "png")} if not root else
                 {root + f[:-4] + end: NEW for f in FX for end in ("skel", "atlas", "png")})
    files.update({root + ICON: VANILLA, root + HEADER: VANILLA})
files[OLD_MOD + FX[0][:-4] + "png"] = VANILLA  # only the picture: drawn for the game's skeleton
files[OLD_MOD + ICON] = files[FX_ONLY + HEADER] = VANILLA
files.update({FX_ONLY + FX[1][:-4] + end: VANILLA for end in ("skel", "atlas", "png")})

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
    found = launcher.discover_class_files(game_dir)
sources = found["sources"]
check("picture sizes tell whose skeletons a skin needs",
      {k: v for k, v in sources["vestal"].items() if k.split("/")[0] != "New"},
      {"Old/vestal_B": "", "Old/vestal_F": "", "123/vestal_G": "New", "Broken/vestal_H": None})
check("mods with only effects or icons are for everyone", sorted(found["owners"]["vestal"]), ["123", "Broken", "New", "Old"])

ALL = [NEW_MOD, OLD_MOD, ADDON, BROKEN, DLC]
SKINS = ["vestal_" + c for c in "ABEFGH"]
own = lambda root, skels=SKELS: [">" + root + s for s in skels]


def run(mods, source=found):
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
        fake.scripts[-1].post({"type": "class_files", "payload": source})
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
looks, panel, _, flag = run(ALL, {"sources": {}, "owners": {}})
check("a skin nothing is known about is left alone", looks["vestal_F"], SKELS + [DEAD])

# ---- effects, icons and the guild header
def shared(mods, name, other="vestal_E"):
    """What the class's files are lent to, and what the hero's own effects are, for one skin."""
    with FakeGame() as fake:
        game = fake.game
        game.add_files(list(files))
        game.enable_mods(mods)
        game.make_class("vestal", SKELS, FX, [HERO + s + "/" for s in SKINS])
        game.set_hero_classes(["vestal"])
        fake.load_hook("hero_inplace_skins.js")
        fake.scripts[-1].post({"type": "class_files", "payload": found})
        for path in FX + [ICON, HEADER]:
            game.load_resource(path)
        game.load_raid("vestal")
        game.make_hero("hero", "vestal")
        seen = []
        for skin_name in (name, other, name):  # the second one uses other files
            game.set_colour("hero", SKINS.index(skin_name))
            game.build_fx_sprite("hero", "vestal")
            game.play_animation("hero", "Actor.spriteFx", "smite")
            fx = game.look("hero", "Actor.spriteFx")
            seen.append({"icon": game.current(ICON), "header": game.current(HEADER), "fx": fx,
                         "target fx": game.target_fx("vestal"), "pictures": game.pictures(fx)})
        check(f"{name} looks the same after {other}", seen[2], seen[0])
        lent = [v for v in (seen[0]["icon"], seen[0]["header"]) if v[0] == ">"]
        game.set_colour("hero", SKINS.index(other))
        check(f"files of one mod are not lent to {other}", [game.current(p) for p in lent], lent)
        return seen[0]


png = lambda path: path[:-4] + "png"
MODS = [NEW_MOD, OLD_MOD, ADDON, BROKEN, FX_ONLY]
got = shared(MODS, "vestal_E")
check("the first mod's own skin keeps its files", got,
      {"icon": ICON, "header": HEADER, "fx": FX, "target fx": FX, "pictures": [png(f) for f in FX]})
got = shared(MODS, "vestal_G")
check("so does an add-on for that mod", [got["fx"], got["icon"]], [FX, ICON])
got = shared(MODS, "vestal_F")
check("another mod's skin gets that mod's icon", got["icon"], ">" + OLD_MOD + ICON)
check("... a header that a mod without skins made for everyone", got["header"], ">" + FX_ONLY + HEADER)
check("... and its effect: the mod's picture on the game's skeleton", [got["fx"][0].replace("./", ""), got["pictures"][0]],
      [">" + FX[0], ">" + OLD_MOD + png(FX[0])])
check("... the other effect is the one for everyone", [got["fx"][1], got["pictures"][1]],
      [">" + FX_ONLY + FX[1], ">" + FX_ONLY + png(FX[1])])
check("effects on the target are the same", got["target fx"], got["fx"])
got = shared([NEW_MOD, OLD_MOD], "vestal_A")
check("the game's own skin gets the game's files", got,
      {"icon": ">" + ICON, "header": ">" + HEADER, "fx": [">" + f for f in FX], "target fx": [">" + f for f in FX],
       "pictures": [">" + png(f) for f in FX]})
got = shared(MODS, "vestal_A", "vestal_F")
check("two skins on the same skeleton file keep their own pictures", [got["fx"][0], got["pictures"][0]], [">" + FX[0], ">" + png(FX[0])])
shared(MODS, "vestal_F", "vestal_A")
got = shared([NEW_MOD, OLD_MOD], "vestal_B")
check("a skin folder both mods have gets the files of the first mod", [got["fx"], got["icon"]], [FX, ICON])
got = shared([OLD_MOD, NEW_MOD], "vestal_B")
check("... also in the other order", [got["icon"], got["pictures"][0]], [ICON, ">" + OLD_MOD + png(FX[0])])
got = shared(MODS, "vestal_H")
check("a skin that fits nothing is left alone", [got["fx"], got["icon"]], [FX, ICON])
got = shared([OLD_MOD, FX_ONLY], "vestal_F")
check("without a conflict nothing changes", got, {"icon": ICON, "header": HEADER, "fx": FX, "target fx": FX, "pictures": [png(f) for f in FX]})

with FakeGame() as fake:  # a skin with its own icon, after one that was lent another mod's
    game = fake.game
    own_icon = HERO + "vestal_E/icons_equip/eqp_weapon_0.png"
    game.add_files(list(files) + [own_icon])
    game.enable_mods(MODS)
    game.make_class("vestal", SKELS, FX, [HERO + s + "/" for s in SKINS])
    game.set_hero_classes(["vestal"])
    fake.load_hook("hero_inplace_skins.js")
    fake.scripts[-1].post({"type": "class_files", "payload": found})
    game.load_resource(ICON)
    game.make_hero("hero", "vestal")
    icons = [(game.set_colour("hero", SKINS.index(s)), game.current(ICON))[1] for s in ("vestal_F", "vestal_E", "vestal_F")]
    check("a mod's icon is not replaced by the next skin's", icons, [">" + OLD_MOD + ICON, own_icon, ">" + OLD_MOD + ICON])

# ---- a skin's effects that are only a picture
SMALL = (80, 60)
lone_files = dict(files)
def effect(skin_root, size, name="smite"):
    lone_files[f"{skin_root}/fx/vestal.sprite.{name}.png"] = size
F_SKIN, G_SKIN, H_SKIN = OLD_MOD + HERO + "vestal_F", ADDON + HERO + "vestal_G", BROKEN + HERO + "vestal_H"
effect(F_SKIN, VANILLA)
effect(G_SKIN, NEW)     # drawn for the new mod's effect
effect(H_SKIN, VANILLA) # the same skeleton as F's
effect(H_SKIN, SMALL, "heal")
with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for path, size in lone_files.items():
        real = f"{game_dir}/{path}"
        os.makedirs(os.path.dirname(real), exist_ok=True)
        with open(real, "wb") as f:
            if path.endswith(".png"):
                f.write(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + size[0].to_bytes(4, "big") + size[1].to_bytes(4, "big"))
            elif path.endswith(".atlas"):
                f.write(f"\nx.png\nsize: {size[0]},{size[1]}\n".encode())
    lone_found = launcher.discover_class_files(game_dir)
SMITE = "vestal.sprite.smite"
check("the launcher finds whose skeleton each picture fits, or leaves it out", lone_found["lone"],
      {"vestal": {"Old/vestal_F": {SMITE: ""}, "123/vestal_G": {SMITE: "New"}, "Broken/vestal_H": {SMITE: ""}}})


def lone(mods, names, payload=lone_found):
    """(skeleton, picture) of both effects, as the class's and as the hero's, per skin."""
    with FakeGame() as fake:
        game = fake.game
        game.add_files(list(lone_files))
        game.enable_mods(mods)
        game.make_class("vestal", SKELS, FX, [HERO + s + "/" for s in SKINS])
        game.set_hero_classes(["vestal"])
        fake.load_hook("hero_inplace_skins.js")
        fake.scripts[-1].post({"type": "class_files", "payload": payload})
        for path in FX:
            game.load_resource(path)
        game.load_raid("vestal")
        game.make_hero("hero", "vestal")
        seen = []
        for name in names:
            game.set_colour("hero", SKINS.index(name))
            game.build_fx_sprite("hero", "vestal")
            game.play_animation("hero", "Actor.spriteFx", "smite")
            fx = game.look("hero", "Actor.spriteFx")
            check(f"{name}: the target's effects are the same", game.target_fx("vestal"), fx)
            seen.append([(f.replace("./", ""), p) for f, p in zip(fx, game.pictures(fx))])
        return seen


order = ["vestal_F", "vestal_H", "vestal_G", "vestal_A", "vestal_F", "vestal_H"]
seen = lone(MODS, order)
at = dict(zip(order[:4], seen))
mine = lambda root: ">" + root + "/fx/vestal.sprite.smite.png"
check("a picture alone is drawn with the game's skeleton", at["vestal_F"][0], (">" + FX[0], mine(F_SKIN)))
check("... or with that of the mod it was drawn for", at["vestal_G"][0], (">" + NEW_MOD + FX[0], mine(G_SKIN)))
check("two skins on one skeleton keep their own pictures", at["vestal_H"][0], (">" + FX[0], mine(H_SKIN)))
check("a picture that fits nothing is not used", at["vestal_H"][1], (FX[1], png(FX[1])))
check("a skin without effects does not get them", mine(F_SKIN) in str(at["vestal_A"]), False)
check("they look the same after other skins", seen[4:], seen[:2])
check("it also works without another mod", lone([OLD_MOD], ["vestal_F"])[0][0], (">" + FX[0], mine(F_SKIN)))
check("a mod that is off lends no skeleton", lone([ADDON], ["vestal_G"])[0][0], (FX[0], png(FX[0])))

# ---- the log
with FakeGame() as fake:  # 300 skin changes in town once left no room for the raid
    game = fake.game
    game.add_files(list(files))
    game.enable_mods(MODS)
    game.make_class("vestal", SKELS, FX, [HERO + s + "/" for s in SKINS])
    game.set_hero_classes(["vestal"])
    fake.load_hook("hero_inplace_skins.js")
    fake.scripts[-1].post({"type": "class_files", "payload": found})
    for path in FX + [ICON, HEADER]:
        game.load_resource(path)
    game.load_raid("vestal")
    game.make_hero("hero", "vestal")
    for i in range(350):
        game.set_colour("hero", i % 2)
    game.set_colour("hero", SKINS.index("vestal_F"))
    game.build_fx_sprite("hero", "vestal")
    game.play_animation("hero", "Actor.spriteFx", "smite")
    time.sleep(0.5)
    logged = [m["payload"] for m in fake.messages if isinstance(m.get("payload"), dict)]
    fx = [m for m in logged if m.get("m") == "heroFx"]
    check("effects are still logged after many skin changes", len(fx), 1)
    check("... with the files they came from", sorted(f.replace("./", "") for f in fx[0]["files"].values()) if fx else None,
          sorted([">" + FX[0], ">" + FX_ONLY + FX[1]]))
    check("repeated messages are limited", max(sum(m.get("m") == k for m in logged) for k in ("swapRes", "skillIcons")), 300)
finish()
