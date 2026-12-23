#!/usr/bin/env python3
"""Launch Darkest Dungeon under Frida with the DDMultiSkins hooks preloaded.

Usage:
    python3 launch_dd.py            # spawn the game with hooks
    python3 launch_dd.py --attach PID  # attach to an already running game
    python3 launch_dd.py --no-hooks    # spawn bare

Close any running instance first: the game is single-instance and shares saves.
"""
import argparse
import os
import sys
import time

import frida

GAME = "/home/snoresville/.local/share/Steam/steamapps/common/DarkestDungeon/_linux/darkest.bin.x86_64"
GAME_DIR = os.path.dirname(os.path.dirname(GAME))
REPO = os.path.dirname(os.path.abspath(__file__))
HOOKS = [
    os.path.join(REPO, "frida", "stage1_append_skel.js"),
    os.path.join(REPO, "frida", "prefer_skin_group.js"),
    os.path.join(REPO, "frida", "monster_multiskin.js"),
]


LOG_PATH = os.path.join(REPO, "logs", "launcher.log")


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--attach", type=int, metavar="PID", help="attach to a running game instead of spawning")
    ap.add_argument("--no-hooks", action="store_true", help="spawn without loading the hook scripts")
    args = ap.parse_args()

    device = frida.get_local_device()
    if args.attach:
        pid = args.attach
        session = device.attach(pid)
        print(f"[launcher] attached to pid {pid}")
    else:
        pid = device.spawn([GAME, "-skipvalidation"], cwd=GAME_DIR)
        session = device.attach(pid)
        print(f"[launcher] spawned pid {pid} (paused)")

    if not args.no_hooks:
        for path in HOOKS:
            with open(path, "r", encoding="utf-8") as f:
                source = f.read()
            script = session.create_script(source, name=os.path.basename(path))
            script.on("message", on_message)
            script.load()
            print(f"[launcher] loaded {os.path.basename(path)}", flush=True)

    if not args.attach:
        device.resume(pid)
        print("[launcher] resumed - the game should be starting")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[launcher] detaching (game keeps running)")
        session.detach()
        return 0


if __name__ == "__main__":
    sys.exit(main())
