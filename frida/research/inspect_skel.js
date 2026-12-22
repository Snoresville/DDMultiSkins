// Compare the base and newly-added spSkeleton structs to find display transform differences.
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
function toHexDump(p, len) {
  try {
    const a = new Uint8Array(p.readByteArray(len));
    const out = [];
    for (let i = 0; i < a.length; i += 16) {
      let line = ("0000" + i.toString(16)).slice(-4) + ": ";
      for (let j = 0; j < 16 && i + j < a.length; j++) line += ("0" + a[i + j].toString(16)).slice(-2) + " ";
      out.push(line);
    }
    return out;
  } catch (e) { return ["<err " + e.message + ">"]; }
}
function toFloats(p, len) {
  const out = [];
  for (let i = 0; i + 4 <= len; i += 4) {
    try { out.push({ off: "0x" + i.toString(16), f: p.add(i).readFloat(), u: p.add(i).readU32().toString() }); } catch (e) {}
  }
  return out.filter((x) => x.f !== 0 && Math.abs(x.f) < 10000);
}
const H_ROOT = "heroes/crusader/zz_crusader_H//";
const H_IDLE = "heroes/crusader/zz_crusader_H/anim/crusader.sprite.idle.skel";
const Load = new NativeFunction(va(0xa691d0), "void", ["pointer", "pointer", "int", "pointer"]);
const AddSpine = new NativeFunction(va(0xa73100), "void", ["pointer", "pointer", "int"]);
const GetRes = new NativeFunction(va(0xc44c60), "pointer", ["pointer", "pointer"]);
const handleBuf = Memory.alloc(16); handleBuf.writeByteArray(new Uint8Array(16));
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));
const idlePath = Memory.allocUtf8String(H_IDLE);
let requested = false, done = false;
Interceptor.attach(va(0xa76650), {
  onEnter(args) {
    try {
      const path = text(args[1], 512) || "";
      if (done || path.indexOf(H_ROOT) !== 0) return;
      if (!requested) { requested = true; Load(handleBuf, idlePath, 0, fnBuf); return; }
      const res = GetRes(ptr(0x31d7c58).readPointer(), handleBuf);
      if (res.isNull()) { send({ step: "not-ready" }); return; }
      done = true;
      const sprite = args[0];
      const begin = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      const oldSkel = begin.add(0x10).readPointer();
      AddSpine(sprite, handleBuf, 1);
      const newCount = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      const newSkel = begin.add((newCount - 1) * 0x30 + 0x10).readPointer();
      send({
        step: "dumped", oldCount: count, newCount,
        oldSkel: oldSkel.toString(), newSkel: newSkel.toString(),
        oldHex:  toHexDump(oldSkel, 0x100), newHex:  toHexDump(newSkel, 0x100),
        oldFloats:  toFloats(oldSkel, 0x100), newFloats:  toFloats(newSkel, 0x100)
      });
    } catch (e) { send({ step: "error", error: String(e) }); }
  }
});
send({ status: "inspect armed" });
