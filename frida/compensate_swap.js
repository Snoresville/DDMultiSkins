// Per-skin skeleton selection with root-scale compensation and full restore.
const MAIN = Process.enumerateModules()[0];
const BASE = MAIN.base;
function va(a) { return BASE.add(a - 0x400000); }
const H_SD = ptr("0x7fa7684393b0");
const H_ROOT = "heroes/crusader/zz_crusader_H//";
const SetAnim = new NativeFunction(va(0xa74b30), "int", ["pointer", "pointer", "int", "int"]);
const idle = Memory.allocUtf8String("idle");
let saved = null;

function swap(begin, i, j) {
  if (i === j) return;
  const tmp = Memory.alloc(0x30);
  tmp.writeByteArray(new Uint8Array(begin.add(i * 0x30).readByteArray(0x30)));
  begin.add(i * 0x30).writeByteArray(new Uint8Array(begin.add(j * 0x30).readByteArray(0x30)));
  begin.add(j * 0x30).writeByteArray(new Uint8Array(tmp.readByteArray(0x30)));
}
function rootOf(begin, i) {
  return begin.add(i * 0x30 + 0x10).readPointer().add(0x18).readPointer();
}
function scan(begin, count) {
  let hIdx = -1, baseIdx = -1;
  for (let i = 0; i < count; i++) {
    const sd = begin.add(i * 0x30 + 8).readPointer();
    if (sd.equals(H_SD)) { if (hIdx < 0) hIdx = i; }
    else if (baseIdx < 0) baseIdx = i;
  }
  return { hIdx, baseIdx };
}
Interceptor.attach(va(0xa76650), {
  onEnter(args) {
    try {
      const sprite = args[0];
      const path = (() => {
        try {
          const a = new Uint8Array(args[1].readByteArray(256));
          let s = ""; for (let i = 0; i < a.length && a[i] !== 0; i++) s += String.fromCharCode(a[i]);
          return s;
        } catch (e) { return ""; }
      })();
      const begin = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      if (count < 2) return;
      const isH = path.indexOf(H_ROOT) === 0;
      let s = scan(begin, count);
      if (s.hIdx < 0 || s.baseIdx < 0) { send({ step: "skip", isH, hIdx: s.hIdx, baseIdx: s.baseIdx, count }); return; }
      if (isH) {
        swap(begin, 0, s.hIdx);
        s = scan(begin, count);
        const baseRoot = rootOf(begin, s.baseIdx);
        const hRoot = rootOf(begin, s.hIdx);
        if (!saved) saved = { root: hRoot, bytes: new Uint8Array(hRoot.add(0x40).readByteArray(16)) };
        hRoot.add(0x40).writeByteArray(new Uint8Array(baseRoot.add(0x40).readByteArray(16)));
        SetAnim(sprite, idle, 1, 0);
        send({ step: "compensated", hIdx: s.hIdx, baseIdx: s.baseIdx, hRoot: hRoot.toString(), after: hRoot.add(0x40).readU32().toString() });
      } else {
        if (saved) {
          saved.root.add(0x40).writeByteArray(saved.bytes);
          send({ step: "rootRestored", root: saved.root.toString() });
          saved = null;
        }
        if (s.hIdx === 0) {
          swap(begin, 0, s.baseIdx);
          SetAnim(sprite, idle, 1, 0);
          send({ step: "baseFront", baseIdx: s.baseIdx });
        }
      }
    } catch (e) { send({ step: "error", error: String(e) }); }
  }
});
send({ status: "compensate armed" });
