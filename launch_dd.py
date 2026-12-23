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
import os
import signal
import sys
import time

import frida

GAME = "/home/snoresville/.local/share/Steam/steamapps/common/DarkestDungeon/_linux/darkest.bin.x86_64"
GAME_DIR = os.path.dirname(os.path.dirname(GAME))
REPO = os.path.dirname(os.path.abspath(__file__))
HOOKS = [
    os.path.join(REPO, "frida", "hero_inplace_skins.js"),
    os.path.join(REPO, "frida", "monster_multiskin.js"),
]
LOG_PATH = os.path.join(REPO, "logs", "launcher.log")

_stop = False


def _handle_signal(signum, frame):
    global _stop
    _stop = True


def _log(line):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def on_message(message, data):
    if message.get("type") == "send":
        line = "[hook] " + repr(message.get("payload"))
        print(line, flush=True)
        _log(line)
    elif message.get("type") == "error":
        line = "[hook error] " + str(message.get("description"))
        print(line, flush=True)
        print(message.get("stack", ""), flush=True)
        _log(line + "\n" + str(message.get("stack", "")))


def discover_monster_skins():
    """Find monster visual-set folders in local mods and Workshop content.

    Returns {class_name: [relative path, ...]} where the relative path is how
    the game addresses the folder: local mods keep their mods/<name>/ prefix,
    Workshop roots are mounted absolutely so only the relative part is used.
    Gameplay variants (*.info.darkest / *.art.darkest) are excluded.
    """
    roots = []
    mods_dir = os.path.join(GAME_DIR, "mods")
    if os.path.isdir(mods_dir):
        for entry in sorted(os.listdir(mods_dir)):
            path = os.path.join(mods_dir, entry)
            if os.path.isdir(path):
                roots.append(("mods/" + entry + "/", path))
    workshop = os.path.expanduser("~/.local/share/Steam/steamapps/workshop/content/262060")
    if os.path.isdir(workshop):
        for entry in sorted(os.listdir(workshop)):
            path = os.path.join(workshop, entry)
            if os.path.isdir(path):
                roots.append(("", path))
    found = {}
    for prefix, real_root in roots:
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
                if any(f.endswith(".info.darkest") or f.endswith(".art.darkest") for f in files):
                    continue
                has_png = False
                for dirpath, dirnames, filenames in os.walk(set_dir):
                    if any(f.endswith(".png") for f in filenames):
                        has_png = True
                        break
                if not has_png:
                    continue
                rel = prefix + "monsters/" + cls + "/" + sub + "/"
                found.setdefault(cls, [])
                if rel not in found[cls]:
                    found[cls].append(rel)
    return found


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--attach", type=int, metavar="PID", help="attach to a running game instead of spawning")
    ap.add_argument("--no-hooks", action="store_true", help="spawn without loading the hook scripts")
    ap.add_argument("--leave-game", action="store_true", help="keep the game running when the launcher stops")
    args = ap.parse_args()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    device = frida.get_local_device()
    spawned = not args.attach
    if args.attach:
        pid = args.attach
        session = device.attach(pid)
        print(f"[launcher] attached to pid {pid}")
    else:
        pid = device.spawn([GAME, "-skipvalidation"], cwd=GAME_DIR)
        session = device.attach(pid)
        print(f"[launcher] spawned pid {pid} (paused)")

    if not args.no_hooks:
        skins = discover_monster_skins()
        print(f"[launcher] discovered monster skins for {len(skins)} classes", flush=True)
        for path in HOOKS:
            with open(path, "r", encoding="utf-8") as f:
                source = f.read()
            script = session.create_script(source, name=os.path.basename(path))
            script.on("message", on_message)
            script.load()
            try:
                script.post({"type": "skins", "payload": skins})
            except Exception:
                pass
            print(f"[launcher] loaded {os.path.basename(path)}", flush=True)

    if spawned:
        device.resume(pid)
        print("[launcher] resumed - the game should be starting")

    try:
        while not _stop:
            if spawned and not game_alive(pid):
                print("[launcher] game exited - closing launcher")
                break
            time.sleep(0.5)
    finally:
        if spawned and not args.leave_game:
            print("[launcher] stopping - closing game")
            stop_game(pid)
        else:
            print("[launcher] detaching (game keeps running)")
        try:
            session.detach()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
