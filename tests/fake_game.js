// A stand-in for the running game, used by common.py.
//
// The real Darkest.exe image is copied into a harmless host process. Its Spine code
// runs for real; everything that needs a window, files or Steam is replaced below.
// Classes, actors, sprites and skills are built with the layout the hooks expect, so
// the unmodified hooks can be loaded on top and their effect read back.
const PREFERRED = ptr("0x140000000");
const TEXT = { start: 0x1000, size: 0xc71000 };
// C runtime functions the Spine code calls, as slots in the import table.
const IMPORTS = { malloc: "0x140c72f40", calloc: "0x140c72f30", free: "0x140c72f38",
                  memcpy: "0x140c72be0", memset: "0x140c72bd8", memmove: "0x140c72bc0", strncpy_s: "0x140c73380", strchr: "0x140c72c18",
                  cos: "0x140c73088", sin: "0x140c73080", cosf: "0x140c73028", sinf: "0x140c72fd8" };
const RESOLVE_HANDLE = "0x14024e780"; // Resource* from a handle, caching it at +8
const COLOUR = 0xb68;                 // Actor: current colour variation
const PATH = 512, SLOT = 0x30, ENTRY = 0x120, HANDLE = 16, GENERATION = 5;
const SKILL = { size: 0x5a0, id: 0x8, names: 0x9c, offsets: 0x370, after: 0x380 };

// The classes' own virtual functions, and the riposte skills they return.
const VTABLES = { heroes: { at: "0x140e8fd90", ripostes: 0x11a0, size: 0x510 },
                  monsters: { at: "0x140e91908", ripostes: 0x11a8, size: 0x500 } };

// Looks a file up in all mods, and joins a mod's folder and a path.
const STORAGE = { find: "0x14024a000", join: "0x14036e2d0" };

// Inventory::Item, everything that copies one, and the list of item classes.
const ITEM = { size: 0x5a8, copy: "0x1403cdf60", assign: "0x1403f5fc0", clone: "0x1405de410", classes: "0x14118e0f8",
               findIcon: "0x1407e4940" }; // GetIconTexture(type, id, ...), the lookup inside ItemGetIconTexture

let base, F, G, O;
const keep = [];               // everything handed to native code must stay alive
const files = {};              // files that "exist"
const resources = {};          // path -> { ptr, index }
const loadedWithTextures = {}; // path -> third argument of its first load
const classes = {}, baseLists = {}, actors = {};
let textureLoads = 0, lastTexture = null, stance = null, lastAttack = null;
let device = null, opened = []; // files the lookup tried
let itemIcon = null;    // handle of the only icon in the game
const items = {};       // name -> Inventory::Item
const overrides = {}; // sprite -> last texture folder
let posed = {};       // sprite -> animation it was last given
let skills = [], lastSkill = null, commonFx = [], iconHandles = [];
let table, resourceCount = 0, createSkeleton, createState;

const at = (va) => base.add(ptr(va).sub(PREFERRED));
const field = (name) => parseInt(O[name], 16);
const call = (va, ret, args, ...values) => new NativeFunction(at(va), ret, args, "win64")(...values);
function zero(size) {
  const m = Memory.alloc(Math.max(16, size));
  m.writeByteArray(new Uint8Array(Math.max(16, size)));
  keep.push(m);
  return m;
}
const kindOf = (paths) => (paths[0] || "").includes("heroes/") ? "heroes" : "monsters";
function string(s) { const m = Memory.allocUtf8String(s); keep.push(m); return m; }
// A string with nothing readable behind it, so reading past its end fails.
function lastString(s) {
  const m = Memory.alloc(2 * Process.pageSize), text = Memory.allocUtf8String(s);
  const size = unescape(encodeURIComponent(s)).length + 1, at = m.add(Process.pageSize - size);
  Memory.copy(at, text, size);
  Memory.protect(m.add(Process.pageSize), Process.pageSize, "---");
  keep.push(m);
  return at;
}
function callback(fn, ret, args) { const c = new NativeCallback(fn, ret, args, "win64"); keep.push(c); return c; }
// Replace a function. The NOPs leave Interceptor room to hook it.
function replace(name, fn, ret, args) {
  const p = at(F[name]);
  p.writeByteArray([...Array(16).fill(0x90), 0x48, 0xb8]); // mov rax, imm64
  p.add(18).writePointer(callback(fn, ret, args));
  p.add(26).writeByteArray([0xff, 0xe0]);                  // jmp rax
}

// ---- vectors of 512-byte paths
function setPaths(cls, name, paths) {
  const v = classes[cls].add(field(name)), m = zero(PATH * Math.max(1, paths.length));
  paths.forEach((p, i) => m.add(i * PATH).writeUtf8String(p));
  v.writePointer(m);
  for (const i of [8, 16]) v.add(i).writePointer(m.add(PATH * paths.length));
}
function getPaths(cls, name) {
  const v = classes[cls].add(field(name)), first = v.readPointer(), out = [];
  for (let p = first; p.compare(v.add(8).readPointer()) < 0; p = p.add(PATH)) out.push(p.readUtf8String());
  return out;
}

// ---- resources
function resource(path) {
  if (resources[path]) return resources[path];
  const bone = zero(0x40), bones = zero(8), data = zero(0x90), res = zero(0x40);
  bone.writePointer(string("root"));
  bone.add(0x20).writeFloat(1);
  bone.add(0x24).writeFloat(1);
  bones.writePointer(bone);
  data.add(0x18).writeS32(1);
  data.add(0x20).writePointer(bones);
  res.add(0x10).writePointer(data);
  res.add(0x18).writePointer(zero(0x18));
  if (path.endsWith(".skel")) { // the atlas: one page, with its picture's path and handle
    const atlas = zero(8), page = zero(0x40), texture = zero(0x110);
    texture.writeUtf8String(path.replace(/skel$/, "png"));
    page.add(0x28).writePointer(texture);
    atlas.writePointer(page);
    res.add(8).writePointer(atlas);
  }
  const index = resourceCount++, entry = table.add(index * ENTRY);
  entry.writeS32(index);
  entry.add(8).writePointer(res);
  entry.add(0x114).writeS32(GENERATION);
  entry.add(0x11c).writeU8(1);
  return resources[path] = { ptr: res, index };
}
const pathOf = (res) => Object.keys(resources).find((k) => resources[k].ptr.equals(res)) || null;
const behind = (index) => table.add(index * ENTRY + 8).readPointer();
function writeHandle(out, path) {
  out.writeS32(resource(path).index);
  out.add(4).writeS32(GENERATION);
  out.add(8).writePointer(ptr(0));
  return out;
}

const skillNames = (skill) => [...Array(8).keys()].map((i) => skill.add(SKILL.names + i * 0x40).readUtf8String());

function loadFx(cls) {
  const fx = getPaths(cls, "ActorClass.fx"), handles = zero(HANDLE * fx.length);
  fx.forEach((p, i) => call(F.SpineDataCreate, "pointer", ["pointer", "pointer", "int", "pointer"],
                            handles.add(i * HANDLE), lastString(p), 1, ptr(0)));
  const list = classes[cls].add(field("ActorClass.fxData"));
  list.writePointer(handles);
  list.add(8).writePointer(handles.add(HANDLE * fx.length));
}

function newItem(amount, type) {
  const m = zero(ITEM.size);
  m.writeS32(amount);
  m.add(4).writeUtf8String(type || "supply");
  m.add(0x48).writeUtf8String("torch");
  const nil = zero(0x28); // the end node of the item's empty std::map of tags
  for (const i of [0, 8, 16]) nil.add(i).writePointer(nil);
  nil.add(0x18).writeU16(0x0101);
  m.add(0x90).writePointer(nil);
  return m;
}

// ---- sprites
function fillSlot(sprite, el, index, res) {
  el.writeS32(index);
  el.add(4).writeS32(GENERATION);
  el.add(8).writePointer(res);
  if (res.isNull()) { el.add(0x10).writePointer(ptr(0)); el.add(0x18).writePointer(ptr(0)); return; } // still loading
  const skeleton = createSkeleton(res.add(0x10).readPointer());
  skeleton.add(0x68).writeS32(1); // a flip flag the hooks have to carry over
  el.add(0x10).writePointer(skeleton);
  const state = createState(res.add(0x18).readPointer());
  state.add(0x10).writePointer(at(F.SpineListener));
  state.add(0x28).writePointer(sprite);
  el.add(0x18).writePointer(state);
}
// Refills the sprite in place when it already has that many slots, as the game does
// when it reuses the memory.
function fillSprite(sprite, slots) {
  let els = sprite.add(0x20).readPointer();
  if (els.isNull() || sprite.add(0x28).readPointer().sub(els).toInt32() !== SLOT * slots.length) {
    els = zero(SLOT * slots.length);
    sprite.add(0x20).writePointer(els);
    sprite.add(0x28).writePointer(els.add(SLOT * slots.length));
  }
  slots.forEach((s, i) => fillSlot(sprite, els.add(i * SLOT), s.index, s.res));
  const anim = zero(8);
  anim.writePointer(string("idle"));
  sprite.writePointer(anim);
  return sprite;
}
const skeletonSlots = (paths) => paths.map((p) => {
  if (!(p in loadedWithTextures)) loadedWithTextures[p] = 0;
  return { index: resource(p).index, res: behind(resource(p).index) };
});
// The game builds fx sprites from the class's handles, which cache the Resource*.
function fxSlots(cls) {
  const list = classes[cls].add(field("ActorClass.fxData")), out = [];
  for (let h = list.readPointer(); h.compare(list.add(8).readPointer()) < 0; h = h.add(HANDLE)) {
    if (h.add(8).readPointer().isNull()) h.add(8).writePointer(behind(h.readS32()));
    out.push({ index: h.readS32(), res: h.add(8).readPointer() });
  }
  return out;
}
// What every slot shows. A slot that is not wired up the way the game does it is
// reported as BROKEN, so comparing paths checks both.
function look(sprite) {
  const out = [], end = sprite.add(0x28).readPointer();
  for (let el = sprite.add(0x20).readPointer(); el.compare(end) < 0; el = el.add(SLOT)) {
    const res = el.add(8).readPointer();
    if (res.isNull()) { out.push(null); continue; }
    const skeleton = el.add(0x10).readPointer(), state = el.add(0x18).readPointer();
    const ok = skeleton.readPointer().equals(res.add(0x10).readPointer()) &&
      state.readPointer().equals(res.add(0x18).readPointer()) &&
      state.add(0x10).readPointer().equals(at(F.SpineListener)) &&
      state.add(0x28).readPointer().equals(sprite) &&
      skeleton.add(0x68).readS32() === 1 && !skeleton.add(0x18).readPointer().isNull();
    out.push((ok ? "" : "BROKEN ") + pathOf(res));
  }
  return out;
}
const spriteOf = (actor, which) => actors[actor].add(field(which)).readPointer();

rpc.exports = {
  // ---- loading the image
  alloc(size) { base = Memory.alloc(size); },
  write(offset, data) { base.add(offset).writeByteArray(data); },
  relocate(offset, size) {
    const delta = base.sub(PREFERRED), end = base.add(offset + size);
    for (let block = base.add(offset); block.compare(end) < 0;) {
      const page = block.readU32(), length = block.add(4).readU32();
      if (!length) break;
      for (let i = 8; i < length; i += 2) {
        const v = block.add(i).readU16();
        if (v >> 12 !== 10) continue;
        const target = base.add(page + (v & 0xfff));
        target.writePointer(target.readPointer().add(delta));
      }
      block = block.add(length);
    }
  },
  setup(profile) {
    F = profile.functions; G = profile.globals; O = profile.offsets;
    Memory.protect(base.add(TEXT.start), TEXT.size, "rwx");
    // Read-only as in the game. Otherwise the page can merge with the memory in front of
    // it, and the hooks look for the image only at the start of a range.
    Memory.protect(base, TEXT.start, "r--");
    const imported = (name, fn, ret, args) => at(IMPORTS[name]).writePointer(callback(fn, ret, args));
    imported("malloc", (n) => zero(Number(n)), "pointer", ["size_t"]);
    imported("calloc", (n, size) => zero(Number(n) * Number(size)), "pointer", ["size_t", "size_t"]);
    imported("free", () => {}, "void", ["pointer"]);
    imported("memcpy", (d, s, n) => { if (Number(n)) Memory.copy(d, s, Number(n)); return d; },
             "pointer", ["pointer", "pointer", "size_t"]);
    imported("strchr", (text, c) => { const k = text.readUtf8String().indexOf(String.fromCharCode(c)); return k < 0 ? ptr(0) : text.add(k); },
             "pointer", ["pointer", "int"]); // the paths here are ASCII
    imported("strncpy_s", (to, size, from) => { to.writeUtf8String(from.readUtf8String()); return 0; },
             "int", ["pointer", "size_t", "pointer", "size_t"]);
    at(ITEM.classes).writePointer(zero(16)); // none: an unknown item
    imported("memmove", (d, s, n) => { if (Number(n)) d.writeByteArray(s.readByteArray(Number(n))); return d; },
             "pointer", ["pointer", "pointer", "size_t"]);
    imported("memset", (d, v, n) => { if (Number(n)) d.writeByteArray(new Uint8Array(Number(n)).fill(v)); return d; },
             "pointer", ["pointer", "int", "size_t"]);
    for (const [name, type] of [["cos", "double"], ["sin", "double"], ["cosf", "float"], ["sinf", "float"]])
      imported(name, name.startsWith("cos") ? (x) => Math.cos(x) : (x) => Math.sin(x), type, [type]);

    const manager = zero(0x1000), storage = zero(64);
    table = zero(ENTRY * 512);
    manager.add(field("ResourceManager.entries")).writePointer(table);
    // The device that finds files, with the enabled mods and DLC. Its lookup is the game's own.
    device = zero(0x200);
    device.writePointer(zero(0x40));
    device.readPointer().add(0x20).writePointer(callback((d, path) => {
      const p = path.readUtf8String();
      opened.push(p);
      return files[p] ? 1 : 0;
    }, "uint", ["pointer", "pointer"]));
    F.joinPath = STORAGE.join;
    replace("joinPath", (out, format, root, path) => { out.writeUtf8String(root.readUtf8String() + path.readUtf8String()); return out; },
            "pointer", ["pointer", "pointer", "pointer", "pointer"]);
    storage.add(field("StorageManager.dataDevice")).writePointer(device);
    at(G.ResourceManager).writePointer(manager);
    at(G.StorageManager).writePointer(storage);

    replace("FileExistsOnDevice", (m, device, path) => {
      const info = zero(0x450);
      call(STORAGE.find, "void", ["pointer", "pointer", "pointer", "pointer"], m, device, path, info);
      return info.add(0x440).readU32() ? 1 : 0;
    },
            "uint8", ["pointer", "pointer", "pointer"]);
    replace("LoadSpineData", (out, path, textures, fn) =>
      call(F.SpineDataCreate, "pointer", ["pointer", "pointer", "int", "pointer"], out, path, textures, fn),
            "pointer", ["pointer", "pointer", "int", "pointer"]);
    replace("SpineDataCreate", (out, path, textures) => {
      const p = path.readUtf8String();
      if (!(p in loadedWithTextures)) loadedWithTextures[p] = textures & 0xff;
      return writeHandle(out, p);
    }, "pointer", ["pointer", "pointer", "int", "pointer"]);
    replace("TexLoad", (out, path) => { textureLoads++; return writeHandle(out, lastTexture = path.readUtf8String()); }, "pointer", ["pointer", "pointer", "int"]);
    // It also gives the hero's sprite the pictures of the skin.
    replace("SetColour", (actor, i) => {
      actor.add(COLOUR).writeS32(i);
      const cls = actor.add(field("Actor.class")).readPointer(), sprite = actor.add(field("Actor.sprite")).readPointer();
      const name = Object.keys(classes).find((k) => classes[k].equals(cls));
      if (!name || sprite.isNull() || kindOf(baseLists[name].skeletons) !== "heroes") return;
      const folder = zero(PATH);
      folder.writeUtf8String(getPaths(name, "ActorClass.skins")[i] + "anim/");
      call(F.SpineOverrideAtlasTextures, "void", ["pointer", "pointer"], sprite, folder);
    }, "void", ["pointer", "int"]);
    replace("SpineOverrideAtlasTextures", (sprite, folder) => { overrides[sprite] = folder.readUtf8String(); }, "void", ["pointer", "pointer"]);
    replace("SpineSetAnimation", (sprite, name) => { posed[sprite] = name.readUtf8String(); return 1; }, "uint8", ["pointer", "pointer", "int", "int"]);
    replace("MonsterSetMonsterClass", () => {}, "void", ["pointer", "pointer"]);
    // Loads the prop type's file for this one prop and builds its sprite from it.
    replace("PropSetType", (prop, type) => {
      const handle = zero(HANDLE);
      call(F.LoadSpineData, "pointer", ["pointer", "pointer", "int", "pointer"], handle, type.add(field("PropType.graphics")), 1, ptr(0));
      const sprite = fillSprite(zero(0xd8), [{ index: handle.readS32(), res: behind(handle.readS32()) }]);
      prop.add(field("Prop.sprite")).writePointer(sprite);
    }, "void", ["pointer", "pointer"]);
    replace("AreaEnter", () => {}, "void", ["pointer", "pointer", "uint"]);
    // Hands out the icon's own handle, without looking at the item.
    replace("ItemGetIcon", (item, out) => { Memory.copy(out, itemIcon, 16); return out; }, "pointer", ["pointer", "pointer"]);
    // ItemGetIconTexture itself is the game's own: only the lookup inside it is replaced.
    F.findIcon = ITEM.findIcon;
    replace("findIcon", (out) => { Memory.copy(out, itemIcon, 16); return out; }, "pointer", ["pointer"]);
    replace("NoveltyVisitBuilding", () => {}, "void", ["pointer", "pointer"]);
    replace("ProvisionOnEnterStart", () => {}, "void", ["pointer"]);
    replace("ActivityLogOnEnterStart", () => {}, "void", ["pointer"]);
    replace("SwitchPerson", (callback) => { // shows the next person
      const shown = callback.add(8).readPointer().add(field("PeopleDisplay.shown"));
      shown.writeU32((shown.readU32() + 1) % 2);
    }, "void", ["pointer"]);
    // The shop makes a new item for what it gets back.
    // The screens that show camping skills, each for one hero.
    replace("BannerSetCurrentHero", () => {}, "void", ["pointer", "pointer", "uint"]);
    replace("ShowCampingSkillGrid", () => {}, "void", ["pointer", "pointer", "pointer", "pointer"]);
    replace("SellBackProvision", (item, amount) => {
      const made = newItem(amount);
      call(F.InventoryAddItem, "void", ["pointer", "pointer", "int"], ptr(0), made, 1);
    }, "void", ["pointer", "int"]);
    replace("InventoryAddItem", (system, item) => { items.shop = item; }, "void", ["pointer", "pointer", "int"]);
    replace("LoadItemIcons", () => {}, "void", ["pointer", "int"]);
    // Rebuilds the class's path lists from scratch, as on every raid load.
    replace("CollectRaidAssets", (cls) => {
      const name = Object.keys(classes).find((k) => classes[k].equals(cls));
      setPaths(name, "ActorClass.skeletons", baseLists[name].skeletons);
      setPaths(name, "ActorClass.fx", baseLists[name].fx);
    }, "void", ["pointer", "int"]);
    replace("AddCommonFx", (cls, name) => {
      const list = cls.add(field("ActorClass.commonFx"));
      if (list.readPointer().isNull()) for (const i of [0, 8]) list.add(i).writePointer(zero(HANDLE * 64));
      if (list.add(8).readPointer().equals(list.readPointer())) commonFx = [];
      list.add(8).writePointer(list.readPointer().add(HANDLE * commonFx.push(name.readUtf8String())));
    }, "void", ["pointer", "pointer"]);
    // Both stances take a riposte's animation from the class's first riposte skill.
    for (const name of ["HeroUpdateStance", "MonsterUpdateStance"])
      replace(name, (actor) => {
        const cls = actor.add(field(name === "HeroUpdateStance" ? "Actor.class" : "Monster.class")).readPointer();
        const skill = new NativeFunction(cls.readPointer().add(field("ActorClass.vtable.riposteAt")).readPointer(),
                                         "pointer", ["pointer", "uint"], "win64")(cls, 0);
        stance = skill.isNull() ? null : skillNames(skill)[0];
      }, "void", ["pointer"]);
    replace("BattleApplyResult", (battle, attack) => {
      lastAttack = skillNames(attack.add(field("Attack.skill")).readPointer());
    }, "void", ["pointer", "pointer"]);
    // Records what the game would use at the moment the skill runs.
    replace("BattleDoSkill", (battle, actor, skill, targets) => {
      const defend = [];
      for (let p = targets.readPointer(); p.compare(targets.add(8).readPointer()) < 0; p = p.add(8)) {
        const at_ = p.readPointer().add(field("Monster.class")).readPointer().add(field("ActorClass.defendOffset"));
        defend.push([at_.readFloat(), at_.add(4).readFloat()]);
      }
      lastSkill = {
        id: skill.add(SKILL.id).readUtf8String(),
        names: skillNames(skill),
        offsets: [0, 1, 2, 3].map((i) => skill.add(SKILL.offsets + 4 * i).readFloat()),
        after: skill.add(SKILL.after).readFloat(), defend };
    }, "void", ["pointer", "pointer", "pointer", "pointer", "int"]);

    createSkeleton = new NativeFunction(at(F.SkeletonCreate), "pointer", ["pointer"], "win64");
    createState = new NativeFunction(at(F.AnimStateCreate), "pointer", ["pointer"], "win64");
  },

  // ---- building the world
  addFiles(paths) { for (const p of paths) files[p] = true; },
  // Folders of the enabled mods and DLC, in the order the game asks them.
  enableMods(folders) {
    const list = zero(0x210 * Math.max(1, folders.length));
    folders.forEach((f, i) => list.add(0x210 * i).writeUtf8String(f));
    device.add(field("StorageDevice.roots")).writePointer(list);
    device.add(field("StorageDevice.roots") + 8).writePointer(list.add(0x210 * folders.length));
  },
  // The mod at this place has a modfiles.txt with only these files. Built like the game's:
  // std::maps from the hash of a name to a folder or file, read by its own FindFileEntry.
  listFiles(index, listed) {
    const hash = (name) => [...name].reduce((h, c) => (Math.imul(h, 0x35) + c.charCodeAt(0)) >>> 0, 0);
    const map = (at, values) => { // a tree in which every node only has a right child
      const head = zero(0x30), keys = Object.keys(values).sort((a, b) => hash(a) - hash(b));
      head.add(0x19).writeU8(1);
      const nodes = keys.map(() => zero(0x30));
      nodes.forEach((n, i) => {
        n.writePointer(head); n.add(8).writePointer(nodes[i - 1] || head); n.add(0x10).writePointer(nodes[i + 1] || head);
        n.add(0x20).writeU32(hash(keys[i])); n.add(0x28).writePointer(values[keys[i]]);
      });
      head.add(8).writePointer(nodes[0] || head);
      at.writePointer(head); at.add(8).writeU64(keys.length);
    };
    const folder = (at, paths) => {
      const folders = {}, files = {};
      for (const p of paths) {
        const k = p.indexOf("/");
        if (k < 0) { files[p] = zero(0x10); files[p].writeU32(24); } // its size
        else (folders[p.slice(0, k)] = folders[p.slice(0, k)] || []).push(p.slice(k + 1));
      }
      for (const name in folders) folders[name] = folder(zero(0x20), folders[name]);
      map(at, folders); map(at.add(0x10), files);
      return at;
    };
    const list = zero(0x400);
    folder(list.add(field("ModList.files")), listed);
    device.add(field("StorageDevice.roots")).readPointer().add(0x210 * index + field("StorageRoot.list")).writePointer(list);
  },
  lookUp(path) {
    opened = [];
    const found = call(F.FileExistsOnDevice, "uint8", ["pointer", "pointer", "pointer"], at(G.StorageManager).readPointer(), device, string(path));
    return [found !== 0, opened];
  },
  makeClass(name, skeletons, fx, skins) {
    classes[name] = zero(0x1800);
    classes[name].add(0x48).writeUtf8String(name);
    classes[name].writePointer(at(VTABLES[kindOf(skeletons)].at));
    baseLists[name] = { skeletons, fx };
    setPaths(name, "ActorClass.skeletons", skeletons);
    setPaths(name, "ActorClass.fx", fx);
    if (skins.length) setPaths(name, "ActorClass.skins", skins);
  },
  setVariant(name, variant) { classes[name].add(field("ActorClass.variant")).writeUtf8String(variant); },
  // What is left of a class once the game has freed it: something else's data.
  freeClass(name) { classes[name].writeByteArray(new Array(0x1800).fill(0xdd)); },
  setHeroClasses(names) {
    const list = zero(8 * names.length);
    names.forEach((n, i) => list.add(8 * i).writePointer(classes[n]));
    at(G.HeroClasses).writePointer(list);
    at(G.HeroClasses).add(8).writePointer(list.add(8 * names.length));
  },
  setDefendOffset(cls, x, y) {
    const p = classes[cls].add(field("ActorClass.defendOffset"));
    p.writeFloat(x); p.add(4).writeFloat(y);
  },
  getDefendOffset(cls) {
    const p = classes[cls].add(field("ActorClass.defendOffset"));
    return [p.readFloat(), p.add(4).readFloat()];
  },
  loadResource(path) {
    const fn = path.endsWith(".skel") ? F.SpineDataCreate : F.TexLoad;
    call(fn, "pointer", ["pointer", "pointer", "int", "pointer"], zero(16), lastString(path), path.includes("/anim/") ? 0 : 1, ptr(0));
  },
  // The raid load: collect the paths, then load the fx into the class's handles.
  loadRaid(cls) {
    call(F.CollectRaidAssets, "void", ["pointer", "int"], classes[cls], 1);
    loadFx(cls);
  },
  // The last user of the class left and a new one came: its raid assets are dropped and
  // loaded again, but the class and its skills stay as they are.
  reloadRaid(cls) {
    const list = classes[cls].add(field("ActorClass.commonFx"));
    list.add(8).writePointer(list.readPointer());
    loadFx(cls);
  },
  addCommonFx(cls, name) { call(F.AddCommonFx, "void", ["pointer", "pointer"], classes[cls], string(name)); },
  // Which file the game really opens when it asks for this one.
  loadPicture(path) {
    call(F.TexLoad, "pointer", ["pointer", "pointer", "int"], zero(16), lastString(path), 0);
    return lastTexture;
  },

  // ---- heroes and the character panel
  makeHero(name, cls) {
    if (!actors[name]) actors[name] = zero(0x2000);
    actors[name].add(field("Actor.class")).writePointer(classes[cls]);
  },
  // lazy: the slots have not looked up their resource yet
  dressHero(name, paths, lazy) {
    const p = actors[name].add(field("Actor.sprite"));
    if (p.readPointer().isNull()) p.writePointer(zero(0xd8));
    fillSprite(p.readPointer(), skeletonSlots(paths));
    if (lazy) for (let i = 0; i < paths.length; i++) p.readPointer().add(0x20).readPointer().add(i * SLOT + 8).writePointer(ptr(0));
  },
  buildFxSprite(name, cls) {
    actors[name].add(field("Actor.spriteFx")).writePointer(fillSprite(zero(0xd8), fxSlots(cls)));
  },
  setColour(name, index) { call(F.SetColour, "void", ["pointer", "int"], actors[name], index); },
  overrideTextures(name, path) {
    const p = zero(PATH);
    p.writeUtf8String(path);
    call(F.SpineOverrideAtlasTextures, "void", ["pointer", "pointer"], spriteOf(name, "Actor.sprite"), p);
  },
  playAnimation(name, which, anim) {
    call(F.SpineSetAnimation, "uint8", ["pointer", "pointer", "int", "int"], spriteOf(name, which), string(anim), 1, 0);
  },
  // The animation a sprite was given since the last call, or null.
  posed(name) { const s = spriteOf(name, "Actor.sprite"), was = posed[s] || null; delete posed[s]; return was; },
  // The picture an effect is drawn with: the one its handle remembers, or its own.
  pictures(paths) {
    return paths.map((p) => {
      const texture = resource(p).ptr.add(8).readPointer().readPointer().add(0x28).readPointer(), res = texture.add(0x108).readPointer();
      return res.isNull() ? texture.readUtf8String() : pathOf(res);
    });
  },
  // Point a slot at another slot's resource without rebuilding its skeleton.
  breakFirstSlot(name) {
    const el = spriteOf(name, "Actor.sprite").add(0x20).readPointer();
    el.add(8).writePointer(el.add(SLOT + 8).readPointer());
  },
  // Two levels of two skills that share an icon. The first level was drawn already.
  makeSkillIcons(cls, path) {
    const size = field("HeroCombatSkill.size"), levels = zero(0x30), list = classes[cls].add(field("HeroClass.combatSkills"));
    iconHandles = [];
    for (let l = 0; l < 2; l++) {
      const row = zero(size * 2);
      levels.add(l * 0x18).writePointer(row);
      levels.add(l * 0x18 + 8).writePointer(row.add(size * 2));
      for (let s = 0; s < 2; s++) {
        const h = writeHandle(row.add(s * size + field("HeroCombatSkill.icon")), path);
        if (l === 0) h.add(8).writePointer(behind(h.readS32()));
        iconHandles.push(h);
      }
    }
    list.writePointer(levels);
    list.add(8).writePointer(levels.add(0x30));
  },
  drawSkillIcons() {
    return iconHandles.map((h) => {
      if (h.add(8).readPointer().isNull()) h.add(8).writePointer(behind(h.readS32()));
      return pathOf(h.add(8).readPointer());
    });
  },

  // ---- props and pictures
  removeFiles(paths) { for (const p of paths) delete files[p]; },
  // Enters an area that has these props: [skeleton, texture folder or null] for each.
  enterArea(name, propFiles) {
    const area = actors["area " + name] = actors["area " + name] || zero(0x40);
    call(F.AreaEnter, "void", ["pointer", "pointer", "uint"], area, ptr(0), 0);
    return propFiles.map((path) => {
      const prop = zero(0x200), type = zero(0x500);
      type.add(field("PropType.graphics")).writeUtf8String(path);
      call(F.PropSetType, "void", ["pointer", "pointer"], prop, type);
      const sprite = prop.add(field("Prop.sprite")).readPointer();
      return [look(sprite)[0], overrides[sprite] || null];
    });
  },
  loadItemIcons(paths) {
    call(F.LoadItemIcons, "void", ["pointer", "int"], ptr(0), 0);
    return paths.map((p) => this.loadPicture(p));
  },

  // ---- items
  loadItems(icon) {
    call(F.LoadItemIcons, "void", ["pointer", "int"], ptr(0), 0);
    itemIcon = zero(16);
    call(F.TexLoad, "pointer", ["pointer", "pointer", "int"], itemIcon, lastString(icon), 0);
  },
  makeItem(name, amount, type) { items[name] = newItem(amount, type); },
  // The game's own functions for moving items: copy constructor, assignment, and the
  // constructor for picking up and dropping, which builds a new item from the fields.
  copyItem(from, to) { call(ITEM.copy, "pointer", ["pointer", "pointer"], items[to] = zero(ITEM.size), items[from]); },
  assignItem(from, to) { call(ITEM.assign, "pointer", ["pointer", "pointer"], items[to], items[from]); },
  cloneItem(from, to) { call(ITEM.clone, "pointer", ["pointer", "pointer"], items[to] = zero(ITEM.size), items[from]); },
  sellBack(name) { call(F.SellBackProvision, "void", ["pointer", "int"], items[name], 1); },
  // Loot or a purchase: the same function, without a sale.
  addNewItem() { call(F.InventoryAddItem, "void", ["pointer", "pointer", "int"], ptr(0), newItem(1), 1); },
  setAmount(name, amount) { items[name].writeS32(amount); },
  drawItem(name) {
    const out = zero(16);
    call(F.ItemGetIcon, "pointer", ["pointer", "pointer"], items[name], out);
    const res = out.add(8).readPointer();
    return [pathOf(res.isNull() ? behind(out.readS32()) : res), out.readS32() === itemIcon.readS32()];
  },
  // The same while the stack is dragged with the mouse. Here the handle comes first.
  dragItem(name) {
    // It looks up the item's class: one that matches, as the hashes of both are 0.
    const out = zero(16), list = zero(16), one = zero(8), before = at(ITEM.classes).readPointer();
    list.writePointer(one.writePointer(zero(0x200)));
    list.add(8).writePointer(one.add(8));
    at(ITEM.classes).writePointer(list);
    call(F.ItemGetIconTexture, "pointer", ["pointer", "pointer"], out, items[name]);
    at(ITEM.classes).writePointer(before);
    const res = out.add(8).readPointer();
    return [pathOf(res.isNull() ? behind(out.readS32()) : res), out.readS32() === itemIcon.readS32()];
  },
  // What the game reads and saves of the field the tag hides in, and everything that changed.
  itemType(name) { return items[name].add(field("Item.type")).readUtf8String(); },
  changedBytes(name, other) {
    const a = new Uint8Array(items[name].readByteArray(ITEM.size)), b = new Uint8Array(items[other].readByteArray(ITEM.size));
    return [...a.keys()].filter((i) => a[i] !== b[i]);
  },

  // ---- camping skill icons, looked up anew on every draw
  showCamp(hero, icons) {
    call(F.BannerSetCurrentHero, "void", ["pointer", "pointer", "uint"], ptr(1), hero === null ? ptr(0) : actors[hero], 4);
    return icons.map((p) => pathOf(behind(resource(p).index)));
  },
  showPanel(hero, icons) {
    const cls = actors[hero].add(field("Actor.class")).readPointer();
    call(F.ShowCampingSkillGrid, "void", ["pointer", "pointer", "pointer", "pointer"], ptr(1), ptr(0x1234), actors[hero], cls);
    return icons.map((p) => pathOf(behind(resource(p).index)));
  },
  // Loading a save can build a file's entry anew, and the old picture is gone.
  rebuildResource(path) { delete resources[path]; this.loadResource(path); },
  handleOf(path) { return [resources[path].index, GENERATION].map((n) => n.toString(16).padStart(8, "0").match(/../g).reverse().join("")).join(""); },
  textureLoads() { return textureLoads; },
  // The picture's file is still being read: its entry has no resource yet.
  setLoading(path, loading) {
    const entry = table.add(resource(path).index * ENTRY + 8);
    entry.writePointer(loading ? ptr(0) : resource(path).ptr);
  },

  // ---- town
  visitBuilding(name) { call(F.NoveltyVisitBuilding, "void", ["pointer", "pointer"], ptr(1), string(name)); },
  // A building with two people; comesFirst says who is shown first.
  openTwoPeople(comesFirst) {
    const display = zero(0x400), list = zero(16);
    ["usual", "second"].forEach((who) => {
      const person = zero(16), vtable = zero(0x200);
      vtable.add(field("Person.vtable.character")).writePointer(at(who === "usual" ? F.PersonDefaultCharacter : F.SwitchPerson));
      person.writePointer(vtable);
      list.add(who === comesFirst ? 0 : 8).writePointer(person);
    });
    display.add(field("PeopleDisplay.people")).writePointer(list);
    this.button = zero(16);
    this.button.add(8).writePointer(display);
  },
  switchPerson() { call(F.SwitchPerson, "void", ["pointer"], this.button); },
  // The page the log draws: its handle looks the picture up once and remembers it.
  openActivityLog(page) {
    call(F.ActivityLogOnEnterStart, "void", ["pointer"], ptr(1));
    const cache = at(G.ActivityLogPage).add(8);
    if (cache.readPointer().isNull()) cache.writePointer(table.add(resource(page).index * ENTRY + 8).readPointer());
    return pathOf(cache.readPointer());
  },
  visitProvision() { call(F.ProvisionOnEnterStart, "void", ["pointer"], ptr(1)); },

  // ---- monsters and skills
  spawnMonster(name, cls) {
    const actor = actors[name] = zero(0x2000);
    actor.add(field("Monster.class")).writePointer(classes[cls]);
    actor.add(field("Actor.sprite")).writePointer(fillSprite(zero(0xd8), skeletonSlots(getPaths(cls, "ActorClass.skeletons"))));
    actor.add(field("Actor.spriteFx")).writePointer(fillSprite(zero(0xd8), fxSlots(cls)));
    call(F.MonsterSetMonsterClass, "void", ["pointer", "pointer"], actor, ptr(0));
    const v = classes[cls].add(field("ActorClass.skins")), first = v.readPointer(), end = v.add(8).readPointer();
    return {
      root: getPaths(cls, "ActorClass.skins")[actor.add(COLOUR).readS32()],
      // The game frees this list, so it must look like one of its own vectors.
      listOk: v.add(16).readPointer().equals(end) &&
        (end.sub(first).toInt32() < 0x1000 || first.and(31).toInt32() === 0),
    };
  },
  makeSkills(list) {
    skills = list.map(() => zero(SKILL.size));
    list.forEach((s, i) => { this.writeSkill(i, s); skills[i].add(SKILL.after).writeFloat(7.5); });
  },
  makeRiposte(cls, s) {
    const v = VTABLES[kindOf(baseLists[cls].skeletons)], list = classes[cls].add(v.ripostes);
    const skill = zero(v.size);
    skills.push(skill);
    this.writeSkill(skills.length - 1, s);
    list.writePointer(skill);
    list.add(8).writePointer(skill.add(v.size));
  },
  // The animation of the riposting stance.
  riposteStance(actor, cls) {
    call(kindOf(baseLists[cls].skeletons) === "heroes" ? F.HeroUpdateStance : F.MonsterUpdateStance,
         "void", ["pointer"], actors[actor]);
    return stance;
  },
  // The names used when the riposte lands.
  riposteHit(actor, cls) {
    const v = VTABLES[kindOf(baseLists[cls].skeletons)], attack = zero(0x58);
    attack.add(field("Attack.actor")).writePointer(actors[actor]);
    attack.add(field("Attack.skill")).writePointer(classes[cls].add(v.ripostes).readPointer());
    call(F.BattleApplyResult, "void", ["pointer", "pointer"], ptr(0), attack);
    return lastAttack;
  },
  writeSkill(i, s) {
    skills[i].add(SKILL.id).writeUtf8String(s.id);
    s.names.forEach((n, k) => {
      skills[i].add(SKILL.names + k * 0x40).writeByteArray(new Uint8Array(0x40));
      skills[i].add(SKILL.names + k * 0x40).writeUtf8String(n);
    });
    s.offsets.forEach((v, k) => skills[i].add(SKILL.offsets + 4 * k).writeFloat(v));
  },
  // actor null: someone the hooks have never seen
  useSkill(actor, i, targets) {
    const v = zero(24), list = zero(8 * targets.length);
    targets.forEach((t, k) => list.add(k * 8).writePointer(actors[t]));
    v.writePointer(list);
    v.add(8).writePointer(list.add(8 * targets.length));
    call(F.BattleDoSkill, "void", ["pointer", "pointer", "pointer", "pointer", "int"],
         ptr(0), actor === null ? zero(0x2000) : actors[actor], skills[i], v, 0);
    return lastSkill;
  },

  // ---- reading the result
  look(name, which) { return look(spriteOf(name, which)); },
  targetFx(cls) { return look(fillSprite(zero(0xd8), fxSlots(cls))); }, // built anew on every hit
  current(path) { return pathOf(behind(resource(path).index)); },
  paths(cls, name) { return getPaths(cls, name); },
  commonFx() { return commonFx; },
  texturesFlag() { return loadedWithTextures; },
};
