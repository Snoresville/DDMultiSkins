"""Local mod titles on the Linux build, using the game's own project.xml reader.

The game is started frozen and never resumed: it opens no window and touches no save.
"""
import os

from common import REPO, check, find_game_binary, finish, frida, is_problem, launcher, skip

DECLARATION = b'<?xml version="1.0" encoding="utf-8"?>\n'


def project(title):
    return DECLARATION + b"<project>\n\t<ItemDescriptionShort/>\n\t" + title + b"\n\t<VersionMajor>3</VersionMajor>\n</project>\n"


CASES = [  # name, title element, title the mod should get
    ("a plain title", b"<Title>Lustiest Lair: Expanded</Title>", "Lustiest Lair: Expanded"),
    ("escaped characters", b"<Title>A &amp; B&apos;s &lt;mod&gt;</Title>", "A & B's <mod>"),
    ("a title starting with an escape", b"<Title>&lt;b</Title>", "<b"),
    ("Chinese characters", "<Title>阎罗王/The Yama Boss Mod</Title>".encode(), "阎罗王/The Yama Boss Mod"),
    ("a commented-out title", b"<!-- <Title>no</Title> --><Title>yes</Title>", "yes"),
    ("a title that is too long", b"<Title>" + b"x" * 700 + b"</Title>", "x" * 511),
    ("an empty title", b"<Title></Title>", ""),
    ("a self-closing title", b"<Title/>", ""),
    ("no title", b"", ""),
]
PROBE = """
const symbol = (name) => Process.enumerateModules()[0].enumerateSymbols().find((s) => s.name === name).address;
const METADATA = 0x6e0; // UserGeneratedContent: its UGCProjectMetadata
const create = new NativeFunction(symbol("_ZN20UserGeneratedContentC1Ev"), "void", ["pointer"]);
const title = new NativeFunction(symbol("_ZNK20UserGeneratedContent8GetTitleEv"), "pointer", ["pointer"]);
const major = new NativeFunction(symbol("_ZNK20UserGeneratedContent15GetVersionMajorEv"), "uint", ["pointer"]);
const read = new NativeFunction(T.fn("ReadProjectXml"), "uint8", ["pointer", "pointer", "pointer"]);
rpc.exports = {
  symbolMatches() { return symbol("_ZN18UGCProjectMetadata11ReadXMLFileEPcP6Logger").equals(T.fn("ReadProjectXml")); },
  read(data) {
    const mod = Memory.alloc(0x2000), xml = Memory.alloc(data.byteLength + 1);
    xml.writeByteArray(data);
    create(mod);
    read(mod.add(METADATA), xml, ptr(0));
    return [title(mod).readUtf8String(), major(mod)];
  },
};
"""

path, profile = find_game_binary("linux")
# Steam removes these when the game is switched to Proton, and a copy may lack them.
if not os.path.isdir(os.path.join(os.path.dirname(path), "lib64")):
    skip(f"{path} cannot start without the game's lib64/ folder next to it")
messages = []
device = frida.get_local_device()
pid = device.spawn([path], cwd=launcher.game_dir_for(path))
try:
    session = device.attach(pid)

    def load(source):
        script = session.create_script(source)
        script.on("message", lambda message, data: messages.append(message))
        script.load()
        return script.exports_sync

    probe = load(launcher.hook_prefix("linux", profile) + PROBE)
    check("the hooked function is the project.xml reader", probe.symbol_matches())
    check("the game alone still loses the title (if not, the hook is not needed)", probe.read(project(CASES[0][1])), ["", 3])
    load(launcher.hook_source(os.path.join(REPO, "frida", "linux_mod_titles.js"), "linux", profile))
    for name, element, want in CASES:
        check(name, probe.read(project(element)), [want, 3])
    check("no hook errors", [m for m in messages if is_problem(m) and "<Title>" not in str(m)], [])
    session.detach()  # or Frida reports the killed game to a Python that is already shutting down, which crashes
finally:
    device.kill(pid)
finish()
