"""A mod's art file for a whole class: skins of other mods keep the animations they have pictures for."""
import os
import tempfile

from common import FakeGame, check, finish, launcher

HERO = "heroes/doctor/"
ART = HERO + "doctor.art.darkest"
NEW, OLD, PLAIN, ADDON = "mods/New/", "mods/Old/", "mods/Plain/", "mods/Addon/"
POSES = ["idle", "walk", "combat", "attack_blast", "attack_grenade"]
SIZE, NEW_SIZE = (200, 100), (150, 400)
files = {}


def skeletons(root, poses, size):
    files.update({f"{root}{HERO}anim/doctor.sprite.{p}.{end}": size for p in poses for end in ("skel", "atlas")})


def skin(root, name, poses, size):
    files.update({f"{root}{HERO}{name}/anim/doctor.sprite.{p}.png": size for p in poses})


skeletons("", POSES, SIZE)
skin("", "doctor_A", POSES, SIZE)
skeletons(NEW, POSES + ["attack_blast0"], NEW_SIZE)       # like Workshop item 3301414652
skin(NEW, "doctor_B", POSES + ["attack_blast0"], NEW_SIZE)
skin(OLD, "doctor_F", POSES, SIZE)
skin(OLD, "doctor_G", POSES, SIZE)                        # with an art file of its own, for one skill
skin(ADDON, "doctor_H", POSES + ["attack_blast0"], NEW_SIZE)  # drawn for the new mod
THIRD = "mods/Third/"                                     # its own skeleton and art file, and a picture that fits nothing
skeletons(THIRD, ["idle"], (90, 90))
skin(THIRD, "doctor_T", ["idle"], (90, 90))
skin(THIRD, "doctor_T", ["attack_grenade"], (64, 64))
SKINS = ["doctor_" + c for c in "ABFGHT"]


def line(i, anim, fx="", chest="", kind="combat_skill"):
    return f'{kind}: .id "{i}" .icon "one" .anim "{anim}" .fx "{fx}" .targchestfx "{chest}"\n'


def names(anim, fx="", chest=""):
    return [anim, fx, "", "", chest, "", "", ""]


texts = {ART: line("blast", "attack_blast", "vapours", "blood_splatter") + line("grenade", "attack_grenade")
         + line("blast", "attack_grenade", kind="riposte_skill"),
         NEW + ART: line("blast", "attack_blast0") + line("grenade", "attack_grenade") + line("blast", "attack_blast0", kind="riposte_skill"),
         PLAIN + ART: line("blast", "attack_blast", "plain") + line("grenade", "attack_grenade"),
         THIRD + ART: line("blast", "attack_blast", "third") + line("grenade", "attack_grenade"),
         OLD + HERO + "doctor_G/doctor.art.darkest": line("grenade", "attack_blast")}

with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for path, content in {**files, **texts}.items():
        real = f"{game_dir}/{path}"
        os.makedirs(os.path.dirname(real), exist_ok=True)
        with open(real, "wb") as f:
            if path.endswith(".png"):
                f.write(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + content[0].to_bytes(4, "big") + content[1].to_bytes(4, "big"))
            elif path.endswith(".atlas"):
                f.write(f"\nx.png\nsize: {content[0]},{content[1]}\n".encode())
            elif path.endswith(".darkest"):
                f.write(content.encode())
    class_files, hero_art = launcher.discover_class_files(game_dir), launcher.discover_hero_art(game_dir)
check("the class's art files are found", sorted(class_files["arts"]["doctor"]), ["", "New", "Plain", "Third"])
check("one skin's pictures fit nothing", class_files["sources"]["doctor"]["Third/doctor_T"], None)

GAME = names("attack_blast", "vapours", "blood_splatter")
MODS = names("attack_blast0")
GRENADE = names("attack_grenade")


def run(mods, active):
    """active: the art file that wins, which the game reads for the whole class."""
    with FakeGame() as fake:
        game = fake.game
        game.add_files([*files, *texts, "fx/blood_splatter/blood_splatter.sprite.skel"])
        game.enable_mods(mods)
        classes = [f"{HERO}anim/doctor.sprite.{p}.skel" for p in POSES + ["attack_blast0"] * (NEW in mods)]
        game.make_class("doctor", classes, [], [HERO + s + "/" for s in SKINS])
        game.set_hero_classes(["doctor"])
        skills = [{"id": i, "names": n, "offsets": [0, 0, 0, 0]} for i, n in (("blast", active), ("grenade", GRENADE))]
        game.make_skills(skills)
        game.make_riposte("doctor", skills[0])
        fake.load_hook("hero_inplace_skins.js")
        fake.post_hero_art(hero_art)
        fake.scripts[-1].post({"type": "class_files", "payload": class_files})
        game.load_raid("doctor")
        game.make_hero("hero", "doctor")
        game.dress_hero("hero", game.paths("doctor", "ActorClass.skeletons"), False)
        used, ripostes = {}, {}
        for i, name in list(enumerate(SKINS)) * 2:  # twice: also when changing back
            game.set_colour("hero", i)
            used[name] = [game.use_skill("hero", k, [])["names"] for k in range(2)]
            ripostes[name] = game.riposte_stance("hero", "doctor")
        return used, ripostes, game.common_fx()


used, ripostes, common = run([NEW, ADDON, OLD, THIRD], MODS)
check("a skin of another mod gets the game's animation and effects", used["doctor_F"], [GAME, GRENADE])
check("so does the game's own skin", used["doctor_A"], [GAME, GRENADE])
check("the mod's own skin keeps its new animation", used["doctor_B"], [MODS, GRENADE])
check("an add-on for that mod too", used["doctor_H"], [MODS, GRENADE])
check("a skin's own art file still wins, for the skills it lists", used["doctor_G"], [GAME, names("attack_blast")])
check("a skin whose pictures fit nothing still gets its own mod's", used["doctor_T"], [names("attack_blast", "third"), GRENADE])
check("ripostes follow", ripostes, {"doctor_A": "attack_grenade", "doctor_B": "attack_blast0", "doctor_F": "attack_grenade",
                                    "doctor_G": "attack_grenade", "doctor_H": "attack_blast0",
                                    "doctor_T": "attack_blast0"})
check("the shared effect the mod left out is loaded, once", common, ["blood_splatter"])

used, _, _ = run([NEW, PLAIN, OLD], MODS)
check("a mod for everyone comes before the game", used["doctor_F"], [names("attack_blast", "plain"), GRENADE])
used, _, _ = run([PLAIN, OLD], names("attack_blast", "plain"))
check("... and is left alone when it wins", used["doctor_F"], [names("attack_blast", "plain"), GRENADE])
used, _, _ = run([OLD], GAME)
check("a disabled mod changes nothing", [used["doctor_F"], used["doctor_A"]], [[GAME, GRENADE]] * 2)
finish()
