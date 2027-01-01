"""Heroes: files that load late, entries built anew by a save, and memory the game reuses."""
from common import FakeGame, check, finish

HERO = "heroes/crusader/"
IDLE, WALK = [HERO + f"anim/crusader.sprite.{a}.skel" for a in ("idle", "walk")]
PLAIN, X, Y = [HERO + f"crusader_{k}/" for k in "AXY"]
IDLE_X, IDLE_Y = [root + "anim/crusader.sprite.idle.skel" for root in (X, Y)]
ICON, SMITE = "icons_equip/w.png", "fx/crusader.sprite.smite.skel"
OTHER, OTHER_FX = "heroes/highwayman/anim/highwayman.sprite.idle.skel", [f"heroes/highwayman/fx/highwayman.sprite.{n}.skel" for n in "abc"]

with FakeGame() as fake:
    game = fake.game
    game.make_class("crusader", [IDLE, WALK], [HERO + SMITE], [PLAIN, X, Y])
    game.make_class("highwayman", [OTHER], OTHER_FX, ["heroes/highwayman/highwayman_A/"])
    game.set_hero_classes(["crusader", "highwayman"])
    game.add_files([IDLE_X, IDLE_Y, X + ICON, X + SMITE])
    fake.load_hook("hero_inplace_skins.js")

    def hero(name, paths=(IDLE, WALK), cls="crusader"):
        game.make_hero(name, cls)
        game.dress_hero(name, list(paths), False)
        game.posed(name)

    idle = lambda name: game.look(name, "Actor.sprite")[0]
    animate = lambda name: game.play_animation(name, "Actor.sprite", "walk")

    # ---- a skeleton that is still loading when the skin is chosen
    hero("late")
    game.set_loading(IDLE_X, True)
    game.set_colour("late", 1)
    before = idle("late")
    game.set_loading(IDLE_X, False)
    animate("late")
    check("a skeleton that loads late is used once it is there", [before, idle("late")], [IDLE, IDLE_X])

    hero("closed")
    game.set_loading(IDLE_X, True)
    game.set_colour("closed", 1)
    game.make_hero("closed", "highwayman")  # the memory becomes another hero's while the skin still loads
    game.dress_hero("closed", [OTHER], False)
    game.posed("closed")
    game.set_loading(IDLE_X, False)
    animate("late")
    check("a skin that comes too late is not put on whoever has the memory now", idle("closed"), OTHER)

    hero("moved")
    game.set_loading(IDLE_Y, True)
    game.set_colour("moved", 2)
    game.rebuild_resource(IDLE_Y)  # the entry that was waited for never gets its file
    for _ in range(3):
        animate("moved")
    check("... also when the game made a new entry for it", idle("moved"), IDLE_Y)

    hero("waiting")
    hero("acting")
    game.set_loading(IDLE_X, True)
    game.set_colour("waiting", 1)
    game.set_loading(IDLE_X, False)
    game.posed("waiting")
    animate("acting")
    check("a hero that stands still gets it too, and is posed again", [idle("waiting"), game.posed("waiting")], [IDLE_X, "idle"])

    for worn_before in (False, True):
        hero("undecided")
        if worn_before:
            game.set_colour("undecided", 1)
            game.set_colour("undecided", 0)
        for choice, want in ((0, IDLE), (2, IDLE_Y)):
            game.set_loading(IDLE_X, True)
            game.set_colour("undecided", 1)
            game.set_colour("undecided", choice)
            game.set_loading(IDLE_X, False)
            animate("undecided")
            check(f"a newer choice ({choice}) replaces one still loading" + ", with a skin worn before" * worn_before, idle("undecided"), want)
            game.set_colour("undecided", 0)

    # ---- files shared by the class
    game.load_resource(HERO + ICON)
    current = lambda: game.current(HERO + ICON)
    hero("shared")
    game.set_loading(HERO + ICON, True)
    game.set_colour("shared", 1)
    check("a class file that is still loading is left alone", current(), None)
    game.set_loading(HERO + ICON, False)
    game.set_colour("shared", 1)
    worn = current()
    game.set_colour("shared", 0)
    check("... swapped once it is there, and restored", [worn, current()], [X + ICON, HERO + ICON])
    game.rebuild_resource(HERO + ICON)
    game.set_colour("shared", 1)
    worn = current()
    game.set_colour("shared", 0)
    check("after loading a save the new entry's own picture is restored", [worn, current()], [X + ICON, HERO + ICON])

    # ---- effects
    game.load_raid("crusader")
    game.load_raid("highwayman")
    hero("one")
    hero("two")
    game.set_colour("two", 0)
    game.set_colour("one", 1)
    game.build_fx_sprite("two", "crusader")  # built while the class's effect is lent to the other hero's skin
    lent = game.look("two", "Actor.spriteFx")
    game.play_animation("two", "Actor.spriteFx", "smite")
    check("a hero without own effects gets the class's back", [lent, game.look("two", "Actor.spriteFx")], [[X + SMITE], [HERO + SMITE]])
    game.make_hero("one", "highwayman")  # the memory is another hero's now, whose skin was not set yet
    game.build_fx_sprite("one", "highwayman")
    game.play_animation("one", "Actor.spriteFx", "a")
    check("another hero reusing the memory keeps their own effects", game.look("one", "Actor.spriteFx"), OTHER_FX)

    # ---- sprites that are not the character panel's, whose first slot is not idle
    game.make_class("turned", [WALK, IDLE], [], [PLAIN, X])
    game.make_class("many", [WALK] * 6 + [IDLE], [], [PLAIN, X])
    game.set_hero_classes(["crusader", "highwayman", "turned", "many"])
    hero("turned", [WALK, IDLE], "turned")
    game.set_colour("turned", 1)
    check("setting a hero's skin does not treat them as the panel", game.look("turned", "Actor.sprite"), [WALK, IDLE_X])
    hero("many", [WALK] * 6 + [IDLE], "many")
    game.override_textures("many", X + "anim/")
    check("neither does giving pictures to a sprite with many animations", game.look("many", "Actor.sprite"), [WALK] * 6 + [IDLE])
finish()
