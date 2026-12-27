"""windows_test.py, with the fake game in place of the one Windows would start."""
import os
import tempfile
import threading
import time

from common import FakeGame, check, finish, frida

import windows_test

ICON = "panels/icons_equip/supply/inv_supply+torch.png"


class Device:
    """Hands out the fake game's process instead of starting the real game."""

    def __init__(self, fake):
        self.fake, self.log = fake, []

    def spawn(self, command, **options):
        self.log.append(("spawn", os.path.basename(command[0]), options["env"]))
        return self.fake.host.pid

    def attach(self, pid):
        return frida.attach(pid)

    def resume(self, pid):
        self.log.append("resume")
        threading.Thread(target=self.play, daemon=True).start()

    def play(self):
        if self.fake.pictures:
            self.fake.game.load_picture(ICON)
        if self.fake.closes_after is not None:
            time.sleep(self.fake.closes_after)
            self.fake.host.kill()

    def kill(self, pid):
        self.log.append("kill")


def attempt(hooks, pictures=True, closes_after=None, watch=2):
    with tempfile.TemporaryDirectory() as folder:
        windows_test.LOG_PATH = folder + "/log/windows_test.log"
        with FakeGame() as fake:
            fake.pictures, fake.closes_after = pictures, closes_after
            fake.game.add_files([ICON])
            device, test = Device(fake), windows_test.Test(watch)
            test.done = windows_test.STEPS[:3]
            error = None
            try:
                test.drive(device, folder + "/DarkestDungeon/_windows/win64/Darkest.exe", hooks)
            except Exception as e:
                error = str(e)
            fake.scripts.clear()  # the process may be gone; nothing left to unload
            with open(windows_test.LOG_PATH, encoding="utf-8") as f:
                return test.done, error, device.log, f.read()


# FakeGame reports a crash when its process is gone, which is the point here.
FakeGame.__exit__ = lambda self, *exc: (self.host.kill(), self.host.wait())[:0]
START = ("spawn", "Darkest.exe", {"SteamAppId": "262060"})

done, error, log, text = attempt(["random_variants.js"], closes_after=4)
check("all steps pass when the game runs until it is closed", [done, error], [windows_test.STEPS, None])
check("the game is started frozen, then let go, and never killed", log, [START, "resume"])
check("the log has the picture, the hook and the verdict",
      [ICON in text, "random_variants armed" in text, "ALL STEPS PASSED" in text], [True] * 3)

done, error, log, text = attempt([], closes_after=0.5)
check("a game that closes at once is a failure", [done[-1], "closed within" in error], ["hooks are called", True])

done, error, log, text = attempt([], pictures=False)
check("a hook that is never called is a failure", [done[-1], "never loaded" in error], ["let it run", True])

done, error, log, text = attempt([], pictures=False, closes_after=0.5)
check("... and it says so when the game closed first", [done[-1], "closed before" in error], ["let it run", True])

done, error, log, text = attempt(["no_such_hook.js"])
check("a failure before the start closes the frozen game", [done[-1], log], ["find the game in memory", [START, "kill"]])

done, error, log, text = attempt(["hero_inplace_skins.js", "monster_multiskin.js", "town_npc_randomizer.js"], closes_after=4)
check("the other hooks load together", [done, error], [windows_test.STEPS, None])
finish()
