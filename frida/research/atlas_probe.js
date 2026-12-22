// Read-only: when atlas textures are overridden for a skin, dump the SpineSprite's state list.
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
let calls = 0;
Interceptor.attach(va(0xa76650), { // SpineSprite::OverrideAtlasTextures(char const*)
  onEnter(args) {
    if (calls >= 20) return;
    calls++;
    const sprite = args[0];
    const rec = { call: calls, path: text(args[1], 512), sprite: sprite.toString() };
    try {
      rec.activeIndex = sprite.add(0x18).readS32();
      const begin = sprite.add(0x20).readPointer();
      const end = sprite.add(0x28).readPointer();
      rec.stateCount = end.sub(begin).toInt32() / 0x30;
      rec.states = [];
      for (let k = 0; k < Math.min(rec.stateCount, 30); k++) {
        const el = begin.add(k * 0x30);
        const sd = el.add(8).readPointer();
        const e = { k: k, sd: sd.toString(), skel: el.add(0x10).readPointer().toString(), anim: el.add(0x18).readPointer().toString() };
        if (!sd.isNull()) {
          try {
            const skelData = sd.add(0x10).readPointer();
            e.names = [];
            for (const off of [0, 8, 0x10, 0x18]) {
              const s = text(skelData.add(off).readPointer(), 64);
              if (s && /^[\x20-\x7e]+$/.test(s)) e.names.push(s);
            }
          } catch (x) {}
        }
        rec.states.push(e);
      }
    } catch (e) { rec.error = String(e); }
    send(rec);
  }
});
send({ status: "atlas probe armed" });
