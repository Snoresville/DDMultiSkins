// Random looks for props (curios, obstacles, traps), the campfire and item icons.
//
// The launcher sends the folders it found, {props, images}:
//   props:  "props/.../chest/chest.skel" -> [folder, ...], each holding a chest.png,
//           with or without its own chest.skel and chest.atlas
//   images: "panels/icons_equip/trinket/inv_trinket+x.png" -> [picture, ...]
// When the game asks for one of these files it is given a variant instead.
const spine = makeSpine();
const Override = new NativeFunction(T.fn("SpineOverrideAtlasTextures"), "void", ["pointer", "pointer"], T.abi);
let variants = { props: {}, images: {} };
recv("variants", function (m) {
  variants = m.payload;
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
  onEnter() { icons = {}; }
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
    } catch (e) { dbg({ m: "imageErr", err: String(e) }); }
  }
});
send({ status: "random_variants armed", target: T.target });
