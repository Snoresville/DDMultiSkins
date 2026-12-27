// Random looks for props (curios, obstacles, traps), the campfire and item icons.
//
// The launcher sends the folders it found, {props, images}:
//   props:  "props/.../chest/chest.skel" -> [folder, ...], each holding a chest.png,
//           with or without its own chest.skel and chest.atlas
//   images: "panels/icons_equip/trinket/inv_trinket+x.png" -> [picture, ...]
//   icons:  "same_for_all" or "per_stack"
// When the game asks for one of these files it is given a variant instead.
const spine = makeSpine();
const Override = new NativeFunction(T.fn("SpineOverrideAtlasTextures"), "void", ["pointer", "pointer"], T.abi);
let variants = { props: {}, images: {} };
recv("variants", function (m) {
  variants = m.payload;
  if (variants.icons === "per_stack") lookPerStack();
  send({ m: "variants", props: Object.keys(variants.props).length, images: Object.keys(variants.images).length });
});
let dbgCount = 0;
function dbg(o) { if (dbgCount < 400 || /Err$/.test(o.m)) { dbgCount++; try { send(o); } catch (e) {} } }
const exists = (path) => { try { return spine.fileExists(path); } catch (e) { return false; } };
const pick = (list) => list[Math.floor(Math.random() * list.length)];
const base = (path) => path.substring(path.lastIndexOf("/") + 1);

// ---- props
// The game builds an area's props anew each time the party enters it. A prop keeps its
// look for the raid: it is remembered per area, by its place among those of its kind.
let area = "", seen = {}, looks = {};
Interceptor.attach(T.fn("AreaEnter"), { // Area::Enter(char const*, unsigned int)
  onEnter(args) { area = T.arg(this, args, 0).toString(); seen = {}; }
});
function lookOf(key) {
  const nth = seen[key] = (seen[key] || 0) + 1, id = area + " " + nth + " " + key;
  // Checked every time: the mod may be disabled in another save.
  const file = base(key), usable = (d) => exists(d + "/" + file.replace(/skel$/, "png")) || exists(d + "/" + file);
  if (looks[id] && usable(looks[id])) return looks[id];
  const found = variants.props[key].filter(usable);
  return found.length ? (looks[id] = pick(found)) : null;
}
const logged = {};
let redirect = null; // { from, to } while a prop with its own skeleton is being set up
Interceptor.attach(T.fn("PropSetType"), { // Prop::SetPropTypeData(PropType const*)
  onEnter(args) {
    try {
      const file = T.arg(this, args, 1).add(T.off("PropType.graphics")), path = file.readUtf8String();
      const key = path.substring(Math.max(0, path.search(/(^|\/)props\//))).replace(/^\//, "");
      // The file is not always named after the prop: say once which ones the game asks for.
      if (!logged[key]) { logged[key] = true; dbg({ m: "propFile", file: key, variants: (variants.props[key] || []).length }); }
      if (!variants.props[key]) return;
      const folder = lookOf(key);
      if (!folder) return;
      const skel = folder + "/" + base(key), own = exists(skel) && exists(skel.replace(/skel$/, "atlas"));
      if (own) redirect = { from: file, to: Memory.allocUtf8String(skel) };
      else { this.prop = T.arg(this, args, 0); this.folder = folder; }
      dbg({ m: "propVariant", prop: key, folder: base(folder), own });
    } catch (e) { dbg({ m: "propErr", err: String(e) }); }
  },
  onLeave() {
    redirect = null;
    if (!this.folder) return;
    try { // only a picture: the game's skeleton with this folder's texture, like a skin
      const sprite = this.prop.add(T.off("Prop.sprite")).readPointer();
      const slot = sprite.isNull() ? ptr(0) : sprite.add(0x20).readPointer();
      if (slot.isNull() || slot.add(0x10).readPointer().isNull()) throw new Error("prop has no skeleton");
      Override(sprite, Memory.allocUtf8String(this.folder + "/"));
    } catch (e) { dbg({ m: "propErr", err: String(e) }); }
  }
});
Interceptor.attach(T.fn("LoadSpineData"), { // new_SpineData_FromFile(outHandle, path, textures, callback)
  onEnter(args) {
    if (!redirect || !T.arg(this, args, 1).equals(redirect.from)) return;
    this.path = redirect.to; // keeps the string alive during the call
    T.setArg(this, args, 1, this.path);
  }
});

// ---- campfire and item icons
let icons = {}; // the picture used for each icon, the same everywhere until they are loaded again
Interceptor.attach(T.fn("LoadItemIcons"), { // UI::CampaignAssets::Instance::LoadItems(bool)
  onEnter() { icons = {}; stackLooks = {}; },
  onLeave() { // load all looks now, so that a stack does not show another one first
    if (variants.icons === "per_stack") for (const key in variants.images) if (key.startsWith("panels/")) looksOf(key);
  }
});
Interceptor.attach(T.fn("TexLoad"), { // TextureFactory::CreateTexture(outHandle, path, flags)
  onEnter(args) {
    try {
      const at = T.arg(this, args, 1);
      if (at.isNull()) return;
      const path = at.readUtf8String();
      // The dungeon view loads the campfire when a raid starts: forget the last raid's looks.
      if (path === "props/shared/campfire.png")
        for (const id in looks) if (!id.startsWith(area + " ")) delete looks[id];
      if (!Object.prototype.hasOwnProperty.call(variants.images, path)) return;
      let chosen = icons[path];
      if (!chosen || !exists(chosen)) {
        const found = variants.images[path].filter(exists);
        if (!found.length) return;
        chosen = pick(found);
        if (path.startsWith("panels/")) icons[path] = chosen;
        dbg({ m: "imageVariant", path, file: base(chosen) });
      }
      this.path = Memory.allocUtf8String(chosen);
      T.setArg(this, args, 1, this.path);
      if (path.startsWith("panels/")) { this.out = T.arg(this, args, 0); this.key = path; }
    } catch (e) { dbg({ m: "imageErr", err: String(e) }); }
  },
  onLeave() { if (this.out) iconOf[handleId(this.out)] = this.key; }
});

// ---- a look for every stack of an item
// The game has no id for a stack: it copies the fields of an Inventory::Item when one is
// moved. The type, a word like "supply", has room for 64 characters, and every copy takes
// all of them. A tag in the unused end follows the stack around. Comparing and saving a
// type stop at the end of the word, so the game never sees the tag and it is not saved.
// When stacks are merged, the game adds to the one that is already there.
const MAGIC = 0x534d4444; // "DDMS", followed by a random number
const iconOf = {};        // handle -> icon it was loaded for
let stackLooks = {};      // icon -> handles of its looks
const TexLoad = new NativeFunction(T.fn("TexLoad"), "pointer", ["pointer", "pointer", "int"], T.abi);
const GetRes = new NativeFunction(T.fn("GetRes"), "pointer", ["pointer", "pointer"], T.abi);
function handleId(h) { return h.readU32() + ":" + h.add(4).readU32(); }
function looksOf(key) {
  if (stackLooks[key]) return stackLooks[key];
  return stackLooks[key] = variants.images[key].filter(exists).map((path) => {
    const h = Memory.alloc(16); h.writeByteArray(new Uint8Array(16));
    TexLoad(h, Memory.allocUtf8String(path), 0);
    return h;
  });
}
// Where an item keeps its tag, or null when its type is too long to have room.
function tagOf(item) {
  const type = item.add(T.off("Item.type"));
  return type.readUtf8String().length < 0x30 ? type.add(0x30) : null;
}
function dressIcon(item, out) {
  if (item.isNull() || item.readS32() <= 0) return;
  const key = iconOf[handleId(out)];
  if (!key) return;
  const looks = looksOf(key);
  if (!looks.length) return;
  const tag = tagOf(item);
  if (!tag) return;
  if (tag.readU32() !== MAGIC) {
    tag.writeU32(MAGIC);
    tag.add(4).writeU32(Math.floor(Math.random() * 0x100000000));
    dbg({ m: "stackLook", icon: base(key), look: tag.add(4).readU32() % looks.length });
  }
  const res = GetRes(T.g("ResourceManager").readPointer(), looks[tag.add(4).readU32() % looks.length]);
  // A handle draws the Resource* it remembers at +0x8. The rest stays, so that the game
  // releases the picture it asked for.
  if (!res.isNull()) out.add(8).writePointer(res);
}
let perStack = false;
function lookPerStack() {
  if (perStack) return;
  perStack = true;
  const attach = (name, itemArg, outArg) => Interceptor.attach(T.fn(name), {
    onEnter(args) { this.item = T.arg(this, args, itemArg); this.out = T.arg(this, args, outArg); },
    onLeave() {
      try { dressIcon(this.item, this.out); } catch (e) { dbg({ m: "stackErr", err: String(e) }); }
    }
  });
  // The shop makes a new item out of a stack that is sold back: give it the same look.
  // If the shop still has some, it adds to those.
  let sold = null;
  Interceptor.attach(T.fn("SellBackProvision"), { // Inventory::Display::AttemptItemSellBackProvision(Item&, unsigned int)
    onEnter(args) {
      try {
        const tag = tagOf(T.arg(this, args, 0));
        sold = tag && tag.readU32() === MAGIC ? tag.readByteArray(8) : null;
      } catch (e) { dbg({ m: "stackErr", err: String(e) }); }
    },
    onLeave() { sold = null; }
  });
  Interceptor.attach(T.fn("InventoryAddItem"), { // Inventory::System::AddItem(Item&, bool)
    onEnter(args) {
      if (!sold) return;
      try { tagOf(T.arg(this, args, 1)).writeByteArray(sold); } catch (e) { dbg({ m: "stackErr", err: String(e) }); }
    }
  });
  // Inventory::Item::GetIcon() const. MSVC passes `this` before the returned handle.
  if (T.target === "windows") attach("ItemGetIcon", 0, 1);
  else attach("ItemGetIcon", 1, 0);
  // Inventory::Display::GetIconTexture(Item const*): while dragging. It has no `this`, so
  // the returned handle comes first on both builds.
  attach("ItemGetIconTexture", 1, 0);
}
send({ status: "random_variants armed", target: T.target });
