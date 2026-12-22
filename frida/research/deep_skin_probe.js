// Read-only: on each SetColourVariation, dump the actor's skin path, sprite states and skeleton names.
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
function dumpSprite(sprite) {
  const rec = { sprite: sprite.toString() };
  if (sprite.isNull()) return rec;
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
  return rec;
}
let calls = 0;
Interceptor.attach(va(0xd70670), {
  onEnter(args) {
    if (calls >= 25) return;
    calls++;
    const rec = { call: calls, actor: args[0].toString(), index: args[1].toInt32() };
    try {
      const cls = args[0].add(0x1300).readPointer();
      rec.className = text(cls.add(0x48), 64);
      const begin = cls.add(0x600).readPointer(), end = cls.add(0x608).readPointer();
      rec.skinCount = end.sub(begin).toInt32() / 512;
      rec.skinPath = text(begin.add(rec.index * 512), 512);
      rec.skinPaths = [];
      for (let i = 0; i < Math.min(rec.skinCount, 12); i++) rec.skinPaths.push(text(begin.add(i * 512), 512));
    } catch (e) { rec.classError = String(e); }
    try { rec.sprite = dumpSprite(args[0].add(0x10e0).readPointer()); } catch (e) { rec.spriteError = String(e); }
    send(rec);
  }
});
send({ status: "deep probe armed" });
