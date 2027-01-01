#!/usr/bin/env python3
"""Draw everything in the test mod mod/, except the skin that make_demo.py draws.

    python3 demo/make_mod.py     # needs Pillow, and the game installed

Everything is drawn here, with nothing of the game's art or of other mods. The names say
what a thing is: "paper" brings its own skeletons, "crayon" is only pictures, drawn on the
game's own skeletons. For those, the places and sizes in the game's .atlas files are read.
What you see in the game has its name written on it or a colour of its own, so a wrong one
is easy to spot.
"""
import math
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

import make_demo as paper
import spine_skel as spine

sys.path.append(paper.REPO)
import launch_dd as launcher  # noqa: E402

MOD = os.path.join(paper.REPO, "mod")
CRUSADER = "heroes/crusader/"
CLEAR = (0, 0, 0, 0)
COLOURS = {"red": (178, 52, 44), "blue": (58, 96, 176), "green": (66, 140, 72), "yellow": (206, 168, 52)}
# A figure in other colours is the same one with its red, green and blue swapped.
TINTS = {"red": "RGB", "blue": "BGR", "green": "GRB", "violet": "GBR", "teal": "BRG", "olive": "RBG"}


# ---- drawing

def tinted(image, tint):
    bands = dict(zip("RGBA", image.split()))
    return Image.merge("RGBA", [bands[c] for c in TINTS[tint] + "A"])


def write(draw, box, text, fill=paper.INK, largest=60):
    """Text in the middle of a box, as large as fits."""
    x0, y0, x1, y1 = box
    for size in range(largest, 7, -1):
        font = ImageFont.load_default(size)
        left, top, right, bottom = draw.multiline_textbbox((0, 0), text, font=font, align="center")
        if right - left <= (x1 - x0) * 0.9 and bottom - top <= (y1 - y0) * 0.9:
            break
    draw.multiline_text(((x0 + x1 - left - right) / 2, (y0 + y1 - top - bottom) / 2), text, font=font, fill=fill, align="center")


def card(w, h, colour, text, border=4):
    image = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((1, 1, w - 2, h - 2), min(w, h) // 6, fill=colour, outline=paper.INK, width=border)
    write(draw, (border, border, w - border, h - border), text, (250, 246, 232))
    return image


def figure(pose, tint, w, h):
    """The paper figure in a pose, as large as fits, standing at the bottom."""
    drawn = paper.render(paper.skeleton("pose", {"pose": [(0, pose)]}), "pose", 0, paper.parts(), (900, 900), (450, 700), CLEAR)
    drawn = drawn.crop(drawn.getbbox())
    scale = min(w / drawn.width, h / drawn.height)
    drawn = tinted(drawn.resize((max(1, int(drawn.width * scale)), max(1, int(drawn.height * scale))), Image.LANCZOS), tint)
    image = Image.new("RGBA", (w, h))
    image.paste(drawn, ((w - drawn.width) // 2, h - drawn.height))
    return image


def labelled(image, text, colour):
    w, h = image.size
    sign = card(min(w, 300), min(h // 6, 80), colour, text)
    image.paste(sign, ((w - sign.width) // 2, h - sign.height), sign)
    return image


def burst(w, h, colour, text):
    """A comic star around a word."""
    star, n = paper.Sheet(w, h), 26
    points = []
    for i in range(n):
        r = 0.48 if i % 2 == 0 else 0.36
        a = 2 * math.pi * i / n
        points.append((w / 2 + w * r * math.cos(a), h / 2 + h * r * math.sin(a)))
    star.shape(points, colour, 5)
    image = star.done()
    write(ImageDraw.Draw(image), (w * 0.2, h * 0.3, w * 0.8, h * 0.7), text, (250, 246, 232))
    return image


# ---- files

def save(path, image):
    path = os.path.join(MOD, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, optimize=True)


def save_text(path, text):
    with open(os.path.join(MOD, path), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def save_sprite(path, skeleton, pictures):
    sheet, atlas = paper.pack(pictures, os.path.basename(path) + ".png")
    save(path + ".png", sheet)
    save_text(path + ".atlas", atlas)
    with open(os.path.join(MOD, path + ".skel"), "wb") as f:
        f.write(spine.write(skeleton))


def paper_poses(folder, cls, files, tint):
    pictures = {k: tinted(p, tint) for k, p in paper.parts().items()}
    for name, animations in files.items():
        save_sprite(f"{folder}/anim/{cls}.sprite.{name}", paper.skeleton(name, animations), pictures)


def flat_skeleton(pictures, places, animations):
    """A skeleton that only shows pictures. animations: {name: [(time, {picture: how visible, 0 to 255}), ...]}"""
    keys = list(pictures)
    bone = {"parent": 0, "x": 0.0, "y": 0.0, "scale_x": 1.0, "scale_y": 1.0, "rotation": 0.0, "length": 0.0,
            "flip_x": 0, "flip_y": 0, "inherit_scale": 1, "inherit_rotation": 1}

    def see(value):
        return value * 0x01010101  # its colours are multiplied with the transparency too
    return {"hash": "card " + keys[0], "version": "2.1.27", "width": 400.0, "height": 300.0, "extras": 0,
            "bones": [{**bone, "name": "root"}, {**bone, "name": "fxskill", "parent": 1}], "ik": [],
            "slots": [{"name": k, "bone": 1, "color": 0xFFFFFFFF, "attachment": k, "blend": 0} for k in keys],
            "skin": [{"slot": i, "attachments": [{
                "key": k, "name": None, "type": spine.REGION, "path": None, "x": float(places[k][0]), "y": float(places[k][1]),
                "scale_x": 1.0, "scale_y": 1.0, "rotation": 0.0, "width": float(pictures[k].width),
                "height": float(pictures[k].height), "color": 0xFFFFFFFF}]} for i, k in enumerate(keys)],
            "skins": [], "events": [],
            "animations": [{"name": name, "bones": [], "ik": [], "ffd": [], "draw_order": [], "events": [], "slots": [
                {"index": i, "timelines": [{"type": spine.COLOR, "frames": [
                    {"time": t, "color": see(seen.get(k, 0)), "curve": None} for t, seen in frames]}]} for i, k in enumerate(keys)]}
                for name, frames in animations.items()]}


def paper_effect(folder, cls, name, colour, at=(110, 170)):
    pictures = {"burst": burst(320, 220, colour, name.replace("_", "\n"))}
    frames = [(0.0, {"burst": 0}), (0.1, {"burst": 255}), (1.0, {"burst": 255}), (1.3, {"burst": 0})]
    save_sprite(f"{folder}/fx/{cls}.sprite.{name}", flat_skeleton(pictures, {"burst": at}, {name: frames}), pictures)


def regions(atlas):
    """((width, height), [(name, turned, x, y, width, height), ...]) of a game's .atlas"""
    with open(atlas, encoding="utf-8-sig") as f:
        text = f.read()
    size = tuple(map(int, re.search(r"^size: *(\d+), *(\d+)", text, re.M).groups()))
    found = re.findall(r"^(\S.*)\n  rotate: (\w+)\n  xy: (\d+), (\d+)\n  size: (\d+), (\d+)", text, re.M)
    return size, [(name, turned == "true", *map(int, numbers)) for name, turned, *numbers in found]


def crayon(game, path, target, tint, pose=paper.STAND, label=""):
    """Our own drawing for one of the game's skeletons: a card for each part, or a figure where a part is a whole pose."""
    size, parts = regions(os.path.join(game, path + ".atlas"))
    sheet = Image.new("RGBA", size)
    shades = [tinted(Image.new("RGBA", (1, 1), c), tint).getpixel((0, 0))
              for c in ((196, 150, 96), (142, 100, 58), (178, 60, 50), (120, 110, 90))]
    for i, (name, turned, x, y, w, h) in enumerate(parts):
        if "shadow" in name:
            part = Image.new("RGBA", (w, h))
            ImageDraw.Draw(part).ellipse((2, 2, w - 2, h - 2), fill=(0, 0, 0, 110))
        elif label:
            part = card(w, h, shades[i % 4], label + "\n" + name)
        elif w * h > 90000 or name in path:
            part = figure(pose, tint, w, h)
        else:
            part = card(w, h, shades[i % 4], name.replace("_", "\n"), 3)
        sheet.paste(part.rotate(90, expand=True) if turned else part, (x, y))
    save(target, sheet)


# ---- heroes

def heroes(game):
    # B has everything a hero skin can have.
    skin = CRUSADER + "zz_paper_crusader_B"
    jump = [(0, paper.mix(paper.SWING, {"y": 60, "leg_front": -30, "leg_back": 40, "arm_front": 30}))]
    paper_poses(skin, "crusader", {**paper.ANIMATIONS, "attack_jump": {"attack_jump": jump}}, "blue")
    for name in ("smite", "zealous_accusation", "stunning_blow", "bulwark_of_faith", "battle_heal", "holy_lance", "inspiring_cry", "confetti"):
        paper_effect(skin, "crusader", name, COLOURS["blue"])
    for name in ("battle_heal_target", "stunning_blow_target"):
        paper_effect(skin, "crusader", name, COLOURS["blue"], (0, 170))
    for i, name in enumerate("one two three four five six seven".split()):
        save(f"{skin}/crusader.ability.{name}.png", card(72, 72, COLOURS["blue"], f"B {i + 1}"))
    for i in range(5):
        for kind, picture in (("weapon", paper.sword()), ("armour", paper.shield())):
            icon = Image.new("RGBA", (72, 144), (24, 26, 40, 255))
            picture.thumbnail((60, 90), Image.LANCZOS)
            picture = tinted(picture, "blue")
            icon.paste(picture, ((72 - picture.width) // 2, 8), picture)
            write(ImageDraw.Draw(icon), (0, 100, 72, 144), f"B {i}", (250, 246, 232), 30)
            save(f"{skin}/icons_equip/eqp_{kind}_{i}.png", icon)
    for name in ("stand_tall", "unshakeable_leader", "zealous_speech"):
        save(f"{skin}/camping/camp_skill_{name}.png", card(72, 72, COLOURS["blue"], "B\n" + name.replace("_", "\n"), 3))
    header = Image.new("RGBA", (715, 630), (16, 18, 30, 255))
    knight = figure(paper.FIGHT, "blue", 600, 560)
    header.paste(knight, (57, 60), knight)
    save(skin + "/crusader_guild_header.png", header)
    save(skin + "/crusader_portrait_roster.png", portrait("blue", 85))
    save_text(skin + "/crusader.art.darkest", '''// Smite uses an animation and an effect that no other crusader has. The other skills stay as they are.
combat_skill: .id "smite" .anim "attack_jump" .fx "confetti" .targchestfx "blood_splatter"
// How a riposte looks, for mods that give the crusader one. They do not agree on its id.
riposte_skill: .id "smite" .anim "attack_charge" .fx "holy_lance" .targchestfx "blood_splatter"
riposte_skill: .id "riposte1" .anim "attack_charge" .fx "holy_lance" .targchestfx "blood_splatter"
''')
    # C is only pictures, for the game's skeletons, with one effect of the same kind.
    skin = CRUSADER + "zz_crayon_crusader_C"
    for name, animations in paper.ANIMATIONS.items():
        file = f"anim/crusader.sprite.{name}"
        crayon(game, CRUSADER + file, f"{skin}/{file}.png", "green", list(animations.values())[-1][0][1])
    crayon(game, CRUSADER + "fx/crusader.sprite.smite", skin + "/fx/crusader.sprite.smite.png", "green", label="crayon")
    save(skin + "/crusader_portrait_roster.png", portrait("green", 85))


def portrait(tint, size, text=""):
    """The head of the figure, on a card."""
    image = Image.new("RGBA", (260, 260), (52, 50, 56, 255))
    whole = figure(paper.STAND, tint, 460, 500)
    image.paste(whole, (-90, 10), whole)
    if text:
        write(ImageDraw.Draw(image), (0, 190, 260, 260), text, (250, 246, 232), 50)
    return image.resize((size, size), Image.LANCZOS)


# ---- monsters

MONSTERS = {  # class: (colours, attacks, effects)
    "cultist_brawler": ("violet", ["attack_melee"], ["brawler_claw"]),
    "cultist_witch": ("teal", ["attack_ranged"], []),
    "skeleton_common": ("olive", ["attack_melee"], ["cudgel"]),
    "skeleton_arbalist": ("blue", ["attack_bayonet", "attack_crossbow"], []),
}


def monsters(game):
    dead = [(0, paper.mix(paper.KNEEL, {"y": -30, "body": -50, "head": -20}))]
    for cls, (tint, attacks, effects) in MONSTERS.items():
        skin = f"monsters/{cls}/paper"
        poses = {"combat": paper.ANIMATIONS["combat"], "defend": paper.ANIMATIONS["defend"],
                 "dead": {"dead": dead, "death": [(0, dead[0][1]), (1.0, dead[0][1])]}}
        for name in attacks + (["attack_jump"] if cls == "skeleton_common" else []):
            up = 60 if name == "attack_jump" else 0
            poses[name] = {name: [(0, paper.mix(paper.SWING, {"y": up}))]}
        paper_poses(skin, cls, poses, tint)
        for name in effects:
            paper_effect(skin, cls, name, COLOURS["red"])
    save_text("monsters/skeleton_common/paper/skeleton_common.art.darkest", '''// This attack uses an animation that only this skin has, and stands a bit further forward.
skill: .id "cudgel" .anim "attack_jump" .fx "cudgel" .targchestfx "blood_splatter" .area_pos_offset 40 0
''')
    for cls in [*MONSTERS, "shambler"]:
        folder = os.path.join(game, "monsters", cls, "anim")
        for file in sorted(f[:-6] for f in os.listdir(folder) if f.endswith(".atlas")):
            pose = {"defend": paper.KNEEL, "dead": dead[0][1], "combat": paper.FIGHT}.get(file.split(".sprite.")[1], paper.SWING)
            crayon(game, f"monsters/{cls}/anim/{file}", f"monsters/{cls}/crayon/anim/{file}.png", "red", pose)


# ---- town

SIZES = {"blacksmith": (865, 760), "comet_trinket_supply": (687, 702), "comet_hero_recruit": (962, 983)}  # others are 811 x 757


def town():
    for look, tint, second in (("red", "red", "olive"), ("blue", "blue", "violet")):
        for building in ("blacksmith", "stage_coach", "nomad_wagon", "provision"):
            folder = ("campaign/town/" if building == "provision" else "campaign/town/buildings/") + f"{building}/{look}/"
            people = launcher.town_people(building)
            for i, (who, files) in enumerate(people.items()):
                colours, w, h = (second if i else tint), *SIZES.get(who, (811, 757))
                for file in files:  # .dd. is shown when the town is in a bad state
                    bad = ".dd." in file
                    drawn = figure(paper.KNEEL if bad else paper.RAISE, colours, w, h)
                    save(folder + file, labelled(drawn, f"{who.replace('_', ' ')}\n{look}{' .dd.' if bad else ''}", COLOURS[look]))
                if len(people) > 1:
                    save(folder + launcher.TOWN_PEOPLE[who]["button"], portrait(colours, 113, look))
        page = Image.new("RGBA", (1395, 776), (14, 12, 12, 255))
        page.paste(COLOURS[look], (0, 0, 1395, 8))
        writer = figure(paper.KNEEL, tint, 360, 300)
        page.paste(writer, (1000, 450), writer)
        write(ImageDraw.Draw(page), (560, 640, 960, 760), f"activity log\n{look}", (90, 84, 80), 40)
        save(f"campaign/town/activity_log/{look}/activitylog_bg.png", page)


# ---- things

def props(game):
    for name in ("alchemy_table", "ancient_coffin", "travellers_tent"):
        base = "props/shared/curios/" + name
        states = {"closed": COLOURS["red"], "open": COLOURS["blue"], "active": COLOURS["yellow"]}
        pictures = {k: card(380, 230, c, f"paper\n{name.replace('_', ' ')}\n{k}", 6) for k, c in states.items()}
        see = {"idle": [(0.0, {"closed": 255})], "investigate": [(0.0, {"open": 255})],
               "active": [(0.0, {"closed": 255, "active": 255}), (0.5, {"closed": 255, "active": 120}), (1.0, {"closed": 255, "active": 255})]}
        save_sprite(f"{base}/paper/{name}", flat_skeleton(pictures, {k: (0, 115) for k in states}, see), pictures)
        crayon(game, f"{base}/{name}", f"{base}/crayon/{name}.png", "green", label="crayon " + name.replace("_", " "))
    for look, colour in COLOURS.items():
        for item in ("bandage", "torch"):
            icon = paper.Sheet(72, 144)
            icon.shape([(1, 1), (71, 1), (71, 143), (1, 143)], (30, 28, 30), 2)
            if item == "torch":
                icon.shape([(31, 60), (43, 60), (40, 134), (34, 134)], paper.DARK, 2)
                icon.shape([(37, 10), (54, 44), (46, 64), (28, 64), (20, 44)], colour, 3)
            else:
                icon.oval(12, 46, 60, 110, paper.TAPE, 3)
                icon.shape([(32, 56), (41, 56), (41, 100), (32, 100)], colour, 0)
                icon.shape([(18, 73), (54, 73), (54, 82), (18, 82)], colour, 0)
            save(f"panels/icons_equip/supply/inv_supply+{item}/{look}.png", icon.done())
        if look in ("red", "blue"):
            fire = paper.Sheet(1017, 252)  # two packs, and the fire between them
            for x in (30, 780):
                fire.shape([(x, 150), (x + 190, 140), (x + 200, 240), (x + 6, 244)], paper.CARD, 6)
            fire.shape([(390, 226), (600, 200), (612, 220), (402, 246)], paper.DARK, 5)
            fire.shape([(390, 200), (402, 180), (612, 226), (600, 246)], paper.CARD, 5)
            fire.shape([(500, 30), (560, 130), (536, 206), (464, 206), (440, 130)], colour, 6)
            save(f"props/shared/campfire/{look}.png", fire.done())
            save(f"props/shared/campfire_log/{look}.png", card(89, 47, colour, "log", 3))


def main():
    game = launcher.resolve_game_path(launcher.load_settings())
    if not game:
        return 1
    game = launcher.game_dir_for(game)
    heroes(game)
    monsters(game)
    town()
    props(game)
    save("preview_icon.png", figure(paper.RAISE, "red", 512, 512))
    return 0


if __name__ == "__main__":
    sys.exit(main())
