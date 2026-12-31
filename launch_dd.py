#!/usr/bin/env python3
"""Launch Darkest Dungeon under Frida with the DDMultiSkins hooks preloaded.

Lifecycles are coupled by default:
  - Ctrl+C / stopping the launcher closes the game it spawned.
  - When the game exits, the launcher exits.

Usage:
    python3 launch_dd.py               # spawn with hooks, coupled lifecycles
    python3 launch_dd.py --attach PID  # attach to a running game (never kills it)
    python3 launch_dd.py --leave-game  # keep the game running when the launcher stops
    python3 launch_dd.py --no-hooks    # spawn bare

Close any running instance first: the game is single-instance and shares saves.
"""
import argparse
import glob
import importlib
import re
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback


def _import_frida():
    """The frida package, or None. Without it, Python takes this repository's frida/ folder for it."""
    try:
        module = importlib.import_module("frida")
        if hasattr(module, "__version__"):
            return module
    except ImportError as e:
        if e.name != "frida":
            print(f"[launcher] Frida cannot be used: {e}", flush=True)
    sys.modules.pop("frida", None)
    importlib.invalidate_caches()
    return None


frida = _import_frida()  # need_frida() gets it when missing; check_mod.py works without
FRIDA_VERSION = "17.32.1"  # the one the hooks were tested with
PACKED = getattr(sys, "frozen", False)  # the downloaded program, made by release/build.py


def _own_folder():
    """Where the program keeps settings, logs and downloads. It stays when the program is replaced."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "DDMultiSkins")


# What the program brings along. Packed, that is a temporary folder which is gone afterwards.
REPO = os.path.join(sys._MEIPASS, "app") if PACKED else os.path.dirname(os.path.abspath(__file__))
OWN = _own_folder() if PACKED else REPO
HOOKS = [
    os.path.join(REPO, "frida", "hero_inplace_skins.js"),
    os.path.join(REPO, "frida", "monster_multiskin.js"),
    os.path.join(REPO, "frida", "town_npc_randomizer.js"),
    os.path.join(REPO, "frida", "random_variants.js"),
    os.path.join(REPO, "frida", "linux_mod_titles.js"),
]
LOG_DIR = os.path.join(OWN, "logs")
LOG_PATH = os.path.join(LOG_DIR, "launcher.log")
SETTINGS_PATH = os.path.join(REPO, "settings.json")
SETTINGS_LOCAL_PATH = os.path.join(OWN, "settings.json" if PACKED else "settings.local.json")
TARGETS_PATH = os.path.join(REPO, "frida", "targets.json")
TARGETS_JS = os.path.join(REPO, "frida", "targets.js")
CLASS_FILES_JS = os.path.join(REPO, "frida", "class_files.js")
SKIN_ART_JS = os.path.join(REPO, "frida", "skin_art.js")
TOOLS_DIR = os.path.join(OWN, "tools")
GADGET_PORT = 27043
GADGET_PORT_COUNT = 32

# Canonical option documentation, also mirrored in settings.json "_options".
OPTION_DOCS = {
    "town_npc_reroll_mode": {
        "default": "on_building_enter",
        "values": {
            "on_building_enter": "Pick a new variant when entering a building or the provision screen, or opening the activity log (default).",
            "on_person_switch": "The same, and in a building with two people (nomad wagon, stage coach) someone you switch away from is picked again for when you come back.",
            "once_per_visit": "Pick variants once per town visit and keep them for the rest of that visit.",
            "every_activation": "Re-roll on every town activation (fires very frequently; for testing).",
        },
    },
    "item_icon_mode": {
        "default": "per_stack",
        "values": {
            "same_for_all": "Every copy of an item shows the same icon, picked when a save is loaded.",
            "per_stack": "Every stack gets its own icon. Merged stacks take the icon of the one they join. Icons are picked again when a save is loaded (default).",
        },
    },
    "game_path": {
        "default": None,
        "description": "Absolute path to the game executable (darkest.bin.x86_64 or Darkest.exe). Leave unset to auto-detect a Steam install; when running from the source, put it in settings.local.json (git-ignored). Windows/Proton (Darkest.exe) loads mod/ content plus the hooks enabled for it in frida/targets.json.",
    },
}

GAME_EXE_NAMES = ("darkest.bin.x86_64", "Darkest.exe")
STEAM_LIBRARY_CANDIDATES = [
    os.path.expanduser("~/.local/share/Steam/steamapps"),
    os.path.expanduser("~/.steam/steam/steamapps"),
    os.path.expanduser("~/Steam/steamapps"),
]

ON_WINDOWS = sys.platform == "win32"
_stop = False
_log_failed = False
_unread = False  # something was printed that the player should see before the window closes
_seen_skins = set()  # skin folders the hooks reported in use, e.g. heroes/crusader/crusader_A


def _handle_signal(signum, frame):
    global _stop
    _stop = True


def _log(line):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:
        global _log_failed
        if not _log_failed:
            _log_failed = True
            print(f"[launcher] WARNING: cannot write the log {LOG_PATH}: {e}", flush=True)


def on_message(message, data):
    if message.get("type") == "send":
        payload = message.get("payload")
        if isinstance(payload, dict):
            skin = payload.get("root") if payload.get("m") == "variation" else \
                payload.get("path") if "monster" in payload else None
            if skin:
                _seen_skins.add(os.path.normpath(skin).replace(os.sep, "/"))
        line = "[hook] " + repr(payload)
        print(line, flush=True)
        _log(line)
    elif message.get("type") == "error":
        line = "[hook error] " + str(message.get("description"))
        print(line, flush=True)
        print(message.get("stack", ""), flush=True)
        _log(line + "\n" + str(message.get("stack", "")))


def need_frida():
    """Import Frida, downloading it into tools/ first if it is missing. False if that fails.

    A folder of its own leaves the user's Python alone, and also works on systems
    that do not let pip install packages for everything.
    """
    global frida
    if frida is not None:
        return True
    folder = os.path.join(TOOLS_DIR, f"python-frida-{FRIDA_VERSION}-{sys.platform}")
    sys.path.append(folder)
    frida = _import_frida()
    if frida is not None:
        return True
    print(f"[launcher] Frida is missing: downloading version {FRIDA_VERSION} into {folder} "
          "(about 60 MB, only once)...", flush=True)
    result = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                             "--only-binary", ":all:", "--upgrade", "--target", folder,
                             f"frida=={FRIDA_VERSION}"])
    if result.returncode == 0:
        importlib.invalidate_caches()
        frida = _import_frida()
        if frida is not None:
            return True
    print("[launcher] ERROR: could not install Frida, see above. If it says \"No module named pip\", "
          "install pip first (python3-pip on most Linux systems). Otherwise try it by hand:\n"
          f"[launcher]   {sys.executable} -m pip install --user frida=={FRIDA_VERSION}", flush=True)
    return False


def mod_roots(game_dir):
    """Folders of every installed mod, local ones first, enabled in the save or not."""
    roots = []
    mods_dir = os.path.join(game_dir, "mods")
    if os.path.isdir(mods_dir):
        for entry in sorted(os.listdir(mods_dir)):
            path = os.path.join(mods_dir, entry)
            if os.path.isdir(path):
                roots.append(path)
    # Steam keeps Workshop content in the same library as the game:
    # <library>/steamapps/common/DarkestDungeon and <library>/steamapps/workshop.
    steamapps = os.path.dirname(os.path.dirname(os.path.abspath(game_dir)))
    workshop = os.path.join(steamapps, "workshop", "content", "262060")
    if os.path.isdir(workshop):
        for entry in sorted(os.listdir(workshop)):
            path = os.path.join(workshop, entry)
            if os.path.isdir(path):
                roots.append(path)
    return roots


def _atlas_size(path):
    """Page size of a single-page .atlas, or None."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            sizes = [line[5:].split(",") for line in f if line.startswith("size:")]
        return (int(sizes[0][0]), int(sizes[0][1])) if len(sizes) == 1 else None
    except (OSError, ValueError, IndexError):
        return None


def _png_size(path):
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        return (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")) \
            if head[:8] == b"\x89PNG\r\n\x1a\n" else None
    except OSError:
        return None


def _fits(png, atlas, slack=0.05):
    """Atlas coordinates are relative, so a rescaled picture fits but a reshaped one
    does not. A few percent, such as trimmed padding, is hard to see in the game."""
    return abs(png[0] * atlas[1] - png[1] * atlas[0]) <= slack * png[1] * atlas[0]


def data_roots(folder):
    """Folders inside the game or a mod that hold heroes/ and monsters/, DLC included."""
    found = [folder]
    for pattern in ("dlc/*", "dlc/*/features/*", "dlc/*/features/*/modes/*"):
        found += sorted(d for d in glob.glob(os.path.join(glob.escape(folder), pattern))
                        if os.path.isdir(os.path.join(d, "heroes")) or os.path.isdir(os.path.join(d, "monsters")))
    return found


def picture_faults(anim, kind, cls, bases):
    """Pictures in a skin's anim/ that do not fit the .atlas they will be drawn with.

    A picture with its own .skel uses the .atlas next to it. Any other picture is
    drawn with the class's map, from one of the bases. Returns three lists of poses:
    not fitting the class's map, .skel without .atlas, not fitting their own .atlas.
    """
    unmapped, no_atlas, reshaped = [], [], []
    for png in sorted(glob.glob(os.path.join(glob.escape(anim), "*.png"))):
        name = os.path.basename(png)[:-4]
        pose, size = name.split(".sprite.")[-1], _png_size(png)
        if size is None:
            continue
        if os.path.isfile(png[:-4] + ".skel"):
            own = _atlas_size(png[:-4] + ".atlas")
            if not os.path.isfile(png[:-4] + ".atlas"):
                no_atlas.append(pose)
            elif own and not _fits(size, own):
                reshaped.append(pose)
            continue
        maps = [_atlas_size(os.path.join(b, kind, cls, "anim", name + ".atlas")) for b in bases]
        maps = [m for m in maps if m]
        if maps and not any(_fits(size, m) for m in maps):
            unmapped.append(pose)
    return unmapped, no_atlas, reshaped


def check_skin_maps(game_dir):
    """Find skin pictures that do not fit the .atlas they will be drawn with, which
    comes from the skin, the game, its DLC or the skin's own mod.
    Returns [(mod folder, skin path inside it, [problem, ...]), ...].
    """
    base = data_roots(game_dir)
    result = []
    for root in mod_roots(game_dir):
        for kind in ("heroes", "monsters"):
            for anim in sorted(glob.glob(os.path.join(glob.escape(root), kind, "*", "*", "anim"))):
                skin = os.path.dirname(anim)
                cls = os.path.basename(os.path.dirname(skin))
                unmapped, no_atlas, reshaped = picture_faults(anim, kind, cls, base + [root])
                problems = []
                if unmapped:
                    problems.append("needs its own .atlas and .skel: " + ", ".join(unmapped))
                if no_atlas:
                    problems.append("has a .skel but no .atlas: " + ", ".join(no_atlas))
                if reshaped:
                    problems.append(".png and .atlas do not match, export them together: " + ", ".join(reshaped))
                if problems:
                    result.append((root, os.path.relpath(skin, root).replace(os.sep, "/"), problems))
    return result


def _version():
    try:
        with open(os.path.join(REPO, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "?"


def _print_block(lines):
    global _unread
    _unread = True
    text = "\n".join(["", "=" * 78] + lines + ["=" * 78, ""])
    print("\033[1;33m" + text + "\033[0m" if sys.stdout.isatty() else text, flush=True)
    _log(text)


def _mod_label(root):
    name = os.path.basename(root)
    return "Workshop item " + name if name.isdigit() else name


def print_skin_summary(skins):
    """Shown before the game starts, so hook messages do not bury it."""
    if not skins:
        return
    lines = [f"  SKIN WARNING: {len(skins)} installed skin(s) may look stretched or sideways, because",
             "  some pictures do not fit the map (.atlas) the game will use for them."]
    for root in dict.fromkeys(skin[0] for skin in skins):
        names = {}
        for _, path, _ in (skin for skin in skins if skin[0] == root):
            _, cls, name = path.split("/")
            names.setdefault(cls, []).append(name)
        lines += ["", "  " + _mod_label(root)]
        lines += [f"    {cls}: " + (", ".join(n) if len(n) <= 3 else f"{len(n)} skins") for cls, n in names.items()]
    lines += ["", "  Details follow when the game closes, for the skins you came across."]
    _print_block(lines)


def print_seen_skin_warnings(skins):
    """Shown last, after the game closed: what is wrong with the skins that were used."""
    seen = [skin for skin in skins if skin[1] in _seen_skins]
    if not seen:
        return
    lines = [f"  SKIN WARNING: {len(seen)} skin(s) used in this session have pictures that do not fit"]
    for root, path, problems in seen:
        lines += ["", f"  {path}  ({_mod_label(root)})"] + ["    - " + problem for problem in problems]
    _print_block(lines)


SKILL_ART_NAMES = ("anim", "fx", "targfx", "targheadfx", "targchestfx",
                   "misstargfx", "misstargheadfx", "misstargchestfx")


def _art_pair(line, key):
    m = re.search(r"\." + key + r"\s+(-?[\d.]+)\s+(-?[\d.]+)", line)
    return [float(m[1]), float(m[2])] if m else [0.0, 0.0]


def read_skin_art(set_dir, name):
    """Read a skin's own <class>.art.darkest.

    A listed skill is taken as a whole, like the game does: a field its line leaves
    out is empty. Skills and lines that are not listed keep the class's values.
    """
    art = {"skills": {}, "ripostes": {}, "defend": None}
    for sub in ("anim", "fx"):
        folder = os.path.join(set_dir, sub)
        art[sub] = sorted(f for f in os.listdir(folder) if f.endswith(".skel")
                          and os.path.isfile(os.path.join(folder, f[:-5] + ".atlas"))) \
            if os.path.isdir(folder) else []
    with open(os.path.join(set_dir, name), encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            line = line.split("//")[0].strip()
            if line.startswith("defending_area_pos_offset:"):
                art["defend"] = _art_pair(line, "offset")
            elif line.startswith(("skill:", "combat_skill:", "riposte_skill:")):
                values = {k: quoted or bare for k, quoted, bare in
                          re.findall(r'\.(\w+)\s+(?:"([^"]*)"|([^\s."]\S*))', line)}
                if values.get("id"):
                    # A riposte can have the id of a normal skill.
                    art["ripostes" if line.startswith("riposte") else "skills"][values["id"]] = {
                        "names": [values.get(k, "")[:63] for k in SKILL_ART_NAMES],
                        "offsets": _art_pair(line, "area_pos_offset") + _art_pair(line, "target_area_pos_offset")}
    return art


def discover_monster_skins(game_dir):
    """Find monster visual-set folders in local mods and Workshop content.

    Returns {class_name: [[skin root, sample file, art], ...]}, paths relative to the
    mod, because the game mounts every enabled mod over its data folder. The hook
    uses the sample file to skip skins whose mod is not enabled in the save.
    Gameplay variants (*.info.darkest / *.art.darkest) are excluded, but a skin may
    hold <class>.art.darkest: its own animations, effects and offsets per skill.
    """
    roots = mod_roots(game_dir)
    found = {}
    for real_root in roots:
        monsters_dir = os.path.join(real_root, "monsters")
        if not os.path.isdir(monsters_dir):
            continue
        for cls in sorted(os.listdir(monsters_dir)):
            cls_dir = os.path.join(monsters_dir, cls)
            if not os.path.isdir(cls_dir):
                continue
            for sub in sorted(os.listdir(cls_dir)):
                set_dir = os.path.join(cls_dir, sub)
                if not os.path.isdir(set_dir) or sub in ("anim", "fx", "ui"):
                    continue
                files = [f for f in os.listdir(set_dir) if os.path.isfile(os.path.join(set_dir, f))]
                own_art = cls + ".art.darkest" if sub != cls else None
                if any(f.endswith((".info.darkest", ".art.darkest")) and f != own_art for f in files):
                    continue
                # Without anim/ textures it is not a skin, for example a mod that
                # only overrides a gameplay variant's tint.png.
                anim_dir = os.path.join(set_dir, "anim")
                pngs = sorted(f for f in os.listdir(anim_dir) if f.endswith(".png")) \
                    if os.path.isdir(anim_dir) else []
                if not pngs:
                    continue
                sample = os.path.relpath(os.path.join(anim_dir, pngs[0]), real_root)
                skin = ["monsters/" + cls + "/" + sub + "/", sample.replace(os.sep, "/"),
                        read_skin_art(set_dir, own_art) if own_art in files else None]
                if skin[0] not in [s[0] for s in found.get(cls, [])]:
                    found.setdefault(cls, []).append(skin)
    return found


def discover_hero_art(game_dir):
    """Find hero skins with their own <class>.art.darkest, in the same form.

    The game finds the skins themselves; it only never reads this file in them.
    """
    found = {}
    for real_root in mod_roots(game_dir):
        for path in sorted(glob.glob(os.path.join(glob.escape(real_root), "heroes", "*", "*", "*.art.darkest"))):
            set_dir, name = os.path.split(path)
            cls = os.path.basename(os.path.dirname(set_dir))
            pngs = sorted(glob.glob(os.path.join(glob.escape(set_dir), "anim", "*.png")))
            if name != cls + ".art.darkest" or not pngs:
                continue
            root = "heroes/" + cls + "/" + os.path.basename(set_dir) + "/"
            if root not in [s[0] for s in found.get(cls, [])]:
                found.setdefault(cls, []).append(
                    [root, root + "anim/" + os.path.basename(pngs[0]), read_skin_art(set_dir, name)])
    return found


def _class_art(cls_dir, name):
    art = read_skin_art(cls_dir, name)
    return {"skills": art["skills"], "ripostes": art["ripostes"], "defend": art["defend"]}


def discover_class_files(game_dir, kind="heroes"):
    """What class_files.js needs to find the files of a class that belong to a skin:

    owners: {class: [mod, ...]}, the mods with skins or skeletons for it.
    sources: {class: {"<mod>/<skin>": source}}, whose skeletons a skin was drawn for when
    its own mod does not say. Only for classes whose skeletons some mod replaces. The
    source is "" for the game or the folder name of a mod. A picture fits the map it was
    drawn for, so it is the one that fits most of the skin's pictures, or None when no one
    fits at least half of them.
    arts: {class: {source: art}}, the class's own art files where some mod replaces it.
    Monsters have one per variant: {"siren_A": {source: art}}.
    lone: {class: {"<mod>/<skin>": {effect: source}}}, effects of which a skin has only the
    picture, and whose skeleton that fits. Those that fit none are left out.
    """
    def maps(roots, cls):
        found = {}
        for root in roots:
            for atlas in glob.glob(os.path.join(glob.escape(root), kind, cls, "anim", "*.atlas")):
                if os.path.isfile(atlas[:-6] + ".skel"):
                    found.setdefault(os.path.basename(atlas)[:-6], _atlas_size(atlas))
        return found

    mods, game = {os.path.basename(root): root for root in reversed(mod_roots(game_dir))}, data_roots(game_dir)
    replaced, owners = {}, {}
    for name, root in mods.items():
        skins = glob.glob(os.path.join(glob.escape(root), kind, "*", "*", "anim", "*.png"))
        for cls in {p.split(os.sep)[-4] for p in skins}:
            owners.setdefault(cls, []).append(name)
        for cls in {p.split(os.sep)[-3] for p in glob.glob(os.path.join(glob.escape(root), kind, "*", "anim", "*.skel"))}:
            replaced.setdefault(cls, {})[name] = maps([root], cls)
            if name not in owners.setdefault(cls, []):
                owners[cls].append(name)
    arts = {}
    where = ("*",) if kind == "heroes" else ("*", "*")
    for name, root in mods.items():
        for path in glob.glob(os.path.join(glob.escape(root), kind, *where, "*.art.darkest")):
            art_dir, file = os.path.split(path)
            owner = os.path.basename(art_dir)  # a class, or a monster's variant
            if file != owner + ".art.darkest":
                continue
            if owner not in arts:
                originals = [d for d in (os.path.join(r, os.path.relpath(art_dir, root)) for r in game) if os.path.isfile(os.path.join(d, file))]
                arts[owner] = {"": _class_art(originals[0], file)} if originals else {}
            arts[owner][name] = _class_art(art_dir, file)
    result = {}
    for cls, by_mod in replaced.items():
        sources = {"": maps(game, cls), **by_mod}  # the game's first: it wins a tie
        for name, root in mods.items():
            for anim in glob.glob(os.path.join(glob.escape(root), kind, cls, "*", "anim")):
                pictures = {os.path.basename(p)[:-4]: _png_size(p) for p in glob.glob(os.path.join(glob.escape(anim), "*.png"))
                            if not os.path.isfile(p[:-4] + ".skel")}
                pictures = {k: v for k, v in pictures.items() if v and k not in by_mod.get(name, {})}
                score = {source: (sum(bool(m.get(k)) and _fits(v, m[k]) for k, v in pictures.items()),
                                  sum(m.get(k) == v for k, v in pictures.items())) for source, m in sources.items()}
                best = max(score, key=score.get)
                if pictures:
                    result.setdefault(cls, {})[name + "/" + os.path.basename(os.path.dirname(anim))] = \
                        best if score[best][0] * 2 >= len(pictures) else None
    lone, bodies = {}, {}
    for name, root in mods.items():
        for fx in glob.glob(os.path.join(glob.escape(root), kind, "*", "*", "fx")):
            cls, skin = fx.split(os.sep)[-3:-1]
            for effect in lone_effects(fx):
                if (cls, effect) not in bodies:
                    bodies[cls, effect] = effect_sizes({"": game, **{n: [r] for n, r in mods.items()}}, kind, cls, effect)
                source = effect_source(os.path.join(fx, effect + ".png"), bodies[cls, effect], name)
                if source is not None:
                    lone.setdefault(cls, {}).setdefault(name + "/" + skin, {})[effect] = source
    return {"sources": result, "owners": owners, "arts": arts, "lone": lone}


def lone_effects(fx):
    """Names of the effects in a skin's fx folder that are only a picture."""
    files = set(os.listdir(fx))
    return sorted(f[:-4] for f in files if f.endswith(".png") and not {f[:-4] + ".skel", f[:-4] + ".atlas"} & files)


def effect_sizes(roots, kind, cls, effect):
    """{source: picture size}, of the class-wide skeletons for this effect."""
    found = {}
    for source, folders in roots.items():
        for folder in folders:
            path = os.path.join(folder, kind, cls, "fx", effect)
            size = _atlas_size(path + ".atlas") if os.path.isfile(path + ".skel") else None
            if size:
                found.setdefault(source, size)
    return found


def effect_source(png, sizes, own):
    """Whose skeleton the picture was drawn for: the best fit, of equals the skin's own
    mod's, then the game's. None when it fits none: then the class's own effect is better
    than a guess, so this is stricter than for skins."""
    size = _png_size(png)
    fitting = [s for s in sizes if size and _fits(size, sizes[s], 0.01)]
    return min(fitting, key=lambda s: (sizes[s] != size, s != own, s != ""), default=None)


def mod_variants(root):
    """Random variants in one mod: {"props": {file: [folder, ...]}, "images": {file: [picture, ...]}}.

    props/.../chest/<any name>/chest.png, with or without its own chest.skel and
    chest.atlas, stands in for props/.../chest/chest.skel. Pictures in a folder called
    like the campfire or an item icon stand in for that picture.
    """
    props, images = {}, {}
    inside = lambda path: os.path.relpath(path, root).replace(os.sep, "/")
    for parent, folders, _ in os.walk(os.path.join(root, "props"), followlinks=True):
        name = os.path.basename(parent)
        for sub in sorted(folders):
            if any(os.path.isfile(os.path.join(parent, sub, name + end)) for end in (".png", ".skel")):
                props.setdefault(inside(parent) + "/" + name + ".skel", []).append(inside(os.path.join(parent, sub)))
    escaped = glob.escape(root)
    for folder in [os.path.join(root, "props", "shared", name) for name in ("campfire", "campfire_log")] + \
            sorted(glob.glob(os.path.join(escaped, "panels", "icons_equip", "*", "*", ""))):
        found = [inside(p) for p in sorted(glob.glob(os.path.join(glob.escape(folder), "*.png")))]
        if found:
            images[inside(folder) + ".png"] = found
    return {"props": props, "images": images}


def discover_variants(game_dir, icons):
    """Random variants of every installed mod. The hook skips those of disabled mods."""
    found = {"props": {}, "images": {}}
    for root in mod_roots(game_dir):
        for kind, files in mod_variants(root).items():
            for key, paths in files.items():
                known = found[kind].setdefault(key, [])
                known += [p for p in paths if p not in known]
    found["icons"] = icons
    return found


def _read_json(path):
    """A settings file, or nothing when there is none. One that cannot be read is reported."""
    import json
    try:
        with open(path, "r", encoding="utf-8-sig") as f:  # Notepad can put a mark in front
            data = json.load(f)
        if isinstance(data, dict):
            return data
        problem = "it is not a list of names and values in { }"
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as e:
        problem = e
    print(f"[launcher] WARNING: ignoring {os.path.basename(path)}: {problem}", flush=True)
    return {}


def print_settings_help(settings):
    """Display every setting: the value in use, the valid ones and a short description."""
    print("[launcher] settings options:", flush=True)
    for name, doc in OPTION_DOCS.items():
        note = "the default" if settings[name] == doc["default"] else f"changed, the default is {doc['default']}"
        line = f"[launcher]   {name} = {settings[name]} ({note})"
        print(line, flush=True)
        _log(line)
        if "values" in doc:
            for value, desc in doc["values"].items():
                print(f"[launcher]     - {value}: {desc}", flush=True)
        elif "description" in doc:
            print(f"[launcher]     {doc['description']}", flush=True)


def _first_settings():
    """Only the explanations: a copy of the defaults would keep a later version from changing them."""
    import json
    with open(SETTINGS_LOCAL_PATH, "w", encoding="utf-8") as f:
        json.dump({"_help": "Write a setting you want to change above this line, "
                            "such as  \"item_icon_mode\": \"same_for_all\",  with the comma. What is missing stays default.",
                   "_options": {name: doc.get("values") or doc["description"] for name, doc in OPTION_DOCS.items()}}, f, indent=2)


def load_settings():
    """Read settings.json plus the git-ignored settings.local.json override."""
    settings = {k: v["default"] for k, v in OPTION_DOCS.items()}
    settings.update({k: v for k, v in _read_json(SETTINGS_PATH).items() if not k.startswith("_")})
    settings.update({k: v for k, v in _read_json(SETTINGS_LOCAL_PATH).items() if not k.startswith("_")})
    for name, value in list(settings.items()):
        doc = OPTION_DOCS.get(name)
        if doc is None:
            print(f"[launcher] WARNING: there is no setting called {name!r}; it is ignored", flush=True)
        elif "values" in doc and value not in list(doc["values"]):
            print(f"[launcher] WARNING: {name} cannot be {value!r}; using {doc['default']!r}. "
                  f"Possible: {', '.join(doc['values'])}", flush=True)
            settings[name] = doc["default"]
    return settings


def _windows_steam_folders():
    """steamapps folder of the Steam install on Windows; other drives are listed inside it."""
    found = [r"C:\Program Files (x86)\Steam"]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            found.insert(0, os.path.normpath(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    return [os.path.join(p, "steamapps") for p in found]


def _steam_library_roots():
    roots = []
    for steamapps in _windows_steam_folders() if ON_WINDOWS else STEAM_LIBRARY_CANDIDATES:
        if not os.path.isdir(steamapps):
            continue
        roots.append(steamapps)
        vdf = os.path.join(steamapps, "libraryfolders.vdf")
        try:
            text = open(vdf, "r", encoding="utf-8", errors="ignore").read()
            for path in re.findall(r'"path"\s+"([^"]+)"', text):
                lib = os.path.join(path.replace("\\\\", "\\"), "steamapps")
                if os.path.isdir(lib) and lib not in roots:
                    roots.append(lib)
        except (FileNotFoundError, OSError):
            pass
    return roots


def _executable_in(steamapps):
    base = os.path.join(steamapps, "common", "DarkestDungeon")
    for exe in GAME_EXE_NAMES:
        for rel in (("_linux", exe), ("_windows", "win64", exe), ("_windows", "win64", "Darkest.exe")):
            candidate = os.path.join(base, *rel)
            if os.path.isfile(candidate):
                return candidate
    return None


def resolve_game_path(settings):
    """Find a valid game executable from local override, env, or Steam installs."""
    configured = settings.get("game_path") or os.environ.get("DD_GAME_PATH")
    if configured:
        configured = os.path.abspath(os.path.expanduser(configured))
        if os.path.isfile(configured):
            return configured
        print(f"[launcher] WARNING: configured game_path does not exist: {configured}", flush=True)
    for steamapps in _steam_library_roots():
        found = _executable_in(steamapps)
        if found:
            return found
    print("[launcher] ERROR: could not find a Darkest Dungeon executable.", flush=True)
    print(f"[launcher] Set \"game_path\" in {SETTINGS_LOCAL_PATH} to the full path of Darkest.exe or "
          "darkest.bin.x86_64, or set DD_GAME_PATH. In a path on Windows, write \\\\ for each \\.", flush=True)
    return None


def game_dir_for(game):
    """Working directory to launch from (the DarkestDungeon game folder)."""
    cur = os.path.dirname(os.path.abspath(game))
    while True:
        if os.path.basename(cur).lower() == "darkestdungeon":
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return os.path.dirname(os.path.dirname(os.path.abspath(game)))
        cur = parent


# People in town who share a building with someone else: the building, their picture, and
# the button that switches to them. The buttons are named the other way round: in the wagon,
# comet_trinket_supply_switch.png shows the usual trader, to go back from the Comet shop.
TOWN_PEOPLE = {
    "nomad_wagon": {"building": "nomad_wagon", "pictures": ["nomad_wagon.character.png", "nomad_wagon.dd.character.png"],
                    "button": "comet_trinket_supply_switch.png"},
    "comet_trinket_supply": {"building": "nomad_wagon", "pictures": ["comet_trinket_supply_character.png"],
                             "button": "trinket_supply_switch.png"},
    "stage_coach": {"building": "stage_coach", "pictures": ["stage_coach.character.png", "stage_coach.dd.character.png"],
                    "button": "comet_hero_recruit_switch.png"},
    "comet_hero_recruit": {"building": "stage_coach", "pictures": ["comet_hero_recruit_character.png"],
                           "button": "hero_recruit_switch.png"},
    # Not a person, but a page with one on it: campaign/town/activity_log/<any name>/.
    "activity_log": {"building": "activity_log", "pictures": ["activitylog_bg.png"]},
}


def town_people(building):
    """{person: the pictures a look of them needs}, of everyone in this building."""
    return {who: d["pictures"] for who, d in TOWN_PEOPLE.items() if d["building"] == building} or \
        {building: [building + ".character.png", building + ".dd.character.png"]}


def discover_town_npc_variants(game_dir):
    """Looks for the people in town, from every installed mod. The hook skips those of disabled mods.

    campaign/town/buildings/<building>/<any name>/ holds <building>.character.png and
    <building>.dd.character.png; the provision shop is campaign/town/provision/. A folder
    can hold several people of a building (TOWN_PEOPLE).
    Returns ({person: [folder, ...]}, {person: folder of the original}).
    """
    found, paths = {}, {}
    for root in mod_roots(game_dir):
        town = os.path.join(root, "campaign", "town")
        for look in sorted(glob.glob(os.path.join(glob.escape(town), "buildings", "*", "*", "")) +
                           [p for place in ("provision", "activity_log") for p in glob.glob(os.path.join(glob.escape(town), place, "*", ""))]):
            folder, name = os.path.split(look.rstrip("/\\"))
            for who, pictures in town_people(os.path.basename(folder)).items():
                if not all(os.path.isfile(os.path.join(look, p)) for p in pictures):
                    continue
                paths[who] = os.path.relpath(folder, root).replace(os.sep, "/")
                looks = found.setdefault(who, [])
                looks += [name] if name not in looks else []
    return found, paths


def game_alive(pid):
    """True while the process exists and is not a zombie."""
    try:
        with open(f"/proc/{pid}/stat", "r") as f:
            data = f.read()
        state = data.rsplit(")", 1)[1].split()[0]
        return state != "Z"
    except (FileNotFoundError, ProcessLookupError, IndexError):
        return False


def stop_game(pid, timeout=5.0):
    if not game_alive(pid):
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.time() + timeout
    while time.time() < deadline and game_alive(pid):
        time.sleep(0.2)
    if game_alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def ensure_linux_gadget():
    """Ensure the Linux Frida Gadget .so + config exist in tools/ (downloaded on demand)."""
    import json, urllib.request, lzma
    ver = frida.__version__
    so = os.path.join(TOOLS_DIR, f"frida-gadget-{ver}-linux-x86_64.so")
    cfg = so[:-3] + ".config"
    os.makedirs(TOOLS_DIR, exist_ok=True)
    packed = os.path.join(REPO, "tools", os.path.basename(so))
    if not os.path.isfile(so) and os.path.isfile(packed):
        shutil.copyfile(packed, so + ".part")
        os.replace(so + ".part", so)
    if not os.path.isfile(so):
        url = (f"https://github.com/frida/frida/releases/download/{ver}/"
               f"frida-gadget-{ver}-linux-x86_64.so.xz")
        print(f"[launcher] downloading Linux Frida Gadget {ver}...", flush=True)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                raw = r.read()
            with open(so + ".part", "wb") as f:  # half a file must not be taken for a whole one
                f.write(lzma.decompress(raw))
            os.replace(so + ".part", so)
        except Exception as e:
            print(f"[launcher] ERROR: failed to download Frida Gadget: {e}", flush=True)
            return None
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"interaction": {"type": "listen", "address": "127.0.0.1",
                                   "port": GADGET_PORT, "on_load": "resume",
                                   # Every Wine helper process inherits the gadget;
                                   # let each take its own port so the game gets one.
                                   "on_port_conflict": "pick-next"}}, f)
    return so


PROTON_VERSIONS = ("Proton 11.0", "Proton - Experimental", "Proton 10.0")  # tried in this order


def _find_proton(libraries):
    """Folder of a Proton installation. It can be in another Steam library than the game."""
    usable = lambda path: all(os.path.isfile(os.path.join(path, *f)) for f in (("proton",), ("files", "bin", "wine")))
    for name in PROTON_VERSIONS:
        for steamapps in libraries:
            if usable(os.path.join(steamapps, "common", name)):
                return os.path.join(steamapps, "common", name)
    others = [p for lib in libraries for p in glob.glob(os.path.join(glob.escape(lib), "common", "Proton*")) if usable(p)]
    if not others:
        raise RuntimeError("no Proton found. Install one in Steam: Library > Tools > Proton 11.0. Looked in " + ", ".join(libraries))
    newest = max(others, key=lambda p: [int(n) for n in re.findall(r"\d+", os.path.basename(p))])
    print(f"[launcher] WARNING: using {os.path.basename(newest)}, which was not tested; "
          f"tested are {', '.join(PROTON_VERSIONS)}", flush=True)
    return newest


def _proton_env(game_dir):
    """Build the Steam Proton environment for launching wine directly."""
    steamapps = os.path.dirname(os.path.dirname(os.path.abspath(game_dir)))
    libraries = _steam_library_roots()
    if os.path.basename(steamapps) == "steamapps":
        libraries = [steamapps] + [p for p in libraries if os.path.realpath(p) != os.path.realpath(steamapps)]
    elif libraries:  # a copy of the game outside Steam
        steamapps = libraries[0]
    # The game's save prefix is in its own library, Steam's files in the first one.
    steam = next((os.path.dirname(p) for p in libraries if os.path.isfile(os.path.join(os.path.dirname(p), "steam.sh"))),
                 os.path.dirname(steamapps))
    proton = _find_proton(libraries)
    compat = os.path.join(steamapps, "compatdata", "262060")
    env = {k: os.environ.get(k, "") for k in (
        "PATH", "HOME", "DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS")}
    env.update({
        "WINEPREFIX": os.path.join(compat, "pfx") + "/",
        "WINEDLLPATH": os.path.join(proton, "files", "lib", "vkd3d") + ":" +
                       os.path.join(proton, "files", "lib", "wine"),
        "WINEDEBUG": "-all", "WINEFSYNC": "1", "WINE_LARGE_ADDRESS_AWARE": "1",
        "PROTON_USE_XALIA": "1", "WINE_CRASH_REPORT_DIR": "/tmp/proton_crashreports",
        "WINEDLLOVERRIDES": "d3d11=n;d3d10core=n;d3d9=n;dxgi=n;d3d12=n;d3d12core=n;nvapi64=n;nvofapi64=n;nvapi=n;nvcuda=b",
        "STEAM_COMPAT_DATA_PATH": compat,
        "STEAM_COMPAT_CLIENT_INSTALL_PATH": steam,
        "SteamAppId": "262060",
        "LD_LIBRARY_PATH": os.path.join(proton, "files", "lib", "x86_64-linux-gnu") + ":" +
                           os.path.join(proton, "files", "lib", "aarch64-linux-gnu"),
    })
    overlay64 = os.path.join(steam, "steamrt64", "gameoverlayrenderer.so")
    if os.path.isfile(overlay64):
        overlay32 = os.path.join(steam, "steamrt32", "gameoverlayrenderer.so")
        env["WINE_LD_PRELOAD"] = overlay64 + (":" + overlay32 if os.path.isfile(overlay32) else "")
    nvidia_dir = "/run/host/usr/lib64/nvidia/wine"
    if os.path.isdir(nvidia_dir):
        env["NVIDIA_WINE_DLL_DIR"] = nvidia_dir
    return env, proton


def stuck_wineservers(env):
    """PIDs of wineservers for this prefix that carry the gadget.

    Launchers before 2026-12-26 preloaded the gadget into wineserver. It forks to
    daemonise, which kills the gadget's threads, so exit() then hangs forever in
    the gadget's destructor while still holding the prefix lock.
    """
    prefix = os.path.normpath(env["WINEPREFIX"]).lstrip("/")
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm") as f:
                if f.read().strip() != "wineserver":
                    continue
            with open(f"/proc/{entry}/environ", "rb") as f:
                variables = dict(v.split("=", 1) for v in
                                 f.read().decode(errors="replace").split("\0") if "=" in v)
            with open(f"/proc/{entry}/maps") as f:
                has_gadget = "frida-gadget" in f.read()
        except OSError:
            continue
        if has_gadget and os.path.normpath(variables.get("WINEPREFIX", "")).lstrip("/") == prefix:
            pids.append(int(entry))
    return sorted(pids)


def start_clean_wineserver(env, proton):
    """Start wineserver without the gadget, so Wine does not spawn one with it.

    Returns False when it cannot be started. A server that is already running
    makes this one exit with status 2, which is fine: Wine will use that one.
    """
    clean = {k: v for k, v in env.items() if k != "LD_PRELOAD"}
    try:
        rc = subprocess.run([os.path.join(proton, "files", "bin", "wineserver")], env=clean,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=15).returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"[launcher] ERROR: could not start wineserver: {e}", flush=True)
        return False
    if rc not in (0, 2):
        print(f"[launcher] ERROR: wineserver exited with status {rc}", flush=True)
        return False
    return True


def steam_running():
    """True when a Steam client process exists (saves and Steam API need it)."""
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open(f"/proc/{entry}/comm") as f:
                    if f.read().strip() == "steam":
                        return True
            except OSError:
                pass
    return False


def load_target_profile(target):
    try:
        import json
        data = json.load(open(TARGETS_PATH, "r", encoding="utf-8"))
        return data.get(target, {})
    except (FileNotFoundError, ValueError, OSError):
        return {}


def hook_prefix(target, profile):
    import json
    return ("var DD_TARGET = " + json.dumps(target) + ";\n"
              "var DD_PROFILE = " + json.dumps(profile) + ";\n"
              + open(TARGETS_JS, "r", encoding="utf-8").read() + "\n")


def hook_source(path, target, profile):
    import json
    prefix = hook_prefix(target, profile)
    prefix += "const DD_LOG_DIR = " + json.dumps(LOG_DIR) + ";\n"
    source = open(path, "r", encoding="utf-8").read()
    if "makeSkinArt(" in source:
        prefix += open(SKIN_ART_JS, "r", encoding="utf-8").read() + "\n"
    if "makeClassFiles(" in source:
        prefix += open(CLASS_FILES_JS, "r", encoding="utf-8").read() + "\n"
    return prefix + source


def matches_profile(game, profile):
    """True when the executable is the exact build the profile was mapped from."""
    import hashlib
    with open(game, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest() == profile.get("sha256")


def find_game_gadget(profile):
    """Attach to the gadget whose process has Darkest.exe mapped, or None.

    Reuses targets.js, whose image lookup throws in every other Wine process.
    """
    prefix = hook_prefix("windows", profile)
    manager = frida.get_device_manager()
    for port in range(GADGET_PORT, GADGET_PORT + GADGET_PORT_COUNT):
        address = f"127.0.0.1:{port}"
        session = None
        try:
            session = manager.add_remote_device(address).attach("Gadget")
            found = []
            probe = session.create_script(prefix + "send(T.base.toString());")
            probe.on("message", lambda m, d: found.append(m))
            probe.load()
            time.sleep(0.2)
            probe.unload()
            if found and found[0].get("type") == "send":
                line = f"[launcher] Darkest.exe mapped at {found[0]['payload']} (gadget port {port})"
                print(line, flush=True)
                _log(line)
                return session
        except Exception:
            pass
        if session is not None:
            try:
                session.detach()
            except Exception:
                pass
        try:
            manager.remove_remote_device(address)
        except Exception:
            pass
    return None


def load_hooks(session, target, game, game_dir, settings, args):
    """Load every hook that is enabled for this build, and send each what the mods contain."""
    if args.no_hooks:
        _print_block(["  THE HOOKS ARE OFF (--no-hooks): skins with their own skeletons look stretched or",
                      "  scrambled, and random looks do not appear."])
        return
    profile = load_target_profile(target)
    if not (game and matches_profile(game, profile)):  # the addresses would point anywhere
        _print_block([f"  WARNING: this {profile.get('binary_name')} is another version than the one this program knows",
                      "  (did the game update?). It runs without the hooks, so skins only change pictures."])
        return
    skins, hero_art = discover_monster_skins(game_dir), discover_hero_art(game_dir)
    variants = discover_variants(game_dir, settings["item_icon_mode"])
    npc_variants, npc_paths = discover_town_npc_variants(game_dir)
    class_files, monster_files = discover_class_files(game_dir), discover_class_files(game_dir, "monsters")
    print(f"[launcher] found monster skins for {len(skins)} classes, {sum(map(len, hero_art.values()))} hero skins "
          f"with their own art file, random variants for {len(variants['props'])} props and "
          f"{len(variants['images'])} pictures, town NPC variants: {npc_variants}", flush=True)
    enabled = profile.get("enabled_hooks")  # None: all of them
    for path in HOOKS + ([args.probe] if args.probe else []):
        name = os.path.basename(path)
        if enabled is not None and name not in enabled and path != args.probe:
            print(f"[launcher] skipping {name} (not for the {target} build)", flush=True)
            continue
        try:
            script = session.create_script(hook_source(path, target, profile), name=name)
            script.on("message", on_message)
            script.load()
            script.post({"type": "skins", "payload": skins})
            script.post({"type": "hero_skins", "payload": hero_art})
            script.post({"type": "class_files", "payload": class_files})
            script.post({"type": "monster_class_files", "payload": monster_files})
            script.post({"type": "variants", "payload": variants})
            script.post({"type": "town_npcs", "payload": {
                "variants": npc_variants, "paths": npc_paths, "people": TOWN_PEOPLE, "mode": settings["town_npc_reroll_mode"]}})
            print(f"[launcher] loaded {name} ({target} profile)", flush=True)
        except Exception as e:
            _print_block([f"  [launcher] hook error loading {name}: {e}"])


def run_proton_with_gadget(game, game_dir, settings, args):
    """Launch Proton with the Linux Frida Gadget preloaded and load hooks into it."""
    gadget = ensure_linux_gadget()
    if gadget is None:
        print("[launcher] continuing data-only (no Frida Gadget)", flush=True)
        return 1
    env, proton = _proton_env(game_dir)
    stuck = stuck_wineservers(env)
    if stuck:
        pids = " ".join(map(str, stuck))
        print("[launcher] ERROR: hung wineserver(s) from an earlier launch block this Wine prefix.\n"
              f"[launcher] Close the game, then clear them with: kill -9 {pids}", flush=True)
        return 1
    if not steam_running():
        print("[launcher] WARNING: Steam is not running; the game will not see your Steam saves", flush=True)
    if not start_clean_wineserver(env, proton):
        return 1
    wine_log = os.path.join(TOOLS_DIR, "proton_gadget.log")
    if args.crash_log:
        # Wine traces every exception with its address, registers and stack walk.
        env["WINEDEBUG"] = "-all,+seh,+loaddll"
        wine_log = os.path.join(LOG_DIR, "wine_crash.log")
        os.makedirs(os.path.dirname(wine_log), exist_ok=True)
        print(f"[launcher] recording Wine exceptions to {wine_log}", flush=True)
    env["LD_PRELOAD"] = gadget
    wine = os.path.join(proton, "files", "bin", "wine")
    print(f"[launcher] Windows/Proton build: Linux Gadget {gadget}", flush=True)
    proc = subprocess.Popen([wine, game, "-skipvalidation"], env=env, cwd=game_dir,
                            stdout=open(wine_log, "w"),
                            stderr=subprocess.STDOUT)
    profile = load_target_profile("windows")
    deadline = time.time() + 45
    session = None
    while not _stop and time.time() < deadline:
        session = find_game_gadget(profile)
        if session is not None:
            break
        time.sleep(0.5)
    if session is None:
        print("[launcher] WARNING: could not connect to Frida Gadget in Proton; "
              "game is running data-only", flush=True)
        try:
            while not _stop and proc.poll() is None:
                time.sleep(0.5)
        finally:
            if not args.leave_game and proc.poll() is None:
                stop_game(proc.pid)
        return 0
    print("[launcher] attached to Linux Gadget inside Wine game process", flush=True)
    load_hooks(session, "windows", game, game_dir, settings, args)
    try:
        while not _stop:
            if proc.poll() is not None:
                print("[launcher] game exited - closing launcher", flush=True)
                break
            time.sleep(0.5)
    finally:
        if not args.leave_game and proc.poll() is None:
            print("[launcher] stopping - closing game", flush=True)
            stop_game(proc.pid)
        try:
            session.detach()
        except Exception:
            pass
    return 0


def windows_ready(device):
    """True when the game can be started on Windows. It runs once, and needs Steam for its saves."""
    names = {p.name.lower(): p.pid for p in device.enumerate_processes()}
    if "darkest.exe" in names:
        print(f"[launcher] ERROR: the game is already running (pid {names['darkest.exe']}); close it first", flush=True)
        return False
    if "steam.exe" not in names:
        print("[launcher] WARNING: Steam is not running; the game will not see your Steam saves", flush=True)
    return True


def close_windows_game(pid, gone, timeout=10):
    """Ask the game to close, like the X of its window. Never forced: it may be saving."""
    subprocess.run(["taskkill", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not gone.wait(timeout):
        print("[launcher] the game is still open, but without the hooks now. Close it yourself "
              "before starting it again", flush=True)


def run(args, settings, game, game_dir):
    windows_build = bool(game) and game.lower().endswith(".exe")
    if windows_build and not args.attach and not ON_WINDOWS:
        return run_proton_with_gadget(game, game_dir, settings, args)

    device = frida.get_local_device()
    target = "windows" if ON_WINDOWS else "linux"
    spawned = not args.attach
    if spawned:
        if ON_WINDOWS and not windows_ready(device):
            return 1
        # Without its number the Windows game may ask Steam to start it again, without the hooks.
        env = {"env": {"SteamAppId": "262060"}} if ON_WINDOWS else {}
        pid = device.spawn([game, "-skipvalidation"], cwd=game_dir, **env)
    else:
        pid = args.attach
    gone = threading.Event()
    try:
        session = device.attach(pid)
        session.on("detached", lambda reason, crash=None: gone.set())
        print(f"[launcher] {'spawned' if spawned else 'attached to'} pid {pid}" + (" (paused)" if spawned else ""), flush=True)
        load_hooks(session, target, game, game_dir, settings, args)
        if spawned:
            device.resume(pid)
            print("[launcher] resumed - the game should be starting", flush=True)
    except BaseException:
        if spawned:  # it is still frozen and never ran
            device.kill(pid)
        raise

    try:
        while not _stop:
            if gone.is_set() or (spawned and not ON_WINDOWS and not game_alive(pid)):
                print("[launcher] game exited - closing launcher", flush=True)
                break
            time.sleep(0.5)
    finally:
        if gone.is_set():
            pass
        elif spawned and not args.leave_game:
            print("[launcher] stopping - closing game", flush=True)
            if ON_WINDOWS:
                close_windows_game(pid, gone)
            else:
                stop_game(pid)
        else:
            print("[launcher] detaching (game keeps running)", flush=True)
        try:
            session.detach()
        except Exception:
            pass
    return 0


def self_test():
    """Everything the program needs, short of the game: run on every release that is built."""
    print(f"DDMultiSkins {_version()}, Frida {frida.__version__}, files in {REPO}, own folder {OWN}")
    for target in ("linux", "windows"):
        profile = load_target_profile(target)
        for path in HOOKS:
            assert len(hook_source(path, target, profile)) > 1000, path
    if sys.platform.startswith("linux"):
        assert ensure_linux_gadget()
    # Hook a harmless program, which waits for a line of input.
    child = subprocess.Popen(["cmd.exe", "/c", "set /p x="] if ON_WINDOWS else ["cat"],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        time.sleep(1)
        session = frida.attach(child.pid)
        script = session.create_script("rpc.exports = { pid: () => Process.id };")
        script.load()
        assert script.exports_sync.pid() == child.pid
        session.detach()
    finally:
        child.kill()
        child.wait()
    print("SELF-TEST PASSED")
    return 0


def main():
    ap = argparse.ArgumentParser(prog="DDMultiSkins" if PACKED else None)
    ap.add_argument("--version", action="version", version=f"DDMultiSkins {_version()}")
    ap.add_argument("--self-test", action="store_true", help="check that the program itself works, without the game")
    ap.add_argument("--attach", type=int, metavar="PID", help="attach to a running game instead of spawning")
    ap.add_argument("--no-hooks", action="store_true", help="spawn without loading the hook scripts")
    ap.add_argument("--leave-game", action="store_true", help="keep the game running when the launcher stops")
    ap.add_argument("--crash-log", action="store_true",
                    help="record Wine exceptions to logs/wine_crash.log (Windows build on Linux)")
    ap.add_argument("--probe", type=os.path.abspath, metavar="JS",
                    help="also load a research script, e.g. frida/research/hero_layout_probe.js")
    args = ap.parse_args()
    if not need_frida():
        return 1
    if args.self_test:
        return self_test()
    print(f"[launcher] DDMultiSkins {_version()}", flush=True)
    if PACKED:
        os.makedirs(OWN, exist_ok=True)
        if not os.path.exists(SETTINGS_LOCAL_PATH):
            _first_settings()
        print("[launcher] Keep this window open while you play. Closing it switches the hooks off.\n"
              f"[launcher] settings: {SETTINGS_LOCAL_PATH}\n[launcher] log: {LOG_PATH}", flush=True)
    _log(f"[launcher] DDMultiSkins {_version()} started {time.strftime('%Y-%m-%d %H:%M:%S')}: "
         + (" ".join(sys.argv[1:]) or "no options"))

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    settings = load_settings()
    print_settings_help(settings)

    game = resolve_game_path(settings)
    if game is not None:
        game_dir = game_dir_for(game)
        print(f"[launcher] game executable: {game}", flush=True)
    else:
        game_dir = REPO
        if not args.attach:
            return 1

    skins = [] if args.no_hooks or game is None else check_skin_maps(game_dir)
    global _unread
    print_skin_summary(skins)
    _unread = False  # this one stays readable while the game runs
    try:
        return run(args, settings, game, game_dir)
    finally:
        print_seen_skin_warnings(skins)


TERMINALS = (("konsole", "-e"), ("gnome-terminal", "--"), ("ptyxis", "--"), ("kgx", "-e"), ("xfce4-terminal", "-x"),
             ("kitty",), ("alacritty", "-e"), ("foot",), ("xterm", "-e"))


def _open_terminal():
    """On Linux a double click gives no window: start again inside one. False if there is none."""
    for name, *option in TERMINALS:
        if shutil.which(name):
            subprocess.Popen([name, *option, sys.executable, *sys.argv[1:]], start_new_session=True,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
            return True
    return False


def start():
    """main(), but the player gets to read what went wrong before the window closes."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # a skin's name the window has no letters for
    if ON_WINDOWS:
        os.system("")  # makes older windows understand colours
    if not PACKED:
        return main()
    if not ON_WINDOWS:
        # The program's own libraries are not for the game or Steam's tools.
        before = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if before:
            os.environ["LD_LIBRARY_PATH"] = before
        if not sys.stdout.isatty() and not sys.argv[1:] and _open_terminal():
            return 0
    try:
        code = main()
    except Exception:
        code = 1
        text = traceback.format_exc()
        print(text + f"\n[launcher] ERROR: this should not happen. Please report it with {LOG_PATH}", flush=True)
        _log(text)
    if (code or _unread) and sys.stdin and sys.stdin.isatty():
        try:
            input("\nPress Enter to close this window.")
        except (EOFError, KeyboardInterrupt):
            pass
    return code


if __name__ == "__main__":
    sys.exit(start())
