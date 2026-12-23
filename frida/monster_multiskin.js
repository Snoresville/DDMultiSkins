// Monster multi-skin: populate MonsterClass+0x600 at runtime, pick a random
// skin per instance, and prefer that skin's own skeletons for its animations.
// The shipped engine never populates a monster skin list.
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
const AddSpine = new NativeFunction(va(0xa73100), "void", ["pointer", "pointer", "int"]);
const Load = new NativeFunction(va(0xa691d0), "void", ["pointer", "pointer", "int", "pointer"]);
const GetRes = new NativeFunction(va(0xc44c60), "pointer", ["pointer", "pointer"]);
const FindAnim = new NativeFunction(va(0x1250120), "pointer", ["pointer", "pointer"]);
const FileExists = new NativeFunction(va(0xa5fb20), "int", ["pointer", "int", "pointer"]);
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));

// D/E/F ship the Snores Lewds skeleton; G/H/I are texture-only. Six entries
// per family means a 50/50 roll between a skin with its own skeleton and one
// without, with red/green/blue within each group.
function skinSet(cls) {
  const out = [];
  for (const p of ["D", "E", "F", "G", "H", "I"]) out.push("monsters/" + cls + "/zz_" + cls + "_" + p + "//");
  return out;
}
const SKINS = {
  skeleton_common: skinSet("skeleton_common"),
  cultist_witch: skinSet("cultist_witch"),
  cultist_brawler: skinSet("cultist_brawler"),
};
const appended = {};
const pending = [];    // { handle, path, sprite }
const prefData = {};   // sprite ptr -> [spSkeletonData ptr]
let curPref = [];
let inSetAnim = false;
let inNested = false;
let dbgCount = 0;
function dbg(o) { if (dbgCount < 250) { dbgCount++; try { send(o); } catch (e) {} } }
function rm() { return ptr(0x31d7c58).readPointer(); }

function ensureSkins(cls, paths) {
  const key = cls.toString();
  const begin = cls.add(0x600).readPointer();
  const end = cls.add(0x608).readPointer();
  const n = end.sub(begin).toInt32() / 512;
  const existing = [];
  for (let i = 0; i < n; i++) existing.push(text(begin.add(i * 512), 512));
  const missing = paths.filter((p) => existing.indexOf(p) < 0);
  if (missing.length === 0) { appended[key] = true; return; }
  const total = n + missing.length;
  const buf = malloc(total * 512);
  if (n > 0) buf.writeByteArray(new Uint8Array(begin.readByteArray(n * 512)));
  for (let i = 0; i < missing.length; i++) {
    const e = buf.add((n + i) * 512);
    e.writeByteArray(new Uint8Array(512));
    e.writeUtf8String(missing[i]);
  }
  cls.add(0x600).writePointer(buf);
  cls.add(0x608).writePointer(buf.add(total * 512));
  cls.add(0x610).writePointer(buf.add(total * 512));
  appended[key] = true;
  dbg({ step: "skins-appended", class: text(cls.add(0x48), 64), oldCount: n, newCount: total });
}

// Prefer the spawned skin's skeletons for animation lookups on that sprite.
Interceptor.attach(va(0x1250120), { // spSkeletonData_findAnimation
  onEnter(args) { this.data = args[0]; this.name = args[1]; },
  onLeave(retval) {
    if (!inSetAnim || inNested || curPref.length === 0) return;
    try {
      if (curPref.indexOf(this.data.toString()) >= 0) return;
      inNested = true;
      let found = null;
      try {
        for (const d of curPref) { found = FindAnim(d, this.name); if (found && !found.isNull()) break; }
      } finally { inNested = false; }
      if (found && !found.isNull()) { dbg({ sup: "base", anim: text(this.name, 64) }); retval.replace(ptr(0)); }
    } catch (e) {}
  }
});

Interceptor.attach(va(0xa74b30), { // SpineSprite::SetAnimation
  onEnter(args) {
    try {
      const sprite = args[0];
      // Resolve pending skin skeletons for this sprite and register them.
      for (let i = pending.length - 1; i >= 0; i--) {
        const p = pending[i];
        if (!p.sprite.equals(sprite)) continue;
        const res = GetRes(rm(), p.handle);
        if (res.isNull()) continue;
        AddSpine(sprite, p.handle, 1);
        const skelData = res.add(0x10).readPointer();
        const key = sprite.toString();
        (prefData[key] = prefData[key] || []).push(skelData.toString());
        pending.splice(i, 1);
        dbg({ step: "skin-skeleton-added", path: p.path, skelData: skelData.toString() });
      }
      inSetAnim = true;
      curPref = prefData[sprite.toString()] || [];
    } catch (e) {}
  },
  onLeave() { inSetAnim = false; }
});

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
      const skinRoot = text(begin.add(index * 512), 512) || "";
      dbg({ monster: name, skins: count, applied: index, path: skinRoot });
      // Queue the skin's own skeletons (if any) for this actor.
      const sprite = actor.add(0x10e0).readPointer();
      if (sprite.isNull()) return;
      const baseBegin = cls.add(0x5d0).readPointer();
      const baseEnd = cls.add(0x5d8).readPointer();
      const baseCount = baseEnd.sub(baseBegin).toInt32() / 512;
      const dir = skinRoot.replace(/\/+$/, "") + "/anim/";
      for (let i = 0; i < baseCount; i++) {
        const p = text(baseBegin.add(i * 512), 512);
        if (!p) continue;
        const basename = p.substring(p.lastIndexOf("/") + 1);
        const skinPath = dir + basename;
        const exists = FileExists(rm(), 1, Memory.allocUtf8String(skinPath));
        if (exists) {
          const handle = Memory.alloc(16);
          handle.writeByteArray(new Uint8Array(16));
          Load(handle, Memory.allocUtf8String(skinPath), 0, fnBuf);
          pending.push({ handle, path: skinPath, sprite });
          dbg({ step: "skin-skeleton-queued", path: skinPath });
        }
      }
    } catch (e) { dbg({ monsterError: String(e) }); }
  }
});
send({ status: "monster_multiskin armed (v3 skins + own skeletons)" });
