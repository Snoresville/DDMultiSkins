#!/usr/bin/env python3
"""Draw the example skin: a crusader made of cardboard, with skeletons of its own.

    python3 demo/make_demo.py            # needs Pillow
    python3 demo/make_demo.py preview/   # also draws every pose as the game would

Everything in it is made here, so it can be given to anyone. It uses nothing of the
game, or of other mods. The names of bones starting with "fx" and of the animations are
the ones the game looks for.
"""
import math
import os
import random
import sys

from PIL import Image, ImageChops, ImageDraw

import spine_skel as spine

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "mod", "heroes", "crusader", "zz_paper_crusader_A")
SMOOTH = 4  # drawn this much larger, then scaled down

CARD, DARK, LIGHT = (196, 150, 96), (142, 100, 58), (222, 182, 128)
INK, RED, FOIL, TAPE = (26, 20, 18), (178, 34, 30), (190, 198, 206), (226, 214, 176)


# ---- pictures

class Sheet:
    """A drawing in the units of the game, y downwards."""

    def __init__(self, w, h):
        self.size = w, h
        self.image = Image.new("RGBA", (w * SMOOTH, h * SMOOTH))
        self.draw = ImageDraw.Draw(self.image)

    def shape(self, points, fill, line=5):
        p = [(x * SMOOTH, y * SMOOTH) for x, y in points]
        self.draw.polygon(p, fill=fill)
        if line:
            self.line([*points, points[0], points[1]], INK, line)

    def line(self, points, fill=INK, width=4):
        self.draw.line([(x * SMOOTH, y * SMOOTH) for x, y in points], fill=fill, width=int(width * SMOOTH), joint="curve")

    def oval(self, x0, y0, x1, y1, fill, line=0):
        self.draw.ellipse([v * SMOOTH for v in (x0, y0, x1, y1)], fill=fill, outline=INK, width=int(line * SMOOTH))

    def corrugated(self, x0, x1, y, h=7):
        """The wavy inside of cardboard, seen where it was cut."""
        self.shape([(x0, y), (x1, y), (x1, y + h), (x0, y + h)], LIGHT, 2)
        for x in range(int(x0) + 3, int(x1) - 3, 6):
            self.line([(x, y + h - 1), (x + 3, y + 1), (x + 6, y + h - 1)], DARK, 1.2)

    def done(self):
        # The game wants colours that are already multiplied with the transparency.
        small = self.image.resize(self.size, Image.LANCZOS)
        r, g, b, a = small.split()
        solid = [ImageChops.multiply(c, a) for c in (r, g, b)]
        return Image.merge("RGBA", (*solid, a))


def scratches(s, x0, y0, x1, y1, n, seed):
    rnd = random.Random(seed)  # the same picture every time
    for _ in range(n):
        x, y = rnd.uniform(x0, x1 - 14), rnd.uniform(y0, y1)
        s.line([(x, y), (x + rnd.uniform(6, 14), y + rnd.uniform(-2, 2))], DARK, 1.3)


def head():
    s = Sheet(164, 150)
    s.shape([(18, 30), (40, 12), (158, 14), (146, 32)], LIGHT)           # open lid
    s.shape([(12, 30), (146, 32), (148, 142), (16, 144)], CARD)          # front
    s.shape([(146, 32), (158, 14), (160, 128), (148, 142)], DARK)        # side
    scratches(s, 22, 44, 140, 134, 16, 1)
    s.corrugated(16, 144, 134)
    s.shape([(36, 64), (140, 62), (140, 82), (36, 84)], INK, 0)          # slit to look through
    s.oval(74, 66, 88, 80, (245, 240, 220))
    s.oval(110, 65, 124, 79, (245, 240, 220))
    s.oval(80, 70, 87, 78, INK)
    s.oval(116, 69, 123, 77, INK)
    s.shape([(88, 40), (99, 40), (100, 128), (89, 128)], RED, 2.5)       # painted cross
    s.shape([(62, 96), (126, 95), (126, 106), (62, 107)], RED, 2.5)
    s.shape([(10, 46), (40, 40), (42, 54), (12, 60)], TAPE, 2)
    return s.done()


def plume():
    s = Sheet(110, 84)
    s.shape([(96, 80), (84, 40), (64, 16), (36, 6), (10, 14), (26, 20), (8, 34), (30, 34), (16, 52), (40, 46), (34, 64),
             (56, 54), (62, 70), (76, 60), (84, 82)], RED)
    s.line([(90, 78), (74, 46), (44, 24)], (110, 16, 18), 3)
    return s.done()


def body():
    s = Sheet(128, 122)
    s.shape([(12, 10), (106, 8), (110, 112), (8, 114)], CARD)
    s.shape([(106, 8), (120, 18), (122, 104), (110, 112)], DARK)
    scratches(s, 16, 18, 104, 104, 14, 2)
    s.corrugated(10, 108, 105)
    s.shape([(52, 22), (68, 22), (69, 96), (53, 96)], RED, 2.5)
    s.shape([(28, 44), (92, 43), (92, 58), (28, 59)], RED, 2.5)
    s.shape([(8, 78), (34, 86), (30, 98), (6, 90)], TAPE, 2)
    return s.done()


def leg(shade):
    s = Sheet(62, 92)
    s.shape([(12, 6), (46, 6), (46, 66), (12, 66)], shade)
    s.shape([(8, 60), (46, 60), (57, 74), (57, 87), (8, 87)], DARK)
    s.corrugated(14, 44, 54)
    return s.done()


def arm(shade):
    s = Sheet(48, 92)
    s.shape([(9, 7), (38, 7), (36, 68), (11, 68)], shade)
    s.shape([(8, 62), (39, 62), (41, 85), (7, 85)], FOIL)
    s.line([(18, 66), (18, 82)], (120, 126, 134), 2)
    s.line([(29, 66), (29, 82)], (120, 126, 134), 2)
    return s.done()


def sword():
    """Points up; held at the grip."""
    s = Sheet(66, 232)
    s.shape([(33, 5), (46, 26), (45, 168), (21, 168), (20, 26)], FOIL)
    s.line([(33, 24), (33, 162)], (130, 138, 146), 3)
    for y in (52, 98, 140):
        s.line([(23, y), (31, y + 6)], (236, 240, 244), 2)
    s.shape([(5, 166), (61, 166), (61, 181), (5, 181)], CARD)
    s.shape([(25, 181), (41, 181), (41, 218), (25, 218)], DARK)
    s.oval(22, 212, 44, 229, CARD, 4)
    return s.done()


def shield():
    s = Sheet(112, 122)
    s.shape([(8, 10), (104, 8), (100, 70), (56, 115), (12, 72)], LIGHT)
    s.shape([(48, 22), (63, 22), (63, 92), (56, 99), (48, 92)], RED, 2.5)
    s.shape([(22, 40), (90, 39), (90, 54), (22, 55)], RED, 2.5)
    s.shape([(78, 8), (104, 26), (98, 36), (70, 17)], TAPE, 2)
    return s.done()


def shadow():
    s = Sheet(230, 44)
    for i in range(12):
        s.oval(4 + i * 8, 2 + i * 1.6, 226 - i * 8, 42 - i * 1.6, (0, 0, 0, 14 * (i + 1)))
    return s.done()


def parts():
    return {"shadow": shadow(), "sword": sword(), "arm_back": arm(DARK), "shield": shield(), "leg_back": leg(DARK),
            "leg_front": leg(CARD), "body": body(), "plume": plume(), "head": head(), "arm_front": arm(CARD)}


def pack(pictures, name):
    """One picture with everything in it, and its .atlas."""
    width, x, y, row, places = 512, 2, 2, 0, {}
    for key, image in sorted(pictures.items(), key=lambda kv: -kv[1].height):
        if x + image.width + 2 > width:
            x, y, row = 2, y + row + 2, 0
        places[key] = x, y
        x, row = x + image.width + 2, max(row, image.height)
    sheet = Image.new("RGBA", (width, y + row + 2))
    for key, place in places.items():
        sheet.paste(pictures[key], place)
    lines = ["", name, "size: %d,%d" % sheet.size, "format: RGBA8888", "filter: Linear,Linear", "repeat: none"]
    for key, (px, py) in places.items():
        w, h = pictures[key].size
        lines += [key, "  rotate: false", f"  xy: {px}, {py}", f"  size: {w}, {h}", f"  orig: {w}, {h}", "  offset: 0, 0", "  index: -1"]
    return sheet, "\n".join(lines) + "\n"


# ---- skeleton. y upwards, the feet stand at 0, and the hero looks to the right.

BONES = {  # name: (parent, x, y)
    "root": (None, 0, 0), "hips": ("root", 0, 84), "leg_back": ("hips", 26, 4), "leg_front": ("hips", -24, 4),
    "body": ("hips", 0, 0), "head": ("body", 6, 106), "plume": ("head", 14, 122), "arm_back": ("body", 50, 92),
    "arm_front": ("body", -46, 92), "sword": ("arm_front", 0, -66), "shield": ("arm_back", 4, -60),
    "fxchest": ("body", 4, 56), "fxdot": ("body", 4, 56), "fxhead": ("head", 0, 70), "fxskill": ("root", 0, 0),
    "fxdeath": ("root", 0, 0),
}
PICTURES = {  # back to front: (bone, x and y of the middle of the picture, rotation)
    "shadow": ("root", 0, 0, 0), "arm_back": ("arm_back", 0, -36, 0), "leg_back": ("leg_back", 0, -42, 0),
    "leg_front": ("leg_front", 0, -42, 0), "body": ("body", 0, 56, 0), "shield": ("shield", 0, 0, 0),
    "plume": ("plume", -40, 30, 0), "head": ("head", 0, 66, 0), "sword": ("sword", 0, 84, 0), "arm_front": ("arm_front", 0, -36, 0),
}

# A pose turns bones, in degrees against the clock, or moves the hips with "x" and "y".
STAND = {"arm_front": -14, "sword": 42, "arm_back": 24, "shield": -24, "head": -2}
FIGHT = {"y": -6, "leg_front": -16, "leg_back": 16, "body": -6, "arm_front": -34, "sword": 62, "arm_back": 50, "shield": -44, "head": 4}
SWING = {"x": 22, "y": -10, "leg_front": -34, "leg_back": 32, "body": -16, "arm_front": 84, "sword": -152, "arm_back": -30, "shield": 34, "head": 10}
RAISE = {"arm_front": 172, "sword": -174, "arm_back": 40, "shield": -36, "head": 8}
KNEEL = {"y": -34, "leg_front": -62, "leg_back": 48, "body": -14, "arm_front": 20, "sword": -10, "arm_back": 54, "shield": -40, "head": -8}


def mix(a, b):
    """b is added to a."""
    return {k: a.get(k, 0) + b.get(k, 0) for k in {*a, *b}}


ANIMATIONS = {  # file: {animation: [(time, pose), ...]}
    "idle": {"idle": [(0, STAND), (0.55, mix(STAND, {"y": -3, "body": -1.5, "head": 3, "arm_front": 4, "arm_back": -4, "plume": 9})),
                      (1.1, STAND)]},
    "walk": {"walk": [(0, mix(STAND, {"leg_front": 30, "leg_back": -30, "arm_front": -18, "plume": 8})),
                      (0.27, mix(STAND, {"y": 5, "body": -2, "head": 3, "plume": -4})),
                      (0.54, mix(STAND, {"leg_front": -30, "leg_back": 30, "arm_front": 18, "plume": 8})),
                      (0.81, mix(STAND, {"y": 5, "body": 2, "head": -3, "plume": -4})),
                      (1.08, mix(STAND, {"leg_front": 30, "leg_back": -30, "arm_front": -18, "plume": 8}))]},
    "combat": {"combat": [(0, FIGHT), (0.5, mix(FIGHT, {"y": -4, "body": -2, "sword": 6, "plume": 9})), (1.0, FIGHT)]},
    "attack_sword": {"attack_sword": [(0, SWING)]},
    "attack_charge": {"attack_charge": [(0, mix(SWING, {"body": -10, "x": 16, "arm_front": 8, "sword": 48}))]},
    "attack_stun": {"attack_stun": [(0, mix(SWING, {"arm_front": -40, "sword": 30, "arm_back": 116, "shield": -108}))]},
    "attack_banner": {"attack_banner": [(0, RAISE)]},
    "attack_heal": {"attack_heal": [(0, mix(RAISE, {"arm_front": -30, "sword": 28, "arm_back": 80, "shield": -60}))]},
    "attack_scroll": {"attack_scroll": [(0, mix(STAND, {"arm_back": 74, "shield": -60, "head": -8, "arm_front": 30}))]},
    "camp": {"camp": [(0, mix(KNEEL, {"y": -14, "leg_front": 140, "leg_back": 32}))]},
    "investigate": {"investigate": [(0, KNEEL)]},
    "afflicted": {"afflicted": [(t / 10, mix(KNEEL, {"head": -14 + (4 if t % 2 else -4), "body": 3 if t % 2 else 0})) for t in range(0, 26)]},
    "heroic": {"heroic": [(0, STAND), (0.4, mix(RAISE, {"y": 6})), (0.7, RAISE), (1.6, mix(RAISE, {"head": 4, "plume": 12})), (2.5, RAISE)]},
    "defend": {"death": [(0, mix(KNEEL, {"body": 18})), (1.87, mix(KNEEL, {"y": -20, "body": -24, "head": -16}))],
               "defend": [(0, mix(FIGHT, {"y": -12, "body": 14, "arm_back": 34, "shield": -38, "arm_front": -20, "head": -4}))]},
}
STEPS = {"walk": (0.0, 0.54)}  # the sound of a foot


def turned(pose, bone):
    return float(pose.get(bone, 0))


def skeleton(name, animations):
    """The first pose of the last animation is how the bones are placed; the animations are turns from there."""
    order = list(BONES)
    base = list(animations.values())[-1][0][1]

    def at(pose, axis):
        return float(pose.get(axis, 0))
    bones = [{"name": b, "parent": 0 if parent is None else order.index(parent) + 1,
              "x": x + (at(base, "x") if b == "hips" else 0.0), "y": y + (at(base, "y") if b == "hips" else 0.0),
              "scale_x": 1.0, "scale_y": 1.0, "rotation": turned(base, b), "length": 0.0,
              "flip_x": 0, "flip_y": 0, "inherit_scale": 1, "inherit_rotation": 1} for b, (parent, x, y) in BONES.items()]
    pictures = parts()
    slots = [{"name": p, "bone": order.index(PICTURES[p][0]), "color": 0xFFFFFFFF, "attachment": p, "blend": 0} for p in PICTURES]
    skin = [{"slot": i, "attachments": [{"key": p, "name": None, "type": spine.REGION, "path": None, "x": float(x), "y": float(y),
                                         "scale_x": 1.0, "scale_y": 1.0, "rotation": float(turn), "width": float(pictures[p].width),
                                         "height": float(pictures[p].height), "color": 0xFFFFFFFF}]}
            for i, (p, (_, x, y, turn)) in enumerate(PICTURES.items())]

    def animation(key, poses):
        def frames(values):
            return [{**v, "time": t, "curve": None} for (t, _), v in zip(poses, values)]
        moving = []
        for i, b in enumerate(order):
            lines = []
            turns = [turned(p, b) - turned(base, b) for _, p in poses]
            if any(turns):
                lines.append({"type": spine.ROTATE, "frames": frames([{"angle": v} for v in turns])})
            if b == "hips":
                moves = [{a: at(p, a) - at(base, a) for a in "xy"} for _, p in poses]
                if any(m["x"] or m["y"] for m in moves):
                    lines.append({"type": spine.TRANSLATE, "frames": frames(moves)})
            if lines:
                moving.append({"index": i, "timelines": lines})
        fading = []
        if key == "death":
            fading = [{"index": i, "timelines": [{"type": spine.COLOR, "frames": [
                {"time": 0.0, "color": 0xFFFFFFFF, "curve": None}, {"time": 0.9, "color": 0x000000FF, "curve": None},
                {"time": poses[-1][0], "color": 0x00000000, "curve": None}]}]} for i in range(len(slots))]
        return {"name": key, "slots": fading, "bones": moving, "ik": [], "ffd": [], "draw_order": [],
                "events": [{"time": t, "event": 0, "int": 0, "float": 0.0, "has_string": 0, "string": None} for t in STEPS.get(key, ())]}
    return {"hash": "cardboard " + name, "version": "2.1.27", "width": 260.0, "height": 340.0, "extras": 0, "bones": bones,
            "ik": [], "slots": slots, "skin": skin, "skins": [],
            "events": [{"name": "step", "int": 0, "float": 0.0, "string": ""}] if name in STEPS else [],
            "animations": [animation(k, v) for k, v in animations.items()]}


# ---- preview

def render(skel, animation, time, pictures, size=(520, 520), feet=(240, 470), back=(92, 88, 96, 255)):
    """Draw a pose from the skeleton that was written, not from the tables above."""
    moves = {e["index"]: e["timelines"] for e in next(a for a in skel["animations"] if a["name"] == animation)["bones"]}

    def value(frames, key):
        before = [f for f in frames if f["time"] <= time + 1e-6][-1]
        after = next((f for f in frames if f["time"] > time + 1e-6), before)
        part = (time - before["time"]) / (after["time"] - before["time"]) if after is not before else 0
        return before[key] + (after[key] - before[key]) * part
    world = []
    for i, b in enumerate(skel["bones"]):
        x, y, r = b["x"], b["y"], b["rotation"]
        for t in moves.get(i, ()):
            if t["type"] == spine.ROTATE:
                r += value(t["frames"], "angle")
            else:
                x, y = x + value(t["frames"], "x"), y + value(t["frames"], "y")
        if b["parent"]:
            px, py, pr = world[b["parent"] - 1]
            c, s = math.cos(math.radians(pr)), math.sin(math.radians(pr))
            x, y, r = px + x * c - y * s, py + x * s + y * c, pr + r
        world.append((x, y, r))
    canvas = Image.new("RGBA", size, back)
    for slot, entry in zip(skel["slots"], skel["skin"]):
        a, image = entry["attachments"][0], pictures[slot["attachment"]]
        x, y, r = world[slot["bone"]]
        c, s = math.cos(math.radians(r)), math.sin(math.radians(r))
        turned_image = image.rotate(r + a["rotation"], expand=True, resample=Image.BICUBIC)
        place = (round(feet[0] + x + a["x"] * c - a["y"] * s - turned_image.width / 2),
                 round(feet[1] - y - a["x"] * s - a["y"] * c - turned_image.height / 2))
        layer = Image.new("RGBA", size)
        layer.paste(turned_image, place)
        rest = ImageChops.invert(layer.getchannel("A"))
        dimmed = Image.merge("RGBA", [ImageChops.multiply(ch, rest) for ch in canvas.split()])
        canvas = ImageChops.add(dimmed, layer)
    return canvas


def main(preview=None):
    os.makedirs(os.path.join(OUT, "anim"), exist_ok=True)
    pictures = parts()
    shots = []
    for name, animations in ANIMATIONS.items():
        stem = os.path.join(OUT, "anim", "crusader.sprite." + name)
        data = spine.write(skeleton(name, animations))
        sheet, atlas = pack(pictures, os.path.basename(stem) + ".png")
        sheet.save(stem + ".png", optimize=True)
        with open(stem + ".atlas", "w", encoding="utf-8", newline="\n") as f:
            f.write(atlas)
        with open(stem + ".skel", "wb") as f:
            f.write(data)
        if preview:
            shots += [(f"{k} {t:.2f}", render(spine.read(data), k, t, pictures)) for k, poses in animations.items()
                      for t in sorted({poses[0][0], poses[len(poses) // 2][0]})]
    portrait = render(skeleton("idle", ANIMATIONS["idle"]), "idle", 0, pictures).crop((160, 90, 340, 270)).resize((85, 85), Image.LANCZOS)
    portrait.save(os.path.join(OUT, "crusader_portrait_roster.png"), optimize=True)
    if preview:
        os.makedirs(preview, exist_ok=True)
        wide = 6
        page = Image.new("RGB", (wide * 260, -(-len(shots) // wide) * 275), "white")
        for i, (title, shot) in enumerate(shots):
            page.paste(shot.convert("RGB").resize((260, 260)), (i % wide * 260, i // wide * 275 + 15))
            ImageDraw.Draw(page).text((i % wide * 260 + 4, i // wide * 275 + 1), title, fill="black")
        page.save(os.path.join(preview, "poses.png"))
        shots[0][1].save(os.path.join(preview, "idle.png"))


if __name__ == "__main__":
    main(*sys.argv[1:2])
