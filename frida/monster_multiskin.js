// Apply a monster class's skin list when the class is assigned to an actor.
// The shipped code hardcodes SetColourVariation(0) behind a flag that is 0 for
// most monsters; this applies skin 0 whenever the class actually has entries.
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
const SetColour = new NativeFunction(va(0xd70670), "void", ["pointer", "int"]);
let dbgCount = 0;
function dbg(o) { if (dbgCount < 150) { dbgCount++; try { send(o); } catch (e) {} } }

Interceptor.attach(va(0xf3cae0), { // Monster::SetMonsterClass(ActorClassChange::Parameters const&)
  onEnter(args) { this.actor = args[0]; },
  onLeave(ret) {
    try {
      const actor = this.actor;
      const cls = actor.add(0x1460).readPointer();
      if (cls.isNull()) return;
      const begin = cls.add(0x600).readPointer();
      const end = cls.add(0x608).readPointer();
      const count = end.sub(begin).toInt32() / 512;
      if (count <= 0) return;
      const index = Math.floor(Math.random() * count);
      SetColour(actor, index);
      dbg({ monster: text(cls.add(0x48), 64), skins: count, applied: index, path: text(begin.add(index * 512), 512) });
    } catch (e) { dbg({ monsterError: String(e) }); }
  }
});
send({ status: "monster_multiskin armed" });
