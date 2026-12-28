"""The launcher's warnings about pictures that do not fit their .atlas."""
import contextlib
import io
import os
import sys
import tempfile

from common import check, finish, launcher

HERO = "heroes/crusader"


def picture(root, name, size, atlas=None, skel=False):
    os.makedirs(root, exist_ok=True)
    base = f"{root}/crusader.sprite.{name}"
    if size:
        with open(base + ".png", "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + size[0].to_bytes(4, "big") + size[1].to_bytes(4, "big"))
    if atlas:
        with open(base + ".atlas", "w") as f:
            f.write(f"\ncrusader.sprite.{name}.png\nsize: {atlas[0]},{atlas[1]}\nformat: RGBA8888\n")
    if skel:
        open(base + ".skel", "w").close()


def output(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            fn(*args)
        except KeyboardInterrupt:
            print("(interrupted)")
    return out.getvalue()


launcher._log = lambda line: None  # keep logs/launcher.log clean
with tempfile.TemporaryDirectory() as steam:
    game_dir = steam + "/steamapps/common/DarkestDungeon"
    for name in ("idle", "walk", "camp", "combat", "defend"):
        picture(f"{game_dir}/{HERO}/anim", name, (200, 100), atlas=(200, 100), skel=True)
    good, bad = (f"{game_dir}/mods/Test/{HERO}/{k}/anim" for k in ("good", "bad"))
    picture(good, "idle", (200, 100))
    picture(good, "walk", (100, 50))   # rescaled
    picture(good, "camp", (204, 100))  # a little off, not visible
    picture(good, "combat", (50, 90), atlas=(50, 90), skel=True)
    picture(bad, "idle", (100, 200))
    picture(bad, "walk", (200, 100), skel=True)
    picture(bad, "combat", (100, 200), atlas=(200, 100), skel=True)
    picture(bad, "defend", (200, 100))

    found = launcher.check_skin_maps(game_dir)
    check("only the faulty skin is reported, with each fault",
          [(os.path.basename(root), path, problems) for root, path, problems in found],
          [("Test", HERO + "/bad", ["needs its own .atlas and .skel: idle", "has a .skel but no .atlas: walk",
                                    ".png and .atlas do not match, export them together: combat"])])
    check("a skin that was not used gets no details", output(launcher.print_seen_skin_warnings, found), "")

    # Through main(): the summary first, the details last, even when interrupted.
    def fake_run(*args):
        print("(game running)")
        launcher.on_message({"type": "send", "payload": {"m": "variation", "root": HERO + "/bad//"}}, None)
        raise KeyboardInterrupt

    launcher.resolve_game_path = lambda settings: game_dir + "/_linux/darkest.bin.x86_64"
    launcher.game_dir_for = lambda game: game_dir
    launcher.print_settings_help = lambda *a: None
    launcher.run = fake_run
    sys.argv = ["launch_dd.py"]
    text = output(launcher.main)
    order = [text.find(s) for s in ("1 installed skin(s)", "(game running)", "used in this session", "(interrupted)")]
    check("summary before the game, details after it", [min(order) >= 0, order == sorted(order)], [True, True])
    launcher._seen_skins.clear()
    sys.argv = ["launch_dd.py", "--no-hooks"]
    text = output(launcher.main)
    check("--no-hooks skips the check", ["(game running)" in text, "SKIN WARNING" in text], [True, False])
finish()
