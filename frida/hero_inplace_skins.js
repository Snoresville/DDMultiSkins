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
//   "art"        a skin's own art file, see skin_art.js
//   "camping"    a skin's own camping skill icons
const FEATURES = T.profile.hero_features || [];
function enabled(name) { return FEATURES.indexOf(name) >= 0; }

const native = (name, ret, args) => new NativeFunction(T.fn(name), ret, args, T.abi);
const Load = native("LoadSpineData", "pointer", ["pointer", "pointer", "int", "pointer"]);
const TexLoad = native("TexLoad", "pointer", ["pointer", "pointer", "int"]);
const GetRes = native("GetRes", "pointer", ["pointer", "pointer"]);
const spine = makeSpine();
const fnBuf = Memory.alloc(64); fnBuf.writeByteArray(new Uint8Array(64)); // empty std::function
// Skins with their own art file, sent by the launcher: class -> [[root, sample file, art], ...].
let artSkins = {};
recv("hero_skins", function (m) {
  artSkins = m.payload || {};
  const counts = {};
  for (const k in artSkins) counts[k] = artSkins[k].length;
  dbg({ m: "heroArtSkins", counts });
});
const skinArt = enabled("art") ? makeSkinArt("heroes", spine, () => artSkins, (o) => dbg(o),
  (cls, root) => classFiles.art(cls, normRoot(root))) : null;
const classFiles = makeClassFiles("heroes", fileExists, (path) => {
  const handle = currentHandleBuf(path, "png"), res = handle ? GetRes(rm(), handle) : ptr(0);
  return { handle, res: res.isNull() ? null : res };
}, (o) => dbg(o));
function rm() { return T.g("ResourceManager").readPointer(); }

const PANEL_MAX_STATES = 6;
const heroClasses = {};   // ActorClass ptr -> true
let inSetColour = 0;       // > 0 while Actor::SetColourVariation runs
const curSkinRootByClass = {}; // className -> skin root path (or null)
const clsByClass = {};       // className -> ActorClass pointer
const classRootPaths = {};  // class-root shared resource paths (fx .skel, icons_equip, ability pngs, guild header) -> kind
const originals = {};     // spriteKey:slot -> { res, id, rootBytes, skel }
const pending = [];       // { sprite, slot, handle, path, flip }
const dbgCounts = {};    // kind of message -> times logged
// Limited per kind, so that browsing skins in town does not use up the log for the raid.
// Errors and skin changes are always logged: a crash report needs the last skin worn.
function dbg(o) {
  const kind = o.m || o.step || Object.keys(o)[0];
  dbgCounts[kind] = (dbgCounts[kind] || 0) + 1;
  if (dbgCounts[kind] > 300 && kind !== "variation" && !/err/i.test(Object.keys(o).join() + o.m)) return;
  try { send(o); } catch (e) {}
}

// Not cached: enabled mods differ between saves, so the answer can change.
function fileExists(path) {
  try { return spine.fileExists(path); } catch (e) { return false; }
}
// Load's third argument asks for the textures named in the .atlas as well. Actor
// skeletons are drawn with the skin's override textures, so the game passes 0 for
// them. Fx have no override and need 1: the first load decides for good, and
// drawing fx that were loaded without textures crashes the game.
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
    if (kind === "skel") Load(h, Memory.allocUtf8String(path), 1, fnBuf); // fx only
    else TexLoad(h, Memory.allocUtf8String(path), 0);
    return h;
  } catch (e) { return null; }
}
// Swap the Resource* inside the ResourceEntry for each recorded class-root
// shared resource that the selected skin provides, so the game's existing
// handles resolve to the skin's resource. Restore the original otherwise.
// Returns whether the skin's resource is in use now.
function swapOneResource(path, clsName, rel, root, handles, origRes, kind, mgr) {
  try {
    // Re-resolve the handle: save reloads can rebuild the entry table.
    const hClass = currentHandleBuf(path, kind);
    if (!hClass) return false;
    const cur = hexBytes(hClass, 16);
    if (!cur) return false;
    if (handles[path] !== cur) {
      handles[path] = cur;
      delete origRes[path];
    }
    // Wait for the load: a pending one would overwrite the swap when it lands.
    if (GetRes(mgr, hClass).isNull()) return false;
    const entry = resourceEntry(cur);
    if (!entry) return false;
    const resPtr = entry.add(0x8);
    if (!(path in origRes)) origRes[path] = resPtr.readPointer().toString();
    let skinPath = normRoot(root) + "/" + rel;
    let skinRes = null;
    const own = fileExists(skinPath);
    if (!own) skinPath = classFiles.shared(path, normRoot(root)) || skinPath;
    if (own || skinPath[0] === ">") {
      const hSkin = currentHandleBuf(skinPath, kind);
      if (hSkin) {
        try { skinRes = GetRes(mgr, hSkin); } catch (e) {}
        if (skinRes && !skinRes.isNull() && !classFiles.paint(skinPath, skinRes)) skinRes = null;
      }
    }
    const target = (skinRes && !skinRes.isNull()) ? skinRes : ptr(origRes[path]);
    if (!target.isNull()) resPtr.writePointer(target);
    if (path.indexOf("guild_header") >= 0 || kind === "skel")
      dbg({ m: "swapRes", path, skinPath, kind, swapped: !!(skinRes && !skinRes.isNull()), res: target.toString() });
    return !!(skinRes && !skinRes.isNull());
  } catch (e) { dbg({ m: "swapErr", path, err: String(e) }); return false; }
}
// ---- camping skill icons, <skin>/camping/camp_skill_<id>.png
// These belong to no class, and one skill can be used by many. The screens that show
// them look every icon up again each time they draw, for one hero: lend the pictures of
// that hero's skin just before. A picture that is still loading is tried again.
const campHandles = {};  // icon path -> current 16-byte handle hex
const campOrig = {};     // icon path -> original Resource* pointer (string)
const campLent = {};     // icon path -> true once a skin's picture was put there
let campLooks = {};      // skin -> icon path -> its Resource* pointer (string)
let campRoot = null;     // skin the icons were last set up for
const CAMP_ICON = /^raid\/camping\/skill_icons\/([^\/]+)$/;
function dressCamping(hero) {
  if (hero.isNull()) return;
  const cls = hero.add(T.off("Actor.class")).readPointer();
  if (cls.isNull() || !isHeroClass(cls)) return;
  const root = skinRootAt(cls, hero.add(T.off("Actor.colour")).readS32()) || "";
  if (root === campRoot) return;
  // Two screens can show different heroes at once, and then this runs twice per frame.
  const known = campLooks[root];
  if (known) {
    for (const path in campLent) {
      const res = known[path] || campOrig[path], entry = resourceEntry(campHandles[path]);
      if (res && entry) entry.add(8).writePointer(ptr(res));
    }
    campRoot = root;
    return;
  }
  let waiting = false;
  const look = {};
  for (const path in campHandles) {
    const rel = "camping/" + CAMP_ICON.exec(path)[1], own = root !== "" && fileExists(normRoot(root) + "/" + rel);
    if (!own && !campLent[path]) continue;
    if (swapOneResource(path, null, rel, root || "none", campHandles, campOrig, "png", rm())) {
      campLent[path] = true;
      look[path] = resourceEntry(campHandles[path]).add(8).readPointer().toString();
    } else if (own) waiting = true;
  }
  if (waiting) return;
  campLooks[root] = look;
  campRoot = root;
  dbg({ m: "campIcons", cls: text(cls.add(0x48), 64), root, icons: Object.keys(look).map((path) => CAMP_ICON.exec(path)[1]) });
}
if (enabled("camping")) {
  const attach = (name, heroArg) => Interceptor.attach(T.fn(name), {
    onEnter(args) {
      try { dressCamping(T.arg(this, args, heroArg)); } catch (e) { dbg({ m: "campErr", err: String(e) }); }
    }
  });
  attach("BannerSetCurrentHero", 1); // Panel_Banner::SetCurrentHero(Hero*, unsigned int): first thing in ShowCamp
  // UI::Panel::CharacterDisplay::ShowCampingSkillGrid(vec2, Hero*, HeroClass const*). The
  // position takes up an argument register on Windows only.
  attach("ShowCampingSkillGrid", T.off("ShowCampingSkillGrid.hero"));
}
// Class-wide resources sit directly in heroes/<class>/ or in fx/ and icons_equip/.
// Skin folders are not shared, and anim/ is handled per sprite: swapping it here
// would hand the selected skin's skeletons to every other hero of the class.
function isSharedPath(path) {
  if (path[0] === ">") return false; // one mod's file, asked for by this script
  const m = splitClassPath("heroes", path);
  return m !== null && /^((fx|icons_equip)\/)?[^\/]+$/.test(m.rel);
}
function swapClassTextures(clsName) {
  if (!enabled("shared")) return;
  const root = curSkinRootByClass[clsName];
  if (!root) return;
  const mgr = rm();
  for (const path in texHandles) {
    const m = splitClassPath("heroes", path);
    if (m && m.cls === clsName) swapOneResource(path, clsName, m.rel, root, texHandles, origTexRes, "png", mgr);
  }
  for (const path in skelHandles) {
    const m = splitClassPath("heroes", path);
    if (m && m.cls === clsName) swapOneResource(path, clsName, m.rel, root, skelHandles, origSkelRes, "skel", mgr);
  }
}
// A texture handle remembers the Resource* it resolved to at +0x8 and never asks
// the ResourceManager again. HeroClass keeps one icon handle per skill and level,
// so icons drawn before a swap would keep the old texture: make them resolve anew.
function refreshSkillIcons(cls) {
  if (!enabled("shared")) return;
  const size = T.off("HeroCombatSkill.size"), icon = T.off("HeroCombatSkill.icon");
  const skills = cls.add(T.off("HeroClass.combatSkills"));
  const end = skills.add(8).readPointer();
  let refreshed = 0;
  for (let levels = skills.readPointer(); levels.compare(end) < 0; levels = levels.add(0x18)) {
    const last = levels.add(8).readPointer();
    for (let skill = levels.readPointer(); skill.compare(last) < 0; skill = skill.add(size)) {
      const handle = skill.add(icon);
      if (handle.add(8).readPointer().isNull() || !resourceEntry(hexBytes(handle, 16))) continue;
      handle.add(8).writePointer(ptr(0));
      refreshed++;
    }
  }
  dbg({ m: "skillIcons", cls: text(cls.add(0x48), 64), refreshed });
}
// Each hero's fx sprite outlives skin changes, so it is dressed right before it
// plays. That also lets heroes of one class use the fx of their own skins.
const heroFx = {};  // Actor ptr -> { actor, cls, name, root, skels }
function classFx(path) {
  const handle = currentHandleBuf(path, "skel");
  let res = GetRes(rm(), handle);
  // The class entry may be lent to a skin: use the resource it came with.
  if (path in origSkelRes && skelHandles[path] === hexBytes(handle, 16)) res = ptr(origSkelRes[path]);
  return { handle, res };
}
function slotSkeletons(sprite) {
  const { begin, count } = stateCount(sprite);
  let s = begin.toString();
  for (let i = 0; i < count; i++) s += " " + begin.add(i * 0x30 + 0x10).readPointer();
  return s;
}
function dressHeroFx(sprite) {
  for (const key in heroFx) {
    const h = heroFx[key];
    try {
      if (!h.actor.add(T.off("Actor.spriteFx")).readPointer().equals(sprite)) continue;
      if (!h.actor.add(T.off("Actor.class")).readPointer().equals(h.cls)) { delete heroFx[key]; continue; }
    } catch (e) { delete heroFx[key]; continue; } // the hero is gone
    if (h.skels === slotSkeletons(sprite)) return;
    h.skels = slotSkeletons(sprite); // a sprite that fails is not retried every frame
    const files = {}; // effect -> the skin's or mod's file, or "waiting" for its picture
    const changed = spine.dressFx(sprite, h.cls, (path) => {
      const m = splitClassPath("heroes", path);
      // By name: another skin may have added this effect to the class.
      let skinPath = m && h.root ? normRoot(h.root) + "/fx/" + path.substring(path.lastIndexOf("/") + 1) : null;
      if (skinPath && !fileExists(skinPath)) skinPath = classFiles.shared(path, normRoot(h.root));
      if (!skinPath) return classFx(path);
      const handle = currentHandleBuf(skinPath, "skel"), res = GetRes(rm(), handle);
      const ready = res.isNull() || classFiles.paint(skinPath, res);
      files[path.substring(path.lastIndexOf("/") + 1)] = res.isNull() ? "missing" : ready ? skinPath : "waiting";
      return ready ? { handle, res } : classFx(path);
    });
    h.skels = slotSkeletons(sprite);
    dbg({ m: "heroFx", cls: h.name, root: h.root, changed, files });
    return;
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
  dropSlot(sprite, slot); // also when nothing was replaced yet: a skin may still be loading
  if (!originalFor(sprite, slot)) return;
  pending.push({ sprite, slot, handle: null, path: "(base)", flip: false });
}
// A newer selection for a slot supersedes anything still queued for it.
function dropSlot(sprite, slot) {
  for (let k = pending.length - 1; k >= 0; k--) {
    if (pending[k].sprite.equals(sprite) && pending[k].slot === slot) pending.splice(k, 1);
  }
}
// Queue a rebuild for every slot of an actor sprite whose base skeleton has a
// matching file in the selected skin, or that another mod replaced (class_files.js). Slots previously rebuilt go back to base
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
      const right = classFiles.skeleton(base, normRoot(root));
      if (right) { queue(sprite, i, right, false); continue; }
    }
    queueRestore(sprite, i);
  }
}
function skinRootAt(cls, index) {
  const { begin, count } = vecInfo(cls.add(T.off("ActorClass.skins")));
  if (index < 0 || index >= count) return null;
  return text(begin.add(index * 512), 512);
}
function rebind(sprite) {
  try { spine.rebind(sprite); } catch (e) {}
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
    const handleBytes = p.handle ? p.handle.readByteArray(8) : orig.id;
    const skel = spine.replaceSlot(sprite, el, target, new Uint8Array(handleBytes));
    if (skel === null) { dbg({ m: "badSkeleton", slot: p.slot, path: p.path }); return true; }
    orig.skel = skel;
    if (fresh) originals[key] = orig;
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
    if (enabled("shared")) {
      try { dressHeroFx(this.sprite); } catch (e) { dbg({ m: "heroFxErr", err: String(e) }); }
    }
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
      // Class-wide resources follow the skin that was applied last.
      const clsName = text(cls.add(0x48), 64);
      try {
        curSkinRootByClass[clsName] = skinRootAt(cls, index);
        clsByClass[clsName] = cls;
        swapClassTextures(clsName);
        refreshSkillIcons(cls);
        if (enabled("shared")) {
          spine.forgetFx(cls);
          if (skinArt) skinArt.lendFx(cls, curSkinRootByClass[clsName]);
          heroFx[actor.toString()] = { actor, cls, name: clsName, root: curSkinRootByClass[clsName] };
        }
      } catch (e) { dbg({ m: "swapErr", cls: clsName, err: String(e) }); }
      const sprite = actor.add(T.off("Actor.sprite")).readPointer();
      // Without a sprite the hero is not in a raid, and neither are the class's effects.
      if (skinArt) skinArt.wear(actor, cls, clsName, curSkinRootByClass[clsName], !sprite.isNull());
      dbg({ m: "variation", cls: clsName, isHero, index, root: curSkinRootByClass[clsName], sprite: sprite.toString(), states: sprite.isNull() ? -1 : stateCount(sprite).count });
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
      const file = text(pathArg, 512) || "";
      if (!file.startsWith("heroes/")) return; // monsters and props
      const skey = sprite.toString();
      if (!panelSeen[skey]) {
        panelSeen[skey] = true;
        dbg({ m: "atlas", sprite: skey, path: file, count: stateCount(sprite).count });
      }
      const { count } = stateCount(sprite);
      if (count > PANEL_MAX_STATES) return;
      const path = file;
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
        const cls = clsByClass[clsName];
        if (cls) refreshSkillIcons(cls);
        if (cls && enabled("shared")) {
          spine.forgetFx(cls);
          if (skinArt) skinArt.lendFx(cls, root);
        }
      } catch (e) { dbg({ m: "swapErr", cls: clsName, err: String(e) }); }
      const animRoot = root + "/anim/";
      const idle = animRoot + clsName + ".sprite.idle.skel";
      const exists = fileExists(idle);
      const right = exists ? idle : classFiles.skeleton("heroes/" + clsName + "/anim/" + clsName + ".sprite.idle.skel", root);
      if (right) queue(sprite, 0, right, true);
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
      if (CAMP_ICON.test(this.path)) {
        const handle = hexBytes(this.out, 16);
        if (campHandles[this.path] !== handle) { // the game loads them with a save, as new entries
          campHandles[this.path] = handle;
          delete campOrig[this.path];
          delete campLent[this.path];
          campLooks = {};
          campRoot = null;
        }
      }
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
send({ status: "hero_inplace_skins armed (in-place SpineData rebuild)", target: T.target, features: FEATURES });
