"""launch_dd.py: settings with mistakes, finding Proton, and refusing a build the hooks do not know."""
import contextlib
import hashlib
import io
import json
import os
import tempfile
from types import SimpleNamespace

from common import check, finish, launcher

write_log = launcher._log
launcher._log = lambda line: None


def said(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            result = fn(*args)
        except RuntimeError as e:
            result = str(e)
    return result, out.getvalue()


def touch(path, data=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)


with open(launcher.SETTINGS_PATH, encoding="utf-8") as f:
    shipped = json.load(f)
for name, doc in launcher.OPTION_DOCS.items():
    check(f"settings.json has the launcher's default and explanation of {name}",
          [shipped.get(name), shipped["_options"][name]], [doc["default"], {k: v for k, v in doc.items() if k != "default"}])
_, text = said(launcher.print_settings_help, {**shipped, "game_path": None, "item_icon_mode": "same_for_all"})
check("the values in use are shown", ["item_icon_mode = same_for_all (changed, the default is per_stack)" in text,
                                      "town_npc_reroll_mode = on_building_enter (the default)" in text], [True, True])

with tempfile.TemporaryDirectory() as disk:
    # ---- settings
    launcher.SETTINGS_PATH, launcher.SETTINGS_LOCAL_PATH = disk + "/settings.json", disk + "/settings.local.json"

    def settings(text):
        touch(launcher.SETTINGS_LOCAL_PATH, text)
        return said(launcher.load_settings)

    default = {k: v["default"] for k, v in launcher.OPTION_DOCS.items()}
    check("without settings files the defaults are used, quietly", said(launcher.load_settings), (default, ""))
    touch(launcher.SETTINGS_PATH, json.dumps({"item_icon_mode": "same_for_all", "_options": {}}))
    check("settings.json is used", said(launcher.load_settings), ({**default, "item_icon_mode": "same_for_all"}, ""))
    check("the local file wins", settings('{"item_icon_mode": "per_stack", "game_path": "/x"}'), ({**default, "game_path": "/x"}, ""))
    check("a file saved by Notepad works", settings('\ufeff{"game_path": "/x"}')[0]["game_path"], "/x")
    for name in ("item_icon_mode", "town_npc_reroll_mode"):
        for wrong in ("per_stak", ["per_stack"]):
            got, text = settings(json.dumps({name: wrong}))
            check(f"a wrong value of {name} is reported", [got[name], name in text and repr(wrong) in text], [default[name], True])
    for wrong in (5, ["/x"]):
        got, text = settings(json.dumps({"game_path": wrong}))
        check(f"a game_path that is not text is reported: {wrong}", [got["game_path"], "game_path must be text" in text], [None, True])
    got, text = settings('{"item_icon_mod": "per_stack"}')
    check("a wrong name is reported", "'item_icon_mod'" in text)
    for broken in ('{"item_icon_mode": "per_stack",}', "[1]", ""):
        got, text = settings(broken)
        check(f"a broken file is reported: {broken!r}", [got["item_icon_mode"], "ignoring settings.local.json" in text], ["same_for_all", True])

    # ---- the log
    launcher.LOG_PATH = disk + "/settings.json/launcher.log"  # inside a file
    texts = [said(write_log, "line")[1] for _ in range(2)]
    check("a log that cannot be written is reported once", ["cannot write the log" in t for t in texts], [True, False])

    # ---- Proton
    main, games = disk + "/Steam/steamapps", disk + "/Games/steamapps"
    game_dir = games + "/common/DarkestDungeon"
    os.makedirs(game_dir)
    if not launcher.ON_WINDOWS:
        touch(disk + "/Steam/steam.sh")
        touch(main + "/libraryfolders.vdf", f'"0" {{ "path" "{disk}/Steam" }}\n"1" {{ "path" "{disk}/Games" }}')
        launcher.STEAM_LIBRARY_CANDIDATES = [main]

        def install(library, name):
            for file in ("proton", "files/bin/wine"):
                touch(f"{library}/common/{name}/{file}")

        result, _ = said(launcher._proton_env, game_dir)
        check("without Proton the player is told what to install", "Install one in Steam" in result)
        touch(main + "/common/Proton 11.0/proton")  # not finished downloading
        install(main, "Proton 9.0 (Beta)")
        install(main, "Proton 8.0")
        (env, proton), text = said(launcher._proton_env, game_dir)
        check("another version is used with a warning", [os.path.basename(proton), "NOTE: using Proton 9.0 (Beta)" in text], ["Proton 9.0 (Beta)", True])
        install(main, "Proton - Experimental")
        (env, proton), text = said(launcher._proton_env, game_dir)
        check("Proton Experimental in another library than the game is found", [proton, "only tested with Proton 11.0" in text], [main + "/common/Proton - Experimental", True])
        check("the saves' prefix is the one next to the game", env["STEAM_COMPAT_DATA_PATH"], games + "/compatdata/262060")
        check("... and Steam itself is where it is installed", env["STEAM_COMPAT_CLIENT_INSTALL_PATH"], disk + "/Steam")
        install(games, "Proton 11.0")
        check("the best tested version is preferred", said(launcher._proton_env, game_dir)[0][1], games + "/common/Proton 11.0")
        for last, want, warned in (("Proton - Experimental", main + "/common/Proton - Experimental", False), ("GE-Proton10-1", games + "/common/Proton 11.0", True)):
            touch(games + "/compatdata/262060/config_info", f"11.0-100\n{main}/common/{last}/files/share/fonts/\n")
            (env, proton), text = said(launcher._proton_env, game_dir)
            check(f"after {last} in Steam", [proton, "last ran with" in text], [want, warned])
        os.environ["LANG"] = "de_DE.UTF-8"
        check("Wine gets the language, for file names", said(launcher._proton_env, game_dir)[0][0]["LANG"], "de_DE.UTF-8")
        (env, proton), _ = said(launcher._proton_env, disk + "/elsewhere/DarkestDungeon")
        check("a copy of the game outside Steam uses Steam's own library", env["STEAM_COMPAT_DATA_PATH"], main + "/compatdata/262060")

    # ---- where the game is
    touch(disk + "/a folder/_windows/win64/Darkest.exe")
    check("game_path can be the game's folder", said(launcher.resolve_game_path, {"game_path": disk + "/a folder"}),
          (os.path.normpath(disk + "/a folder/_windows/win64/Darkest.exe"), ""))
    check("... whatever its name", [launcher.game_dir_for(f"{disk}/a folder/{exe}") for exe in ("_windows/win64/Darkest.exe", "_linux/darkest.bin.x86_64")],
          [os.path.normpath(disk + "/a folder")] * 2)

    # ---- a game update moves everything the hooks point at
    loaded = []
    script = SimpleNamespace(on=lambda *a: None, load=lambda: loaded.append(1), post=lambda m: None)
    session = SimpleNamespace(create_script=lambda source, name: script)
    args = SimpleNamespace(no_hooks=False, probe=None)
    profile = launcher.load_target_profile
    for target, exe in (("linux", "darkest.bin.x86_64"), ("windows", "Darkest.exe")):
        game = f"{game_dir}/{exe}"
        touch(game, "game")
        known = {**profile(target), "sha256": hashlib.sha256(b"game").hexdigest()}
        for name, text, want in (("the known", "game", True), ("an updated", "game 2", False)):
            touch(game, text)
            launcher.load_target_profile = lambda t: known
            loaded.clear()
            _, out = said(launcher.load_hooks, session, target, game, game_dir, default, args)
            check(f"{name} {target} build: hooks", [bool(loaded), "WARNING" in out], [want, not want])
finish()
