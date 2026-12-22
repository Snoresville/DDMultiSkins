// Compare root bone transforms of the base and H skeletons.
const MAIN = Process.enumerateModules()[0];
const BASE = MAIN.base;
function va(a) { return BASE.add(a - 0x400000); }
const H_SD = ptr("0x7fa7684393b0");
function hexLines(p, len) {
  try {
    const a = new Uint8Array(p.readByteArray(len));
    const out = [];
    for (let i = 0; i < a.length; i += 16) {
      let line = ("0000" + i.toString(16)).slice(-4) + ": ";
      for (let j = 0; j < 16 && i + j < a.length; j++) line += ("0" + a[i + j].toString(16)).slice(-2) + " ";
      out.push(line);
    }
    return out;
  } catch (e) { return ["<err>"]; }
}
function floats(p, len) {
  const out = [];
  for (let i = 0; i + 4 <= len; i += 4) {
    try { const f = p.add(i).readFloat(); if (f !== 0 && Math.abs(f) < 100000) out.push("0x" + i.toString(16) + "=" + f); } catch (e) {}
  }
  return out;
}
let done = false;
Interceptor.attach(va(0xa76650), {
  onEnter(args) {
    if (done) return;
    try {
      const sprite = args[0];
      const begin = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      let hIdx = -1;
      for (let i = 1; i < count; i++) if (begin.add(i * 0x30 + 8).readPointer().equals(H_SD)) { hIdx = i; break; }
      if (hIdx < 0) return;
      done = true;
      const baseSkel = begin.add(0x10).readPointer();
      const hSkel = begin.add(hIdx * 0x30 + 0x10).readPointer();
      const baseRoot = baseSkel.add(0x18).readPointer();
      const hRoot = hSkel.add(0x18).readPointer();
      send({
        step: "roots", baseRoot: baseRoot.toString(), hRoot: hRoot.toString(),
        baseFloats: floats(baseRoot, 0x80), hFloats: floats(hRoot, 0x80),
        baseHex: hexLines(baseRoot, 0x80), hHex: hexLines(hRoot, 0x80)
      });
    } catch (e) { send({ step: "rootError", error: String(e) }); }
  }
});
send({ status: "root probe armed" });
