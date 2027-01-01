#!/usr/bin/env python3
"""Build the downloads of a release into dist/, for the system this runs on.

    pip install -r release/requirements.txt
    python release/build.py            # the program for this system
    python release/build.py prototype  # the test mod, the same for both systems

GitHub runs this for both systems, see .github/workflows/release.yml.
"""
import ast
import glob
import importlib.metadata
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST, WORK = os.path.join(REPO, "dist"), os.path.join(REPO, "build")
WINDOWS = sys.platform == "win32"
sys.path.append(REPO)
import launch_dd as launcher  # noqa: E402

VERSION = launcher._version()


def tracked(*folders):
    """Only files that are in Git: no logs, settings or downloads of whoever builds this."""
    return subprocess.check_output(["git", "ls-files", "-z", *folders], cwd=REPO, text=True, encoding="utf-8").split("\0")[:-1]


def archive(name, files):
    """files: name inside the archive -> path. A .tar.gz keeps the program executable on Linux."""
    path = os.path.join(DIST, name)
    if name.endswith(".zip"):
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for inside, source in files.items():
                z.write(source, inside)
    else:
        with tarfile.open(path, "w:gz") as t:
            for inside, source in files.items():
                t.add(source, inside, filter=lambda i: i.replace(uid=0, gid=0, uname="", gname="", deep=False))
    print(f"{path}: {os.path.getsize(path) / 1e6:.0f} MB, {len(files)} files")


def system_licences(libraries):
    """{name in the archive: licence text} of the Linux packages these libraries come from."""
    def ask(*command):
        result = subprocess.run(command, capture_output=True, text=True)
        return result.stdout.split("\n")[:-1] if result.returncode == 0 else []

    found = {}
    for path in sorted(map(os.path.realpath, libraries)):
        if shutil.which("dpkg"):  # it may know a file in /usr/lib as /lib
            owner = next((o for p in (path, path.removeprefix("/usr")) for o in ask("dpkg", "-S", p)), "").split(":")[0]
            texts = glob.glob(f"/usr/share/doc/{owner}/copyright") if owner else []
        else:
            owner = (ask("rpm", "-qf", "--qf", "%{NAME}\n", path) or [""])[0]
            texts = [t for t in ask("rpm", "-q", "--licensefiles", owner) if os.path.isfile(t)] if owner else []
        if not texts:
            problem = f"no licence text for {path} (package: {owner or 'unknown'})"
            assert not shutil.which("dpkg"), problem  # GitHub's builds are the ones people get
            print(f"WARNING: {problem}: do not give this build to others")
        found.update({f"licences/{owner}/{os.path.basename(t)}": t for t in texts})
    return found


def bundled_libraries():
    """Libraries of the system that PyInstaller put into the program. Python's own come with its licence."""
    with open(os.path.join(WORK, "work", "DDAnimationsUnbound", "Analysis-00.toc"), encoding="utf-8") as f:
        entries = [e for part in ast.literal_eval(f.read()) if isinstance(part, list) for e in part if isinstance(e, tuple) and len(e) == 3]
    packages = os.path.dirname(str(importlib.metadata.distribution("frida").locate_file("frida")))
    own = [os.path.dirname(os.__file__) + os.sep, packages + os.sep, REPO + os.sep]
    if sys.base_prefix != "/usr":  # a Python of its own, with everything in one folder
        own.append(sys.base_prefix + os.sep)
    return {path for _, path, kind in entries if kind == "BINARY" and not path.startswith(tuple(own))
            and "/libpython" not in path}


def program():
    data = [f for f in tracked("frida", "settings.json", "VERSION", "LICENSE") if not f.startswith("frida/research/")]
    if not WINDOWS:
        gadget = launcher.ensure_linux_gadget()
        assert gadget, "no Frida Gadget"
        data.append(os.path.relpath(gadget, REPO))
    options = []
    for f in data:  # in a folder of their own: the hooks' folder has the name of the frida package
        options += ["--add-data", os.path.join(REPO, f) + os.pathsep + os.path.join("app", os.path.dirname(f))]
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--console", "--noconfirm", "--clean", "--noupx",
                    "--name", "DDAnimationsUnbound", "--hidden-import", "frida", "--distpath", os.path.join(WORK, "out"),
                    "--workpath", os.path.join(WORK, "work"), "--specpath", WORK, *options,
                    os.path.join(REPO, "launch_dd.py")], check=True, cwd=WORK)
    exe = os.path.join(WORK, "out", "DDAnimationsUnbound" + (".exe" if WINDOWS else ""))
    subprocess.run([exe, "--self-test"], check=True, timeout=120)

    frida = next(str(f.locate()) for f in importlib.metadata.files("frida") if f.name == "COPYING")
    python = next(p for p in (os.path.join(sys.base_prefix, "LICENSE.txt"), os.path.join(os.path.dirname(os.__file__), "LICENSE.txt"))
                  if os.path.isfile(p))
    files = {os.path.basename(exe): exe, "README.txt": os.path.join(REPO, "release", "README.txt"),
             "LICENSE.txt": os.path.join(REPO, "LICENSE"), "licences/Frida.txt": frida,
             "licences/Frida-components.txt": os.path.join(REPO, "release", "frida-components.txt"), "licences/Python.txt": python}
    if not WINDOWS:  # there Python's own text covers the libraries it comes with
        files.update(system_licences(bundled_libraries()))
    archive("DDAnimationsUnbound-windows.zip" if WINDOWS else "DDAnimationsUnbound-linux.tar.gz",
            files if WINDOWS else {"DDAnimationsUnbound/" + k: v for k, v in files.items()})


def prototype():
    files = {"ZZPrototype" + f[len("mod"):]: os.path.join(REPO, f) for f in tracked("mod")}
    archive("DDAnimationsUnbound-prototype.zip", {**files, "ZZPrototype/LICENSE.txt": os.path.join(REPO, "LICENSE")})


if __name__ == "__main__":
    os.makedirs(DIST, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    prototype() if sys.argv[1:] == ["prototype"] else program()
