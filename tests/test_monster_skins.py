"""Monsters: every spawn gets a random skin, with its own skeletons and effects."""
from common import FakeGame, check, finish

MONSTER = "monsters/brute/"
BASE = [MONSTER + f"anim/brute.sprite.{a}.skel" for a in ("idle", "walk")]
SMITE, PLAIN_FX = "mods/Other/" + MONSTER + "fx/brute.sprite.smite.skel", MONSTER + "fx/brute.sprite.other.skel"
SPAWNS = 80


def own_smite(root):
    has_one = root in (MONSTER + "mod_D/", MONSTER + "mod_E/")
    return root + "fx/brute.sprite.smite.skel" if has_one else SMITE


with FakeGame() as fake:
    game = fake.game
    # Two skins the class already has, six from mods, one from a disabled mod (its
    # files cannot be found) and a duplicate.
    game.make_class("brute", BASE, [SMITE, PLAIN_FX], [MONSTER + "brute_A//", MONSTER + "brute_B//"])
    mods = [MONSTER + f"mod_{k}/" for k in "DEFGHI"]
    found = [[root, root + "anim/t.png", None, mod] for root, mod in
             [(m, "Test") for m in mods] + [(MONSTER + "disabled/", "Off"), (MONSTER + "brute_A/", "Test"), (mods[0], "Off")]]
    game.enable_mods(["mods/Test/"])
    game.add_files(["mods/Test/" + s[1] for s in found if s[3] == "Test"] + [
        MONSTER + "mod_D/anim/brute.sprite.idle.skel", MONSTER + "mod_D/fx/brute.sprite.smite.skel",
        MONSTER + "mod_E/fx/brute.sprite.smite.skel"])
    fake.load_hook("monster_multiskin.js")
    fake.post_monster_skins({"brute": found})
    game.load_raid("brute")

    roots, wrong_skeletons, wrong_fx, bad_lists = [], [], [], 0
    for i in range(SPAWNS):
        name = f"brute {i}"
        spawned = game.spawn_monster(name, "brute")
        root = spawned["root"]
        roots.append(root)
        idle = root + "anim/brute.sprite.idle.skel" if root == mods[0] else BASE[0]
        if game.look(name, "Actor.sprite") != [idle, BASE[1]]:
            wrong_skeletons.append(root)
        want = [own_smite(root), PLAIN_FX]
        if [game.look(name, "Actor.spriteFx"), game.target_fx("brute")] != [want, want]:
            wrong_fx.append(root)
        bad_lists += not spawned["listOk"]
    want = [MONSTER + "brute_A//", MONSTER + "brute_B//"] + mods
    check("mod skins are added once, without the disabled one and the duplicate",
          game.paths("brute", "ActorClass.skins"), want)
    check("the game can free the skin list", bad_lists, 0)
    check("every skin gets picked", sorted(set(roots)), sorted(want))
    check("skeletons follow the picked skin", wrong_skeletons, [])
    check("caster and target effects follow the picked skin", wrong_fx, [])
    check("monsters alive together keep their own effects",
          [r for i, r in enumerate(roots) if game.look(f"brute {i}", "Actor.spriteFx")[0] != own_smite(r)], [])
    check("the class's effect paths are never rewritten", game.paths("brute", "ActorClass.fx"), [SMITE, PLAIN_FX])

    # ---- a class effect that is still loading, and one whose entry a save built anew
    IMP, GROWL = "monsters/imp/", "monsters/imp/fx/imp.sprite.growl.skel"
    game.make_class("imp", [IMP + "anim/imp.sprite.idle.skel"], [GROWL], [IMP + "imp_A/", IMP + "imp_B/"])
    own = IMP + "imp_B/fx/imp.sprite.growl.skel"
    game.add_files([own])
    game.load_raid("imp")

    def spawn(root):
        """The class's effect after a monster with this skin appeared."""
        while game.spawn_monster("imp", "imp")["root"] != IMP + root:
            pass
        return game.current(GROWL)

    game.set_loading(GROWL, True)
    check("a class effect that is still loading is left alone", spawn("imp_B/"), None)
    game.set_loading(GROWL, False)
    check("... swapped once it is there, and restored", [spawn("imp_B/"), spawn("imp_A/")], [own, GROWL])
    game.rebuild_resource(GROWL)
    check("after loading a save the new entry's own effect is restored", [spawn("imp_B/"), spawn("imp_A/")], [own, GROWL])
    fake.check_texture_loading()
finish()
