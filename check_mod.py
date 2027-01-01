#!/usr/bin/env python3
"""Check a mod folder before playing: what it adds, and what will not work.

    python3 check_mod.py                    every installed mod, also from the Workshop
    python3 check_mod.py mod SnoresLewds    a folder, or a name inside mods/
    python3 check_mod.py --llm mod          one line per problem, for scripts and LLMs

It only reads files. The exit code is 1 when there are errors, 0 otherwise.
"""
import argparse
import contextlib
import glob
import json
import os
import re
import sys

import launch_dd as launcher

KINDS = ("heroes", "monsters")
PARTS = ("anim", "fx", "icons_equip", "ui")
# The lines in the game's own art files
ART_LINES = ("skill", "combat_skill", "riposte_skill", "defending_area_pos_offset", "commonfx", "weapon", "armour", "rendering",
             "act_out_display", "combat_move_skill", "audio_modifier", "battle_stage", "captor_full", "display_modifier",
             "health_bar", "shape_shifter")
# Hero skins are found by the game itself, with this pattern: (.*)<class>_([A-Z])/
SKIN_NAME = r".*%s_[A-Z]$"


def listing(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def files(folder, ending=""):
    return [f for f in listing(folder) if f.endswith(ending) and os.path.isfile(os.path.join(folder, f))]


def pose(name):
    """attack_sword from crusader.sprite.attack_sword.skel"""
    return re.sub(r"\.(skel|atlas|png)$", "", name).split(".sprite.")[-1]


def read(path):
    with open(path, "rb") as f:
        return f.read()


def some(names):
    names = list(names)
    return ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")


def atlas_pages(path):
    """(picture names, region names) of an .atlas."""
    lines = read(path).decode("utf-8-sig", "replace").splitlines()
    pages = [line.strip() for line, after in zip(lines, lines[1:]) if after.startswith("size:")]
    regions = [line.strip() for line, after in zip(lines, lines[1:]) if after.startswith("  rotate:")]
    return pages, regions


class Checker:
    def __init__(self, mod, game_dir):
        self.mod = mod
        self.game = launcher.data_roots(game_dir) if game_dir else []
        self.own = launcher.data_roots(mod)
        self.others = [d for other in (launcher.mod_roots(game_dir) if game_dir else [])
                       if os.path.realpath(other) != os.path.realpath(mod) for d in launcher.data_roots(other)]
        self.problems = []  # (level, path inside the mod, message)
        self.notes = []
        self.skins = []     # (kind, class, folder, summary)
        self.classes = {}   # (kind, class) -> what the mod replaces for the whole class
        self.camping = None # camping skill id -> classes that have it
        self.towns = []
        self.variants = []  # (file it stands in for, [variant, ...])
        self.used = []      # files the launcher or the game takes from the mod's skins

    def error(self, path, message, compared=False):
        """compared: this can only be said next to the game's files."""
        if compared and not self.game:
            return
        self.problems.append(("ERROR", self.inside(path), message))

    def warn(self, path, message, compared=False):
        if compared and not self.game:
            return
        self.problems.append(("WARNING", self.inside(path), message))

    def inside(self, path):
        return os.path.relpath(path, self.mod).replace(os.sep, "/")

    # ---- the class a skin belongs to
    def class_dirs(self, kind, cls, others=False):
        roots = self.own + self.game + (self.others if others else [])
        return [d for d in (os.path.join(r, kind, cls) for r in roots) if os.path.isdir(d)]

    def class_poses(self, kind, cls, part, others=False):
        """pose -> .skel path, of the skeletons every skin of the class can use."""
        found = {}
        for d in self.class_dirs(kind, cls, others):
            for f in files(os.path.join(d, part), ".skel"):
                found.setdefault(pose(f), os.path.join(d, part, f))
        return found

    def is_class(self, kind, cls):
        return any(files(d, ".info.darkest") or glob.glob(os.path.join(glob.escape(d), "*", "*.info.darkest"))
                   for d in self.class_dirs(kind, cls, others=True))

    def skill_ids(self, kind, cls, roots):
        """(skills, ripostes) the class has in the given folders."""
        skills, ripostes = set(), set()
        for r in roots:
            d = os.path.join(glob.escape(os.path.join(r, kind, cls)))
            for path in glob.glob(d + "/*.darkest") + glob.glob(d + "/*/*.info.darkest"):
                if not path.endswith((".info.darkest", ".override.darkest")):
                    continue
                text = read(path).decode("utf-8-sig", "replace")
                for line, i in re.findall(r'^\s*(skill|combat_skill|riposte_skill):.*?\.id\s+"?([^\s"]+)', text, re.M):
                    (ripostes if line == "riposte_skill" else skills).add(i)
        return skills, ripostes

    def game_anims(self, kind, cls):
        """(table, skill, animation) in the game's own art files. Some name one that does not exist."""
        found = set()
        for r in self.game:
            for path in glob.glob(os.path.join(glob.escape(os.path.join(r, kind, cls)), "**", "*.art.darkest"), recursive=True):
                art = launcher.read_skin_art(os.path.dirname(path), os.path.basename(path))
                found |= {(table, i, v["names"][0]) for table in ("skills", "ripostes") for i, v in art[table].items()}
        return found

    def camping_skills(self):
        if self.camping is None:
            self.camping = {}
            for root in self.own + self.game + self.others:
                for path in glob.glob(os.path.join(glob.escape(root), "raid", "camping", "*camping_skills.json")):
                    try:
                        for skill in json.loads(read(path).decode("utf-8-sig", "replace"))["skills"]:
                            self.camping.setdefault(skill["id"], set()).update(skill.get("hero_classes", []))
                    except (ValueError, KeyError, TypeError):
                        continue  # the game is less strict than JSON
        return self.camping

    def check_camping(self, folder, cls):
        """A hero skin's own camping skill icons. Returns how many can be used."""
        skills, used = self.camping_skills(), 0
        for name in files(folder):
            path = os.path.join(folder, name)
            m = re.match(r"camp_skill_(.+)\.png$", name)
            if not name.endswith(".png"):
                continue
            if not m:
                self.warn(path, "not used, the file must be called camp_skill_<skill>.png")
            elif launcher._png_size(path) is None:
                self.error(path, "not a PNG picture")
            elif skills and m[1] not in skills:
                self.warn(path, f"not used, there is no camping skill called {m[1]}", compared=True)
            elif skills and cls not in skills[m[1]]:
                self.warn(path, f"not used, {cls} does not have the camping skill {m[1]}", compared=True)
            else:
                used += 1
        return used

    # ---- files
    def check_sprites(self, folder, kind, cls, part):
        """A folder of .skel/.atlas/.png sets. In a skin, a set must be complete."""
        names = {ext: {f[:-len(ext)] for f in files(folder, ext)} for ext in (".skel", ".atlas", ".png")}
        for f in files(folder, ".png"):
            if launcher._png_size(os.path.join(folder, f)) is None:
                self.error(os.path.join(folder, f), "not a PNG picture")
        lone = sorted(names[".skel"] - names[".atlas"])
        if lone:
            self.error(folder, ".skel without its .atlas, cannot be loaded: " + some(map(pose, lone)))
        lone = sorted(names[".atlas"] - names[".skel"])
        if lone:
            self.warn(folder, ".atlas without its .skel, not used: " + some(map(pose, lone)))
        for name in sorted(names[".skel"] & names[".atlas"]):
            pages, regions = atlas_pages(os.path.join(folder, name + ".atlas"))
            missing = [p for p in pages if not os.path.isfile(os.path.join(folder, p))]
            if not pages:
                self.error(os.path.join(folder, name + ".atlas"), "names no picture")
            elif missing:
                self.error(os.path.join(folder, name + ".atlas"), "its picture is missing: " + some(missing))
            skel = read(os.path.join(folder, name + ".skel"))
            if regions and not any(r.encode() in skel for r in regions):
                self.warn(os.path.join(folder, name + ".atlas"), "shares no part names with its .skel, they may not belong together")
        return names

    def check_skin(self, root, kind, cls, name):
        folder = os.path.join(root, kind, cls, name)
        in_dlc = root != self.mod
        art_name = cls + ".art.darkest"
        art_files = files(folder, ".art.darkest")
        anim, fx = os.path.join(folder, "anim"), os.path.join(folder, "fx")
        gameplay = [f for f in art_files + files(folder, ".info.darkest") if f != art_name or name == cls]
        if kind == "monsters" and gameplay:
            # One of the game's own variants, with its own skills. Those have no pictures in anim/.
            if files(anim, ".png"):
                self.error(folder, "not used as a skin, these files make it a gameplay variant: " + some(gameplay)
                           + f" (a skin's art file is called {art_name}, and it has no .info.darkest)")
            return
        if not files(anim):
            loose = [f for f in files(folder, ".png") if f.startswith(cls + ".sprite.")]
            if loose:
                self.error(folder, "not used, these pictures must be in an anim/ folder inside it: " + some(pose(f[:-4]) for f in loose))
            elif art_files:
                self.warn(folder, "has an art file but no pictures in anim/, so it is not a skin")
            return
        if kind == "heroes" and not re.match(SKIN_NAME % re.escape(cls), name):
            self.error(folder, f"the game will not find this skin: the folder name must end with {cls}_ and one capital letter")
        if not files(anim, ".png"):
            self.error(anim, "has no pictures")

        sets = self.check_sprites(anim, kind, cls, "anim")
        unmapped, _, reshaped = launcher.picture_faults(anim, kind, cls, self.game + self.own)
        if unmapped:
            self.warn(anim, "will look stretched, needs its own .atlas and .skel: " + some(unmapped))
        if reshaped:
            self.warn(anim, "will look stretched, .png and .atlas do not match (export them together): " + some(reshaped))
        effects = self.check_sprites(fx, kind, cls, "fx") if os.path.isdir(fx) else {".skel": set(), ".atlas": set(), ".png": set()}
        lone = effects[".png"] - effects[".skel"] - effects[".atlas"]
        lone = sorted(p for p in lone if not any(
            p + ".png" in atlas_pages(os.path.join(fx, a + ".atlas"))[0] for a in effects[".atlas"]))
        # A picture alone is enough if it fits a skeleton of the class.
        roots = {"own": self.own, "": self.game, "others": self.others}
        lone = [p for p in lone if launcher.effect_source(
            os.path.join(fx, p + ".png"), launcher.effect_sizes(roots, kind, cls, p), "own") is None]
        if lone:
            self.warn(fx, "not used, does not fit the class's effect: add its .skel and .atlas: " + some(map(pose, lone)), compared=True)

        # Compared with the class: all pictures there, no names the class never plays.
        known = self.class_poses(kind, cls, "anim") or self.class_poses(kind, cls, "anim", others=True)
        has_art = art_name in art_files
        if not known:
            if not self.is_class(kind, cls):
                self.warn(folder, f"no {kind[:-1] if kind == 'monsters' else 'hero'} called {cls} in the game or an installed mod", compared=True)
        without = []
        if known:
            pictures = {pose(n) for n in sets[".png"]}
            without = sorted(set(known) - pictures - {pose(n) for n in sets[".skel"]})
            extra = sorted((pictures | {pose(n) for n in sets[".skel"]}) - set(known))
            pages = {pose(p) for n in sets[".atlas"] for p in atlas_pages(os.path.join(anim, n + ".atlas"))[0]}
            extra = [e for e in extra if not (e in pages and e not in {pose(n) for n in sets[".skel"]})]
            if extra and not has_art:
                self.warn(anim, "not used, the class has no such animation (a new one needs an art file): " + some(extra), compared=True)
        if art_files and not has_art:
            self.warn(os.path.join(folder, art_files[0]), "ignored, it must be called " + art_name)
        art = self.check_art(os.path.join(folder, art_name), kind, cls, in_dlc) if has_art else None
        if art:  # an attack is not missed when the skin plays another one for all its skills
            used = self.game_anims(kind, cls)
            shown = {v["names"][0] for table in ("skills", "ripostes") for v in art[table].values()}
            skills = {p: [(table, i) for table, i, name in used if name == p] for p in without}
            without = [p for p in without if p in shown or not skills[p] or any(i not in art[table] for table, i in skills[p])]
        if without:
            self.warn(anim, "has no picture for: " + some(without), compared=True)
        if in_dlc and kind == "monsters":
            self.error(folder, "the launcher does not look for monster skins inside dlc/: move it to monsters/ in the mod")

        summary = [plural(len(sets[".png"]), "picture")]
        for label, count in (("own skeleton", len(sets[".skel"] & sets[".atlas"])),
                             ("effect", len(effects[".skel"] & effects[".atlas"]))):
            if count:
                summary.append(plural(count, label))
        if kind == "heroes":
            icons = [f for f in files(folder, ".png") if f.startswith(cls + ".ability.")]
            for label, count in (("skill icon", len(icons)), ("equipment icon", len(files(os.path.join(folder, "icons_equip"), ".png")))):
                if count:
                    summary.append(plural(count, label))
            count = self.check_camping(os.path.join(folder, "camping"), cls)
            if count:
                summary.append(plural(count, "camping icon"))
            if os.path.isfile(os.path.join(folder, cls + "_guild_header.png")):
                summary.append("guild header")
        if art:
            summary.append(f"art file ({plural(len(art['skills']), 'skill')}, {plural(len(art['ripostes']), 'riposte')})")
        inside = os.path.relpath(folder, root)
        replaced = any(os.path.isdir(os.path.join(g, inside)) for g in self.game)
        self.skins.append((kind, cls, name, "replaces the game's" if replaced else "added", ", ".join(summary)))
        self.used += [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs
                      if f.endswith((".png", ".skel", ".atlas"))]

    def check_art(self, path, kind, cls, in_dlc):
        folder = os.path.dirname(path)
        art = launcher.read_skin_art(folder, os.path.basename(path))
        for problem in launcher.art_mistakes.get(path, []):
            self.error(path, problem)
        if in_dlc:
            self.error(path, "the launcher does not look for art files inside dlc/: move the skin to " + kind + "/ in the mod")
        lines = re.findall(r"^\s*(skill|combat_skill|riposte_skill):(.*)$", read(path).decode("utf-8-sig", "replace"), re.M)
        seen = set()
        for line, rest in lines:
            m = re.search(r'\.id\s+"?([^\s".]+)', rest.split("//")[0])
            if not m:
                self.error(path, f"a {line}: line has no .id")
            elif (line == "riposte_skill", m[1]) in seen:
                self.warn(path, f"{line} {m[1]} is listed twice, the last line is used")
            else:
                seen.add((line == "riposte_skill", m[1]))
        known = "|".join(ART_LINES)
        for line in read(path).decode("utf-8-sig", "replace").splitlines():
            if re.match(r"\s*[^\s/]", line) and not re.match(rf"\s*({known}):", line):
                self.warn(path, "ignored, it must start with a known word and a colon: " + line.strip()[:60])
        if not lines and art["defend"] is None:
            self.warn(path, "changes nothing: no " + ("combat_skill:" if kind == "heroes" else "skill:") + " or riposte_skill: lines")

        near, far = self.skill_ids(kind, cls, self.own + self.game), None
        skeletons = {part: {**self.class_poses(kind, cls, part, others=True),
                            **{pose(f): os.path.join(folder, part, f) for f in files(os.path.join(folder, part), ".skel")}}
                     for part in ("anim", "fx")}
        contents = {}

        def exists(name, part):
            if name in skeletons[part]:
                return True
            # A skeleton can hold several animations, under names its file does not have.
            if part not in contents:
                contents[part] = b"\0".join(read(p) for p in skeletons[part].values())
            return name.encode() in contents[part]

        def shared(name):
            return any(os.path.isfile(os.path.join(r, "fx", name, name + ".sprite.skel"))
                       for r in self.own + self.game + self.others)

        for index, (table, label) in enumerate((("skills", "skill"), ("ripostes", "riposte_skill"))):
            for i, values in art[table].items():
                if i not in near[index]:
                    far = far or self.skill_ids(kind, cls, self.others)
                    if i in far[index]:
                        self.notes.append(f"{self.inside(path)}: {label} {i} only exists with another installed mod enabled")
                    elif near[0] or far[0]:
                        self.error(path, f"{cls} has no {label} called {i}", compared=True)
                names = dict(zip(launcher.SKILL_ART_NAMES, values["names"]))
                if not names["anim"]:
                    self.warn(path, f"{label} {i} has no .anim, so no animation will play")
                elif skeletons["anim"] and not exists(names["anim"], "anim") and (table, i, names["anim"]) not in self.game_anims(kind, cls):
                    self.error(path, f"{label} {i}: no animation called {names['anim']}", compared=True)
                if names["fx"] and not exists(names["fx"], "fx"):
                    self.error(path, f"{label} {i}: no effect called {names['fx']}", compared=True)
                for field in launcher.SKILL_ART_NAMES[2:]:
                    if names[field] and not exists(names[field], "fx") and not shared(names[field]):
                        self.error(path, f"{label} {i}: no effect called {names[field]} (.{field})", compared=True)
        self.used.append(path)
        return art

    # ---- the whole mod
    def check_class(self, root, kind, cls):
        """Files directly in the class's folder replace the class for every skin."""
        folder = os.path.join(root, kind, cls)
        found = []
        for part in PARTS[:2]:
            sub = os.path.join(folder, part)
            count = len(files(sub, ".skel"))
            if count:
                found.append(f"{count} {'skeletons' if part == 'anim' else 'effects'}")
            # The other half of a set can come from the game.
            have = {f for d in self.class_dirs(kind, cls, others=True) for f in files(os.path.join(d, part))}
            stray = [f for f in files(sub, ".skel") if not f.startswith(cls + ".sprite.")]
            if stray:
                self.warn(sub, f"not used, the file name must start with {cls}.sprite.: " + some(stray))
            lone = [f for f in files(sub, ".skel") if f not in stray and f[:-5] + ".atlas" not in have]
            if lone:
                self.error(sub, ".skel without its .atlas, cannot be loaded: " + some(map(pose, lone)))
        for ending, label in ((".info.darkest", "stats and skills"), (".art.darkest", "art file")):
            if files(folder, ending):
                found.append(label)
        if found:
            self.classes[(kind, cls)] = found

    def check_towns(self):
        town = os.path.join(self.mod, "campaign", "town")
        places = [(b, os.path.join(town, "buildings", b)) for b in listing(os.path.join(town, "buildings"))]
        for npc, folder in places + [(place, os.path.join(town, place)) for place in ("provision", "activity_log")]:
            for sub in listing(folder):
                look, someone = set(files(os.path.join(folder, sub))), False
                for who, pictures in launcher.town_people(npc).items():
                    button = launcher.TOWN_PEOPLE.get(who, {}).get("button")
                    if look.issuperset(pictures):
                        self.towns.append(f"{who}: {sub}")
                        if button and button not in look:
                            self.warn(os.path.join(folder, sub), f"has no {button}, the button that switches to {who} shows the original")
                    elif look & set(pictures):
                        self.error(os.path.join(folder, sub), "not used: needs both " + " and ".join(pictures))
                    someone = someone or bool(look & {*pictures, button})
                if not someone and any(f.endswith(("character.png", "activitylog_bg.png")) for _, _, fs in os.walk(os.path.join(folder, sub)) for f in fs):
                    self.warn(os.path.join(folder, sub), "not used: the pictures of a look must be directly in this folder, named like the originals")

    def curio_files(self):
        """Curio name -> name of the files it is drawn with, which can be another curio's."""
        found = {}
        for root in self.others + self.game + self.own:
            for path in glob.glob(os.path.join(glob.escape(root), "curios", "**", "*curio_props.csv"), recursive=True):
                for line in read(path).decode("utf-8-sig", "replace").splitlines()[1:]:
                    cells = [c.strip() for c in line.split(",")]
                    if len(cells) > 1 and cells[0] and cells[1]:
                        found[cells[0]] = cells[1]
        return found

    def check_variants(self):
        """Random looks for props, the campfire and item icons."""
        found = launcher.mod_variants(self.mod)
        roots = self.own + self.game + self.others
        curios = self.curio_files() if found["props"] else {}
        for key, folders in found["props"].items():
            name = os.path.basename(key)[:-5]
            drawn = curios.get(name, name)
            if "/curios/" in key and drawn != name and name not in curios.values():
                self.error(os.path.join(self.mod, os.path.dirname(key)), f"not used, the game draws {name} with the files of {drawn}: "
                           f"move the variants to props/shared/curios/{drawn}/ and name the files after it")
            original = next((p for p in (os.path.join(r, key) for r in roots) if os.path.isfile(p)), None)
            if not original:
                self.warn(os.path.join(self.mod, os.path.dirname(key)), f"no {name}.skel to stand in for, in the game or an installed mod", compared=True)
            size = launcher._atlas_size(original[:-5] + ".atlas") if original else None
            for folder in (os.path.join(self.mod, f) for f in folders):
                self.check_sprites(folder, "props", name, "")
                picture = os.path.join(folder, name + ".png")
                have = launcher._png_size(picture)
                own = os.path.isfile(picture[:-4] + ".skel") and os.path.isfile(picture[:-4] + ".atlas")
                size_of = launcher._atlas_size(picture[:-4] + ".atlas") if own else size
                if have and size_of and not launcher._fits(have, size_of):
                    self.warn(picture, "will look stretched, .png and .atlas do not match (export them together)" if own else
                              "will look stretched, needs its own .atlas and .skel")
                self.used += [os.path.join(folder, f) for f in files(folder) if f.endswith((".png", ".skel", ".atlas"))]
            self.variants.append((key, [os.path.basename(f) for f in folders]))
        for key, pictures in found["images"].items():
            original = next((p for p in (os.path.join(r, key) for r in roots) if os.path.isfile(p)), None)
            size = launcher._png_size(original) if original else None
            if not original:
                self.warn(os.path.join(self.mod, key[:-4]), "no picture of that name to stand in for, in the game or an installed mod", compared=True)
            for path in (os.path.join(self.mod, p) for p in pictures):
                have = launcher._png_size(path)
                if have is None:
                    self.error(path, "not a PNG picture")
                elif size and not launcher._fits(have, size):
                    self.warn(path, f"another shape than the original ({have[0]}x{have[1]}, not {size[0]}x{size[1]}), it may look stretched")
                self.used.append(path)
            self.variants.append((key, [os.path.basename(p) for p in pictures]))
        # Folders that were probably meant to be variants.
        for kind in ("curios", "obstacles", "traps"):
            for folder in sorted(glob.glob(os.path.join(glob.escape(self.mod), "props", "shared", kind, "*", "*", ""))):
                name = os.path.basename(os.path.dirname(os.path.dirname(folder)))
                if files(folder, ".png") and not any(os.path.isfile(os.path.join(folder, name + e)) for e in (".png", ".skel")):
                    self.warn(folder, f"not used, the files must be called {name}.png, {name}.skel and {name}.atlas")

    def check_modfiles(self):
        path = os.path.join(self.mod, "modfiles.txt")
        if not os.path.isfile(path):
            return
        listed = {line.rsplit(" ", 1)[0].replace("\\", "/") for line in read(path).decode("utf-8-sig", "replace").splitlines()}
        missing = [f for f in map(self.inside, self.used) if f not in listed and not f.endswith(".art.darkest")]
        for folder in sorted({os.path.dirname(f) for f in missing}):
            names = [os.path.basename(f) for f in missing if os.path.dirname(f) == folder]
            fallback = [n for n in names if any(os.path.isfile(os.path.join(g, folder, n)) for g in self.game)]
            lost = [n for n in names if n not in fallback]
            if lost:
                self.error(os.path.join(self.mod, folder), "not listed in modfiles.txt, so the game does not see: " + some(lost))
            if fallback:
                self.warn(os.path.join(self.mod, folder), "not listed in modfiles.txt, so the game uses its own: " + some(fallback))

    def check_layout(self):
        """Folders where the game and the launcher do not look."""
        if not any(os.path.isfile(os.path.join(self.mod, "project" + end)) for end in (".xml", ".json")):
            self.error(self.mod, "no project.xml, so the game does not know this mod")
        meant = {"hero": "heroes", "monster": "monsters"}
        for depth, names in ((1, KINDS), (4, PARTS + ("camping",))):
            for root in self.own:
                for path in glob.glob(os.path.join(glob.escape(root), *["*"] * depth, "")):
                    name = os.path.basename(path.rstrip("/\\"))
                    right = meant.get(name.lower(), name.lower()) if depth == 1 else name.lower()
                    kind = os.path.relpath(path, root).split(os.sep)[0].lower()
                    if right in names and right != name and (depth == 1 or meant.get(kind, kind) in KINDS):
                        self.error(path, f"must be called {right}")
        if not (self.skins or self.classes or self.towns or self.variants):
            for depth in (1, 2):
                for path in glob.glob(os.path.join(glob.escape(self.mod), *["*"] * depth, "")):
                    inside = [k for k in KINDS if os.path.isdir(os.path.join(path, k))]
                    if inside and path.rstrip("/\\") not in self.own:
                        self.error(path, f"{' and '.join(k + '/' for k in inside)} must be in the mod's own folder, not in a folder inside it")

    def run(self):
        for root in self.own:
            for kind in KINDS:
                for cls in listing(os.path.join(root, kind)):
                    folder = os.path.join(root, kind, cls)
                    if not os.path.isdir(folder):
                        continue
                    self.check_class(root, kind, cls)
                    for name in listing(folder):
                        if name not in PARTS and os.path.isdir(os.path.join(folder, name)):
                            self.check_skin(root, kind, cls, name)
        self.check_towns()
        self.check_variants()
        self.check_modfiles()
        self.check_layout()
        self.problems.sort(key=lambda p: (p[0] != "ERROR", p[1]))
        return self


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")


def report(c):
    print(f"\n{'=' * 78}\n{os.path.basename(os.path.normpath(c.mod))}  ({c.mod})\n{'=' * 78}")
    for kind in KINDS:
        rows = [s for s in c.skins if s[0] == kind]
        if not rows:
            continue
        print(f"\n{kind.capitalize()}: {plural(len(rows), 'skin')}")
        for cls in dict.fromkeys(s[1] for s in rows):
            print(f"  {cls}")
            for _, _, name, state, summary in (s for s in rows if s[1] == cls):
                print(f"    {name}  [{state}]  {summary}")
    if c.classes:
        print("\nReplaced or added for the whole class, whatever the skin")
        for (kind, cls), found in c.classes.items():
            print(f"  {kind}/{cls}: {', '.join(found)}")
    if c.towns:
        print("\nTown characters\n  " + "\n  ".join(c.towns))
    if c.variants:
        print("\nRandom looks")
        for key, names in c.variants:
            print(f"  {key}: {some(names)}")
    if not c.skins and not c.towns and not c.variants:
        print("\nNothing for the launcher: no skins, town characters or random looks.")
    for level, title in (("ERROR", "Errors: these do not work"), ("WARNING", "Warnings: check these")):
        rows = [p for p in c.problems if p[0] == level]
        if rows:
            print(f"\n{title}")
            for path in dict.fromkeys(p[1] for p in rows):
                print(f"  {path}")
                for message in (p[2] for p in rows if p[1] == path):
                    print(f"    - {message}")
    if c.notes:
        print("\nNotes\n  " + "\n  ".join(c.notes))
    errors = sum(p[0] == "ERROR" for p in c.problems)
    print("\n" + (f"{plural(errors, 'error')}, {plural(len(c.problems) - errors, 'warning')}" if c.problems else "No problems found"))


def report_llm(checkers):
    """OK, or FAIL/WARN and one tab-separated line per problem."""
    rows = [(level, os.path.basename(os.path.normpath(c.mod)) + "/" + path, message)
            for c in checkers for level, path, message in c.problems]
    errors = sum(r[0] == "ERROR" for r in rows)
    print(f"{'FAIL' if errors else 'WARN' if rows else 'OK'} mods={len(checkers)} "
          f"skins={sum(len(c.skins) for c in checkers)} errors={errors} warnings={len(rows) - errors}")
    for row in rows:
        print("\t".join(row))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mods", nargs="*", metavar="MOD", help="mod folder, or its name inside the game's mods/")
    parser.add_argument("--llm", action="store_true", help="only OK, or one line per problem")
    args = parser.parse_args(argv)
    with contextlib.redirect_stdout(sys.stderr):  # keep the launcher's messages out of the result
        game = launcher.resolve_game_path(launcher.load_settings())
    game_dir = launcher.game_dir_for(game) if game and os.path.exists(game) else None
    if game_dir is None:
        print("WARNING: game not found, so only the mod itself is checked, not whether it fits the game", file=sys.stderr)
    installed = os.path.join(game_dir, "mods") if game_dir else ""
    mods = args.mods or (launcher.mod_roots(game_dir) if game_dir else [])
    folders = [m if os.path.isdir(m) else os.path.join(installed, m) for m in mods]
    for given, folder in zip(mods, folders):
        if not os.path.isdir(folder):
            print(f"ERROR: this is not a mod's folder: {given}" +
                  (". Unpack it first" if given.lower().endswith((".zip", ".7z", ".rar", ".gz")) else ""), file=sys.stderr)
            return 2
    if not folders:
        print("ERROR: no mods found, give a mod folder", file=sys.stderr)
        return 2
    checkers = [Checker(os.path.abspath(f), game_dir).run() for f in folders]
    if args.llm:
        report_llm(checkers)
    else:
        for c in checkers:
            report(c)
    return 1 if any(p[0] == "ERROR" for c in checkers for p in c.problems) else 0


if __name__ == "__main__":
    sys.exit(main())
