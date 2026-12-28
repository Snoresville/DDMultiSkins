"""Shared parts of the tests: the fake game and a small check helper."""
import os
import struct
import subprocess
import sys
import time

sys.dont_write_bytecode = True
TESTS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(TESTS)
sys.path.insert(0, REPO)
import frida  # noqa: E402
import launch_dd as launcher  # noqa: E402

SKIPPED = 77  # exit code: the test could not run here

_failures = []
_count = 0


def check(name, got, want=True):
    global _count
    _count += 1
    ok = got == want
    print("PASS" if ok else "FAIL", name, flush=True)
    if not ok:
        print("     got: ", got, "\n     want:", want, flush=True)
        _failures.append(name)


def finish():
    print(f"{_count - len(_failures)} of {_count} checks passed")
    sys.exit(1 if _failures else 0)


def skip(why):
    print("SKIPPED:", why)
    sys.exit(SKIPPED)


def find_game_binary(target):
    """The exact build frida/targets.json was mapped from, or skip the test."""
    profile = launcher.load_target_profile(target)
    name = profile["binary_name"]
    sub = ("_windows", "win64") if target == "windows" else ("_linux",)
    candidates = [os.path.join(lib, "common", "DarkestDungeon", *sub, name)
                  for lib in launcher._steam_library_roots()]
    candidates.append(os.path.join(REPO, "source", target, name))
    for path in candidates:
        if os.path.isfile(path) and launcher.matches_profile(path, profile):
            return path, profile
    skip(f"no {name} of the mapped build in the Steam library or in source/{target}/")


def is_problem(message):
    if message["type"] == "error":
        return True
    payload = message.get("payload")
    return isinstance(payload, dict) and (
        any(str(k).endswith(("Err", "err", "Error")) for k in payload) or
        str(payload.get("m", "")).endswith("Err") or
        payload.get("step") in ("skeleton-unavailable", "state-count-differs", "loopErr"))


class FakeGame:
    """Runs the hooks against the real Darkest.exe code, without starting the game."""

    def __init__(self):
        self.messages = []
        self.scripts = []

    def __enter__(self):
        path, self.profile = find_game_binary("windows")
        self.host = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            # Attaching while a process is still starting corrupts it, so wait for an echo.
            self.host.stdin.write(b"ready\n")
            self.host.stdin.flush()
            self.host.stdout.readline()
            self.session = frida.attach(self.host.pid)
            with open(os.path.join(TESTS, "fake_game.js"), encoding="utf-8") as f:
                self.game = self._load(f.read())
            self._map_image(path)
            self.game.setup(self.profile)
        except BaseException:
            self.host.kill()
            self.host.wait()
            raise
        return self

    def __exit__(self, *exc):
        alive = self.host.poll() is None
        if alive:  # hooks first: they are patched into memory the fake game owns
            for script in reversed(self.scripts):
                script.unload()
        self.host.kill()
        self.host.wait()
        if exc[0] is None:
            check("no hook errors", [m for m in self.messages if is_problem(m)], [])
            check("the process did not crash", alive)

    def _load(self, source):
        script = self.session.create_script(source)
        script.on("message", lambda message, data: self.messages.append(message))
        script.load()
        self.scripts.append(script)
        return script.exports_sync

    def _map_image(self, path):
        with open(path, "rb") as f:
            exe = f.read()
        pe = struct.unpack_from("<I", exe, 0x3c)[0]
        count, optional = struct.unpack_from("<H", exe, pe + 6)[0], struct.unpack_from("<H", exe, pe + 20)[0]
        self.game.alloc(self.profile["pe_size_of_image"])
        self.game.write(0, exe[:0x400])
        for i in range(count):
            _, address, size, start = struct.unpack_from("<IIII", exe, pe + 24 + optional + 40 * i + 8)
            for k in range(0, size, 1 << 20):
                self.game.write(address + k, exe[start + k:start + min(size, k + (1 << 20))])
        self.game.relocate(*struct.unpack_from("<II", exe, pe + 24 + 112 + 8 * 5))

    def load_hook(self, name, log_dir=None):
        path = os.path.join(REPO, "frida", name)
        source = launcher.hook_source(path, "windows", self.profile)
        if log_dir:
            source = source.replace(os.path.join(REPO, "logs"), log_dir)
        self._load(source + '\nsend({ testHookLoaded: true });\n')
        deadline = time.time() + 5
        while not any(isinstance(m.get("payload"), dict) and m["payload"].pop("testHookLoaded", None) for m in self.messages):
            errors = [m.get("description") for m in self.messages if m.get("type") == "error"]
            if errors or time.time() > deadline:
                raise RuntimeError(f"{name} did not load: {errors}")
            time.sleep(0.005)

    def post_monster_skins(self, skins):
        self._post("skins", skins, "monsterSkins")

    def post_hero_art(self, skins):
        self._post("hero_skins", skins, "heroArtSkins")

    def post_variants(self, variants):
        self._post("variants", variants, "variants")

    def post_town_npcs(self, config):
        self._post("town_npcs", config, "npcConfig")

    def _post(self, kind, skins, answer):
        """Send the skins like the launcher does, and wait until the hook has them."""
        self.scripts[-1].post({"type": kind, "payload": skins})
        deadline = time.time() + 5
        while not any(isinstance(m.get("payload"), dict) and m["payload"].get("m") == answer and
                      m["payload"].get("counts", True) for m in self.messages):
            if time.time() > deadline:
                raise RuntimeError("the hook did not receive the skins")
            time.sleep(0.02)

    def check_texture_loading(self):
        flags = self.game.textures_flag()
        fx = {k: v for k, v in flags.items() if "/fx/" in k}
        anim = {k: v for k, v in flags.items() if "/anim/" in k}
        # The first load decides for good; drawing fx without textures crashes the game.
        check("effects are first loaded with textures", fx and [k for k, v in fx.items() if v != 1], [])
        check("actor skeletons are first loaded without", anim and [k for k, v in anim.items() if v != 0], [])
