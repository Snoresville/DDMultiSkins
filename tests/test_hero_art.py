"""Hero art files: each skin's own animations, effects and offsets per skill, and ripostes."""
import os
import tempfile

from common import FakeGame, check, finish, launcher

HERO = "heroes/knight/"
SKIN_X_ART = """
// ignored for a skin: .icon and the tooltip fields
combat_skill: .id "smite" .icon "one" .anim "attack_axe" .fx "axe" .targchestfx "blood_splatter" .area_pos_offset -50 0
combat_skill: .id "heal" .icon "two" .anim "attack_axe" .fx "heal" .can_display_performer_selection_after_turn false
riposte_skill: .id "smite" .anim "attack_heal" .fx "heal" .targchestfx "riposte_blood"
"""
SKIN_Y_ART = """
combat_skill: .id "smite" .anim "attack_sword" .fx "axe" .targfx "stress_cloud"
"""


def skill(i, anim, fx, targfx="", chest="", offsets=(0, 0, 0, 0)):
    return {"id": i, "names": [anim, fx, targfx, "", chest, "", "", ""], "offsets": list(offsets)}


SMITE = skill("smite", "attack_sword", "smite", chest="old_blood", offsets=(0, -20, 0, 0))
HEAL = skill("heal", "attack_heal", "heal")
RIPOSTE = skill("smite", "attack_sword", "smite")  # the same id as the normal skill, as gameplay mods do
EXPECTED = {
    "A": [SMITE, HEAL],
    "X": [skill("smite", "attack_axe", "axe", chest="blood_splatter", offsets=(-50, 0, 0, 0)), skill("heal", "attack_axe", "heal")],
    "Y": [skill("smite", "attack_sword", "axe", targfx="stress_cloud"), HEAL],
    "Z": [SMITE, HEAL],
}
X_RIPOSTE = skill("smite", "attack_heal", "heal", chest="riposte_blood")
SKINS = ["A", "X", "Y", "Z"]
BASE = {"anim": ["idle", "attack_sword", "attack_heal"], "fx": ["smite", "heal"]}
OWN = {"X": {"anim": ["idle", "attack_axe"], "fx": ["axe", "smite"]},
       "Y": {"anim": ["idle", "attack_axe"], "fx": ["axe"]},
       "Z": {"anim": ["attack_heal"], "fx": []},  # no art file
       "Off": {"anim": ["attack_off"], "fx": ["off"]}}


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def path_of(root, sub, stem, ext="skel"):
    return f"{root}{sub}/knight.sprite.{stem}.{ext}"


def skin_root(k):
    return f"{HERO}knight_{k}/"


with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    mod = game_dir + "/mods/Test/"
    for k, own in OWN.items():
        for sub, stems in own.items():
            for stem in stems:
                for ext in ("skel", "atlas", "png"):
                    write(mod + path_of(skin_root(k), sub, stem, ext))
    write(mod + skin_root("X") + "knight.art.darkest", SKIN_X_ART)
    write(mod + skin_root("Y") + "knight.art.darkest", SKIN_Y_ART)
    write(mod + skin_root("Off") + "knight.art.darkest", SKIN_X_ART)
    write(mod + HERO + "knight.art.darkest", SKIN_X_ART)  # the class's file, which the game reads itself
    write(mod + HERO + "knight_W/knight.art.darkest", SKIN_X_ART)  # no pictures: not a skin
    skins = launcher.discover_hero_art(game_dir)
    disk = [os.path.relpath(os.path.join(d, f), mod) for d, _, fs in os.walk(mod) for f in fs]

check("only skins with an art file are found", {k: [s[0] for s in v] for k, v in skins.items()},
      {"knight": [skin_root(k) for k in ("Off", "X", "Y")]})
check("combat and riposte skills are read", [sorted(skins["knight"][1][2][k]) for k in ("skills", "ripostes")], [["heal", "smite"], ["smite"]])

with FakeGame() as fake:
    game = fake.game
    base = {sub: [path_of(HERO, sub, stem) for stem in BASE[sub]] for sub in BASE}
    game.make_class("knight", base["anim"], base["fx"], [skin_root(k) for k in SKINS])
    game.set_hero_classes(["knight"])
    game.make_skills([SMITE, HEAL])
    game.make_riposte("knight", RIPOSTE)
    game.enable_mods(["mods/Test/"])
    game.add_files(["mods/Test/" + f for f in disk if "knight_Off" not in f] +
                   [f"fx/{n}/{n}.sprite.skel" for n in ("stress_cloud", "blood_splatter", "old_blood", "riposte_blood")])
    fake.load_hook("hero_inplace_skins.js")
    fake.post_hero_art(skins)
    game.load_raid("knight")

    lists = {"anim": game.paths("knight", "ActorClass.skeletons"), "fx": game.paths("knight", "ActorClass.fx")}
    check("animations and effects only a skin has join the class, without a disabled mod's",
          lists, {"anim": base["anim"] + [path_of(skin_root("X"), "anim", "attack_axe")],
                  "fx": base["fx"] + [path_of(skin_root("X"), "fx", "axe")]})

    def dress(name, k):
        game.set_colour(name, SKINS.index(k))

    def act(name):
        used = [game.use_skill(name, i, []) for i in range(2)]
        assert all(u["after"] == 7.5 for u in used), "the hook wrote past the offsets"
        return [{f: u[f] for f in ("id", "names", "offsets")} for u in used]

    def effects(k):
        return [path_of(skin_root(k), "fx", s.split(".sprite.")[1][:-5])
                if s.split(".sprite.")[1][:-5] in OWN.get(k, {"fx": []})["fx"] else s for s in lists["fx"]]

    for name in ("one", "two"):
        game.make_hero(name, "knight")
        game.dress_hero(name, lists["anim"], False)
        game.build_fx_sprite(name, "knight")
    dress("one", "X")
    check("a skin gets a slot for its own new animation", game.look("one", "Actor.sprite"),
          [path_of(skin_root("X"), "anim", "idle")] + base["anim"][1:] + [path_of(skin_root("X"), "anim", "attack_axe")])

    # ---- skills
    dress("two", "A")
    check("heroes of one class take turns with their own skills",
          [act(n) for n in ("one", "two", "one", "two")], [EXPECTED[k] for k in "XAXA"])
    for k in ("Y", "Z", "X", "A"):
        dress("one", k)
        check(f"after changing to skin {k}: its skills", act("one"), EXPECTED[k])
        game.play_animation("one", "Actor.spriteFx", "smite")
        check(f"after changing to skin {k}: its effects", [game.look("one", "Actor.spriteFx"), game.target_fx("knight")],
              [effects(k)] * 2)

    changed = skill("smite", "attack_heal", "heal", offsets=(5, 5, 0, 0))
    dress("one", "X")
    act("one")
    game.write_skill(0, changed)  # the game read the class again, with other values
    dress("one", "A")
    check("a skill the game loaded again keeps its new values", act("one"), [changed, HEAL])
    game.write_skill(0, SMITE)
    act("one")

    # ---- ripostes, which do not go through the skill function
    dress("one", "Y")
    check("a skin with only the normal skill listed keeps the original riposte", game.riposte_hit("one", "knight"), RIPOSTE["names"])
    dress("one", "X")
    dress("two", "Z")
    order, want = ("one", "two", "one", "two"), [s["names"] for s in (X_RIPOSTE, RIPOSTE) * 2]
    check("each riposting stance uses the hero's skin", [game.riposte_stance(n, "knight") for n in order], [n[0] for n in want])
    check("each riposte lands with the hero's skin, also when both are under way",
          [game.riposte_hit(n, "knight") for n in order], want)
    check("the normal skill with the same id is not affected", act("one"), EXPECTED["X"])

    # ---- pictures
    axe = path_of(skin_root("X"), "anim", "attack_axe", "png")
    ask = [path_of(skin_root(k), "anim", s, "png") for k, s in (("Z", "attack_axe"), ("Y", "attack_axe"), ("Z", "attack_heal"), ("Z", "idle"))]
    check("a skin without the new animation borrows its picture; other requests are left alone",
          [game.load_picture(p) for p in ask], [axe] + ask[1:])

    # ---- shared effects
    check("shared effects of all skins are loaded", {"blood_splatter", "riposte_blood", "stress_cloud"} <= set(game.common_fx()))
    dress("one", "X")
    act("one")  # the skill now holds the skin's names, and the game reads those on the next raid
    game.reload_raid("knight")
    game.add_common_fx("knight", "blood_splatter")
    dress("two", "A")
    check("the next raid has them again, and the original ones too",
          sorted(set(game.common_fx())), ["blood_splatter", "old_blood", "riposte_blood", "stress_cloud"])
    fake.check_texture_loading()
finish()
