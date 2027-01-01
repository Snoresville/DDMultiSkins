"""Town: the people in a building get one of their looks on every visit."""
import os
import tempfile
import time

from common import FakeGame, check, finish, launcher

TOWN = "campaign/town/"
PLACES = [f"place_{i}" for i in range(30)]  # each is visited once: visits right after each other count as one
FOLDERS = ["red", "blue"]
AGAIN = 0.85  # seconds until the same building counts as visited again


def pictures(building, folder=""):
    place = building if building == "provision" else "buildings/" + building
    return [f"{TOWN}{place}/{folder and folder + '/'}{building}{end}" for end in (".character.png", ".dd.character.png")]


# ---- what the launcher finds
every = {p: FOLDERS for p in PLACES}
every.update({"provision": ["cook"], "inn": ["guest", "off"], "closed": ["off"]})
with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    files = {"mods/One": [f for b, looks in every.items() for look in looks if look != "off" for f in pictures(b, look)] +
                         pictures("inn", "half")[:1] + pictures("inn", "half2")[1:] +  # one picture of the pair is missing
                         pictures("inn") + ["campaign/town/buildings/inn/anim/other.dd.character.png"],
             "../../workshop/content/262060/123": pictures("inn", "off") + pictures("closed", "off") + pictures("inn", "guest")}
    for mod, paths in files.items():
        for path in paths:
            os.makedirs(os.path.dirname(f"{game_dir}/{mod}/{path}"), exist_ok=True)
            open(f"{game_dir}/{mod}/{path}", "w").close()
    variants, folders = launcher.discover_town_npc_variants(game_dir)
check("looks of every installed mod are found, once and only in pairs", {k: sorted(v) for k, v in variants.items()},
      {k: sorted(v) for k, v in every.items()})
check("the provision shop is not one of the buildings", [folders["provision"], folders["inn"]], [TOWN + "provision", TOWN + "buildings/inn"])


with FakeGame() as fake:
    game = fake.game
    game.add_files([f for b, looks in every.items() for look in [""] + looks if look != "off" for f in pictures(b, look)])
    fake.load_hook("town_npc_randomizer.js")
    fake.post_town_npcs({"variants": variants, "paths": folders, "mode": "on_building_enter"})
    now = lambda building: [game.current(p) for p in pictures(building)]

    seen = []
    for place in PLACES:
        game.visit_building(place)
        seen.append(now(place))
    check("each building gets one of its looks, the same for both pictures",
          {tuple(s) for s in seen} - {tuple(pictures(p, f)) for p in PLACES for f in FOLDERS}, set())
    check("every look is used", {s[0].split("/")[-2] for s in seen}, set(FOLDERS))
    check("other buildings are left alone", [now("inn"), now("provision")], [pictures("inn"), pictures("provision")])
    check("one visit is not counted twice", [(game.visit_building(p), now(p))[1] for p in PLACES], seen)
    game.visit_provision()
    check("the provisions shop has its own way in", now("provision"), pictures("provision", "cook"))
    game.visit_building("nowhere")
    game.visit_building("closed")
    check("looks of a disabled mod are not used", now("closed"), pictures("closed"))

    late = PLACES[0]
    for p in pictures(late):
        game.set_loading(p, True)
    game.visit_building("inn")
    first = now("inn")
    time.sleep(AGAIN)
    for p in pictures("inn", "guest"):
        game.set_loading(p, True)
    game.visit_building("inn")
    game.visit_building(late)
    check("an original that is still loading is left alone", now(late), [None, None])
    check("a look that is still loading leaves the original", [first, now("inn")], [pictures("inn", "guest"), pictures("inn")])
    for p in pictures("inn"):  # loading a save builds the entry anew
        game.rebuild_resource(p)
    time.sleep(AGAIN)
    game.visit_building("inn")
    check("... the one of this save", now("inn"), pictures("inn"))

# ---- once_per_visit: a look stays until the party has been in a dungeon
with FakeGame() as fake:
    game = fake.game
    many = {"inn": [f"look_{i}" for i in range(8)], "provision": [f"cook_{i}" for i in range(8)]}
    game.add_files([f for b, looks in many.items() for look in ["", *looks] for f in pictures(b, look)])
    fake.load_hook("town_npc_randomizer.js")
    fake.post_town_npcs({"variants": many, "paths": folders, "mode": "once_per_visit"})

    def visit():
        time.sleep(AGAIN)
        game.visit_building("inn")
        game.visit_provision()
        return [game.current(pictures(b)[0]) for b in many]

    visits = []
    for _ in range(6):
        visits.append([visit(), visit()])
        game.enter_area("corridor", [])
    for p in pictures("inn"):
        game.rebuild_resource(p)
    after = visit()
    for p in pictures("inn"):  # loading a save in the same visit
        game.rebuild_resource(p)
    check("once_per_visit: the same look all visit long", [a == b for a, b in visits], [True] * 6)
    check("... and new ones after an expedition", [len({v[0][i] for v in visits}) > 1 for i in (0, 1)], [True, True])
    check("... also after loading the save", visit(), after)
    over = [m["payload"]["forgets"] for m in fake.messages if isinstance(m.get("payload"), dict) and m["payload"].get("m") == "visitOver"]
    check("the log says when a visit ends", over, [["inn", "provision"]] * 6)

# ---- two people in one building
WAGON = TOWN + "buildings/nomad_wagon/"
LADY = ["nomad_wagon.character.png", "nomad_wagon.dd.character.png", "comet_trinket_supply_switch.png"]
COMET = ["comet_trinket_supply_character.png", "trinket_supply_switch.png"]
looks = {"both": LADY + COMET, "other": LADY + COMET, "lady": LADY[:2], "half": LADY[:1]}  # "lady" has no button
with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for look, names in looks.items():
        os.makedirs(f"{game_dir}/mods/One/{WAGON}{look}")
        for name in names:
            open(f"{game_dir}/mods/One/{WAGON}{look}/{name}", "w").close()
    variants, folders = launcher.discover_town_npc_variants(game_dir)
check("people who share a building are found by their file names", variants,
      {"nomad_wagon": ["both", "lady", "other"], "comet_trinket_supply": ["both", "other"]})


def wagon(originals):
    with FakeGame() as fake:
        game, seen = fake.game, set()
        game.add_files([WAGON + n for n in originals] + [f"{WAGON}{look}/{n}" for look, names in looks.items() for n in names])
        fake.load_hook("town_npc_randomizer.js")
        fake.post_town_npcs({"variants": variants, "paths": folders, "people": launcher.TOWN_PEOPLE, "mode": "on_building_enter"})
        for _ in range(12):
            game.visit_building("nomad_wagon")
            seen.add(tuple(game.current(WAGON + n)[len(WAGON):].rpartition("/")[0] for n in originals))
            time.sleep(AGAIN)
        return seen


PAGE = TOWN + "activity_log/activitylog_bg.png"
PAGES = {n: PAGE.replace("/activitylog", f"/{n}/activitylog") for n in ("fox", "owl", "cat")}


def switching(first, mode="on_person_switch"):
    """Who has which look after each switch, as (usual person, their button, second person, their button)."""
    with FakeGame() as fake:
        game, seen = fake.game, []
        three = {k: LADY + COMET for k in ("one", "two", "three")}
        game.add_files([WAGON + n for n in LADY + COMET] + [f"{WAGON}{look}/{n}" for look in three for n in LADY + COMET] + [PAGE, *PAGES.values()])
        fake.load_hook("town_npc_randomizer.js")
        fake.post_town_npcs({"variants": {"nomad_wagon": list(three), "comet_trinket_supply": list(three), "activity_log": list(PAGES)},
                             "paths": {**folders, "activity_log": TOWN + "activity_log"}, "people": launcher.TOWN_PEOPLE, "mode": mode})
        game.visit_building("nomad_wagon")
        game.open_two_people(first)
        look = lambda: [game.current(WAGON + n)[len(WAGON):].split("/")[0] for n in (LADY[0], LADY[2], COMET[0], COMET[1])]
        seen.append(look())
        for _ in range(20):
            game.switch_person()
            seen.append(look())
        return seen, [game.open_activity_log(PAGE) for _ in range(30)]


for first in ("usual", "second"):
    seen, pages = switching(first)
    turns = list(zip(seen, seen[1:]))
    usual_leaves = [(a, b) for i, (a, b) in enumerate(turns) if (i % 2 == 0) == (first == "usual")]
    second_leaves = [t for t in turns if t not in usual_leaves]
    check(f"{first} first: the one you see keeps their look",
          [all(a[2:] == b[2:] for a, b in usual_leaves), all(a[:2] == b[:2] for a, b in second_leaves)], [True, True])
    check("... and who leaves is picked again", [any(a[0] != b[0] for a, b in usual_leaves), any(a[2] != b[2] for a, b in second_leaves)], [True, True])
    check("... and the buttons follow", all(s[0] == s[1] and s[2] == s[3] for s in seen))
    check("the activity log's page is picked every time it opens", set(pages), set(PAGES.values()))
seen, pages = switching("usual", "on_building_enter")
check("by default nobody changes until the building is entered again", len({tuple(s) for s in seen}), 1)
check("... but the activity log does", len(set(pages)), 3)

from concurrent.futures import ThreadPoolExecutor  # noqa: E402
with ThreadPoolExecutor() as pool:  # visits need time in between
    both, no_dlc = pool.map(wagon, (LADY + COMET, LADY[:2]))
check("a button always shows the person it leads to", {(s[0], s[1], s[2]) for s in both} - {("both",) * 3, ("other",) * 3, ("lady", "lady", "")}, set())
check("... also the other way", {s[3:] for s in both} - {("both",) * 2, ("other",) * 2}, set())
check("the two are picked separately", len({(s[0], s[3]) for s in both}) > 2)
check("it works without the DLC", {s[0] == s[1] and s[0] != "" for s in no_dlc}, {True})
finish()
