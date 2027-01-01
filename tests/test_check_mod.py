"""check_mod.py: a good mod gives no problems, and each kind of mistake is reported."""
import contextlib
import io
import os
import shutil
import sys
import tempfile

from common import REPO, check, finish, launcher

sys.path.insert(0, REPO)
import check_mod


def write(path, data=b""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())


def png(path, size=(200, 100)):
    write(path, b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + size[0].to_bytes(4, "big") + size[1].to_bytes(4, "big"))


def sprite(folder, cls, name, parts=("skel", "atlas", "png")):
    base = f"{folder}/{cls}.sprite.{name}"
    if "skel" in parts:
        write(base + ".skel", b"\x05body\x08" + name.encode())
    if "atlas" in parts:
        write(base + ".atlas", f"\n{cls}.sprite.{name}.png\nsize: 200,100\nformat: RGBA8888\nbody\n  rotate: false\n")
    if "png" in parts:
        png(base + ".png")


def skin(root, folder, cls):
    for name in ("idle", "attack"):
        png(f"{root}/{folder}/anim/{cls}.sprite.{name}.png")
    return f"{root}/{folder}"


def problems(mod):
    write(mod + "/project.xml")
    return check_mod.Checker(mod, game_dir).run().problems


def run(*args):
    out = io.StringIO()
    sys.argv = ["check_mod.py", *args]
    with contextlib.redirect_stdout(out):
        code = check_mod.main()
    return code, out.getvalue()


with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for kind, cls in (("heroes", "knight"), ("monsters", "ghoul")):
        for name in ("idle", "attack"):
            sprite(f"{game_dir}/{kind}/{cls}/anim", cls, name)
        sprite(f"{game_dir}/{kind}/{cls}/fx", cls, "smite")
    sprite(game_dir + "/fx/blood", "blood", "x")
    write(game_dir + "/fx/blood/blood.sprite.skel")
    skin(game_dir, "heroes/knight/knight_A", "knight")
    write(game_dir + "/heroes/knight/knight.info.darkest", 'combat_skill: .id "smite" .level 0\n')
    write(game_dir + "/monsters/ghoul/ghoul_A/ghoul_A.info.darkest", 'skill: .id "bite" .type "melee"\n')
    write(game_dir + "/mods/Other/heroes/knight/knight.info.darkest", 'riposte_skill: .id "smite" .level 0\n')

    launcher.load_settings = lambda: {}
    launcher.resolve_game_path = lambda settings: game_dir + "/_linux/darkest.bin.x86_64"
    write(game_dir + "/_linux/darkest.bin.x86_64")

    # ---- a good mod
    good = game_dir + "/mods/Good"
    write(good + "/project.xml")
    skin(good, "heroes/knight/knight_A", "knight")
    new = skin(good, "heroes/knight/my_knight_B", "knight")
    sprite(new + "/anim", "knight", "idle")
    sprite(new + "/anim", "knight", "attack_axe")
    sprite(new + "/fx", "knight", "axe")
    write(new + "/knight.art.darkest", 'combat_skill: .id "smite" .anim "attack_axe" .fx "axe" .targchestfx "blood"\n'
                                       'riposte_skill: .id "smite" .anim "attack" .fx "smite"\n')
    write(skin(good, "monsters/ghoul/pale", "ghoul") + "/ghoul.art.darkest", 'skill: .id "bite" .anim "attack"\n')
    write(good + "/monsters/ghoul/ghoul_D/ghoul_D.info.darkest")  # a variant with its own skills, not a skin
    result = check_mod.Checker(good, game_dir).run()
    check("a good mod has no problems", result.problems, [])
    check("skins are listed as added or replacing the game's", [(s[2], s[3]) for s in result.skins],
          [("knight_A", "replaces the game's"), ("my_knight_B", "added"), ("pale", "added")])
    check("what a skin brings is listed", result.skins[1][4], "3 pictures, 2 own skeletons, 1 effect, art file (1 skill, 1 riposte)")
    check("a riposte that comes from another mod is only a note", [n.split(": ")[1] for n in result.notes],
          ["riposte_skill smite only exists with another installed mod enabled"])
    check("short output for a good mod", run("--llm", "Good"), (0, "OK mods=1 skins=3 errors=0 warnings=0\n"))

    # ---- one mistake per skin
    K, G = "heroes/knight/", "monsters/ghoul/"
    number = iter(range(100))

    def mistake(level, path, message, make):
        bad = f"{steam}/bad{next(number)}"
        make(bad)
        check(f"{level}: {message}", problems(bad), [(level, path, message)])

    def with_skin(folder, cls, change):
        return lambda bad: change(skin(bad, folder, cls))

    def art(line):
        return with_skin(K + "knight_B", "knight", lambda s: write(s + "/knight.art.darkest", line + "\n"))

    B = K + "knight_B"
    ART = B + "/knight.art.darkest"
    mistake("ERROR", B + "/anim", ".skel without its .atlas, cannot be loaded: idle",
            with_skin(B, "knight", lambda s: sprite(s + "/anim", "knight", "idle", ("skel", "png"))))
    mistake("WARNING", B + "/anim", ".atlas without its .skel, not used: idle",
            with_skin(B, "knight", lambda s: sprite(s + "/anim", "knight", "idle", ("atlas", "png"))))
    mistake("ERROR", B + "/fx/knight.sprite.smite.atlas", "its picture is missing: knight.sprite.smite.png",
            with_skin(B, "knight", lambda s: sprite(s + "/fx", "knight", "smite", ("skel", "atlas"))))
    mistake("WARNING", B + "/fx", "not used, does not fit the class's effect: add its .skel and .atlas: smite",
            with_skin(B, "knight", lambda s: png(s + "/fx/knight.sprite.smite.png", (100, 200))))
    mistake("WARNING", G + "pale/fx", "not used, does not fit the class's effect: add its .skel and .atlas: smite",
            with_skin(G + "pale", "ghoul", lambda s: png(s + "/fx/ghoul.sprite.smite.png", (100, 200))))
    mistake("WARNING", B + "/anim", "will look stretched, needs its own .atlas and .skel: idle",
            with_skin(B, "knight", lambda s: png(s + "/anim/knight.sprite.idle.png", (100, 200))))

    def reshaped(s):
        sprite(s + "/anim", "knight", "idle")
        png(s + "/anim/knight.sprite.idle.png", (100, 200))
    mistake("WARNING", B + "/anim", "will look stretched, .png and .atlas do not match (export them together): idle",
            with_skin(B, "knight", reshaped))

    def foreign(s):
        sprite(s + "/anim", "knight", "idle")
        write(s + "/anim/knight.sprite.idle.skel", b"other")
    mistake("WARNING", B + "/anim/knight.sprite.idle.atlas", "shares no part names with its .skel, they may not belong together",
            with_skin(B, "knight", foreign))
    mistake("ERROR", B + "/anim/knight.sprite.idle.png", "not a PNG picture",
            with_skin(B, "knight", lambda s: write(s + "/anim/knight.sprite.idle.png", b"JFIF")))
    mistake("WARNING", B + "/anim", "has no picture for: idle",
            with_skin(B, "knight", lambda s: os.remove(s + "/anim/knight.sprite.idle.png")))
    mistake("WARNING", B + "/anim", "not used, the class has no such animation (a new one needs an art file): atack",
            with_skin(B, "knight", lambda s: png(s + "/anim/knight.sprite.atack.png")))
    for name in ("knight_b", "knight_BB", "fancy"):
        mistake("ERROR", K + name, "the game will not find this skin: the folder name must end with knight_ and one capital letter",
                lambda bad, name=name: skin(bad, K + name, "knight"))
    mistake("WARNING", "monsters/ghuol/pale", "no monster called ghuol in the game or an installed mod",
            lambda bad: skin(bad, "monsters/ghuol/pale", "ghuol"))
    mistake("ERROR", "dlc/1_x/monsters/ghoul/pale", "the launcher does not look for monster skins inside dlc/: move it to monsters/ in the mod",
            lambda bad: skin(bad, "dlc/1_x/monsters/ghoul/pale", "ghoul"))
    mistake("ERROR", ART, "knight has no skill called smitte", art('combat_skill: .id "smitte" .anim "attack"'))
    mistake("ERROR", ART, "knight has no riposte_skill called parry", art('riposte_skill: .id "parry" .anim "attack"'))
    mistake("ERROR", ART, "skill smite: no animation called atack", art('combat_skill: .id "smite" .anim "atack"'))
    mistake("ERROR", ART, "skill smite: no effect called smoke", art('combat_skill: .id "smite" .anim "attack" .fx "smoke"'))
    mistake("ERROR", ART, "skill smite: no effect called blod (.targchestfx)", art('combat_skill: .id "smite" .anim "attack" .targchestfx "blod"'))
    mistake("WARNING", ART, "skill smite has no .anim, so no animation will play", art('combat_skill: .id "smite" .fx "smite"'))
    mistake("WARNING", ART, "combat_skill smite is listed twice, the last line is used", art('combat_skill: .id "smite" .anim "attack"\n' * 2))
    mistake("WARNING", ART, "changes nothing: no combat_skill: or riposte_skill: lines", art("commonfx: .deathfx x"))
    mistake("WARNING", B + "/crusader.art.darkest", "ignored, it must be called knight.art.darkest",
            with_skin(B, "knight", lambda s: write(s + "/crusader.art.darkest")))
    mistake("ERROR", G + "pale", "not used, these pictures must be in an anim/ folder inside it: attack, idle",
            lambda bad: [png(f"{bad}/{G}pale/ghoul.sprite.{n}.png") for n in ("attack", "idle")])
    for name in ("ghoul_C.art.darkest", "ghoul.info.darkest"):
        mistake("ERROR", G + "pale", f"not used as a skin, these files make it a gameplay variant: {name} "
                "(a skin's art file is called ghoul.art.darkest, and it has no .info.darkest)",
                with_skin(G + "pale", "ghoul", lambda s: write(f"{s}/{name}")))
    # The game's own art file for this monster names an animation that does not exist.
    game_art = game_dir + "/monsters/ghoul/ghoul_A/ghoul_A.art.darkest"
    write(game_art, 'skill: .id "bite" .anim "attack_old"\n')
    write(skin(steam + "/copied", G + "pale", "ghoul") + "/ghoul.art.darkest", 'skill: .id "bite" .anim "attack_old"\n')
    check("a line the game has itself is no mistake", problems(steam + "/copied"), [])
    mistake("ERROR", G + "pale/ghoul.art.darkest", "skill bite: no animation called attack_new",
            with_skin(G + "pale", "ghoul", lambda s: write(s + "/ghoul.art.darkest", 'skill: .id "bite" .anim "attack_new"\n')))
    write(game_art, 'skill: .id "bite" .anim "attack"\n')
    def other_attack(s, line='skill: .id "bite" .anim "jump"\n'):
        os.remove(s + "/anim/ghoul.sprite.attack.png")
        sprite(s + "/anim", "ghoul", "jump")
        write(s + "/ghoul.art.darkest", line)
    with_skin(G + "pale", "ghoul", other_attack)(steam + "/jumps")
    check("an attack the skin replaces needs no picture", problems(steam + "/jumps"), [])
    mistake("WARNING", G + "pale/anim", "has no picture for: attack",
            with_skin(G + "pale", "ghoul", lambda s: other_attack(s, 'skill: .id "bite" .anim "attack"\n')))
    os.remove(game_art)
    mistake("WARNING", G + "anim", "not used, the file name must start with ghoul.sprite.: bat.sprite.idle.skel",
            lambda bad: sprite(bad + "/monsters/ghoul/anim", "bat", "idle"))
    mistake("ERROR", "campaign/town/provision/inn", "not used: needs both provision.character.png and provision.dd.character.png",
            lambda bad: png(bad + "/campaign/town/provision/inn/provision.character.png"))
    mistake("ERROR", B + "/anim", "not listed in modfiles.txt, so the game does not see: knight.sprite.idle.png",
            lambda bad: (skin(bad, B, "knight"), write(bad + "/modfiles.txt", B + "/anim/knight.sprite.attack.png 24\n")))
    mistake("WARNING", K + "knight_A/anim", "not listed in modfiles.txt, so the game uses its own: knight.sprite.idle.png",
            lambda bad: (skin(bad, K + "knight_A", "knight"), write(bad + "/modfiles.txt", K + "knight_A/anim/knight.sprite.attack.png 24\n")))

    def no_page(folder):
        sprite(folder + "/anim", "knight", "idle")
        write(folder + "/anim/knight.sprite.idle.atlas", "\n")
    mistake("ERROR", B + "/anim/knight.sprite.idle.atlas", "names no picture", with_skin(B, "knight", no_page))
    mistake("WARNING", B, "has an art file but no pictures in anim/, so it is not a skin",
            lambda bad: write(f"{bad}/{ART}", 'combat_skill: .id "smite" .anim "attack"\n'))

    def only_skeletons(bad):
        for name in ("idle", "attack"):
            write(f"{bad}/{B}/anim/knight.sprite.{name}.skel")
            write(f"{bad}/{B}/anim/knight.sprite.{name}.atlas", "\n../knight.png\nsize: 200,100\n")
        png(f"{bad}/{B}/knight.png")
    mistake("ERROR", B + "/anim", "has no pictures", only_skeletons)
    mistake("ERROR", "dlc/1_x/" + ART, "the launcher does not look for art files inside dlc/: move the skin to heroes/ in the mod",
            lambda bad: write(skin(bad, "dlc/1_x/" + B, "knight") + "/knight.art.darkest", 'combat_skill: .id "smite" .anim "attack"\n'))
    mistake("ERROR", ART, "a combat_skill: line has no .id", art('combat_skill: .anim "attack"'))
    mistake("ERROR", K + "anim", ".skel without its .atlas, cannot be loaded: jump",
            lambda bad: sprite(bad + "/heroes/knight/anim", "knight", "jump", ("skel", "png")))

    # ---- people in town
    WAGON = "campaign/town/buildings/nomad_wagon/"
    def town(folder, *names):
        return lambda bad: [png(f"{bad}/{folder}/{n}") for n in names]
    lady = ("nomad_wagon.character.png", "nomad_wagon.dd.character.png")
    town("campaign/town/provision/inn", "provision.character.png", "provision.dd.character.png")(good)
    town(WAGON + "both", *lady, "comet_trinket_supply_switch.png", "comet_trinket_supply_character.png", "trinket_supply_switch.png")(good)
    result = check_mod.Checker(good, game_dir).run()
    check("looks of people in town are listed without problems", [sorted(result.towns), result.problems],
          [["comet_trinket_supply: both", "nomad_wagon: both", "provision: inn"], []])
    mistake("WARNING", WAGON + "pink", "has no comet_trinket_supply_switch.png, the button that switches to nomad_wagon shows the original",
            town(WAGON + "pink", *lady))
    mistake("ERROR", WAGON + "pink", "not used: needs both nomad_wagon.character.png and nomad_wagon.dd.character.png",
            town(WAGON + "pink", lady[0]))
    mistake("WARNING", WAGON + "nomad_wagon", "not used: the pictures of a look must be directly in this folder, named like the originals",
            town(WAGON + "nomad_wagon/pink", *lady))

    # ---- camping skill icons
    write(game_dir + "/raid/camping/default.camping_skills.json",
          '{"skills": [{"id": "stand_tall", "hero_classes": ["knight"]}, {"id": "bless", "hero_classes": ["vestal"]}]}')
    png(new + "/camping/camp_skill_stand_tall.png", (72, 72))
    result = check_mod.Checker(good, game_dir).run()
    check("a skin's camping icons are listed without problems", ["1 camping icon" in result.skins[1][4], result.problems], [True, []])

    def camping(name, data=None):
        def make(skin_folder):
            png(f"{skin_folder}/camping/{name}") if data is None else write(f"{skin_folder}/camping/{name}", data)
        return with_skin(B, "knight", make)
    mistake("WARNING", B + "/camping/stand_tall.png", "not used, the file must be called camp_skill_<skill>.png", camping("stand_tall.png"))
    mistake("WARNING", B + "/camping/camp_skill_stand.png", "not used, there is no camping skill called stand", camping("camp_skill_stand.png"))
    mistake("WARNING", B + "/camping/camp_skill_bless.png", "not used, knight does not have the camping skill bless", camping("camp_skill_bless.png"))
    mistake("ERROR", B + "/camping/camp_skill_stand_tall.png", "not a PNG picture", camping("camp_skill_stand_tall.png", b"JFIF"))

    # ---- random looks
    CHEST, RING = "props/shared/curios/chest", "panels/icons_equip/trinket/inv_trinket+ring"

    def prop(folder, parts, size=(200, 100)):
        for part in parts:
            path = f"{folder}/chest.{part}"
            if part == "png":
                png(path, size)
            else:
                write(path, b"body" if part == "skel" else "\nchest.png\nsize: 200,100\nbody\n  rotate: false\n")
    prop(f"{game_dir}/{CHEST}", ("skel", "atlas", "png"))
    png(f"{game_dir}/{RING}.png", (72, 144))
    prop(f"{good}/{CHEST}/gold", ("skel", "atlas", "png"))
    prop(f"{good}/{CHEST}/old", ("png",))
    png(f"{good}/{RING}/shiny.png", (72, 144))
    result = check_mod.Checker(good, game_dir).run()
    check("good random looks are listed without problems", [result.variants, result.problems],
          [[(CHEST + "/chest.skel", ["gold", "old"]), (RING + ".png", ["shiny.png"])], []])
    mistake("ERROR", CHEST + "/bad", ".skel without its .atlas, cannot be loaded: chest", lambda bad: prop(f"{bad}/{CHEST}/bad", ("skel", "png")))
    mistake("WARNING", CHEST + "/bad/chest.png", "will look stretched, needs its own .atlas and .skel",
            lambda bad: prop(f"{bad}/{CHEST}/bad", ("png",), (100, 200)))
    mistake("WARNING", CHEST + "/bad/chest.png", "will look stretched, .png and .atlas do not match (export them together)",
            lambda bad: prop(f"{bad}/{CHEST}/bad", ("skel", "atlas", "png"), (100, 200)))
    mistake("WARNING", CHEST + "/bad", "not used, the files must be called chest.png, chest.skel and chest.atlas",
            lambda bad: png(f"{bad}/{CHEST}/bad/box.png"))
    write(game_dir + "/curios/curio_props.csv", "Curio Prop Name,Sprite Reference\nchest,chest\ntent_tutorial,tent\nold_chest,chest\n")
    for ext in ("skel", "atlas", "png"):
        write(f"{game_dir}/props/shared/curios/tent_tutorial/tent_tutorial.{ext}", "\ntent_tutorial.png\nsize: 200,100\n")
    mistake("ERROR", "props/shared/curios/tent_tutorial", "not used, the game draws tent_tutorial with the files of tent: "
            "move the variants to props/shared/curios/tent/ and name the files after it",
            lambda bad: png(f"{bad}/props/shared/curios/tent_tutorial/red/tent_tutorial.png"))
    mistake("WARNING", "props/shared/curios/chst", "no chst.skel to stand in for, in the game or an installed mod",
            lambda bad: png(f"{bad}/props/shared/curios/chst/gold/chst.png"))
    mistake("WARNING", RING + "/a.png", "another shape than the original (200x100, not 72x144), it may look stretched",
            lambda bad: png(f"{bad}/{RING}/a.png"))
    mistake("ERROR", RING + "/a.png", "not a PNG picture", lambda bad: write(f"{bad}/{RING}/a.png", b"JFIF"))
    mistake("WARNING", "panels/icons_equip/trinket/inv_trinket+rng", "no picture of that name to stand in for, in the game or an installed mod",
            lambda bad: png(f"{bad}/panels/icons_equip/trinket/inv_trinket+rng/a.png"))

    for typo in ('combat_skill .id "smite" .anim "idle"', 'combat_skils: .id "smite"'):
        mistake("WARNING", ART, "ignored, it must start with a known word and a colon: " + typo, art('commonfx: .deathfx x\n// a note\ncombat_skill: .id "smite" .anim "idle"\n' + typo))
    mistake("ERROR", ART, ".area_pos_offset needs two numbers, not '-50.0.1 0'; 0 0 is used", art('combat_skill: .id "smite" .anim "idle" .area_pos_offset -50.0.1 0'))

    # ---- a mod that is put together wrong
    def moved(there):
        return lambda bad: os.makedirs(os.path.dirname(f"{bad}/{there}"), exist_ok=True) or \
            os.rename(skin(f"{steam}/whole{next(number)}", B, "knight"), f"{bad}/{there}")

    mistake("ERROR", "hero", "must be called heroes", moved("hero/knight/knight_B"))
    mistake("ERROR", "Heroes", "must be called heroes", moved("Heroes/knight/knight_B"))
    mistake("ERROR", "MyMod", "heroes/ must be in the mod's own folder, not in a folder inside it", moved("MyMod/" + B))
    upper = f"{steam}/bad{next(number)}"
    os.rename(skin(upper, B, "knight") + "/anim", f"{upper}/{B}/Anim")
    check("Anim is not anim", ("ERROR", B + "/Anim", "must be called anim") in problems(upper))
    bare = f"{steam}/bare"
    skin(bare, B, "knight")
    check("a mod without project.xml is unknown to the game", check_mod.Checker(bare, game_dir).run().problems,
          [("ERROR", ".", "no project.xml, so the game does not know this mod")])

    # ---- the command
    shop = os.path.join(steam, "steamapps", "workshop", "content", "262060", "123")
    os.makedirs(shop)
    here = len([d for d in os.listdir(game_dir + "/mods") if os.path.isdir(os.path.join(game_dir, "mods", d))])
    check("without a name all mods are checked, also from the Workshop", run("--llm")[1].split()[1], f"mods={here + 1}")
    shutil.rmtree(shop)
    code, text = run("--llm", steam + "/bad0")
    check("errors give exit code 1 and one line each", [code, text.splitlines()],
          [1, ["FAIL mods=1 skins=1 errors=1 warnings=0", f"ERROR\tbad0/{B}/anim\t.skel without its .atlas, cannot be loaded: idle"]])
    check("warnings alone do not", run("--llm", steam + "/bad1")[0], 0)
    text = run(steam + "/bad0")[1]
    check("the normal report has the skin and the error", ["knight_B  [added]" in text, "Errors: these do not work" in text, "1 error, 0 warnings" in text], [True] * 3)
    sys.argv, out = ["DDAnimationsUnbound", steam + "/bad0"], io.StringIO()
    with contextlib.redirect_stdout(out):
        code = launcher.main()
    check("the program checks a folder that is dropped on it", [code, "knight_B  [added]" in out.getvalue()], [1, True])
    launcher.resolve_game_path = lambda settings: print("[launcher] ERROR: not found")
    with contextlib.redirect_stderr(io.StringIO()):
        code, text = run("--llm", good)
        check("without the game nothing is said about how a mod compares to it", [code, text], [0, "OK mods=1 skins=3 errors=0 warnings=0\n"])
        check("... but its own mistakes are found", run("--llm", steam + "/bad0")[0], 1)
finish()
