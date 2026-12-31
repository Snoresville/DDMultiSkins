// Monster multi-skin: extend the MonsterClass skin list at runtime, pick a random
// skin per instance, and (when that skin ships its own skeletons) overwrite the
// existing SpineData states in place at spawn - no states are added or removed.
//
// Addresses, struct offsets and the calling convention come from targets.js.
const native = (name, ret, args) => new NativeFunction(T.fn(name), ret, args, T.abi);
const SetColour = native("SetColour", "void", ["pointer", "int"]);
const Load = native("LoadSpineData", "pointer", ["pointer", "pointer", "int", "pointer"]);
const GetRes = native("GetRes", "pointer", ["pointer", "pointer"]);
const TexLoad = native("TexLoad", "pointer", ["pointer", "pointer", "int"]);
const spine = makeSpine();
const fnBuf = Memory.alloc(64); fnBuf.writeByteArray(new Uint8Array(64)); // empty std::function
// Skin folders found on disk by the launcher: class -> [[root, sample file, art], ...].
let discovered = {};
recv("skins", function (m) {
  discovered = m.payload || {};
  const counts = {};
  for (const k in discovered) counts[k] = discovered[k].length;
  dbg({ m: "monsterSkins", counts });
});
// Only skins whose mod is enabled in this save: the sample file must resolve.
function skinPaths(name) {
  return (discovered[name] || []).filter((s) => fileExists(s[1])).map((s) => s[0]);
}
const appended = {};
const clsByClass = {};    // class name -> ActorClass* (for fx swaps)
const fxSkelHandles = {}; // class-root fx .skel path -> current 16-byte handle hex
const fxOrigRes = {};     // class-root fx .skel path -> original Resource* pointer
let dbgCount = 0;
// Errors and chosen skins are always logged: the launcher warns about faulty skins in use.
function dbg(o) { if (dbgCount < 250 || o.monster || /err/i.test(Object.keys(o).join())) { dbgCount++; try { send(o); } catch (e) {} } }
const classFiles = makeClassFiles("monsters", fileExists, (path) => {
  const handle = Memory.alloc(16); handle.writeByteArray(new Uint8Array(16));
  TexLoad(handle, Memory.allocUtf8String(path), 0);
  const res = GetRes(rm(), handle);
  return { handle, res: res.isNull() ? null : res };
}, dbg);
const skinArt = makeSkinArt("monsters", spine, () => discovered, dbg,
  (name, root, cls) => classFiles.art(name, normRoot(root), text(cls.add(T.off("ActorClass.variant")), 64)));
function rm() { return T.g("ResourceManager").readPointer(); }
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
  try { return spine.fileExists(path); }
  catch (e) { return false; }
}
function resourceEntry(handleHex) {
  if (!handleHex || handleHex.length < 16) return null;
  const idx = parseInt(handleHex.substring(6, 8) + handleHex.substring(4, 6) +
                       handleHex.substring(2, 4) + handleHex.substring(0, 2), 16) | 0;
  const gen = parseInt(handleHex.substring(14, 16) + handleHex.substring(12, 14) +
                       handleHex.substring(10, 12) + handleHex.substring(8, 10), 16) | 0;
  const entries = rm().add(T.off("ResourceManager.entries")).readPointer();
  if (entries.isNull() || idx < 0) return null;
  const entry = entries.add(idx * 0x120);
  if (entry.add(0x114).readS32() !== gen) return null;
  return entry;
}
// withTextures: 0 for actor skeletons, which are drawn with the skin's override
// textures; 1 for fx, which have none and crash the game when drawn without.
function currentSkelHandle(path, withTextures) {
  try {
    const h = Memory.alloc(16); h.writeByteArray(new Uint8Array(16));
    Load(h, Memory.allocUtf8String(path), withTextures, fnBuf);
    return h;
  } catch (e) { return null; }
}

function ensureSkins(cls, paths) {
  const key = cls.toString();
  const skins = cls.add(T.off("ActorClass.skins"));
  const begin = skins.readPointer();
  const end = skins.add(8).readPointer();
  const n = end.sub(begin).toInt32() / 512;
  const existing = [];
  for (let i = 0; i < n; i++) existing.push(normRoot(text(begin.add(i * 512), 512) || ""));
  const missing = paths.filter((p) => existing.indexOf(normRoot(p)) < 0);
  if (missing.length === 0) { appended[key] = true; return; }
  const total = n + missing.length;
  const buf = skinArt.allocate(total * 512);
  if (n > 0) buf.writeByteArray(new Uint8Array(begin.readByteArray(n * 512)));
  for (let i = 0; i < missing.length; i++) {
    const e = buf.add((n + i) * 512);
    e.writeByteArray(new Uint8Array(512));
    e.writeUtf8String(missing[i]);
  }
  skins.writePointer(buf);
  skins.add(8).writePointer(buf.add(total * 512));
  skins.add(16).writePointer(buf.add(total * 512));
  appended[key] = true;
  dbg({ step: "skins-appended", class: text(cls.add(0x48), 64), oldCount: n, newCount: total });
}

// Rebuild every state the skin ships a skeleton for, or whose skeleton another mod
// replaced (class_files.js), in place, before the game draws the new sprite.
function applySkeletons(cls, sprite, skinRoot) {
  const list = cls.add(T.off("ActorClass.skeletons"));
  const begin = list.readPointer();
  const count = list.add(8).readPointer().sub(begin).toInt32() / 512;
  const states = sprite.add(0x20).readPointer();
  const stateCount = sprite.add(0x28).readPointer().sub(states).toInt32() / 0x30;
  if (count !== stateCount) dbg({ step: "state-count-differs", count, stateCount });
  const dir = normRoot(skinRoot) + "/anim/";
  let rebuilt = 0;
  for (let i = 0; i < count && i < stateCount; i++) {
    const base = text(begin.add(i * 512), 512);
    if (!base) continue;
    const own = dir + base.substring(base.lastIndexOf("/") + 1);
    const path = fileExists(own) ? own : classFiles.skeleton(base, normRoot(skinRoot));
    if (!path) continue;
    const handle = currentSkelHandle(path, 0);
    const res = handle ? GetRes(rm(), handle) : ptr(0);
    const ok = !res.isNull() && spine.replaceSlot(sprite, states.add(i * 0x30), res,
      new Uint8Array(handle.readByteArray(8))) !== null;
    if (ok) rebuilt++;
    dbg({ step: ok ? "spinedata-overridden" : "skeleton-unavailable", state: i, path });
  }
  if (rebuilt > 0) spine.rebind(sprite);
}

Interceptor.attach(T.fn("MonsterSetMonsterClass"), { // Monster::SetMonsterClass(ActorClassChange::Parameters const&)
  onEnter(args) { this.actor = T.arg(this, args, 0); },
  onLeave(ret) {
    try {
      const actor = this.actor;
      const cls = actor.add(T.off("Monster.class")).readPointer();
      if (cls.isNull()) return;
      const name = text(cls.add(0x48), 64);
      const paths = name ? skinPaths(name) : null;
      if (paths && paths.length) ensureSkins(cls, paths);
      const begin = cls.add(T.off("ActorClass.skins")).readPointer();
      const end = cls.add(T.off("ActorClass.skins") + 8).readPointer();
      const count = end.sub(begin).toInt32() / 512;
      if (count <= 0) return;
      const index = Math.floor(Math.random() * count);
      SetColour(actor, index);
      const skinRoot = text(begin.add(index * 512), 512) || "";
      dbg({ monster: name, skins: count, applied: index, path: skinRoot });
      clsByClass[name] = cls;
      applyMonsterFx(name, skinRoot);
      const sprite = actor.add(T.off("Actor.sprite")).readPointer();
      if (!sprite.isNull()) applySkeletons(cls, sprite, skinRoot);
      skinArt.wear(actor, cls, name, skinRoot, true);
      const spriteFx = actor.add(T.off("Actor.spriteFx")).readPointer();
      if (!spriteFx.isNull()) dbg({ step: "monsterFx", class: name, changed: spine.dressFx(spriteFx, cls, (path) => {
        const own = skinArt.ownFx(path, skinRoot);
        return own ? skinArt.load(own) : classFx(path);
      }) });
    } catch (e) { dbg({ monsterError: String(e) }); }
  }
});
// Monster skins can ship their own fx/ folder with .skel/.atlas/.png files, just
// like hero skins. The class keeps its own fx paths; the ResourceEntry+0x8
// Resource* behind them is lent to the selected skin, and handed back when a skin
// has no such file and needs none of another mod's or the game's (class_files.js). The new monster's fx sprite already exists by then and holds
// the previous data, so it is updated as well.
function classFx(path) {
  const handle = currentSkelHandle(path, 1);
  return { handle, res: GetRes(rm(), handle) }; // already swapped for this skin
}
function swapMonsterFxResources(name, root) {
  try {
    const mgr = rm();
    for (const path in fxSkelHandles) {
      if (splitClassPath("monsters", path).cls !== name) continue;
      const hClass = currentSkelHandle(path, 1);
      if (!hClass) continue;
      const cur = hexBytes(hClass, 16);
      if (!cur) continue;
      if (fxSkelHandles[path] !== cur) {
        fxSkelHandles[path] = cur;
        delete fxOrigRes[path];
      }
      // Wait for the load: a pending one would overwrite the swap when it lands.
      if (GetRes(mgr, hClass).isNull()) continue;
      const entry = resourceEntry(cur);
      if (!entry) continue;
      const resPtr = entry.add(0x8);
      if (!(path in fxOrigRes)) fxOrigRes[path] = resPtr.readPointer().toString();
      const file = path.substring(path.lastIndexOf("/") + 1);
      let skinPath = root ? normRoot(root) + "/fx/" + file : "";
      let skinRes = null, waiting = false;
      if (skinPath && !fileExists(skinPath)) skinPath = classFiles.shared(path, normRoot(root)) || "";
      if (skinPath) {
        const hSkin = currentSkelHandle(skinPath, 1);
        if (hSkin) { try { skinRes = GetRes(mgr, hSkin); } catch (e) {} }
        // Its picture is still loading: keep the class's own effect.
        if (skinRes && !skinRes.isNull() && !classFiles.paint(skinPath, skinRes)) { skinRes = null; waiting = true; }
      }
      const target = (skinRes && !skinRes.isNull()) ? skinRes : ptr(fxOrigRes[path]);
      if (!target.isNull()) resPtr.writePointer(target);
      dbg({ step: "monsterFxRes", class: name, path, skinPath,
            swapped: !!(skinRes && !skinRes.isNull()), waiting });
    }
  } catch (e) { dbg({ monsterFxResErr: String(e) }); }
}

function applyMonsterFx(name, root) {
  const cls = clsByClass[name];
  if (!cls) return;
  swapMonsterFxResources(name, root);
  spine.forgetFx(cls);
  skinArt.lendFx(cls, root);
}

Interceptor.attach(T.fn("SpineDataCreate"), { // SpineDataFactory::CreateSpineData(outHandle, path, bool, callback)
  onEnter(args) { this.out = T.arg(this, args, 0); this.path = text(T.arg(this, args, 1), 512); },
  onLeave() {
    try {
      if (!this.out || !this.path) return;
      // Class-wide fx only: a skin's own fx/ folder must never be swapped.
      const m = splitClassPath("monsters", this.path);
      if (!m || !/^fx\/[^\/]+$/.test(m.rel)) return;
      if (!(this.path in fxSkelHandles)) fxSkelHandles[this.path] = hexBytes(this.out, 16);
    } catch (e) {}
  }
});
send({ status: "monster_multiskin armed (in-place SpineData override + skin fx)", target: T.target });
