"""Heroes: skeletons, panel preview, effects, icons and the guild header follow the skin."""
import os
import tempfile

from common import FakeGame, check, finish

HERO = "heroes/crusader/"
SKIN = HERO + "crusader_X/"  # has its own idle skeleton, one effect and some icons
IDLE, WALK = [HERO + f"anim/crusader.sprite.{a}.skel" for a in ("idle", "walk")]
OTHER_HERO = [f"heroes/highwayman/anim/highwayman.sprite.{a}.skel" for a in ("idle", "walk")]
SKIN_IDLE = SKIN + "anim/crusader.sprite.idle.skel"
# Files of a mod can carry its root in front.
SMITE, SKIN_SMITE = "mods/Other/" + HERO + "fx/crusader.sprite.smite.skel", SKIN + "fx/crusader.sprite.smite.skel"
PLAIN_FX = HERO + "fx/crusader.sprite.other.skel"  # the skin has no version of this one
SHARED = ["icons_equip/w.png", "crusader_guild_header.png"]
ABILITY = "crusader.ability.one.png"

with FakeGame() as fake:
    game = fake.game
    game.make_class("crusader", [IDLE, WALK], [SMITE, PLAIN_FX], [HERO + "crusader_A/", SKIN])
    game.make_class("highwayman", OTHER_HERO, ["heroes/highwayman/fx/highwayman.sprite.smite.skel"],
                    ["heroes/highwayman/highwayman_A/", "heroes/highwayman/highwayman_X/"])
    game.set_hero_classes(["crusader", "highwayman"])
    game.add_files([SKIN_IDLE, SKIN_SMITE] + [SKIN + f for f in SHARED + [ABILITY]])
    fake.load_hook("hero_inplace_skins.js")

    # ---- skeletons
    game.make_hero("hero", "crusader")
    game.dress_hero("hero", [IDLE, WALK], False)
    game.set_colour("hero", 0)
    check("the base skin leaves the skeletons alone", game.look("hero", "Actor.sprite"), [IDLE, WALK])
    game.set_colour("hero", 1)
    check("a skin gets its own skeleton, and the base one where it has none",
          game.look("hero", "Actor.sprite"), [SKIN_IDLE, WALK])
    game.set_colour("hero", 0)
    check("back to the base skeletons", game.look("hero", "Actor.sprite"), [IDLE, WALK])
    game.set_colour("hero", 1)
    game.make_hero("hero", "highwayman")
    game.dress_hero("hero", OTHER_HERO, False)
    game.set_colour("hero", 0)
    check("another hero reusing the memory keeps their own", game.look("hero", "Actor.sprite"), OTHER_HERO)
    game.make_hero("hero", "crusader")
    game.dress_hero("hero", [IDLE, WALK], True)
    game.set_colour("hero", 1)
    game.set_colour("hero", 0)
    check("a skeleton the game had not looked up yet is restored", game.look("hero", "Actor.sprite")[0], IDLE)

    # ---- character panel
    game.make_hero("panel", "crusader")
    game.dress_hero("panel", [IDLE], False)
    game.override_textures("panel", SKIN + "anim/")
    check("the panel shows the skin's skeleton", game.look("panel", "Actor.sprite"), [SKIN_IDLE])
    game.override_textures("panel", HERO + "crusader_A/anim/")
    check("the panel goes back to the base", game.look("panel", "Actor.sprite"), [IDLE])

    # ---- files shared by the class
    for path in [SMITE, PLAIN_FX, IDLE] + [HERO + f for f in SHARED + [ABILITY]]:
        game.load_resource(path)
    game.make_skill_icons("crusader", HERO + ABILITY)
    game.dress_hero("hero", [IDLE, WALK], False)
    game.set_colour("hero", 1)
    check("skill icons switch, already drawn or not", game.draw_skill_icons(), [SKIN + ABILITY] * 4)
    game.set_colour("hero", 0)
    check("skill icons switch back", game.draw_skill_icons(), [HERO + ABILITY] * 4)
    game.set_colour("hero", 1)
    check("effect, equipment icon and guild header switch",
          [game.current(p) for p in [SMITE] + [HERO + f for f in SHARED]], [SKIN_SMITE] + [SKIN + f for f in SHARED])
    check("files the skin lacks, and skeletons, are not swapped",
          [game.current(PLAIN_FX), game.current(IDLE)], [PLAIN_FX, IDLE])
    game.set_colour("hero", 0)
    check("everything is restored for the base skin",
          [game.current(p) for p in [SMITE] + [HERO + f for f in SHARED]], [SMITE] + [HERO + f for f in SHARED])
    check("the class's effect paths are never rewritten", game.paths("crusader", "ActorClass.fx"), [SMITE, PLAIN_FX])

    # ---- effects in a raid
    game.load_raid("crusader")
    game.load_raid("highwayman")

    def cast(name):
        game.play_animation(name, "Actor.spriteFx", "smite")
        return game.look(name, "Actor.spriteFx")

    dressed, plain = [SKIN_SMITE, PLAIN_FX], [SMITE, PLAIN_FX]
    for name in ("reynauld", "dismas"):
        game.make_hero(name, "crusader")
    game.set_colour("reynauld", 1)
    game.build_fx_sprite("reynauld", "crusader")
    check("caster effects use the skin", cast("reynauld"), dressed)
    check("target effects use the skin", game.target_fx("crusader"), dressed)
    game.set_colour("reynauld", 0)
    check("caster effects follow a skin change", cast("reynauld"), plain)
    check("target effects follow a skin change", game.target_fx("crusader"), plain)
    game.set_colour("reynauld", 1)
    check("caster effects follow it back", cast("reynauld"), dressed)
    game.set_colour("dismas", 0)
    game.build_fx_sprite("dismas", "crusader")
    check("two heroes of one class keep their own effects",
          [cast("reynauld"), cast("dismas"), cast("reynauld")], [dressed, plain, dressed])
    game.build_fx_sprite("reynauld", "crusader")
    check("effects are right after a save reload", cast("reynauld"), dressed)
    check("another class is not touched", game.target_fx("highwayman"), ["heroes/highwayman/fx/highwayman.sprite.smite.skel"])

    # ---- camping skill icons
    CAMP = "raid/camping/skill_icons/"
    ICONS = [CAMP + f"camp_skill_{n}.png" for n in ("stand_tall", "encourage", "zealous_vigil")]
    own = [SKIN + "camping/" + i[len(CAMP):] for i in ICONS[:2]] + ICONS[2:]  # no picture for the last one
    game.make_hero("other", "highwayman")
    game.set_colour("other", 1)
    check("camping icons before the game loaded them: nothing to do", game.show_camp("reynauld", []), [])
    game.add_files(own[:2])
    for icon in ICONS:
        game.load_resource(icon)
    check("a skin's own camping icons are shown at camp, the game's where it has none", game.show_camp("reynauld", ICONS), own)
    check("the next hero of the same class shows their own skin's", game.show_camp("dismas", ICONS), ICONS)
    check("the character panel knows the hero too", [game.show_panel(h, ICONS) for h in ("reynauld", "dismas", "reynauld")], [own, ICONS, own])
    before = game.texture_loads()
    check("two screens with different heroes keep showing the right ones",
          [game.show_camp(h, ICONS) for h in ("reynauld", "dismas") * 50], [own, ICONS] * 50)
    check("... without loading them again every time", game.texture_loads(), before)
    check("a shared skill is not changed for another class", game.show_camp("other", ICONS), ICONS)
    game.set_colour("dismas", 1)
    check("they follow a skin change", game.show_camp("dismas", ICONS), own)
    game.show_camp("reynauld", ICONS)
    for icon in ICONS:
        game.rebuild_resource(icon)
    check("after loading a save they are set up again", game.show_camp("reynauld", ICONS), own)
    game.set_colour("dismas", 0)
    check("... and restored to that save's pictures", game.show_camp("dismas", ICONS), ICONS)
    check("no hero selected: no error", game.show_camp(None, []), [])
    game.set_colour("dismas", 0)
    for icon in ICONS:  # another save, nothing is known about the skin's pictures yet
        game.rebuild_resource(icon)
    game.set_loading(own[0], True)
    first = game.show_camp("reynauld", ICONS)
    game.set_loading(own[0], False)
    check("a picture that is still loading is shown as soon as it is there", [first, game.show_camp("reynauld", ICONS)],
          [[ICONS[0], own[1], ICONS[2]], own])
    fake.check_texture_loading()

    # ---- loading another save: the game frees its classes and makes new ones
    game.set_colour("hero", 0)
    game.free_class("crusader")
    game.make_class("crusader", [IDLE, WALK], [SMITE, PLAIN_FX], [HERO + "crusader_A/", SKIN])
    game.make_skill_icons("crusader", HERO + ABILITY)
    game.set_hero_classes(["crusader", "highwayman"])
    game.make_hero("panel", "crusader")
    game.dress_hero("panel", [IDLE], False)
    game.override_textures("panel", SKIN + "anim/")
    check("the panel dresses the new class, not the freed one", game.draw_skill_icons(), [SKIN + ABILITY] * 4)
    for name in ("hero", "reynauld", "dismas"):
        game.make_hero(name, "crusader")
    game.dress_hero("hero", [IDLE, WALK], False)
    game.set_hero_classes(["highwayman"])
    game.set_colour("hero", 1)
    check("memory that no longer holds a hero class is left alone", game.look("hero", "Actor.sprite"), [IDLE, WALK])
    game.set_hero_classes(["crusader", "highwayman"])
    game.set_colour("hero", 1)
    check("... until it holds one again", game.look("hero", "Actor.sprite"), [SKIN_IDLE, WALK])

    # ---- the crash recorder, frida/research/anim_trace.js
    with tempfile.TemporaryDirectory() as logs:
        fake.load_hook(os.path.join("research", "anim_trace.js"), log_dir=logs)
        game.dress_hero("hero", [IDLE, WALK], False)
        game.play_animation("hero", "Actor.sprite", "attack_sword")
        game.break_first_slot("hero")
        game.play_animation("hero", "Actor.sprite", "idle")
        with open(os.path.join(logs, "anim_trace.log")) as f:
            lines = f.read().splitlines()
    check("the recorder logs each animation", [len(lines), "attack_sword states=2" in lines[0]], [4, True])
    check("the recorder flags only the broken slot", ["MISMATCH@0" in line for line in lines[::2]], [False, True])
finish()
