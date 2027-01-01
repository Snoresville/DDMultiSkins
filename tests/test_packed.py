"""launch_dd.py as the downloaded program: its own folder, first start, and a window that waits."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

from common import REPO, check, finish

with tempfile.TemporaryDirectory() as disk:
    # What PyInstaller unpacks, reduced to what is needed here.
    app = os.path.join(disk, "unpacked", "app")
    os.makedirs(app)
    for name in ("settings.json", "VERSION"):
        shutil.copy(os.path.join(REPO, name), app)
    os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = home = os.path.join(disk, "home")
    sys.frozen, sys._MEIPASS = True, os.path.dirname(app)
    spec = importlib.util.spec_from_file_location("packed_launcher", os.path.join(REPO, "launch_dd.py"))
    packed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packed)
    del sys.frozen, sys._MEIPASS
    own = os.path.join(home, "DDAnimationsUnbound")

    check("settings, log and downloads are not in the unpacked folder, which is gone afterwards",
          [packed.SETTINGS_LOCAL_PATH, packed.LOG_PATH, packed.TOOLS_DIR],
          [os.path.join(own, "settings.json"), os.path.join(own, "logs", "launcher.log"), os.path.join(own, "tools")])
    check("the hooks come with the program", os.path.dirname(packed.HOOKS[0]), os.path.join(app, "frida"))

    # ---- the gadget comes along too
    packed.frida = SimpleNamespace(__version__="1.2.3")
    gadget = "frida-gadget-1.2.3-linux-x86_64.so"
    os.makedirs(os.path.join(app, "tools"))
    with open(os.path.join(app, "tools", gadget), "w") as f:
        f.write("gadget")
    path = packed.ensure_linux_gadget()
    check("the gadget is copied to a place that stays, without a download",
          [path, open(path).read()], [os.path.join(own, "tools", gadget), "gadget"])

    # ---- the folder from when the program was called DDMultiSkins
    old, aside = os.path.join(home, "DDMultiSkins"), own + ".aside"
    os.rename(own, aside)
    os.makedirs(old)
    with open(os.path.join(old, "settings.json"), "w") as f:
        f.write('{"item_icon_mode": "per_stack"}')
    with contextlib.redirect_stdout(io.StringIO()):
        packed._move_old_folder()
    check("settings from before the new name are kept",
          [open(packed.SETTINGS_LOCAL_PATH).read(), os.path.exists(old)], ['{"item_icon_mode": "per_stack"}', False])
    os.makedirs(old)
    with contextlib.redirect_stdout(io.StringIO()):
        packed._move_old_folder()
    check("... but never replace newer ones", [open(packed.SETTINGS_LOCAL_PATH).read(), os.path.isdir(old)],
          ['{"item_icon_mode": "per_stack"}', True])
    shutil.rmtree(own)
    os.rename(aside, own)

    # ---- starting, without a game
    asked = []

    def start(tty=True, *args, find=lambda settings: None):
        packed.resolve_game_path, packed._unread = find, False
        packed.input = lambda text: asked.append(text)
        packed._open_terminal = lambda: asked.append("terminal") or True
        asked.clear()
        out = io.StringIO()
        out.isatty = lambda: tty
        argv, stdin = sys.argv, sys.stdin
        sys.argv, sys.stdin = ["DDAnimationsUnbound", *args], SimpleNamespace(isatty=lambda: tty)
        try:
            with contextlib.redirect_stdout(out):
                return packed.start(), out.getvalue()
        finally:
            sys.argv, sys.stdin = argv, stdin

    code, text = start()
    check("without a game the window waits, so the reason can be read", [code, len(asked)], [1, 1])
    check("the first start makes a settings file", os.path.isfile(packed.SETTINGS_LOCAL_PATH), True)
    check("... that leaves the defaults to the program", [k for k in json.load(open(packed.SETTINGS_LOCAL_PATH)) if k[0] != "_"], [])
    with open(packed.SETTINGS_LOCAL_PATH, "w") as f:
        f.write('{"item_icon_mode": "per_stack"}')
    start()
    kept = json.load(open(packed.SETTINGS_LOCAL_PATH))
    check("later starts keep the player's settings", {k: v for k, v in kept.items() if k[0] != "_"}, {"item_icon_mode": "per_stack"})
    check("... and bring this version's explanations", list(kept["_options"]["town_npc_reroll_mode"]), list(packed.OPTION_DOCS["town_npc_reroll_mode"]["values"]))
    with open(packed.SETTINGS_LOCAL_PATH, "w") as f:
        f.write('{"item_icon_mode": "per_stack",}')
    start()
    check("a file with a mistake in it is left alone", open(packed.SETTINGS_LOCAL_PATH).read(), '{"item_icon_mode": "per_stack",}')

    real, packed.self_test = packed.self_test, lambda: os.makedirs(own, exist_ok=True) or 0
    shutil.rmtree(own)  # and "old" is there from above
    start(True, "--self-test")
    check("the old folder is moved before a self-test makes a new one", [os.path.isdir(own), os.path.exists(old)], [True, False])
    packed.self_test = real

    def broken(settings):
        raise ValueError("something new")
    code, text = start(find=broken)
    check("an unexpected error is shown, logged and waits",
          [code, "something new" in text, "something new" in open(packed.LOG_PATH).read(), len(asked)], [1, True, True, 1])
    sys.modules["launch_dd"] = sys.modules["packed_launcher"] = packed
    zipped = os.path.join(home, "skins.zip")
    open(zipped, "w").close()
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = start(True, zipped)[0]
    check("a zip dropped on it is explained, and waits", [code, "Unpack it first" in err.getvalue(), len(asked)], [2, True, 1])
    with contextlib.redirect_stderr(err):
        check("a wrong option waits too", [start(True, "--nope")[0], len(asked)], [2, 1])
        check("... --version does not", [start(True, "--version")[0], len(asked)], [0, 0])
    if sys.platform != "win32":
        check("a double click on Linux opens a terminal", [start(False)[0], asked], [0, ["terminal"]])
        start(False, "--leave-game")
        check("... but a start with options does not", asked, [])
finish()
