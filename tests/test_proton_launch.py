"""Starting the Windows game through Proton: the login of the gadget, and what the player is told
when the hooks cannot be loaded. Proton is a stand-in, the gadget is the real one."""
import argparse
import contextlib
import io
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

from common import check, finish, launcher, skip

if not sys.platform.startswith("linux"):
    skip("Proton is only for Linux")
import pty  # Windows does not have it

frida = launcher.frida
launcher._log = lambda line: None
real_ready, launcher.linux_ready = launcher.linux_ready, lambda: True
real_env = launcher._proton_env
launcher.stuck_wineservers = lambda env: []


def proton(folder, wine):
    """A Proton whose wine is this shell line."""
    for name, line in (("wine", wine), ("wineserver", "exit 0")):
        path = f"{folder}/files/bin/{name}"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + line + "\n")
        os.chmod(path, 0o755)
    launcher._proton_env = lambda game_dir: ({"PATH": os.environ["PATH"], "WINEPREFIX": folder}, folder)


def start(wine, known=True, gadget="/lib/none.so", session=None, **options):
    proton(disk + "/Proton", wine)
    launcher._stop = launcher._hung_up = launcher._unread = False
    launcher.matches_profile = lambda game, profile: known
    launcher.ensure_linux_gadget = lambda: gadget
    launcher.find_game_gadget = lambda profile: session
    args = argparse.Namespace(**{"no_hooks": False, "leave_game": False, "crash_log": False, "probe": None, **options})
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = launcher.run_proton_with_gadget("Darkest.exe", disk, launcher.load_settings(), args)
    return code, out.getvalue(), launcher._unread


with tempfile.TemporaryDirectory() as disk:
    real_gadget = launcher.ensure_linux_gadget
    launcher.TOOLS_DIR = disk + "/tools"

    # ---- the first start ever, without anything that needs the gadget
    code, text, unread = start("sleep 0.1", known=False, gadget=None)
    check("an unknown version of the game also starts on a new installation", [code, "did the game update?" in text], [0, True])

    # ---- the gadget only listens to this launcher
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        launcher.GADGET_PORT = port = s.getsockname()[1]
    so = real_gadget()
    if so:
        check("only the player can read the token", oct(os.stat(so[:-3] + ".config").st_mode & 0o777), "0o600")
        host = subprocess.Popen(["cat"], env={**os.environ, "LD_PRELOAD": so}, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)

        def attach(**login):
            device = frida.get_device_manager().add_remote_device(f"127.0.0.1:{port}", **login)
            try:
                session = device.attach("Gadget")
                script = session.create_script("rpc.exports = { pid: () => Process.id };")
                script.load()
                pid = script.exports_sync.pid()
                session.detach()
                return pid == host.pid
            except Exception:
                return False
            finally:
                frida.get_device_manager().remove_remote_device(f"127.0.0.1:{port}")

        try:
            deadline = time.time() + 10
            while not (ours := attach(**launcher.GADGET_LOGIN)) and time.time() < deadline:
                time.sleep(0.1)
            check("the launcher can log in", ours)
            check("... and finds the port by its process", launcher.gadget_ports(), [port])
            check("without the token nobody can", attach(origin=launcher.GADGET_LOGIN["origin"]), False)
            check("... nor with a wrong one", attach(**{**launcher.GADGET_LOGIN, "token": "guess"}), False)
            with socket.create_connection(("127.0.0.1", port), 5) as s:
                s.sendall(b"GET /ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\nOrigin: https://evil.example\r\n\r\n")
                check("a web page is refused", b" 101 " in s.recv(200), False)
        finally:
            host.kill()
            host.wait()

        # A program that answers nothing must not get the token, nor stop the launcher.
        silent = socket.create_server(("127.0.0.1", 0))
        launcher.GADGET_PORT, normal = silent.getsockname()[1], launcher.GADGET_PORT
        check("other programs' ports are not asked", launcher.gadget_ports(), [])
        ports, launcher.gadget_ports = launcher.gadget_ports, lambda: [launcher.GADGET_PORT]
        launcher.GADGET_ANSWER, began = 0.5, time.time()
        found = launcher.find_game_gadget(launcher.load_target_profile("windows"))
        check("a gadget that does not answer is given up", [found, time.time() - began < 5], [None, True])
        launcher.GADGET_PORT, launcher.gadget_ports = normal, ports
        silent.close()

    # ---- a folder with a space in its name
    if so:
        launcher.TOOLS_DIR = disk + "/My Games: DD"
        spaced = real_gadget()
        launcher.TOOLS_DIR = disk + "/tools"
        os.environ["XDG_RUNTIME_DIR"] = disk
        host = subprocess.Popen(["cat"], env={**os.environ, "LD_PRELOAD": launcher._preloadable(spaced)}, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        try:
            deadline = time.time() + 10
            while not (ours := attach(**launcher.GADGET_LOGIN)) and time.time() < deadline:
                time.sleep(0.1)
            check("the gadget also loads from a folder with a space and a colon, with its settings", ours)
        finally:
            host.kill()
            host.wait()
        os.environ["XDG_RUNTIME_DIR"] = "/none"
        check("... or the launcher knows that it cannot", launcher._preloadable(spaced), None)
        os.environ["XDG_RUNTIME_DIR"] = disk

    # ---- what the player is told
    code, text, unread = start("sleep 0.3", known=False, gadget=None)
    check("after a game update the reason is given at once", [code, "did the game update?" in text, unread], [0, True, True])
    code, text, unread = start("sleep 0.3", gadget=None)
    check("without the gadget nothing starts, and it says so", [code, "was not started" in text], [1, True])
    code, text, unread = start("exit 3")
    check("a game that closes at once is not called running", [code, "the game closed before" in text, "runs without" in text], [1, True, False])
    launcher.GADGET_WAIT = 0.3
    code, text, unread = start("sleep 1.5")
    check("hooks that never come are reported", [code, "could not be loaded" in text, unread], [0, True, True])
    code, text, unread = start('echo "[$LD_PRELOAD]"; sleep 0.2', no_hooks=True)
    with open(launcher.TOOLS_DIR + "/proton_gadget.log") as f:
        check("--no-hooks starts the plain game", ["THE HOOKS ARE OFF" in text, f.read()], [True, "[]\n"])

    # ---- mistakes before the start
    def no_proton(game_dir):
        raise RuntimeError("no Proton found")
    find, launcher._find_proton = launcher._find_proton, lambda *a: no_proton(a)
    fake_env, out = launcher._proton_env, io.StringIO()
    launcher._proton_env = real_env
    options = argparse.Namespace(no_hooks=True, leave_game=False, crash_log=False, probe=None)
    with contextlib.redirect_stdout(out):
        code = launcher.run_proton_with_gadget("Darkest.exe", disk, launcher.load_settings(), options)
        launcher._proton_env = lambda game_dir: ({"WINEPREFIX": disk + "/none"}, disk)
        code = [code, launcher.run_proton_with_gadget("Darkest.exe", disk, launcher.load_settings(), options)]
    launcher._find_proton, launcher._proton_env = find, fake_env
    check("no Proton, and a game that Steam never set up, are explained",
          [code, "ERROR: no Proton found" in out.getvalue(), "once from Steam first" in out.getvalue()], [[1, 1], True, True])

    # ---- the game already runs: under Wine its name is a Windows path
    for name in (r"Z:\games\Darkest.exe", "/games/darkest.bin.x86_64"):
        running = subprocess.Popen([name, "20"], executable=shutil.which("sleep"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ready = real_ready()
        running.kill()
        running.wait()
        check(f"{name} is not started twice", [ready, "already running" in out.getvalue()], [False, True])

    # ---- a mod with mistakes does not stop the game, nor hide the others
    game_dir, session = disk + "/library/common/DarkestDungeon", []
    for mod, art in (("Bad", ".area_pos_offset 1..5 ."), ("Good", ".area_pos_offset 5 0")):
        for path, text in ((f"{mod}/heroes/crusader/x_{mod}_crusader_E/crusader.art.darkest", f'combat_skill: .id "smite" {art}\n'),
                           (f"{mod}/heroes/crusader/x_{mod}_crusader_E/anim/crusader.sprite.idle.png", "not a picture")):
            os.makedirs(os.path.dirname(f"{game_dir}/mods/{path}"), exist_ok=True)
            with open(f"{game_dir}/mods/{path}", "w") as f:
                f.write(text)
    with open(f"{game_dir}/mods/Bad/heroes/crusader/x_Bad_crusader_E/fx", "w") as f:
        f.write("a file where a folder belongs")

    class Session:
        def create_script(self, source, name):
            return argparse.Namespace(on=lambda *a: None, load=lambda: None, post=session.append)
    for broken in (False, True):
        session.clear()
        if broken:
            launcher.discover_variants = lambda *a: 1 / 0
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            launcher.matches_profile = lambda game, profile: True
            launcher.load_hooks(Session(), "windows", "Darkest.exe", game_dir, launcher.load_settings(),
                                argparse.Namespace(no_hooks=False, probe=None))
        skins = next(m["payload"] for m in session if m["type"] == "hero_skins")
        check("a failing search only loses its own part" if broken else "a typo is reported with its file, and other mods work",
              [[s[2]["skills"]["smite"]["offsets"][0] for s in skins["crusader"]],
               "x_Bad_crusader_E/crusader.art.darkest: .area_pos_offset needs two numbers" in out.getvalue(), "division by zero" in out.getvalue()],
              [[0.0, 5.0], True, broken])

    # ---- closing the window
    for how, want in (("window", True), ("Ctrl+C", False)):
        proton(disk + "/Proton", f'echo $$ > "{disk}/pid"; exec sleep 30')
        with contextlib.suppress(FileNotFoundError):
            os.remove(disk + "/pid")
        pid, window = pty.fork()
        if pid == 0:  # the launcher, in a window of its own
            signal.signal(signal.SIGHUP, launcher._handle_hangup)
            signal.signal(signal.SIGINT, launcher._handle_signal)
            launcher._stop = launcher._hung_up = False
            launcher.matches_profile = lambda game, profile: False
            args = argparse.Namespace(no_hooks=False, leave_game=False, crash_log=False, probe=None)
            os._exit(launcher.run_proton_with_gadget("Darkest.exe", disk, launcher.load_settings(), args))
        deadline = time.time() + 10
        while time.time() < deadline and not (os.path.exists(disk + "/pid") and os.path.getsize(disk + "/pid")):
            time.sleep(0.05)
        time.sleep(0.3)
        if how == "window":
            os.close(window)
        else:
            os.write(window, b"\x03")
        code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        with open(disk + "/pid") as f:
            game = int(f.read())
        alive = launcher.game_alive(game)
        check(f"{how}: the launcher ends by itself, and the game {'stays open' if want else 'closes'}", [code, alive], [0, want])
        if alive:
            os.kill(game, signal.SIGKILL)
finish()
