"""Starting without the frida package, with a stand-in for pip. Nothing is downloaded."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile

from common import REPO, check, finish, launcher

real = sys.modules.pop("frida")
elsewhere = sys.path[:]
calls = []


def start(pip):
    """need_frida() in a Python that has no frida, where pip does what the function says."""
    def run(command, **options):
        calls.append(command)
        return subprocess.CompletedProcess(command, pip(command[command.index("--target") + 1]))
    launcher.frida, launcher.subprocess.run = None, run
    sys.modules.pop("frida", None)
    sys.path[:] = [p for p in elsewhere if not os.path.isfile(os.path.join(p, "frida", "__init__.py"))]
    assert REPO in sys.path, "its frida/ folder must not be taken for the package"
    calls.clear()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        return launcher.need_frida(), out.getvalue()


def works(folder):
    os.makedirs(folder + "/frida")
    with open(folder + "/frida/__init__.py", "w") as f:
        f.write("__version__ = 'downloaded'\n")
    return 0


real_run = subprocess.run
try:
    with tempfile.TemporaryDirectory() as tools:
        launcher.TOOLS_DIR = tools
        ok, text = start(lambda folder: 1)
        check("a failed download is explained", [ok, launcher.frida, "could not install Frida" in text], [False, None, True])
        ok, text = start(lambda folder: 0)
        check("so is a download that cannot be used", [ok, "could not install Frida" in text], [False, True])
        ok, text = start(works)
        check("a missing frida is downloaded", [ok, launcher.frida.__version__], [True, "downloaded"])
        check("... in the tested version, into tools/", [calls[0][-1], calls[0][-2].startswith(tools)],
              ["frida==" + launcher.FRIDA_VERSION, True])
        ok, text = start(works)
        check("the next start uses it without pip", [ok, launcher.frida.__version__, calls, text], [True, "downloaded", [], ""])
finally:
    subprocess.run = real_run
launcher.frida = real
check("an installed frida is used as it is", [launcher.need_frida(), launcher.frida is real], [True, True])
finish()
