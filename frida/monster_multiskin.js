// Monster multi-skin: populate MonsterClass+0x600 at runtime, pick a random
// skin per instance, and (when that skin ships its own skeletons) overwrite the
// existing SpineData states in place at spawn - no states are added or removed.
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
const Load = new NativeFunction(va(0xa691d0), "void", ["pointer", "pointer", "int", "pointer"]);
const GetRes = new NativeFunction(va(0xc44c60), "pointer", ["pointer", "pointer"]);
const FileExists = new NativeFunction(va(0xa5fb20), "int", ["pointer", "int", "pointer"]);
const SkeletonCreate = new NativeFunction(va(0x124f100), "pointer", ["pointer"]);
const AnimStateDataCreate = new NativeFunction(va(0x124d780), "pointer", ["pointer"]);
const AnimStateCreate = new NativeFunction(va(0x124cac0), "pointer", ["pointer"]);
const SetToSetupPose = new NativeFunction(va(0x124f770), "void", ["pointer"]);
const UpdateWorld = new NativeFunction(va(0x124f6b0), "void", ["pointer"]);
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));

function skinSet(cls) {
  const out = [];
  for (const p of ["D", "E", "F", "G", "H", "I"]) out.push("monsters/" + cls + "/zz_" + cls + "_" + p + "//");
  return out;
}
const SKINS = {
  skeleton_common: skinSet("skeleton_common"),
  cultist_witch: skinSet("cultist_witch"),
  cultist_brawler: skinSet("cultist_brawler"),
  skeleton_arbalist: skinSet("skeleton_arbalist"),
};
// Skin sets discovered on disk by the launcher (local mods + Workshop).
const discovered = {};
recv(function (m) {
  if (m && m.type === "skins" && m.payload) {
    for (const k in m.payload) discovered[k] = (discovered[k] || []).concat(m.payload[k] || []);
  }
});
const appended = {};
const rebuilds = []; // { sprite, stateIndex, handle, path }
let dbgCount = 0;
function dbg(o) { if (dbgCount < 250) { dbgCount++; try { send(o); } catch (e) {} } }
function rm() { return ptr(0x31d7c58).readPointer(); }
function sm() { return ptr(0x1d895f0).readPointer(); }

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

// Once the skin's SpineData resources resolve, rebuild the matching states in place.
Interceptor.attach(va(0xa74b30), { // SpineSprite::SetAnimation
  onEnter(args) {
    try {
      const sprite = args[0];
      for (let k = rebuilds.length - 1; k >= 0; k--) {
        const rb = rebuilds[k];
        if (!rb.sprite.equals(sprite)) continue;
        const res = GetRes(rm(), rb.handle);
        if (res.isNull()) continue;
        const begin = sprite.add(0x20).readPointer();
        const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
        if (rb.stateIndex >= count) { rebuilds.splice(k, 1); dbg({ step: "override-abandoned", reason: "index-out-of-range", path: rb.path }); continue; }
        const el = begin.add(rb.stateIndex * 0x30);
        const skelData = res.add(0x10).readPointer();
        const skel = SkeletonCreate(skelData);
        const asd = AnimStateDataCreate(skelData);
        const as = AnimStateCreate(asd);
        el.add(8).writePointer(res);
        el.add(0x10).writePointer(skel);
        el.add(0x18).writePointer(as);
        try { el.writeByteArray(new Uint8Array(rb.handle.readByteArray(8))); } catch (e) {}
        SetToSetupPose(skel);
        UpdateWorld(skel);
        rebuilds.splice(k, 1);
        dbg({ step: "spinedata-overridden", state: rb.stateIndex, path: rb.path });
      }
    } catch (e) { dbg({ overrideError: String(e) }); }
  }
});

Interceptor.attach(va(0xf3cae0), { // Monster::SetMonsterClass(ActorClassChange::Parameters const&)
  onEnter(args) { this.actor = args[0]; },
  onLeave(ret) {
    try {
      const actor = this.actor;
      const cls = actor.add(0x1460).readPointer();
      if (cls.isNull()) return;
      const name = text(cls.add(0x48), 64);
      const paths = name ? (SKINS[name] || []).concat(discovered[name] || []) : null;
      if (paths && paths.length) ensureSkins(cls, paths);
      const begin = cls.add(0x600).readPointer();
      const end = cls.add(0x608).readPointer();
      const count = end.sub(begin).toInt32() / 512;
      if (count <= 0) return;
      const index = Math.floor(Math.random() * count);
      SetColour(actor, index);
      const skinRoot = text(begin.add(index * 512), 512) || "";
      dbg({ monster: name, skins: count, applied: index, path: skinRoot });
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
        if (!FileExists(sm(), 1, Memory.allocUtf8String(skinPath))) continue;
        const handle = Memory.alloc(16);
        handle.writeByteArray(new Uint8Array(16));
        Load(handle, Memory.allocUtf8String(skinPath), 0, fnBuf);
        rebuilds.push({ sprite, stateIndex: i, handle, path: skinPath });
        dbg({ step: "skin-skeleton-queued", state: i, path: skinPath });
      }
    } catch (e) { dbg({ monsterError: String(e) }); }
  }
});
send({ status: "monster_multiskin armed (v4 in-place SpineData override)" });
