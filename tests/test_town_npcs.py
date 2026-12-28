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
finish()
