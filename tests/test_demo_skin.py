"""The test mod mod/: skeletons the game can read, which match their pictures, and nothing of the game or of others."""
import glob
import os
import re
import struct
import sys
import tempfile
import zipfile

from common import REPO, check, finish

sys.path.insert(0, os.path.join(REPO, "demo"))
import spine_skel  # noqa: E402

MOD = os.path.join(REPO, "mod")
HERO = os.path.join(MOD, "heroes", "crusader")
FX = {"fxchest", "fxdot", "fxhead", "fxskill"}
TWO = {"defend": ["death", "defend"], "dead": ["dead", "death"]}
NAMES = "afflicted attack_banner attack_charge attack_heal attack_scroll attack_stun attack_sword camp combat defend heroic idle investigate walk".split()


def strings(value):
    if isinstance(value, dict):
        value = value.values()
    return [value] if isinstance(value, str) else [s for v in value for s in strings(v)] if hasattr(value, "__iter__") else []


for skin, ending, extra in (("zz_paper_crusader_A", "skel", []), ("zz_paper_crusader_B", "skel", ["attack_jump"]), ("zz_crayon_crusader_C", "png", [])):
    found = [os.path.basename(f).split(".")[2] for f in glob.glob(os.path.join(HERO, skin, "anim", "*." + ending))]
    check(f"every pose of {skin} is there", sorted(found), sorted(NAMES + extra))
files = sorted(glob.glob(os.path.join(MOD, "**", "*.skel"), recursive=True))
for path in files:
    name, body = os.path.basename(path)[:-5].split(".sprite.")[-1], os.sep + "anim" + os.sep in path
    prop = os.sep + "props" + os.sep in path
    with open(path, "rb") as f:
        data = f.read()
    skel = spine_skel.read(data)
    with open(path[:-5] + ".atlas", encoding="utf-8") as f:
        atlas = f.read()
    with open(path[:-5] + ".png", "rb") as f:
        size = struct.unpack(">II", f.read(24)[16:])
    regions = {m[0]: tuple(map(int, m[1:])) for m in
               re.findall(r"^(\w+)\n  rotate: false\n  xy: (\d+), (\d+)\n  size: (\d+), (\d+)", atlas, re.M)}
    used = {a["key"]: (a["width"], a["height"]) for s in skel["skin"] for a in s["attachments"]}
    bones = [b["name"] for b in skel["bones"]]
    wrong = []
    if spine_skel.write(skel) != data:
        wrong.append("not the same after reading and writing")
    if max(len(s.encode()) for s in strings(skel)) >= 64:
        wrong.append("a name the game has no room for: buffer too small!")
    if {k: (float(r[2]), float(r[3])) for k, r in regions.items()} != used:
        wrong.append("skeleton and atlas have other pictures")
    if "size: %d,%d" % size not in atlas or any(x + w > size[0] or y + h > size[1] for x, y, w, h in regions.values()):
        wrong.append("the atlas does not fit the picture")
    if not (FX if body else {"fxskill"}) <= set(bones) or any(b["parent"] > i for i, b in enumerate(skel["bones"])):
        wrong.append("bones")
    if [a["name"] for a in skel["animations"]] != (["idle", "investigate", "active"] if prop else TWO.get(name, [name])):
        wrong.append("animations")
    if any(s["bone"] >= len(bones) or s["attachment"] not in used for s in skel["slots"]):
        wrong.append("slots")
    check(f"{os.path.relpath(path, MOD)} is sound", wrong, [])

shown = [os.path.relpath(f, MOD).replace(os.sep, "/") for f in glob.glob(os.path.join(MOD, "**", "*.*"), recursive=True)]
for feature, pattern in {
        "hero effect": r"heroes/.*/fx/.*\.skel", "effect that is only a picture": r"heroes/.*crayon.*/fx/.*\.png", "skill icon": r".*\.ability\.\w+\.png",
        "equipment icon": r".*/icons_equip/eqp_\w+\.png", "guild header": r".*_guild_header\.png", "camping icon": r".*/camping/camp_skill_\w+\.png",
        "hero art file": r"heroes/.*\.art\.darkest", "monster effect": r"monsters/.*/fx/.*\.skel", "monster art file": r"monsters/.*\.art\.darkest",
        "second person": r".*/stage_coach/\w+/comet_hero_recruit_character\.png", "activity log": r".*/activity_log/\w+/activitylog_bg\.png",
        "provisions": r".*/provision/\w+/provision\.character\.png", "prop without skeleton": r"props/.*/crayon/\w+\.png",
        "campfire": r"props/shared/campfire/\w+\.png", "item icon": r"panels/icons_equip/supply/.*\.png"}.items():
    check(f"there is something to test in the game: {feature}", any(re.fullmatch(pattern, f) for f in shown))

# ---- the download
sys.path.insert(0, os.path.join(REPO, "release"))
import build  # noqa: E402
with tempfile.TemporaryDirectory() as build.DIST:
    build.prototype()
    with zipfile.ZipFile(os.path.join(build.DIST, "DDAnimationsUnbound-prototype.zip")) as z:
        names = z.namelist()
check("the download is one mod folder, with all of it and the licence", sorted(names),
      sorted(["ZZPrototype/LICENSE.txt"] + ["ZZPrototype/" + f for f in shown]))
finish()
