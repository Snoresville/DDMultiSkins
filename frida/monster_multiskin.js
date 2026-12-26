// Monster multi-skin: extend the MonsterClass skin list at runtime, pick a random
// skin per instance, and (when that skin ships its own skeletons) overwrite the
// existing SpineData states in place at spawn - no states are added or removed.
//
// Addresses, struct offsets and the calling convention come from targets.js.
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
const SetColour = native("SetColour", "void", ["pointer", "int"]);
const Load = native("LoadSpineData", "pointer", ["pointer", "pointer", "int", "pointer"]);
const GetRes = native("GetRes", "pointer", ["pointer", "pointer"]);
const spine = makeSpine();
const fnBuf = Memory.alloc(64); fnBuf.writeByteArray(new Uint8Array(64)); // empty std::function
// The game frees the vector we install, so it must come from the game's allocator.
// libstdc++ uses plain malloc; MSVC's std::allocator adds a header to big blocks.
const allocate = T.fn("VectorAllocate")
  ? native("VectorAllocate", "pointer", ["size_t"])
  : new NativeFunction(Module.getGlobalExportByName("malloc"), "pointer", ["size_t"]);

// Skin folders found on disk by the launcher: class -> [[root, sample file], ...].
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
// Art read from a skin's own <class>.art.darkest, or null.
function skinArt(name, root) {
  const s = (discovered[name] || []).find((s) => normRoot(s[0]) === normRoot(root));
  return (s && s[2]) || null;
}
const appended = {};
const clsByClass = {};    // class name -> ActorClass* (for fx swaps)
const fxSkelHandles = {}; // class-root fx .skel path -> current 16-byte handle hex
const fxOrigRes = {};     // class-root fx .skel path -> original Resource* pointer
let dbgCount = 0;
// Errors and chosen skins are always logged: the launcher warns about faulty skins in use.
function dbg(o) { if (dbgCount < 250 || o.monster || /err/i.test(Object.keys(o).join())) { dbgCount++; try { send(o); } catch (e) {} } }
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
  const buf = allocate(total * 512);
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

// Rebuild every state the skin ships a skeleton for, in place, before the game
// draws the new sprite.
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
    const path = dir + base.substring(base.lastIndexOf("/") + 1);
    if (!fileExists(path)) continue;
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
      dressed[actor.toString()] = { actor, cls, name, art: skinArt(name, skinRoot) };
      loadCommonFx(cls, name);
      const spriteFx = actor.add(T.off("Actor.spriteFx")).readPointer();
      if (!spriteFx.isNull()) dbg({ step: "monsterFx", class: name, changed: spine.dressFx(spriteFx, cls, classFx) });
    } catch (e) { dbg({ monsterError: String(e) }); }
  }
});
// Monster skins can ship their own fx/ folder with .skel/.atlas/.png files, just
// like hero skins. The class keeps its own fx paths; the ResourceEntry+0x8
// Resource* behind them is lent to the selected skin, and handed back when a skin
// has no such file. The new monster's fx sprite already exists by then and holds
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
      const skinPath = root ? normRoot(root) + "/fx/" + file : "";
      let skinRes = null;
      if (skinPath && fileExists(skinPath)) {
        const hSkin = currentSkelHandle(skinPath, 1);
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
  swapMonsterFxResources(name, root);
  spine.forgetFx(cls);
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
// ---- A skin's own art file: animations, effects and offsets per skill.
// The game keeps these once per class and reads them when a skill starts, so they
// are written into the skill just before the monster uses it.
const dressed = {};    // Actor ptr -> { actor, cls, name, art }
const skillArt = {};   // skill ptr -> { orig, now } of the bytes below
const NAMES = 8, NAME_SIZE = 0x40; // .anim, .fx, .targfx ... .misstargchestfx
function hexOf(bytes) { return Array.from(bytes, (b) => ("0" + b.toString(16)).slice(-2)).join(""); }
function readArt(skill) {
  const out = new Uint8Array(NAMES * NAME_SIZE + 16);
  out.set(new Uint8Array(skill.add(T.off("CombatSkill.anim")).readByteArray(NAMES * NAME_SIZE)));
  out.set(new Uint8Array(skill.add(T.off("CombatSkill.areaOffsets")).readByteArray(16)), NAMES * NAME_SIZE);
  return out;
}
function writeArt(skill, bytes) {
  skill.add(T.off("CombatSkill.anim")).writeByteArray(bytes.slice(0, NAMES * NAME_SIZE));
  skill.add(T.off("CombatSkill.areaOffsets")).writeByteArray(bytes.slice(NAMES * NAME_SIZE));
}
function artBytes(a) {
  const out = new Uint8Array(NAMES * NAME_SIZE + 16);
  a.names.forEach((s, i) => { for (let k = 0; k < s.length; k++) out[i * NAME_SIZE + k] = s.charCodeAt(k) & 0xff; });
  out.set(new Uint8Array(new Float32Array(a.offsets).buffer), NAMES * NAME_SIZE);
  return out;
}
function liveMonster(actor) {
  const d = dressed[actor.toString()];
  // Actor addresses are reused, by heroes too.
  return d && actor.add(T.off("Monster.class")).readPointer().equals(d.cls) ? d : null;
}
function applySkillArt(actor, skill) {
  const d = liveMonster(actor);
  if (!d) return;
  const key = skill.toString(), cur = readArt(skill), id = text(skill.add(T.off("CombatSkill.id")), 64);
  let s = skillArt[key];
  if (!s || s.now !== hexOf(cur)) s = skillArt[key] = { orig: cur, now: hexOf(cur) }; // new, or reloaded by the game
  const own = d.art && d.art.skills[id];
  const want = own ? artBytes(own) : s.orig;
  if (hexOf(want) !== s.now) { writeArt(skill, want); s.now = hexOf(want); }
  if (own) dbg({ step: "skill-art", class: d.name, skill: id, anim: own.names[0], fx: own.names[1], offsets: own.offsets });
}
// The game asks each target's class for its offset, so of several targets of one
// class only the first one's value can be used.
function applyDefendOffsets(targets) {
  const undo = [], seen = {};
  for (let p = targets.readPointer(), end = targets.add(8).readPointer(); p.compare(end) < 0; p = p.add(8)) {
    const d = liveMonster(p.readPointer());
    if (!d || seen[d.cls]) continue;
    seen[d.cls] = true;
    if (!d.art || !d.art.defend) continue;
    const at = d.cls.add(T.off("ActorClass.defendOffset"));
    undo.push([at, at.readByteArray(8)]);
    at.writeFloat(d.art.defend[0]); at.add(4).writeFloat(d.art.defend[1]);
  }
  return undo;
}
Interceptor.attach(T.fn("BattleDoSkill"), { // Battle::Actor_DoSkill(Actor*, ActorCombatSkill const*, vector<Actor*> const&, bool)
  onEnter(args) {
    try {
      applySkillArt(T.arg(this, args, 1), T.arg(this, args, 2));
      this.undo = applyDefendOffsets(T.arg(this, args, 3));
    } catch (e) { dbg({ skillArtErr: String(e) }); }
  },
  onLeave() { for (const [at, bytes] of this.undo || []) at.writeByteArray(bytes); }
});

// Skeletons only a skin has (new animation names) join the class's own lists before
// the game loads them; every sprite of the class then gets a slot for them.
function appendPaths(cls, list, paths) {
  const v = cls.add(T.off(list)), begin = v.readPointer();
  const n = v.add(8).readPointer().sub(begin).toInt32() / 512;
  const have = {}, base = (p) => p.substring(p.lastIndexOf("/") + 1);
  for (let i = 0; i < n; i++) have[base(text(begin.add(i * 512), 512) || "")] = true;
  const add = paths.filter((p) => !have[base(p)] && (have[base(p)] = true));
  if (!add.length) return 0;
  const buf = allocate((n + add.length) * 512);
  if (n > 0) Memory.copy(buf, begin, n * 512);
  add.forEach((p, i) => {
    const e = buf.add((n + i) * 512);
    e.writeByteArray(new Uint8Array(512));
    e.writeUtf8String(p);
  });
  const end = buf.add((n + add.length) * 512);
  v.writePointer(buf); v.add(8).writePointer(end); v.add(16).writePointer(end);
  return add.length;
}
const commonFxDone = {};
function artSkins(name) { return (discovered[name] || []).filter((s) => s[2] && fileExists(s[1])); }
Interceptor.attach(T.fn("CollectRaidAssets"), { // ActorClass::CollectRaidAssets(bool)
  onEnter(args) { this.cls = T.arg(this, args, 0); },
  onLeave() {
    try {
      const name = text(this.cls.add(0x48), 64);
      const first = text(this.cls.add(T.off("ActorClass.skeletons")).readPointer(), 512);
      const at = first && splitClassPath("monsters", first);
      if (!at || at.cls !== name) return; // heroes, or a class without skeletons
      delete commonFxDone[this.cls];
      const skins = artSkins(name);
      if (!skins.length) return;
      const files = (sub) => [].concat(...skins.map((s) => s[2][sub].map((f) => normRoot(s[0]) + "/" + sub + "/" + f)));
      dbg({ step: "skin-art-assets", class: name, anim: appendPaths(this.cls, "ActorClass.skeletons", files("anim")),
            fx: appendPaths(this.cls, "ActorClass.fx", files("fx")) });
    } catch (e) { dbg({ skinArtAssetsErr: String(e) }); }
  }
});
// Shared effects (blood_splatter ...) are loaded per class from its own skills only.
// AddCommonFx itself skips names the class has in its fx/ folder.
const AddCommonFx = native("AddCommonFx", "void", ["pointer", "pointer"]);
function loadCommonFx(cls, name) {
  if (commonFxDone[cls]) return;
  commonFxDone[cls] = true;
  const names = {};
  for (const s of artSkins(name))
    for (const id in s[2].skills) s[2].skills[id].names.slice(2).forEach((n) => { if (n) names[n] = true; });
  for (const n in names)
    if (fileExists("fx/" + n + "/" + n + ".sprite.skel")) AddCommonFx(cls, Memory.allocUtf8String(n));
}
send({ status: "monster_multiskin armed (in-place SpineData override + skin fx)", target: T.target });
