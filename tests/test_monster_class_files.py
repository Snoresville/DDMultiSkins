"""Mods that replace a monster's look: skins of other mods keep the files they were drawn for."""
import os
import tempfile

from common import FakeGame, check, finish, launcher

ROOT = "monsters/shambler/"
POSES, EFFECTS = ["combat", "defend"], ["howl", "spores"]
SKELS = [ROOT + f"anim/shambler.sprite.{p}.skel" for p in POSES]
FX = [ROOT + f"fx/shambler.sprite.{e}.skel" for e in EFFECTS]
VANILLA, NEW, THIRD = (200, 100), (150, 400), (64, 64)
NEW_MOD, OLD_MOD, ADDON, BROKEN = "mods/New/", "mods/Old/", "../../workshop/content/262060/123/", "mods/Broken/"
MODS = [NEW_MOD, OLD_MOD, ADDON, BROKEN]
files, texts = {}, {}  # path from the game's folder -> picture size, or text


def sprites(folder, stems, size, ends=("skel", "atlas", "png")):
    for stem in stems:
        for end in ends:
            files[f"{folder}/shambler.sprite.{stem}.{end}"] = size


def art(root, variant, anim, offset):
    texts[f"{root}{ROOT}shambler_{variant}/shambler_{variant}.art.darkest"] = \
        f'skill: .id "howl" .anim "{anim}" .fx "howl"\ndefending_area_pos_offset: .offset {offset} 0\n'


for root, size in (("", VANILLA), (NEW_MOD, NEW)):  # the whole class
    sprites(root + ROOT + "anim", POSES, size)
    sprites(root + ROOT + "fx", EFFECTS, size)
for variant, offset in (("A", 1), ("B", 2)):
    art("", variant, "attack_" + variant, offset)
    art(NEW_MOD, variant, "attack_new", 9)
sprites(NEW_MOD + ROOT + "pink/anim", POSES, NEW, ["png"])
sprites(OLD_MOD + ROOT + "plain/anim", POSES, VANILLA, ["png"])
sprites(OLD_MOD + ROOT + "plain/fx", ["howl"], VANILLA, ["png"])  # only the picture
sprites(OLD_MOD + ROOT + "royal/anim", POSES, THIRD)              # everything of its own
sprites(OLD_MOD + ROOT + "royal/fx", ["howl"], THIRD)
sprites(ADDON + ROOT + "extra/anim", POSES, NEW, ["png"])         # drawn for the new mod
sprites(BROKEN + ROOT + "odd/anim", POSES, THIRD, ["png"])        # fits nothing
sprites(BROKEN + ROOT + "odd/fx", ["howl"], THIRD, ["png"])

with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for path in {**files, **texts}:
        real = f"{game_dir}/{path}"
        os.makedirs(os.path.dirname(real), exist_ok=True)
        size = files.get(path)
        with open(real, "wb") as f:
            if path.endswith(".png"):
                f.write(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + size[0].to_bytes(4, "big") + size[1].to_bytes(4, "big"))
            elif path.endswith(".atlas"):
                f.write(f"\nx.png\nsize: {size[0]},{size[1]}\n".encode())
            elif path in texts:
                f.write(texts[path].encode())
    skins = launcher.discover_monster_skins(game_dir)
    found = launcher.discover_class_files(game_dir, "monsters")

check("picture sizes tell whose skeletons a skin needs",
      {k: v for k, v in found["sources"]["shambler"].items() if k.split("/")[0] != "New"},
      {"Old/plain": "", "123/extra": "New", "Broken/odd": None})
check("an art file is known per variant", {k: sorted(v) for k, v in found["arts"].items()},
      {"shambler_A": ["", "New"], "shambler_B": ["", "New"]})
check("a picture alone finds its skeleton, or is left out", found["lone"],
      {"shambler": {"Old/plain": {"shambler.sprite.howl": ""}}})

NAMES = ["extra", "odd", "pink", "plain", "royal"]
png = lambda path: path[:-4] + "png"
no_dots = lambda paths: [p.replace("./", "") if p[0] == ">" else p for p in paths]


def names(anim):
    return [anim, "howl"] + [""] * 6


def run(mods, variant="A", class_art=("attack_new", 9)):
    """What a monster looks like and does in each skin, and again after all the others."""
    with FakeGame() as fake:
        game = fake.game
        game.add_files(list(files) + list(texts))
        game.enable_mods(mods)
        game.make_class("shambler", SKELS, FX, [])
        game.set_variant("shambler", "shambler_" + variant)
        game.make_skills([{"id": "howl", "names": names(class_art[0]), "offsets": [0, 0, 0, 0]}])
        game.set_defend_offset("shambler", class_art[1], 0)
        fake.load_hook("monster_multiskin.js")
        fake.post_monster_skins(skins)
        fake.scripts[-1].post({"type": "monster_class_files", "payload": found})
        for path in FX:
            game.load_resource(path)
        game.load_raid("shambler")
        looks, unstable = {}, []
        for i in range(60):
            name = f"mob {i}"
            root = game.spawn_monster(name, "shambler")["root"]
            fx = game.look(name, "Actor.spriteFx")
            used = game.use_skill(name, 0, [name])
            look = {"anim": game.look(name, "Actor.sprite"), "fx": no_dots(fx), "pictures": game.pictures(fx),
                    "same on target": game.target_fx("shambler") == fx,
                    "skill": used["names"][0], "defend": used["defend"][0][0]}
            skin = root.split("/")[2]
            if looks.setdefault(skin, look) != look:
                unstable.append(skin)
        check(f"{variant} {len(mods)} mods: a skin looks the same every time", unstable, [])
        check("... and also on the target", [k for k, v in looks.items() if not v["same on target"]], [])
        return looks


looks = run(MODS)
check("every skin appears", sorted(looks), NAMES)
own = lambda paths: [">" + p for p in paths]
view = lambda name, *keys: [looks[name][k] for k in keys]
check("a skin drawn for the game's skeletons gets those", view("plain", "anim"), [own(SKELS)])
check("... and the game's skill animation and offset", view("plain", "skill", "defend"), ["attack_A", 1])
check("... the effect it has a picture for, and the game's other one", view("plain", "fx", "pictures"),
      [own(FX), [">" + OLD_MOD + ROOT + "plain/fx/shambler.sprite.howl.png", ">" + png(FX[1])]])
check("the mod's own skin keeps everything", view("pink", "anim", "fx", "pictures", "skill", "defend"),
      [SKELS, FX, [png(f) for f in FX], "attack_new", 9])
check("so does an add-on for that mod", view("extra", "anim", "fx", "skill", "defend"), [SKELS, FX, "attack_new", 9])
check("a skin with its own files uses them", view("royal", "anim", "fx"),
      [[ROOT + f"royal/anim/shambler.sprite.{p}.skel" for p in POSES],
       [ROOT + "royal/fx/shambler.sprite.howl.skel", ">" + FX[1]]])
check("a skin that fits nothing is left alone", view("odd", "anim", "fx", "skill"), [SKELS, FX, "attack_new"])
check("the other variant uses its own art file",
      [(v["skill"], v["defend"]) for k, v in sorted(run(MODS, "B").items()) if k in ("pink", "plain")],
      [("attack_new", 9), ("attack_B", 2)])
looks = run([OLD_MOD, ADDON], class_art=("attack_A", 1))
check("without the mod nothing changes", [view(k, "anim", "skill", "defend") for k in ("plain", "extra")],
      [[SKELS, "attack_A", 1]] * 2)
finish()
