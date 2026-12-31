"""Monster art files: reading them, and using each skin's own values per skill."""
import os
import tempfile

from common import FakeGame, check, finish, launcher

ROOT = "monsters/harpy/"
GAME_ART = """
commonfx: .deathfx death_medium
skill: .id "song" .anim "attack_lure" .fx "song" .area_pos_offset 0 -40
skill: .id "horror" .anim "attack_horn" .fx "horror" .targchestfx "stress_cloud" .area_pos_offset 0 -20
skill: .id "claw" .anim "attack_horn" .fx "claw" .targchestfx "blood_splatter" .area_pos_offset 0 -20
skill: .id "rest" .anim "attack_lure" .fx "song" .area_pos_offset 1 2 .target_area_pos_offset 3 4
defending_area_pos_offset: .offset 0 -40
"""
# "rest" is not listed, "song" leaves its offset out, and there is no defending line.
SKIN_A_ART = """
commonfx: .deathfx death_large_boss
// skill: .id "rest" .anim "commented_out"
skill: .id "song" .anim "attack_spores" .fx "song"
skill: .id "horror" .anim "attack_howl" .fx howl .targchestfx "stress_cloud" .area_pos_offset -150 0 .target_area_pos_offset 150.5 0
skill: .id "claw" .anim "attack_howl" .fx "howl" .targchestfx "blood_splatter"
"""
SKIN_B_ART = """
skill: .id "song" .anim "attack_horror" .fx "song" .area_pos_offset 5 6
riposte_skill: .id "riposte1" .anim "attack_horror" .targchestfx "blood_splatter"
defending_area_pos_offset: .offset 33 44
"""


def names(anim="", fx="", targchest=""):
    return [anim, fx, "", "", targchest, "", "", ""]


def skill(i, n, offsets):
    return {"id": i, "names": n, "offsets": offsets}


ORIGINAL = [skill("song", names("attack_lure", "song"), [0, -40, 0, 0]),
            skill("horror", names("attack_horn", "horror", "stress_cloud"), [0, -20, 0, 0]),
            skill("claw", names("attack_horn", "claw", "blood_splatter"), [0, -20, 0, 0]),
            skill("rest", names("attack_lure", "song"), [1, 2, 3, 4])]
EXPECTED = {
    "A": [skill("song", names("attack_spores", "song"), [0, 0, 0, 0]),
          skill("horror", names("attack_howl", "howl", "stress_cloud"), [-150, 0, 150.5, 0]),
          skill("claw", names("attack_howl", "howl", "blood_splatter"), [0, 0, 0, 0]),
          ORIGINAL[3]],
    "B": [skill("song", names("attack_horror", "song"), [5, 6, 0, 0])] + ORIGINAL[1:],
    "C": ORIGINAL,  # no art file
}
BASE = {"anim": ["attack_horn", "attack_lure", "combat", "defend"], "fx": ["claw", "horror", "song"]}
OWN = {"A": {"anim": ["attack_howl", "attack_spores", "combat", "defend"], "fx": ["howl", "song"]},
       "B": {"anim": ["attack_horror", "attack_lure", "combat"], "fx": []},
       "C": {"anim": ["combat"], "fx": ["claw"]}}


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def sprite_files(root, own):
    for sub, stems in own.items():
        for stem in stems:
            for ext in ("skel", "atlas", "png"):
                write(f"{root}/{sub}/harpy.sprite.{stem}.{ext}")


def base_paths(sub):
    return [f"{ROOT}{sub}/harpy.sprite.{stem}.skel" for stem in BASE[sub]]


with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    mod = game_dir + "/mods/Test"
    write(f"{game_dir}/{ROOT}harpy_A/harpy_A.art.darkest", GAME_ART)
    for k in OWN:
        sprite_files(f"{mod}/{ROOT}{k}", OWN[k])
    write(f"{mod}/{ROOT}A/harpy.art.darkest", SKIN_A_ART)
    write(f"{mod}/{ROOT}B/harpy.art.darkest", SKIN_B_ART)
    write(f"{mod}/{ROOT}A/anim/harpy.sprite.no_atlas.skel")  # cannot be loaded, so not offered
    # The game's own variants are not skins.
    for k, file in (("harpy_A", "harpy_A.art.darkest"), ("harpy_B", "harpy_B.info.darkest")):
        sprite_files(f"{mod}/{ROOT}{k}", {"anim": ["combat"]})
        write(f"{mod}/{ROOT}{k}/{file}")
    skins = launcher.discover_monster_skins(game_dir)["harpy"]
    original = launcher.read_skin_art(f"{game_dir}/{ROOT}harpy_A", "harpy_A.art.darkest")
    disk = [os.path.relpath(os.path.join(d, f), mod) for d, _, fs in os.walk(mod) for f in fs]

# ---- reading
art = {s[0].split("/")[2]: s[2] for s in skins}
check("only skins are found, not the game's own variants", sorted(art), ["A", "B", "C"])
check("a skin without an art file has none", art["C"], None)
as_list = lambda a: [skill(i, s["names"], s["offsets"]) for i, s in a["skills"].items()]
check("the original art is read right", [as_list(original), original["defend"]], [ORIGINAL, [0, -40]])
check("skin A's art is read right", [as_list(art["A"]), art["A"]["defend"]], [EXPECTED["A"][:3], None])
check("skin B's art is read right", [as_list(art["B"])[:1], art["B"]["defend"]], [EXPECTED["B"][:1], [33, 44]])
check("only skeletons with an atlas are offered", art["A"]["anim"], [f"harpy.sprite.{s}.skel" for s in OWN["A"]["anim"]])

# ---- in the game
with FakeGame() as fake:
    game = fake.game
    game.make_class("harpy", base_paths("anim"), base_paths("fx"), [])
    game.set_defend_offset("harpy", 0, -40)
    game.make_skills(ORIGINAL)
    game.enable_mods(["mods/Test/"])
    game.add_files(["mods/Test/" + f for f in disk] + [f"fx/{n}/{n}.sprite.skel" for n in ("stress_cloud", "blood_splatter")])
    fake.load_hook("monster_multiskin.js")
    fake.post_monster_skins({"harpy": skins})
    game.load_raid("harpy")

    lists = {"anim": game.paths("harpy", "ActorClass.skeletons"), "fx": game.paths("harpy", "ActorClass.fx")}
    stem = lambda path: path.split(".sprite.")[1][:-5]
    check("the original lists stay in front",
          [lists[s][:len(BASE[s])] for s in BASE], [base_paths("anim"), base_paths("fx")])
    check("new animations join once each",
          sorted(stem(p) for p in lists["anim"][len(BASE["anim"]):]), ["attack_horror", "attack_howl", "attack_spores"])
    check("new effects join once each", [stem(p) for p in lists["fx"][len(BASE["fx"]):]], ["howl"])

    mobs = {}
    for i in range(200):
        mobs.setdefault(game.spawn_monster(f"harpy {i}", "harpy")["root"].split("/")[2], f"harpy {i}")
        if len(mobs) == 3:
            break
    check("all three skins spawn", sorted(mobs), ["A", "B", "C"])
    for k, name in sorted(mobs.items()):
        for sub, which in (("anim", "Actor.sprite"), ("fx", "Actor.spriteFx")):
            want = [f"{ROOT}{k}/{sub}/harpy.sprite.{stem(p)}.skel" if stem(p) in OWN[k][sub] else p for p in lists[sub]]
            check(f"skin {k} {sub}: own files where it has them", game.look(name, which), want)

    def act(k):
        used = [game.use_skill(mobs[k], i, []) for i in range(len(ORIGINAL))]
        assert all(u["after"] == 7.5 for u in used), "the hook wrote past the offsets"
        return [skill(u["id"], u["names"], u["offsets"]) for u in used]

    for turn in ("A", "B", "A", "C", "B", "A"):
        check(f"skin {turn} uses its own skills on its turn", act(turn), EXPECTED[turn])
    check("someone the hook never saw can use a skill", game.use_skill(None, 3, [])["id"], "rest")

    reloaded = skill("rest", names("attack_new", "new"), [9, 9, 9, 9])
    game.write_skill(3, reloaded)
    check("reloaded definitions become the new original", act("B")[3], reloaded)

    check("defend offset: the target's own", game.use_skill(None, 0, [mobs["B"]])["defend"], [[33, 44]])
    check("defend offset: original when not listed", game.use_skill(None, 0, [mobs["A"]])["defend"], [[0, -40]])
    check("defend offset: restored after the skill", game.get_defend_offset("harpy"), [0, -40])
    check("shared effects are loaded once", sorted(game.common_fx()), ["blood_splatter", "stress_cloud"])
    game.reload_raid("harpy")
    game.add_common_fx("harpy", "stress_cloud")  # by the game, from the class's own skills
    game.spawn_monster("harpy again", "harpy")
    check("shared effects are loaded again after the game dropped them",
          sorted(set(game.common_fx())), ["blood_splatter", "stress_cloud"])

    game.make_riposte("harpy", skill("riposte1", names("attack_lure", "song"), [0, 0, 0, 0]))
    want = {k: ["attack_lure", names("attack_lure", "song")] for k in "AC"}
    want["B"] = ["attack_horror", names("attack_horror", "", "blood_splatter")]
    check("ripostes use the skin's own values",
          [[game.riposte_stance(mobs[k], "harpy"), game.riposte_hit(mobs[k], "harpy")] for k in "ABCBA"], [want[k] for k in "ABCBA"])
    game.load_raid("harpy")
    check("the next raid adds the same files, no duplicates",
          [game.paths("harpy", "ActorClass.skeletons"), game.paths("harpy", "ActorClass.fx")], [lists["anim"], lists["fx"]])
    fake.check_texture_loading()

# ---- two mods have a skin folder of the same name: the art of the one the game takes counts
with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for name, text in (("First", SKIN_A_ART), ("Second", SKIN_B_ART)):
        sprite_files(f"{game_dir}/mods/{name}/{ROOT}same", {"anim": ["combat"]})
        write(f"{game_dir}/mods/{name}/{ROOT}same/harpy.art.darkest", text)
    same = launcher.discover_monster_skins(game_dir)["harpy"]
check("both mods' art is known", [s[3] for s in same], ["First", "Second"])
for order in (["First", "Second"], ["Second", "First"], ["Second"]):
    with FakeGame() as fake:
        game = fake.game
        game.make_class("harpy", base_paths("anim"), base_paths("fx"), [])
        game.make_skills(ORIGINAL)
        game.enable_mods([f"mods/{m}/" for m in order])
        game.add_files([f"mods/{m}/{s[1]}" for m in order for s in same[:1]])
        fake.load_hook("monster_multiskin.js")
        fake.post_monster_skins({"harpy": same})
        game.load_raid("harpy")
        game.spawn_monster("mob", "harpy")
        want = dict(zip(("First", "Second"), same))[order[0]][2]["skills"]
        used = [game.use_skill("mob", i, []) for i in range(len(ORIGINAL))]
        check(f"enabled {order}: the art of {order[0]}, and one skin",
              [[u["names"] for u in used if u["id"] in want], len(game.paths("harpy", "ActorClass.skins"))],
              [[want[u["id"]]["names"] for u in used if u["id"] in want], 1])
finish()
