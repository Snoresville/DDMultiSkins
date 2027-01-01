"""launch_dd.py on Windows itself, with a stand-in for Frida's device. It starts nothing."""
import argparse
import contextlib
import io
import os
import tempfile
import threading
from types import SimpleNamespace

from common import check, finish, launcher

launcher.ON_WINDOWS = True
launcher._log = lambda line: None
launcher.matches_profile = lambda game, profile: True


class Session:
    def __init__(self):
        self.loaded, self.posted, self.source, self.on_detached = [], [], "", None

    def on(self, signal, callback):
        self.on_detached = callback

    def create_script(self, source, name):
        if self.fails:
            raise RuntimeError("cannot load")
        self.source += source
        return SimpleNamespace(on=lambda *a: None, load=lambda: self.loaded.append(name),
                               post=lambda m: self.posted.append(m["type"]))

    def detach(self):
        pass


class Device:
    def __init__(self, processes=("steam.exe",), closes=True, attach_fails=False, hooks_fail=False):
        self.names, self.closes, self.attach_fails = processes, closes, attach_fails
        self.session, self.log = Session(), []
        self.session.fails = hooks_fail

    def enumerate_processes(self):
        return [SimpleNamespace(name=n, pid=i + 1) for i, n in enumerate(self.names)]

    def spawn(self, command, **options):
        self.log.append(("spawn", os.path.basename(command[0]), options["env"]))
        return 42

    def attach(self, pid):
        if self.attach_fails:
            raise RuntimeError("access denied")
        self.log.append("attach")
        if pid == 7:  # already running, and closed by the player
            threading.Timer(0.1, lambda: self.session.on_detached("process-terminated")).start()
        return self.session

    def resume(self, pid):
        self.log.append("resume")
        if self.closes:
            threading.Timer(0.1, self.session.on_detached, ["process-terminated"]).start()
        else:
            launcher._stop = True  # Ctrl+C

    def kill(self, pid):
        self.log.append("kill")


def start(device, **options):
    launcher._stop = False
    launcher.frida = SimpleNamespace(get_local_device=lambda: device)
    launcher.subprocess = SimpleNamespace(DEVNULL=None, run=lambda command, **k: (
        device.log.append(tuple(command)), device.session.on_detached("process-terminated")))
    args = argparse.Namespace(**{"attach": None, "no_hooks": False, "leave_game": False, "probe": None, **options})
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            code = launcher.run(args, launcher.load_settings(), game, launcher.game_dir_for(game))
        except RuntimeError as e:
            code = str(e)
    return code, device.log, out.getvalue()


SPAWN = ("spawn", "Darkest.exe", {"SteamAppId": "262060"})
with tempfile.TemporaryDirectory() as disk:
    steam, library = disk + "/Steam/steamapps", disk + "/Games/steamapps"
    game = library + "/common/DarkestDungeon/_windows/win64/Darkest.exe"
    os.makedirs(steam)
    os.makedirs(os.path.dirname(game))
    open(game, "w").close()
    with open(steam + "/libraryfolders.vdf", "w") as f:
        f.write(f'"libraryfolders"\n{{\n"0" {{ "path" "{disk}/Steam" }}\n"1" {{ "path" "{disk}/Games" }}\n}}\n')
    launcher._windows_steam_folders = lambda: [steam]
    check("the game is found in a library on another drive", os.path.normpath(launcher.resolve_game_path({})), os.path.normpath(game))

    device = Device()
    code, log, text = start(device)
    check("the game starts with the hooks and the launcher ends with it", [code, log], [0, [SPAWN, "attach", "resume"]])
    check("only the hooks of the Windows build are loaded", sorted(device.session.loaded),
          sorted(launcher.load_target_profile("windows")["enabled_hooks"]))
    check("they get the Windows addresses", ['DD_TARGET = "windows";' in device.session.source,
                                             'DD_TARGET = "linux";' in device.session.source], [True, False])
    check("and what the mods contain", set(device.session.posted), {"skins", "hero_skins", "variants", "town_npcs", "class_files", "monster_class_files"})

    code, log, text = start(Device(closes=False))
    check("Ctrl+C asks the game to close, without force", log[-1], ("taskkill", "/PID", "42"))
    code, log, text = start(Device(closes=False), leave_game=True)
    check("--leave-game leaves it running", [log[-1], "keeps running" in text], ["resume", True])
    code, log, text = start(Device(processes=("steam.exe", "Darkest.exe")))
    check("a game that already runs is not started twice", [code, log, "already running" in text], [1, [], True])
    code, log, text = start(Device(processes=()))
    check("a missing Steam is only a warning", [code, "Steam is not running" in text], [0, True])
    code, log, text = start(Device(attach_fails=True))
    check("a game Frida cannot attach to is not left frozen", [code, log], ["access denied", [SPAWN, "kill"]])
    code, log, text = start(Device(hooks_fail=True))
    check("a hook that fails is reported and the game still starts", [log[-1], text.count("hook error loading")], ["resume", 4])
    code, log, text = start(Device(), attach=7)
    check("--attach joins a running game and starts nothing", [code, log], [0, ["attach"]])
finish()
