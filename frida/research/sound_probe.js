// Which sounds start, and which are still playing? Windows build only (fmodstudio.dll).
//   python3 launch_dd.py --probe frida/research/sound_probe.js
// Look for 'sound' in logs/launcher.log. A mod's sounds have no path: search for the id
// in the mod's audio/*.guid_overrides.json.
const FMOD = Process.getModuleByName("fmodstudio.dll");
const INSTANCE = "@EventInstance@Studio@FMOD@@", DESCRIPTION = "@EventDescription@Studio@FMOD@@";
const RESULT = "?AW4FMOD_RESULT@@";
const fn = (name, args) => new NativeFunction(FMOD.getExportByName(name), "int", args);
const getDescription = fn("?getDescription" + INSTANCE + "QEBA" + RESULT + "PEAPEAVEventDescription@23@@Z", ["pointer", "pointer"]);
const getState = fn("?getPlaybackState" + INSTANCE + "QEBA" + RESULT + "PEAW4FMOD_STUDIO_PLAYBACK_STATE@@@Z", ["pointer", "pointer"]);
const getID = fn("?getID" + DESCRIPTION + "QEBA" + RESULT + "PEAUFMOD_GUID@@@Z", ["pointer", "pointer"]);
const getPath = fn("?getPath" + DESCRIPTION + "QEBA" + RESULT + "PEADHPEAH@Z", ["pointer", "pointer", "int", "pointer"]);
const started = new Date();
const seconds = () => Math.round((new Date() - started) / 1000);
const playing = {}; // EventInstance -> name

function nameOf(instance) {
  const out = Memory.alloc(0x200), size = Memory.alloc(4);
  if (getDescription(instance, out) !== 0) return "?";
  const description = out.readPointer();
  if (getID(description, out) !== 0) return "?";
  const hex = (n, digits) => n.toString(16).padStart(digits, "0");
  const tail = Array.from(new Uint8Array(out.add(8).readByteArray(8)), (b) => hex(b, 2)).join("");
  const id = `{${hex(out.readU32(), 8)}-${hex(out.add(4).readU16(), 4)}-${hex(out.add(6).readU16(), 4)}-${tail.slice(0, 4)}-${tail.slice(4)}}`;
  return getPath(description, out, 0x200, size) === 0 ? id + " " + out.readUtf8String() : id;
}
Interceptor.attach(FMOD.getExportByName("?start" + INSTANCE + "QEAA" + RESULT + "XZ"), {
  onEnter(args) {
    try {
      const name = playing[args[0]] = nameOf(args[0]);
      send({ m: "sound", at: seconds(), start: name });
    } catch (e) { send({ m: "soundErr", err: String(e) }); }
  }
});
let last = "";
setInterval(() => {
  const state = Memory.alloc(4);
  for (const at in playing) // 2 is stopped; a released instance gives an error
    if (getState(ptr(at), state) !== 0 || state.readS32() === 2) delete playing[at];
  const now = Object.values(playing).sort();
  if (now.join() === last) return;
  last = now.join();
  send({ m: "sound", at: seconds(), stillPlaying: now });
}, 3000);
send({ status: "sound_probe armed" });
