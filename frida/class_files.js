// Which of a class's files belong to a skin that does not bring its own.
//
// A mod can replace files of a whole class, such as heroes/vestal/anim/*.skel, fx/ or
// icons_equip/. The game then uses them for every skin of the class, also those of other
// mods. This finds the file that fits each skin instead. A skin belongs to
//   1. the mod its pictures come from,
//   2. the one it was drawn for, which the launcher finds by comparing picture sizes: the
//      game's skeletons or another mod's.
// Those are asked for a file first. After them come mods without skins or skeletons for
// the class, which are meant for everyone, and last the game itself. Never a mod that has
// skins of its own: its files are for those.
//
// The game looks a file up in every enabled mod and DLC folder, first match wins. A path
// that starts with ">" skips them, so ">" + folder + path is the file of one mod. That also
// skips the mod's modfiles.txt: a file missing there does not exist for the game.
// Injected by launch_dd.py before a hook that calls makeClassFiles.
//   loadPicture(path) -> { handle, res }, res is null while it is not loaded.
function makeClassFiles(kind, fileExists, loadPicture, dbg) {
  let sources = {}; // class -> { "<mod>/<skin>": "" for the game, a mod folder, or null when nothing fits }
  let owners = {};  // class -> mod folders with skins or skeletons for it
  let arts = {};    // class, or variant of a monster -> { "" for the game, or a mod folder: its art file }
  let lone = {};    // class -> { "<mod>/<skin>": { effect: whose skeleton its picture fits, as in sources } }
  let known = {}, signature = null;
  const copies = {}; // folder of a skin's effect pictures -> its number
  const paintings = {}, keep = {}; // path of an effect's copy -> folder of its picture
  recv(kind === "heroes" ? "class_files" : "monster_class_files", (m) => { sources = m.payload.sources; owners = m.payload.owners; arts = m.payload.arts; lone = m.payload.lone || {}; known = {}; });

  // StorageDeviceArchive::DirectoryEntry::FindFileEntry(char const*): the file's size, or null
  const ModListFind = new NativeFunction(T.fn("ModListFind"), "pointer", ["pointer", "pointer"], T.abi);

  function roots() {
    const device = T.g("StorageManager").readPointer().add(T.off("StorageManager.dataDevice")).readPointer();
    const list = device.add(T.off("StorageDevice.roots")), end = list.add(8).readPointer(), out = [];
    for (let p = list.readPointer(); p.compare(end) < 0; p = p.add(T.off("StorageRoot.size"))) {
      const path = p.readUtf8String(), parts = path.split(/[\/\\]+/).filter((s) => s);
      out.push({ path, list: p.add(T.off("StorageRoot.list")).readPointer(), name: parts[parts.length - 1], game: parts[0] === "dlc" || parts[0] === "." && parts[1] === "dlc" });
    }
    return out;
  }
  const GAME = { path: "", list: ptr(0), name: "", game: true };
  const inside = (root, file) => ">" + root.path + file;
  function listed(root, file) {
    if (root.list.isNull()) return true; // a mod without modfiles.txt
    const size = ModListFind(root.list.add(T.off("ModList.files")), Memory.allocUtf8String(file));
    return !size.isNull() && size.readU32() !== 0;
  }
  const has = (root, file) => listed(root, file) && fileExists(inside(root, file));
  const hasSpine = (root, file) => has(root, file) && has(root, file.replace(/skel$/, "atlas"));
  const first = (all, file) => all.find((r) => has(r, file)) || (has(GAME, file) ? GAME : null);
  const gameFolder = (all, file) => first(all.filter((r) => r.game), file);

  // The mod or game folder a skin's picture comes from, and the one it was drawn for:
  // null for the game, undefined when that is not known.
  function home(all, cls, skin, picture) {
    const holder = first(all, kind + "/" + cls + "/" + skin + "/anim/" + picture);
    if (!holder) return null;
    const source = holder.game ? "" : (sources[cls] || {})[holder.name + "/" + skin];
    return { holder: holder.game ? null : holder,
             source: source === undefined ? undefined : source ? all.find((r) => r.name === source) : source === "" ? null : undefined,
             fitsNothing: source === null };
  }

  function findSkeleton(all, cls, rel, skin) {
    const file = kind + "/" + cls + "/" + rel;
    const at = home(all, cls, skin, rel.substring(rel.lastIndexOf("/") + 1).replace(/skel$/, "png"));
    if (!at) return null;
    let want = at.holder && hasSpine(at.holder, file) ? at.holder : at.source;
    if (want === undefined) return null;
    if (want === null) want = gameFolder(all, file);
    // The same file the game took by itself: nothing to change.
    return !want || !hasSpine(want, file) || first(all, file) === want ? null : { path: inside(want, file), from: want };
  }

  // Where a skin's files other than skeletons come from: its own mods, then those for everyone.
  function suppliers(all, cls, skin) {
    let at = null;
    for (const pose of ["idle", "combat", "walk"]) at = at || home(all, cls, skin, cls + ".sprite." + pose + ".png");
    return at && { at, own: [at.holder, at.source].filter((r) => r),
                   everyone: all.filter((r) => r.game || !(owners[cls] || []).includes(r.name)) };
  }

  // The class's art file names the animation and effects of each skill. A mod's can name
  // animations that only its own skins have pictures for; others are then drawn white.
  function findArt(all, cls, rel, skin) {
    const file = kind + "/" + cls + "/" + rel, from = suppliers(all, cls, skin);
    if (!from) return null;
    const own = from.own.find((r) => has(r, file));
    if (!own && from.at.fitsNothing) return null;
    const want = own || first(from.everyone, file);
    return !want || first(all, file) === want ? null : { path: inside(want, file), from: want };
  }

  // An effect of which the skin has only the picture: the skeleton it fits, under a name
  // of its own. The folders' order decides about "./", so these count in another place.
  function findLone(all, cls, rel, skin) {
    const file = kind + "/" + cls + "/" + rel, name = rel.replace(/^fx\//, "").replace(/\.skel$/, "");
    if (!/^fx\/[^\/]+\.skel$/.test(rel)) return null;
    const own = kind + "/" + cls + "/" + skin + "/fx/", holder = first(all, own + name + ".png");
    const source = holder && ((lone[cls] || {})[holder.name + "/" + skin] || {})[name];
    if (source === undefined || source === null) return null;
    const body = source ? all.find((r) => r.name === source) : gameFolder(all, file);
    if (!body || !hasSpine(body, file)) return null;
    const folder = inside(holder, own);
    if (!(folder in copies)) copies[folder] = Object.keys(copies).length;
    const n = copies[folder], dots = (k) => "./".repeat(k);
    const path = ">" + body.path + dots(n % 16) + kind + "/" + dots(1 + Math.floor(n / 16)) + cls + "/" + rel;
    paintings[path] = folder;
    return { path, from: holder };
  }

  function findShared(all, cls, rel, skin) {
    const mine = findLone(all, cls, rel, skin);
    if (mine) return mine;
    const file = kind + "/" + cls + "/" + rel, picture = file.replace(/skel$/, "png");
    const from = suppliers(all, cls, skin);
    if (!from) return null;
    const { at, own, everyone } = from;
    let want = own.find((r) => has(r, picture));
    if (!want && at.fitsNothing) return null;
    if (!want) want = first(everyone, picture);
    if (!want) return null;
    if (file === picture) return first(all, file) === want ? null : { path: inside(want, file), from: want };
    // An effect is a skeleton and a picture. A mod with only the picture drew it for the game's.
    const body = hasSpine(want, file) ? want : gameFolder(all, file);
    if (!body || !hasSpine(body, file)) return null;
    if (first(all, file) === body && first(all, picture) === want) return null;
    if (body === want) return { path: inside(want, file), from: want };
    // The same file under a name of its own, so that its picture can differ from other copies.
    const path = ">" + body.path + "./".repeat(1 + all.indexOf(want)) + file;
    paintings[path] = inside(want, picture).replace(/[^\/]+$/, "");
    return { path, from: want };
  }

  function ask(find, base, skinRoot) {
    const file = splitClassPath(kind, base), skin = skinRoot ? splitClassPath(kind, skinRoot) : null;
    if (!file || !skin || file.cls !== skin.cls) return null;
    try {
      const all = roots(), now = all.map((r) => r.path).join("|"); // differs between saves
      if (now !== signature) {
        signature = now;
        known = {};
        dbg({ m: "modFolders", folders: all.map((r) => r.path) });
      }
      const key = file.cls + "|" + file.rel + "|" + skin.rel;
      if (!(key in known)) {
        const found = find(all, file.cls, file.rel, skin.rel), art = file.rel.replace(/^.*\/|\.art\.darkest$/g, "");
        known[key] = !found ? null : find === findArt ? (arts[art] || {})[found.from.game ? "" : found.from.name] || null : found.path;
        const what = /^anim\//.test(file.rel) ? "anim" : /^fx\//.test(file.rel) ? "fx" : /\.darkest$/.test(file.rel) ? "art" : "icons", told = file.cls + "/" + skin.rel + "|" + what;
        if (found && !known[told]) { // once per skin and kind of file
          known[told] = true;
          dbg({ m: "classFile", skin: file.cls + "/" + skin.rel, what, from: found.from.path || "(game)", use: found.path });
        }
      }
      return known[key];
    } catch (e) { dbg({ m: "classFileErr", err: String(e) }); return null; }
  }

  return {
    // Whether the game takes this file from this mod: it is enabled, and none before it has the file.
    uses(mod, file) {
      try {
        const holder = first(roots(), file);
        return holder !== null && holder.name === mod;
      } catch (e) { dbg({ m: "classFileErr", err: String(e) }); return false; }
    },
    // The skeleton to use instead of the class's file `base`, or null to keep that one.
    skeleton: (base, skinRoot) => ask(findSkeleton, base, skinRoot),
    // The same for an effect, icon or other picture of the class.
    shared: (base, skinRoot) => ask(findShared, base, skinRoot),
    // The art file to use instead of the class's, or null. Monsters have one per variant (siren_A).
    art: (cls, skinRoot, variant) => ask(findArt, kind + "/" + cls + "/" + (variant ? variant + "/" + variant : cls) + ".art.darkest", skinRoot),
    // Give a copy of an effect the picture it needs. False while that is still loading.
    paint(path, res) {
      const folder = paintings[path];
      if (!folder) return true;
      const atlas = res.add(T.off("SpineData.atlas")).readPointer();
      if (atlas.isNull()) return false;
      for (let page = atlas.readPointer(); !page.isNull(); page = page.add(T.off("AtlasPage.next")).readPointer()) {
        const texture = page.add(T.off("AtlasPage.texture")).readPointer();
        const picture = folder + texture.readUtf8String().replace(/^.*[\/\\]/, "");
        if (!fileExists(picture)) continue;
        const loaded = loadPicture(picture);
        if (!loaded.res) return false;
        keep[picture] = loaded.handle;
        // A handle draws the Resource* it remembers. The rest stays: the game releases it.
        texture.add(T.off("PageTexture.resource")).writePointer(loaded.res);
      }
      return true;
    },
  };
}
