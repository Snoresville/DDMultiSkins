// Give selected monster classes a skin list at runtime and pick one at random
// per spawned instance. The shipped engine never populates MonsterClass+0x600.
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
const SetColour = new NativeFunction(va(0xd70670), "void", ["pointer", "int"]);

// Skin roots per base class name (as stored: trailing slash like the engine's).
const SKINS = {
  skeleton_common: [
    "monsters/skeleton_common/zz_skeleton_common_A//",
    "monsters/skeleton_common/zz_skeleton_common_B//",
    "monsters/skeleton_common/zz_skeleton_common_C//",
  ],
  cultist_witch: [
    "monsters/cultist_witch/zz_cultist_witch_A//",
    "monsters/cultist_witch/zz_cultist_witch_B//",
    "monsters/cultist_witch/zz_cultist_witch_C//",
  ],
  cultist_brawler: [
    "monsters/cultist_brawler/zz_cultist_brawler_A//",
    "monsters/cultist_brawler/zz_cultist_brawler_B//",
    "monsters/cultist_brawler/zz_cultist_brawler_C//",
  ],
};
const appended = {};
let dbgCount = 0;
function dbg(o) { if (dbgCount < 200) { dbgCount++; try { send(o); } catch (e) {} } }

function ensureSkins(cls, paths) {
  const key = cls.toString();
  if (appended[key]) return;
  const begin = cls.add(0x600).readPointer();
  const end = cls.add(0x608).readPointer();
  const n = end.sub(begin).toInt32() / 512;
  for (let i = 0; i < n; i++) if (paths.indexOf(text(begin.add(i * 512), 512)) >= 0) return;
  const total = n + paths.length;
  const buf = malloc(total * 512);
  if (n > 0) buf.writeByteArray(new Uint8Array(begin.readByteArray(n * 512)));
  for (let i = 0; i < paths.length; i++) {
    const e = buf.add((n + i) * 512);
    e.writeByteArray(new Uint8Array(512));
    e.writeUtf8String(paths[i]);
  }
  cls.add(0x600).writePointer(buf);
  cls.add(0x608).writePointer(buf.add(total * 512));
  cls.add(0x610).writePointer(buf.add(total * 512));
  appended[key] = true;
  dbg({ step: "skins-appended", class: text(cls.add(0x48), 64), oldCount: n, newCount: total });
}

Interceptor.attach(va(0xf3cae0), { // Monster::SetMonsterClass(ActorClassChange::Parameters const&)
  onEnter(args) { this.actor = args[0]; },
  onLeave(ret) {
    try {
      const actor = this.actor;
      const cls = actor.add(0x1460).readPointer();
      if (cls.isNull()) return;
      const name = text(cls.add(0x48), 64);
      const paths = name && SKINS[name];
      if (paths) ensureSkins(cls, paths);
      const begin = cls.add(0x600).readPointer();
      const end = cls.add(0x608).readPointer();
      const count = end.sub(begin).toInt32() / 512;
      if (count <= 0) return;
      const index = Math.floor(Math.random() * count);
      SetColour(actor, index);
      dbg({ monster: name, skins: count, applied: index, path: text(begin.add(index * 512), 512) });
    } catch (e) { dbg({ monsterError: String(e) }); }
  }
});
send({ status: "monster_multiskin armed (v2 runtime skin list)" });
