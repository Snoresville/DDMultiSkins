"""The example skin: skeletons the game can read, which match their pictures."""
import glob
import os
import re
import struct
import sys

from common import REPO, check, finish

sys.path.insert(0, os.path.join(REPO, "demo"))
import spine_skel  # noqa: E402

SKIN = os.path.join(REPO, "mod", "heroes", "crusader", "zz_paper_crusader_A")
FX = {"fxchest", "fxdot", "fxhead", "fxskill"}
NAMES = "afflicted attack_banner attack_charge attack_heal attack_scroll attack_stun attack_sword camp combat defend heroic idle investigate walk".split()


def strings(value):
    if isinstance(value, dict):
        value = value.values()
    return [value] if isinstance(value, str) else [s for v in value for s in strings(v)] if hasattr(value, "__iter__") else []


files = sorted(glob.glob(os.path.join(SKIN, "anim", "*.skel")))
check("every pose of the crusader is there", [os.path.basename(f).split(".")[2] for f in files], NAMES)
for path in files:
    name = os.path.basename(path).split(".")[2]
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
    if not FX <= set(bones) or any(b["parent"] > i for i, b in enumerate(skel["bones"])):
        wrong.append("bones")
    if [a["name"] for a in skel["animations"]] != (["death", "defend"] if name == "defend" else [name]):
        wrong.append("animations")
    if any(s["bone"] >= len(bones) or s["attachment"] not in used for s in skel["slots"]):
        wrong.append("slots")
    check(f"{name} is sound", wrong, [])
finish()
