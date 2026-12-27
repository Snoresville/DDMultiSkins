#!/usr/bin/env python3
r"""Does Frida work with Darkest Dungeon on Windows itself? Run this ON WINDOWS.

    py windows_test.py                  start the game with one hook
    py windows_test.py --hook NAME.js   with another hook from frida\ (can be repeated)
    py windows_test.py --no-hook        only look, change nothing
    py windows_test.py --late           start the game first, attach a few seconds later

Goes through the steps below and says which one fails. The verdict comes about a
minute after the game starts. Then play as long as you like and close the game from
its own menu. Everything is also written to logs\windows_test.log.
See docs/WINDOWS.md for what each result means.
"""
import argparse
import os
import platform
import subprocess
import sys
import threading
import time
import traceback

import launch_dd as launcher

LOG_PATH = os.path.join(launcher.REPO, "logs", "windows_test.log")
GAME = "darkest.exe"
WATCH = 60  # seconds the game has to stay alive with the hooks before the verdict
STEPS = ["this computer", "the game", "nothing in the way", "start the game", "attach Frida",
         "find the game in memory", "load the hooks", "let it run", "hooks are called", "game stays alive"]

# Counts calls of the game's own texture loader: proof that hooks run, without any mod.
PROBE = """
let calls = 0;
Interceptor.attach(T.fn("TexLoad"), { onEnter(args) {
  if (++calls > 3 && calls % 500) return;
  let path = null;
  try { path = T.arg(this, args, 1).readUtf8String(); } catch (e) {}
  send({ m: "probe", calls, path });
} });
rpc.exports = {
  where() { return T.base.toString(); },
  calls() { return calls; },
};
"""


class Failed(Exception):
    pass


class Test:
    def __init__(self, watch=WATCH):
        self.watch, self.done, self.messages = watch, [], []
        self.gone = threading.Event()
        self.reason = None
        self.lock = threading.Lock()

    def say(self, line):
        with self.lock:
            print(line, flush=True)
            os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def ok(self, detail=""):
        self.say(f"[ OK ] {STEPS[len(self.done)]}" + (f": {detail}" if detail else ""))
        self.done.append(STEPS[len(self.done)])

    def on_message(self, message, data):
        self.messages.append(message)
        if message["type"] == "error":
            self.say("[hook error] " + str(message.get("stack") or message.get("description")))
        else:
            self.say("[hook] " + repr(message.get("payload")))

    def on_detached(self, reason, crash=None):
        self.reason = reason
        if crash is not None:
            self.say("[crash] " + str(getattr(crash, "report", crash)))
        self.gone.set()

    def load(self, session, name, source):
        script = session.create_script(source, name=name)
        script.on("message", self.on_message)
        script.load()
        return script

    def drive(self, device, game, hooks, late=False):
        """Everything from starting the game to the verdict. Returns when the game is gone."""
        profile = launcher.load_target_profile("windows")
        game_dir = launcher.game_dir_for(game)
        command = [game, "-skipvalidation"]
        pid, frozen = None, False
        try:
            # The game asks Steam to start it again unless it knows its own number.
            if late:
                pid = subprocess.Popen(command, cwd=game_dir, env={**os.environ, "SteamAppId": "262060"}).pid
                time.sleep(8)
            else:
                pid = device.spawn(command, cwd=game_dir, env={"SteamAppId": "262060"})
                frozen = True
            self.ok(f"pid {pid}" + (", frozen" if frozen else ""))
            session = device.attach(pid)
            session.on("detached", self.on_detached)
            self.ok()
            probe = self.load(session, "probe", launcher.hook_prefix("windows", profile) + PROBE)
            self.ok(f"at {probe.exports_sync.where()}")
            for name in hooks:
                script = self.load(session, name, launcher.hook_source(
                    os.path.join(launcher.REPO, "frida", name), "windows", profile))
                self.post(script, game_dir)
            time.sleep(0.5)  # errors of a hook arrive as messages
            if any(m["type"] == "error" for m in self.messages):
                raise Failed("a hook reported an error, see above")
            self.ok(", ".join(hooks) or "none asked for")
            if frozen:
                device.resume(pid)
                frozen = False
            self.ok()
        except BaseException:
            if frozen:  # it never ran, so there is nothing to save
                device.kill(pid)
            raise

        deadline, calls = time.time() + self.watch, 0
        while time.time() < deadline and not self.gone.wait(1):
            try:
                calls = probe.exports_sync.calls()
            except launcher.frida.InvalidOperationError:  # the game closed in between
                self.gone.wait(5)
        # A game that closes at once cannot be asked any more, but its messages arrived.
        seen = [m["payload"]["calls"] for m in self.messages
                if isinstance(m.get("payload"), dict) and m["payload"].get("m") == "probe"]
        calls = max([calls] + seen)
        if not calls:
            what = "the game closed before it" if self.gone.is_set() else "the game runs, but never"
            raise Failed(f"{what} loaded a picture{self.ending()}")
        self.ok(f"{calls} pictures loaded")
        if self.gone.is_set():
            raise Failed(f"it closed within {self.watch} seconds{self.ending()}")
        errors = [m for m in self.messages if m["type"] == "error"]
        if errors:
            raise Failed(f"it runs, but with {len(errors)} hook error(s), see above")
        self.ok(f"{self.watch} seconds")
        self.say("\nALL STEPS PASSED. Play on, then close the game from its own menu.")
        while not self.gone.wait(1):
            pass
        self.say(f"[done] the game closed{self.ending()}")

    def ending(self):
        return f" (Frida says: {self.reason})" if self.reason else ""

    def post(self, script, game_dir):
        """What launch_dd.py sends to every hook; each one picks out its own."""
        settings = launcher.load_settings()
        variants, paths = launcher.discover_town_npc_variants()
        for kind, payload in (
                ("skins", launcher.discover_monster_skins(game_dir)),
                ("hero_skins", launcher.discover_hero_art(game_dir)),
                ("variants", launcher.discover_variants(game_dir, settings["item_icon_mode"])),
                ("town_npcs", {"variants": variants, "paths": paths, "mode": settings["town_npc_reroll_mode"]})):
            script.post({"type": kind, "payload": payload})


def steam_folders():
    """steamapps folder of the Steam install on this Windows machine."""
    found = [r"C:\Program Files (x86)\Steam"]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            found.insert(0, os.path.normpath(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    return [os.path.join(p, "steamapps") for p in found]


def run(args, test):
    test.say(f"\n===== windows_test {time.strftime('%Y-%m-%d %H:%M:%S')} {vars(args)}")
    test.say(f"{platform.system()} {platform.version()}, {platform.machine()}, Python {platform.python_version()} "
             f"{platform.architecture()[0]}, Frida {launcher.frida.__version__}")
    if sys.platform != "win32":
        raise Failed("run this on Windows itself; on Linux use launch_dd.py")
    test.ok()

    launcher.STEAM_LIBRARY_CANDIDATES[:0] = steam_folders()
    game = launcher.resolve_game_path(launcher.load_settings())
    if game is None or os.path.basename(game).lower() != GAME:
        raise Failed(f"Darkest.exe not found (got {game}); set game_path in settings.local.json")
    if not launcher.matches_profile(game, launcher.load_target_profile("windows")):
        raise Failed(f"{game} is another build than the one the addresses are for")
    test.ok(game)

    device = launcher.frida.get_local_device()
    names = {p.name.lower(): p.pid for p in device.enumerate_processes()}
    if GAME in names:
        raise Failed(f"the game is already running (pid {names[GAME]}); close it first")
    if "steam.exe" not in names:
        raise Failed("Steam is not running; start it first, or the game cannot see your saves")
    test.ok()
    hooks = [] if args.no_hook else args.hook or ["random_variants.js"]
    test.drive(device, game, hooks, args.late)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hook", action="append", metavar="NAME.js", help="hook from the frida folder")
    ap.add_argument("--no-hook", action="store_true", help="only count the pictures the game loads")
    ap.add_argument("--late", action="store_true", help="attach after the game has started")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not launcher.need_frida():
        return 1
    test = Test()
    try:
        run(args, test)
        return 0
    except KeyboardInterrupt:
        test.say("[stop] stopped by Ctrl+C. The hooks are gone; close the game if it still runs.")
    except Exception as e:
        if not isinstance(e, Failed):
            test.say(traceback.format_exc())
        step = STEPS[len(test.done)] if len(test.done) < len(STEPS) else "after the test"
        test.say(f"[FAIL] {step}: {type(e).__name__ + ': ' if not isinstance(e, Failed) else ''}{e}")
        test.say(f"Look up \"{step}\" in docs/WINDOWS.md. The log is {LOG_PATH}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
