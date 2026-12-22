// Activate H's existing state on selection and read the active skeleton's root-scale fingerprint.
const MAIN = Process.enumerateModules()[0];
const BASE = MAIN.base;
function va(a) { return BASE.add(a - 0x400000); }
const H_SD = ptr("0x7fa7684393b0");
const SetAnim = new NativeFunction(va(0xa74b30), "int", ["pointer", "pointer", "int", "int"]);
const idle = Memory.allocUtf8String("idle");
let swaps = 0;
Interceptor.attach(va(0xa76650), {
  onEnter(args) {
    try {
      const sprite = args[0];
      const begin = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      if (count < 2) return;
      let hIdx = -1;
      for (let i = 0; i < count; i++) if (begin.add(i * 0x30 + 8).readPointer().equals(H_SD)) { hIdx = i; break; }
      const firstSd = begin.add(8).readPointer().toString();
      if (hIdx > 0 && swaps < 3) {
        const tmp = Memory.alloc(0x30);
        tmp.writeByteArray(new Uint8Array(begin.readByteArray(0x30)));
        begin.writeByteArray(new Uint8Array(begin.add(hIdx * 0x30).readByteArray(0x30)));
        begin.add(hIdx * 0x30).writeByteArray(new Uint8Array(tmp.readByteArray(0x30)));
        SetAnim(sprite, idle, 1, 0);
        swaps++;
      }
      const firstSd2 = begin.add(8).readPointer().toString();
      const skel = begin.add(0x10).readPointer();
      let rootScale = null;
      try { rootScale = skel.add(0x18).readPointer().add(0x48).readFloat(); } catch (e) {}
      send({ step: "active", count, firstBefore: firstSd, firstAfter: firstSd2, hIdx, swapped: swaps, activeRootScale: rootScale });
    } catch (e) { send({ step: "error", error: String(e) }); }
  }
});
send({ status: "activate probe armed", hsd: H_SD.toString() });
