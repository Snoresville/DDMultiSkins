// Read-only: dump the three path vectors of the crusader class.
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
  } catch (e) { return "<err>"; }
}
function findClass(regAddr, name) {
  const begin = ptr(regAddr).readPointer(), end = ptr(regAddr).add(8).readPointer();
  const n = end.sub(begin).toInt32() / 8;
  for (let i = 0; i < n; i++) {
    const o = begin.add(i * 8).readPointer();
    if (!o.isNull() && text(o.add(0x48), 64) === name) return o;
  }
  return null;
}
function dumpVec(cls, off) {
  try {
    const begin = cls.add(off).readPointer();
    const end = cls.add(off + 8).readPointer();
    const n = end.sub(begin).toInt32() / 512;
    const out = [];
    for (let i = 0; i < Math.min(n, 24); i++) out.push(text(begin.add(i * 512), 512));
    return { offset: "0x" + off.toString(16), count: n, entries: out };
  } catch (e) { return { offset: "0x" + off.toString(16), error: String(e) }; }
}
setTimeout(function () {
  const c = findClass(0x36baae0, "crusader");
  if (!c) { send({ error: "crusader not found" }); return; }
  send({ cls: c.toString(), v5d0: dumpVec(c, 0x5d0), v5e8: dumpVec(c, 0x5e8), v600: dumpVec(c, 0x600) });
}, 500);
