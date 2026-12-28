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
    variants = launcher.discover_variants(game_dir, "same_for_all")
    per_stack = launcher.discover_variants(game_dir, "per_stack")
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

# ---- item_icon_mode: per_stack
ALL = set(variants["images"][ICON])
with FakeGame() as fake:
    game = fake.game
    game.add_files([ICON] + FILES["One"] + FILES["Two"])
    fake.load_hook("random_variants.js")
    fake.post_variants(per_stack)
    game.load_items(ICON)
    draw = lambda name: game.draw_item(name)[0]

    names = [f"stack {i}" for i in range(60)]
    for name in names:
        game.make_item(name, 3)
    looks = {name: draw(name) for name in names}
    check("stacks of one item have different looks", set(looks.values()), ALL)
    check("a stack keeps its look", [draw(n) for n in names * 3], list(looks.values()) * 3)
    check("the game still gets the handle it has to release", all(game.draw_item(n)[1] for n in names))

    check("a stack keeps its look while it is dragged", [game.drag_item(n) for n in names], [[looks[n], True] for n in names])

    one, two = names[0], next(n for n in names if looks[n] != looks[names[0]])
    game.copy_item(one, "moved")
    check("a stack that is copied to another place keeps its look", draw("moved"), looks[one])
    game.assign_item(two, one)
    check("a stack that is moved over another slot keeps its look", draw(one), looks[two])
    game.clone_item(two, "picked up")
    game.assign_item("picked up", one)
    check("a stack that is picked up and dropped keeps its look", [draw("picked up"), draw(one)], [looks[two]] * 2)
    for _ in range(12):
        sold = names.pop()
        game.sell_back(sold)
        assert draw("shop") == looks[sold], "sold stack changed its look"
    check("items found after a sale do not get the sold stack's look",
          len({(game.add_new_item(), draw("shop"))[1] for _ in range(40)}) > 1)
    game.make_item("new", 1)
    game.sell_back("new")
    check("a stack that is sold back keeps its look, one without a look does not get the last one's",
          len({(game.sell_back("new"), draw("shop"))[1] for _ in range(40)}) > 1)
    game.set_amount(two, 8)
    check("a stack that others are added to keeps its look", draw(two), looks[two])

    game.make_item("plain", 3)
    game.make_item("tagged", 3)
    draw("tagged")
    pointers = range(0x90, 0x98)  # each item has its own empty map
    changed = [i for i in game.changed_bytes("tagged", "plain") if i not in pointers]
    check("only the tag's 8 bytes in the item change", [len(changed) > 4, changed[0] >= 0x34, changed[-1] < 0x3c], [True] * 3)
    check("the game reads and saves the same type as before", game.item_type("tagged"), "supply")
    game.make_item("empty", 0)
    draw("empty")
    check("empty slots are left alone", [i for i in game.changed_bytes("empty", "plain") if i not in pointers], [0])

    long_type = "a_very_long_item_type_that_leaves_no_room_for_a_tag_here"
    game.make_item("long", 1, long_type)
    check("an item type that is too long for the tag is left alone", [draw("long") in ALL, game.item_type("long")], [True, long_type])

    game.load_items(ICON)
    check("a stack keeps its look when the icons are loaded again", [draw(n) for n in names[2:]], [looks[n] for n in names[2:]])
    game.remove_files(FILES["One"])
    game.load_items(ICON)
    check("looks of a mod that is now disabled are not used", {draw(n) for n in names}, {ICON[:-4] + "/c.png"})
    game.remove_files(FILES["One"] + FILES["Two"])
    game.load_items(ICON)
    check("without the mod every stack is original", {draw(n) for n in names}, {ICON})
finish()
