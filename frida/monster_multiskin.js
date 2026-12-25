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
const clsByClass = {};    // class name -> ActorClass* (for fx rewrites)
const fxRoots = {};       // class name -> selected skin root (or "")
const fxOrigPaths = {};   // class name -> original +0x5e8 fx .skel paths
const fxSkelHandles = {}; // class-root fx .skel path -> current 16-byte handle hex
const fxOrigRes = {};     // class-root fx .skel path -> original Resource* pointer
let dbgCount = 0;
function dbg(o) { if (dbgCount < 250) { dbgCount++; try { send(o); } catch (e) {} } }
function rm() { return ptr(0x31d7c58).readPointer(); }
function sm() { return ptr(0x1d895f0).readPointer(); }
function hexBytes(p, n) {
  try {
    const a = new Uint8Array(p.readByteArray(n));
    let s = "";
    for (let i = 0; i < a.length; i++) s += ("0" + a[i].toString(16)).slice(-2);
    return s;
  } catch (e) { return null; }
}
function normRoot(path) { return path.replace(/\/+$/, ""); }
function fileExists(path) {
  try { return !!FileExists(sm(), 1, Memory.allocUtf8String(path)); }
  catch (e) { return false; }
}
function resourceEntry(handleHex) {
  if (!handleHex || handleHex.length < 16) return null;
  const idx = parseInt(handleHex.substring(6, 8) + handleHex.substring(4, 6) +
                       handleHex.substring(2, 4) + handleHex.substring(0, 2), 16) | 0;
  const gen = parseInt(handleHex.substring(14, 16) + handleHex.substring(12, 14) +
                       handleHex.substring(10, 12) + handleHex.substring(8, 10), 16) | 0;
  const entries = rm().add(0x68).readPointer();
  if (entries.isNull() || idx < 0) return null;
  const entry = entries.add(idx * 0x120);
  if (entry.add(0x114).readS32() !== gen) return null;
  return entry;
}
function currentSkelHandle(path) {
  try {
    const h = Memory.alloc(16); h.writeByteArray(new Uint8Array(16));
    Load(h, Memory.allocUtf8String(path), 0, fnBuf);
    return h;
  } catch (e) { return null; }
}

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
      clsByClass[name] = cls;
      applyMonsterFx(name, skinRoot);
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
// Monster skins can ship their own fx/ folder with .skel/.atlas/.png files,
// just like hero skins. ActorClass+0x5e8 holds the fx .skel path strings
// collected by ActorClass::CollectRaidAssets, and ActorClass+0xf8 holds the
// loaded ResourceHandle<SpineData> entries pointing into the ResourceManager.
// Rewrite the paths when the selected skin provides a file, and swap the
// class-root ResourceEntry+0x8 Resource* so already-loaded fx SpineData also
// resolves to the skin's .skel (and restores to base when the skin lacks it).
function rewriteMonsterFxPaths(cls, name, root) {
  try {
    const begin = cls.add(0x5e8).readPointer();
    const end = cls.add(0x5f0).readPointer();
    if (begin.isNull() || end.isNull()) return;
    const count = end.sub(begin).toInt32() / 0x200;
    if (!fxOrigPaths[name]) {
      const orig = [];
      for (let i = 0; i < count; i++) orig.push(text(begin.add(i * 0x200), 512) || "");
      fxOrigPaths[name] = orig;
    }
    for (let i = 0; i < count; i++) {
      const slot = begin.add(i * 0x200);
      const orig = fxOrigPaths[name][i] || text(slot, 512) || "";
      const file = orig.substring(orig.lastIndexOf("/") + 1);
      if (!file) continue;
      const skinPath = root ? normRoot(root) + "/fx/" + file : "";
      const target = (skinPath && fileExists(skinPath)) ? skinPath : orig;
      if (target !== (text(slot, 512) || "")) {
        const src = Memory.allocUtf8String(target);
        slot.writeByteArray(new Uint8Array(src.readByteArray(Math.min(512, target.length + 1))));
      }
      if (i === 0) dbg({ step: "monsterFx", class: name, count, target, swapped: target !== orig });
    }
  } catch (e) { dbg({ monsterFxErr: String(e) }); }
}

function swapMonsterFxResources(name, root) {
  try {
    const mgr = rm();
    for (const path in fxSkelHandles) {
      const m = /^monsters\/([^\/]+)\//.exec(path);
      if (!m || m[1] !== name || path.indexOf("/fx/") < 0) continue;
      const hClass = currentSkelHandle(path);
      if (!hClass) continue;
      const cur = hexBytes(hClass, 16);
      if (!cur) continue;
      if (fxSkelHandles[path] !== cur) {
        fxSkelHandles[path] = cur;
        delete fxOrigRes[path];
      }
      const entry = resourceEntry(cur);
      if (!entry) continue;
      const resPtr = entry.add(0x8);
      if (!(path in fxOrigRes)) fxOrigRes[path] = resPtr.readPointer().toString();
      const file = path.substring(path.lastIndexOf("/") + 1);
      const skinPath = root ? normRoot(root) + "/fx/" + file : "";
      let skinRes = null;
      if (skinPath && fileExists(skinPath)) {
        const hSkin = currentSkelHandle(skinPath);
        if (hSkin) { try { skinRes = GetRes(mgr, hSkin); } catch (e) {} }
      }
      const target = (skinRes && !skinRes.isNull()) ? skinRes : ptr(fxOrigRes[path]);
      if (!target.isNull()) resPtr.writePointer(target);
      dbg({ step: "monsterFxRes", class: name, path, skinPath,
            swapped: !!(skinRes && !skinRes.isNull()) });
    }
  } catch (e) { dbg({ monsterFxResErr: String(e) }); }
}

function applyMonsterFx(name, root) {
  const cls = clsByClass[name];
  if (!cls) return;
  fxRoots[name] = root || "";
  rewriteMonsterFxPaths(cls, name, fxRoots[name]);
  swapMonsterFxResources(name, fxRoots[name]);
}

Interceptor.attach(va(0xc3fab0), { // SpineDataFactory::CreateSpineData(outHandle, path, bool, callback)
  onEnter(args) { this.out = args[0]; this.path = text(args[1], 512); },
  onLeave() {
    try {
      if (!this.out || !this.path) return;
      if (!/^monsters\/[^/]+\//.test(this.path) || this.path.indexOf("/fx/") < 0) return;
      if (this.path.indexOf("//") >= 0) return;
      if (!(this.path in fxSkelHandles)) fxSkelHandles[this.path] = hexBytes(this.out, 16);
    } catch (e) {}
  }
});
Interceptor.attach(va(0xd82600), { // ActorClass::CollectRaidAssets(bool)
  onEnter(args) { this.cls = args[0]; },
  onLeave() {
    try {
      if (!this.cls || this.cls.isNull()) return;
      const name = text(this.cls.add(0x48), 64);
      if (!name) return;
      clsByClass[name] = this.cls;
      if (name in fxRoots) applyMonsterFx(name, fxRoots[name]);
    } catch (e) {}
  }
});

send({ status: "monster_multiskin armed (v4 in-place SpineData override + skin fx)" });
