// Stage 1: append skin-local skeleton paths to the class skeleton list at load time.
// Read-only with respect to game code; edits only in-process vectors of the owned game.
const MAIN = Process.enumerateModules()[0];
const BASE = MAIN.base;
function va(a) { return BASE.add(a - 0x400000); }
function text(p, max) {
  try {
    if (!p || p.isNull()) return null;
    const a = new Uint8Array(p.readByteArray(max));
    let s = "";
    for (let i = 0; i < a.length && a[i] !== 0; i++) s += String.fromCharCode(a[i]);
    return s;
  } catch (e) { return null; }
}
const mallocAddr = Module.findGlobalExportByName ? Module.findGlobalExportByName("malloc") : Module.getGlobalExportByName("malloc");
const malloc = new NativeFunction(mallocAddr, "pointer", ["size_t"]);

function findClass(regAddr, name) {
  const begin = ptr(regAddr).readPointer(), end = ptr(regAddr).add(8).readPointer();
  const n = end.sub(begin).toInt32() / 8;
  for (let i = 0; i < n; i++) {
    const o = begin.add(i * 8).readPointer();
    if (!o.isNull() && text(o.add(0x48), 64) === name) return o;
  }
  return null;
}
function vecCount(vecAddr) {
  const begin = ptr(vecAddr).readPointer(), end = ptr(vecAddr).add(8).readPointer();
  return end.sub(begin).toInt32() / 512;
}
function vecEntry(vecAddr, i) {
  return text(ptr(vecAddr).readPointer().add(i * 512), 512);
}
function appendPaths(vecAddr, entries) {
  const begin = ptr(vecAddr).readPointer();
  const end = ptr(vecAddr).add(8).readPointer();
  const n = end.sub(begin).toInt32() / 512;
  const total = n + entries.length;
  const buf = malloc(total * 512);
  if (n > 0) buf.writeByteArray(new Uint8Array(begin.readByteArray(n * 512)));
  for (let i = 0; i < entries.length; i++) {
    const e = buf.add((n + i) * 512);
    e.writeByteArray(new Uint8Array(512));
    e.writeUtf8String(entries[i]);
  }
  ptr(vecAddr).writePointer(buf);
  ptr(vecAddr).add(8).writePointer(buf.add(total * 512));
  ptr(vecAddr).add(16).writePointer(buf.add(total * 512));
  return { oldCount: n, newCount: total };
}

// Skins (stored root form) that ship their own skeletons.
const SKINS_WITH_SKEL = ["heroes/crusader/zz_crusader_H//"];
let done = false;

// Log skeleton loads from our skin folders.
Interceptor.attach(va(0xa691d0), { // new_SpineData_FromFile
  onEnter(args) {
    const p = text(args[1], 512);
    if (p && p.indexOf("zz_crusader_H") >= 0) send({ loadedSkinSkel: p });
  }
});

Interceptor.attach(va(0xd82600), { // ActorClass::CollectRaidAssets(bool)
  onEnter(args) { this.self = args[0]; },
  onLeave() {
    try {
      if (done) return;
      const className = text(this.self.add(0x48), 64);
      if (className !== "crusader") return;
      done = true;
      const crusader = this.self;
      const baseCount = vecCount(crusader.add(0x5d0));
      const baseNames = [];
      for (let i = 0; i < baseCount; i++) {
        const p = vecEntry(crusader.add(0x5d0), i);
        if (p) baseNames.push(p.substring(p.lastIndexOf("/") + 1));
      }
      const toAdd = [];
      const skinCount = vecCount(crusader.add(0x600));
      for (let i = 0; i < skinCount; i++) {
        const root = vecEntry(crusader.add(0x600), i);
        if (!root || SKINS_WITH_SKEL.indexOf(root) < 0) continue;
        const animRoot = root.replace(/\/+$/, "") + "/anim/";
        for (const b of baseNames) toAdd.push(animRoot + b);
      }
      if (toAdd.length) {
        const res = appendPaths(crusader.add(0x5d0), toAdd);
        send({ appended: toAdd.length, first: toAdd[0], ...res });
      } else {
        send({ appended: 0, baseCount, skinCount });
      }
    } catch (e) { send({ stage1Error: String(e) }); }
  }
});
send({ status: "stage1 armed" });
