// Hero per-skin skeletons by in-place SpineData rebuild (monster-proven pattern).
//
// Instead of appending extra states to the SpineSprite and suppressing the base
// skeleton during animation lookup, this script swaps the skin's SpineData into
// the existing state elements: same vector, same indices, fresh spSkeleton /
// spAnimationState built from the skin's own .skel. The game's active-state
// index therefore always points at a valid state, which is what makes the
// selection survive save reloads.
//
// Trigger points:
//  - Actor::SetColourVariation: covers Hero::LoadAssetsInternal, Hero::Restore
//    and every palette click (the index is the argument, so it is correct even
//    before Actor+0xb68 is written).
//  - SpineSprite::OverrideAtlasTextures: covers the character-panel preview
//    sprite, which is not attached to an Actor; its single idle slot is rebuilt
//    from the selected skin's idle skeleton.
//
// Addresses, struct offsets and the calling convention come from targets.js.
// DD_PROFILE.hero_features lists the parts that are enabled for this target:
//   "skeletons"  per-skin skeletons on hero actors
//   "panel"      the character-panel preview
//   "shared"     class-wide fx, icons and guild header
const FEATURES = T.profile.hero_features || [];
function enabled(name) { return FEATURES.indexOf(name) >= 0; }
function text(p, max) {
  try {
    if (!p || p.isNull()) return null;
    const a = new Uint8Array(p.readByteArray(max));
    let s = "";
    for (let i = 0; i < a.length && a[i] !== 0; i++) s += String.fromCharCode(a[i]);
    return s;
  } catch (e) { return null; }
}

const native = (name, ret, args) => new NativeFunction(T.fn(name), ret, args, T.abi);
const Load = native("LoadSpineData", "pointer", ["pointer", "pointer", "int", "pointer"]);
const TexLoad = native("TexLoad", "pointer", ["pointer", "pointer", "int"]);
const GetRes = native("GetRes", "pointer", ["pointer", "pointer"]);
const SkeletonCreate = native("SkeletonCreate", "pointer", ["pointer"]);
const AnimStateCreate = native("AnimStateCreate", "pointer", ["pointer"]);
const SetToSetupPose = native("SetToSetupPose", "void", ["pointer"]);
const UpdateWorld = native("UpdateWorld", "void", ["pointer"]);
const SetAnim = native("SpineSetAnimation", "uint8", ["pointer", "pointer", "int", "int"]);
// Windows inlined FileExists(mount, path); its helper takes the device instead.
const FileExists = T.fn("FileExistsOnDevice")
  ? native("FileExistsOnDevice", "uint8", ["pointer", "pointer", "pointer"])
  : native("FileExists", "uint8", ["pointer", "int", "pointer"]);
const fnBuf = Memory.alloc(64); fnBuf.writeByteArray(new Uint8Array(64)); // empty std::function
function rm() { return T.g("ResourceManager").readPointer(); }
function sm() { return T.g("StorageManager").readPointer(); }

const PANEL_MAX_STATES = 6;
const heroClasses = {};   // ActorClass ptr -> true
let inSetColour = 0;       // > 0 while Actor::SetColourVariation runs
const curSkinRootByClass = {}; // className -> skin root path (or null)
const clsByClass = {};       // className -> ActorClass pointer
const classRootPaths = {};  // class-root shared resource paths (fx .skel, icons_equip, ability pngs, guild header) -> kind
const existence = {};     // path -> bool
const originals = {};     // spriteKey:slot -> { res, id, rootBytes, skel }
const pending = [];       // { sprite, slot, handle, path, flip }
let dbgCount = 0;
function dbg(o) { if (dbgCount < 600) { dbgCount++; try { send(o); } catch (e) {} } }

function fileExists(path) {
  if (path in existence) return existence[path];
  let r = false;
  try { const mount = T.fn("FileExistsOnDevice") ? sm().add(T.off("StorageManager.dataDevice")).readPointer() : 1;
    r = FileExists(sm(), mount, Memory.allocUtf8String(path)) !== 0; } catch (e) {}
  existence[path] = r;
  return r;
}
function handleFor(path) {
  const h = Memory.alloc(16); h.writeByteArray(new Uint8Array(16));
  Load(h, Memory.allocUtf8String(path), 0, fnBuf);
  return h;
}
const texHandles = {};  // class-root png path -> current 16-byte handle hex
const origTexRes = {};  // class-root png path -> original Resource* pointer (string)
const skelHandles = {}; // class-root fx .skel path -> current 16-byte handle hex
const origSkelRes = {}; // class-root fx .skel path -> original Resource* pointer (string)
function hexBytes(p, n) {
  try { const a = new Uint8Array(p.readByteArray(n)); let s = "";
    for (let i = 0; i < a.length; i++) s += ("0" + a[i].toString(16)).slice(-2);
    return s; } catch (e) { return null; }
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
// OBTAINASync returns the current ResourceEntryHandle for path, so this keeps
// up with ResourceManager entry rebuilds (e.g. after loading a save).
function currentHandleBuf(path, kind) {
  try {
    const h = Memory.alloc(16); h.writeByteArray(new Uint8Array(16));
    if (kind === "skel") Load(h, Memory.allocUtf8String(path), 0, fnBuf);
    else TexLoad(h, Memory.allocUtf8String(path), 0);
    return h;
  } catch (e) { return null; }
}
// Swap the Resource* inside the ResourceEntry for each recorded class-root
// shared resource that the selected skin provides, so the game's existing
// handles resolve to the skin's resource. Restore the original otherwise.
function swapOneResource(path, clsName, rel, root, handles, origRes, kind, mgr) {
  try {
    // Re-resolve the handle: save reloads can rebuild the entry table.
    const hClass = currentHandleBuf(path, kind);
    if (!hClass) return;
    const cur = hexBytes(hClass, 16);
    if (!cur) return;
    if (handles[path] !== cur) {
      handles[path] = cur;
      delete origRes[path];
    }
    const entry = resourceEntry(cur);
    if (!entry) return;
    const resPtr = entry.add(0x8);
    if (!(path in origRes)) origRes[path] = resPtr.readPointer().toString();
    const skinPath = normRoot(root) + "/" + rel;
    let skinRes = null;
    if (fileExists(skinPath)) {
      const hSkin = currentHandleBuf(skinPath, kind);
      if (hSkin) {
        try { skinRes = GetRes(mgr, hSkin); } catch (e) {}
      }
    }
    const target = (skinRes && !skinRes.isNull()) ? skinRes : ptr(origRes[path]);
    if (!target.isNull()) resPtr.writePointer(target);
    if (path.indexOf("guild_header") >= 0 || kind === "skel")
      dbg({ m: "swapRes", path, skinPath, kind, swapped: !!(skinRes && !skinRes.isNull()), res: target.toString() });
  } catch (e) { dbg({ m: "swapErr", path, err: String(e) }); }
}
// Class-wide resources sit directly in heroes/<class>/ or in fx/ and icons_equip/.
// Skin folders are not shared, and anim/ is handled per sprite: swapping it here
// would hand the selected skin's skeletons to every other hero of the class.
function isSharedPath(path) {
  return /^heroes\/[^\/]+\/((fx|icons_equip)\/)?[^\/]+$/.test(path);
}
function swapClassTextures(clsName) {
  if (!enabled("shared")) return;
  const root = curSkinRootByClass[clsName];
  if (!root) return;
  const mgr = rm();
  for (const path in texHandles) {
    const m = /^heroes\/([^\/]+)\/(.+)$/.exec(path);
    if (m && m[1] === clsName) swapOneResource(path, clsName, m[2], root, texHandles, origTexRes, "png", mgr);
  }
  for (const path in skelHandles) {
    const m = /^heroes\/([^\/]+)\/(.+)$/.exec(path);
    if (m && m[1] === clsName) swapOneResource(path, clsName, m[2], root, skelHandles, origSkelRes, "skel", mgr);
  }
}
// ActorClass.fx holds the 512-byte fx .skel path strings collected by
// ActorClass::CollectRaidAssets from heroes/<class>/fx/. Point them at the
// selected skin's fx/ files when the skin provides them, so raid fx SpineData
// (and its .atlas dependency) load from the skin.
function rewriteRaidFxPaths(clsName) {
  if (!enabled("shared")) return;
  const cls = clsByClass[clsName];
  if (!cls) return;
  const root = curSkinRootByClass[clsName];
  const begin = cls.add(T.off("ActorClass.fx")).readPointer();
  const end = cls.add(T.off("ActorClass.fx") + 8).readPointer();
  if (begin.isNull() || end.isNull()) return;
  const count = end.sub(begin).toInt32() / 0x200;
  for (let i = 0; i < count; i++) {
    try {
      const slot = begin.add(i * 0x200);
      const cur = text(slot, 512);
      // CollectRaidAssets runs for monster classes too; only touch hero fx paths.
      if (!cur || !/^heroes\/[^/]+\//.test(cur)) continue;
      const file = cur.substring(cur.lastIndexOf("/") + 1);
      if (!file) continue;
      const classPath = "heroes/" + clsName + "/fx/" + file;
      let target = classPath;
      if (root) {
        const skinPath = normRoot(root) + "/fx/" + file;
        if (fileExists(skinPath)) target = skinPath;
      }
      if (target !== cur) {
        const src = Memory.allocUtf8String(target);
        slot.writeByteArray(new Uint8Array(src.readByteArray(Math.min(512, target.length + 1))));
      }
      if (i === 0) dbg({ m: "raidFx", cls: clsName, count, target, swapped: target !== classPath });
    } catch (e) {}
  }
}
function normRoot(path) {
  return path.replace(/\/+/g, "/").replace(/\/+$/, "");
}
function stateCount(sprite) {
  const begin = sprite.add(0x20).readPointer();
  const end = sprite.add(0x28).readPointer();
  return { begin, count: end.sub(begin).toInt32() / 0x30 };
}
function isHeroClass(cls) {
  const key = cls.toString();
  if (key in heroClasses) return heroClasses[key];
  let found = false;
  try {
    const begin = T.g("HeroClasses").readPointer();
    const end = T.g("HeroClasses").add(8).readPointer();
    const n = end.sub(begin).toInt32() / 8;
    for (let i = 0; i < n; i++) if (begin.add(i * 8).readPointer().equals(cls)) { found = true; break; }
  } catch (e) {}
  heroClasses[key] = found;
  return found;
}
function vecInfo(vecAddr) {
  const begin = ptr(vecAddr).readPointer();
  const end = ptr(vecAddr).add(8).readPointer();
  return { begin, count: end.sub(begin).toInt32() / 512 };
}
function queue(sprite, slot, path, flip) {
  if (!path) return;
  for (const p of pending) if (p.sprite.equals(sprite) && p.slot === slot && p.path === path) return;
  dropSlot(sprite, slot);
  pending.push({ sprite, slot, handle: handleFor(path), path, flip });
}
// Sprite addresses are reused, so a record only counts while the slot still
// holds the skeleton this script put there. Otherwise it describes a dead sprite.
function originalFor(sprite, slot) {
  const key = sprite.toString() + ":" + slot;
  const orig = originals[key];
  if (!orig) return null;
  const { begin, count } = stateCount(sprite);
  if (slot < count && begin.add(slot * 0x30 + 0x10).readPointer().equals(orig.skel)) return orig;
  delete originals[key];
  return null;
}
function queueRestore(sprite, slot) {
  const orig = originalFor(sprite, slot);
  if (!orig) return;
  if (pending.some((p) => p.sprite.equals(sprite) && p.slot === slot && !p.handle)) return;
  dropSlot(sprite, slot);
  pending.push({ sprite, slot, handle: null, path: "(base)", flip: false });
}
// A newer selection for a slot supersedes anything still queued for it.
function dropSlot(sprite, slot) {
  for (let k = pending.length - 1; k >= 0; k--) {
    if (pending[k].sprite.equals(sprite) && pending[k].slot === slot) pending.splice(k, 1);
  }
}
// Queue a rebuild for every slot of an actor sprite whose base skeleton has a
// matching file in the selected skin. Slots previously rebuilt go back to base
// when the selected skin has no file for them.
function queueActor(cls, sprite, index) {
  const root = skinRootAt(cls, index);
  const { begin, count } = vecInfo(cls.add(T.off("ActorClass.skeletons")));
  const slots = stateCount(sprite).count;
  const animRoot = root ? normRoot(root) + "/anim/" : null;
  for (let i = 0; i < count && i < slots; i++) {
    const base = text(begin.add(i * 512), 512);
    if (!base) continue;
    const basename = base.substring(base.lastIndexOf("/") + 1);
    if (animRoot) {
      const skinPath = animRoot + basename;
      if (fileExists(skinPath)) { queue(sprite, i, skinPath, false); continue; }
    }
    queueRestore(sprite, i);
  }
}
function skinRootAt(cls, index) {
  const { begin, count } = vecInfo(cls.add(T.off("ActorClass.skins")));
  if (index < 0 || index >= count) return null;
  return text(begin.add(index * 512), 512);
}
// Re-pose the sprite through the game's own binding after a rebuild.
function rebind(sprite) {
  try {
    const anim = sprite.readPointer();
    if (anim.isNull()) return;
    const name = anim.readPointer();
    sprite.writePointer(ptr(0));
    SetAnim(sprite, name, 1, 0); // ends with SpineSprite::Update(0)
  } catch (e) {}
}

// One queued slot: rebuild the element in place when its resource resolves.
function applyOne(p) {
  const sprite = p.sprite;
  const { begin, count } = stateCount(sprite);
  if (p.slot >= count) return true; // sprite was recreated: drop
  const key = sprite.toString() + ":" + p.slot;
  const el = begin.add(p.slot * 0x30);
  let orig = originalFor(sprite, p.slot);
  let target;
  if (p.handle) {
    target = GetRes(rm(), p.handle);
    if (target.isNull()) {
      if (p.flip && !p.missLogged) { p.missLogged = true; dbg({ m: "panelMiss", slot: p.slot, path: p.path }); }
      // The cached handle can outlive its resource (e.g. after a save reload
      // destroys the old sprite). Re-request it a few times, then give up.
      p.misses = (p.misses || 0) + 1;
      if (p.misses <= 5) { p.handle = handleFor(p.path); return false; }
      dbg({ m: "unresolved", slot: p.slot, path: p.path });
      return true;
    }
    if (p.flip && !p.tried) { p.tried = true; dbg({ m: "panelTry", slot: p.slot, target: target.toString(), current: el.add(8).readPointer().toString() }); }
  } else {
    if (!orig) return true;
    target = orig.res;
  }
  if (el.add(8).readPointer().equals(target)) return true; // already this data
  const data = target.add(0x10).readPointer();
  const mix = target.add(0x18).readPointer();
  if (data.isNull() || mix.isNull()) { dbg({ m: "badSkeleton", slot: p.slot, path: p.path }); return true; }
  const fresh = !orig;
  if (!orig) {
    const oldSkel = el.add(0x10).readPointer();
    const oldRoot = oldSkel.isNull() ? null : oldSkel.add(0x18).readPointer();
    orig = {
      // The game resolves this pointer lazily, so it can still be null here.
      res: el.add(8).readPointer().isNull() ? GetRes(rm(), el) : el.add(8).readPointer(),
      id: new Uint8Array(el.readByteArray(8)),
      rootBytes: oldRoot && !oldRoot.isNull() ? new Uint8Array(oldRoot.add(0x40).readByteArray(16)) : null,
    };
    if (orig.res.isNull()) { dbg({ m: "noBase", slot: p.slot, path: p.path }); return true; }
  }
  try {
    // Build the slot the way SpineSprite::AddSpineData does: shared mix data,
    // the sprite's event listener, and the flip flags of the slot it replaces.
    const oldSkel = el.add(0x10).readPointer();
    const skel = SkeletonCreate(data);
    const as = AnimStateCreate(mix);
    as.add(0x10).writePointer(T.fn("SpineListener"));
    as.add(0x28).writePointer(sprite);
    if (!oldSkel.isNull()) skel.add(0x64).writeByteArray(oldSkel.add(0x64).readByteArray(8));
    SetToSetupPose(skel);
    UpdateWorld(skel);
    // Fully built: only now touch the live slot.
    orig.skel = skel;
    if (fresh) originals[key] = orig;
    el.add(8).writePointer(target);
    el.add(0x10).writePointer(skel);
    el.add(0x18).writePointer(as);
    if (p.handle) { try { el.writeByteArray(new Uint8Array(p.handle.readByteArray(8))); } catch (e) {} }
    else el.writeByteArray(orig.id);
    // Panel workaround verified on Linux only. These are the root bone's computed
    // world values, which UpdateWorld overwrites, so other targets do not use it.
    if (T.target === "linux" && p.flip && p.handle && orig.rootBytes) {
      const root = skel.add(0x18).readPointer();
      if (!root.isNull()) root.add(0x40).writeByteArray(orig.rootBytes);
    }
    dbg({ step: "rebuilt", slot: p.slot, path: p.path, flip: !!p.flip });
  } catch (e) { dbg({ rebuildError: String(e) }); }
  return true;
}

// Apply every queued rebuild for one sprite that can resolve right now.
function flushPending(sprite) {
  let applied = false;
  for (let k = pending.length - 1; k >= 0; k--) {
    const p = pending[k];
    if (!p.sprite.equals(sprite)) continue;
    if (applyOne(p)) { pending.splice(k, 1); applied = true; }
  }
  return applied;
}

// Apply queued rebuilds right before the game binds an animation. The rebuild
// clears the sprite's current-animation pointer, so the game re-searches and
// re-establishes its own active index afterwards.
if (enabled("skeletons") || enabled("panel")) Interceptor.attach(T.fn("SpineSetAnimation"), { // SpineSprite::SetAnimation
  onEnter(args) {
    this.sprite = T.arg(this, args, 0);
    this.others = [];
    try {
      // Retry every pending rebuild, not just this sprite's: a panel sprite is
      // not updated every frame, so its resource may resolve while some other
      // sprite is being bound and it would otherwise never get another chance.
      for (let k = pending.length - 1; k >= 0; k--) {
        const p = pending[k];
        if (applyOne(p)) {
          if (!p.sprite.equals(this.sprite)) this.others.push(p.sprite);
          pending.splice(k, 1);
        }
      }
    } catch (e) { dbg({ applyError: String(e) }); }
  },
  // Re-pose sprites rebuilt behind the scenes through the game's own binding.
  onLeave() {
    try {
      const done = {};
      for (const s of this.others) {
        const key = s.toString();
        if (done[key]) continue;
        done[key] = true;
        rebind(s);
      }
    } catch (e) {}
  }
});

// Hero actor: every variation change (load, restore, palette click).
const seenClass = {};
Interceptor.attach(T.fn("SetColour"), { // Actor::SetColourVariation
  onEnter(args) {
    this.sprite = null;
    inSetColour++;
    try {
      const actor = T.arg(this, args, 0);
      const index = T.arg(this, args, 1).toInt32();
      // Monsters keep their class elsewhere, so this is only valid for heroes.
      const cls = actor.add(T.off("Actor.class")).readPointer();
      if (cls.isNull() || !isHeroClass(cls)) return;
      const isHero = true;
      const ckey = cls.toString();
      // Track the selected skin's root for this class so fx path rewrites work.
      const clsName = text(cls.add(0x48), 64);
      try {
        curSkinRootByClass[clsName] = skinRootAt(cls, index);
        clsByClass[clsName] = cls;
        swapClassTextures(clsName);
        rewriteRaidFxPaths(clsName);
      } catch (e) { dbg({ m: "swapErr", cls: clsName, err: String(e) }); }
      const sprite = actor.add(T.off("Actor.sprite")).readPointer();
      if (!seenClass[ckey]) seenClass[ckey] = 0;
      if (seenClass[ckey] < 40) {
        seenClass[ckey]++;
        dbg({ m: "variation", cls: text(cls.add(0x48), 64), isHero, index, sprite: sprite.toString(), states: sprite.isNull() ? -1 : stateCount(sprite).count });
      }
      if (sprite.isNull() || !enabled("skeletons")) return;
      queueActor(cls, sprite, index);
      this.sprite = sprite;
    } catch (e) { dbg({ actorError: String(e) }); }
  },
  // Apply synchronously so the palette change is visible immediately instead
  // of waiting for the next animation bind of any sprite.
  onLeave() {
    inSetColour--;
    if (!this.sprite) return;
    try { if (flushPending(this.sprite)) rebind(this.sprite); } catch (e) {}
  }
});

// Character-panel preview sprite (not attached to an Actor): rebuild its idle
// slot from the selected skin, or restore the base idle when the skin has none.
const panelSeen = {};
const panelTries = {};
if (enabled("panel")) Interceptor.attach(T.fn("SpineOverrideAtlasTextures"), { // SpineSprite::OverrideAtlasTextures
  onEnter(args) {
    try {
      if (inSetColour > 0) return; // the actor's own sprite, handled above
      const sprite = T.arg(this, args, 0);
      const pathArg = T.arg(this, args, 1);
      const skey = sprite.toString();
      if (!panelSeen[skey]) {
        panelSeen[skey] = true;
        dbg({ m: "atlas", sprite: skey, path: text(pathArg, 512), count: stateCount(sprite).count });
      }
      const { count } = stateCount(sprite);
      if (count > PANEL_MAX_STATES) return;
      const path = text(pathArg, 512) || "";
      const m = /^heroes\/([^\/]+)\/([^\/]+)\//.exec(path);
      if (!m) return;
      const clsName = m[1];
      // The path handed to OverrideAtlasTextures is already "<skin root>/anim/".
      let root = normRoot(path);
      if (/\/anim$/.test(root)) root = root.substring(0, root.length - 5);
      // Panel preview may be created without a fresh SetColourVariation.
      try {
        curSkinRootByClass[clsName] = root;
        swapClassTextures(clsName);
        rewriteRaidFxPaths(clsName);
      } catch (e) {}
      const animRoot = root + "/anim/";
      const idle = animRoot + clsName + ".sprite.idle.skel";
      const exists = fileExists(idle);
      if (exists) queue(sprite, 0, idle, true);
      else queueRestore(sprite, 0);
      const applied = flushPending(sprite);
      const n = (panelTries[skey] = (panelTries[skey] || 0) + 1);
      if (n <= 3) dbg({ m: "panel", sprite: skey, idle, exists, pending: pending.length, applied });
      rebind(sprite);
    } catch (e) { dbg({ panelError: String(e) }); }
  }
});

// Record class-root texture handles as they are created.
if (enabled("shared")) Interceptor.attach(T.fn("TexLoad"), { // TextureFactory::CreateTexture(outHandle, path, flags)
  onEnter(args) {
    this.out = T.arg(this, args, 0);
    this.path = text(T.arg(this, args, 1), 512);
  },
  onLeave() {
    try {
      if (!this.out || !this.path) return;
      if (!isSharedPath(this.path)) return;
      if (!(this.path in texHandles)) texHandles[this.path] = hexBytes(this.out, 16);
    } catch (e) {}
  }
});
if (enabled("shared")) Interceptor.attach(T.fn("SpineDataCreate"), { // SpineDataFactory::CreateSpineData(outHandle, path, bool, callback)
  onEnter(args) {
    this.out = T.arg(this, args, 0);
    this.path = text(T.arg(this, args, 1), 512);
  },
  onLeave() {
    try {
      if (!this.out || !this.path) return;
      if (!isSharedPath(this.path)) return;
      if (!(this.path in skelHandles)) {
        skelHandles[this.path] = hexBytes(this.out, 16);
        if (this.path.indexOf("heroes/crusader") >= 0 || this.path.indexOf("/fx/") >= 0)
          dbg({ m: "skelRec", path: this.path, h: skelHandles[this.path] });
      }
    } catch (e) {}
  }
});
if (enabled("shared")) Interceptor.attach(T.fn("CollectRaidAssets"), { // ActorClass::CollectRaidAssets(bool)
  onEnter(args) { this.cls = T.arg(this, args, 0); },
  onLeave() {
    try {
      if (this.cls && !this.cls.isNull()) {
        const clsName = text(this.cls.add(0x48), 64);
        if (clsName) { clsByClass[clsName] = this.cls; rewriteRaidFxPaths(clsName); }
      }
    } catch (e) {}
  }
});
send({ status: "hero_inplace_skins armed (in-place SpineData rebuild)", target: T.target, features: FEATURES });
