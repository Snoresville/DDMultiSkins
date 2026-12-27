// Which skeleton a skin without its own was drawn for.
//
// A mod can replace a class's skeletons (heroes/vestal/anim/*.skel). The game then uses
// them for every skin of that class, also for those of other mods and its own, which look
// scrambled. This finds the right file for each skin instead:
//   1. the one from the mod the skin's picture comes from,
//   2. else what the launcher found by comparing picture sizes: the game's or another mod's.
//
// The game looks a file up in every enabled mod and DLC folder, first match wins. A path
// that starts with ">" skips them, so ">" + folder + path is the file of one mod.
// Injected by launch_dd.py before a hook that calls makeClassSkeletons.
function makeClassSkeletons(kind, fileExists, dbg) {
  let sources = {}; // class -> { "<mod folder>/<skin>": "" for the game's, or a mod folder }
  recv("skeletons", (m) => { sources = m.payload || {}; known = {}; });
  let known = {}, signature = null;

  function roots() {
    const device = T.g("StorageManager").readPointer().add(T.off("StorageManager.dataDevice")).readPointer();
    const list = device.add(T.off("StorageDevice.roots")), end = list.add(8).readPointer(), out = [];
    for (let p = list.readPointer(); p.compare(end) < 0; p = p.add(T.off("StorageRoot.size"))) {
      const path = p.readUtf8String(), parts = path.split(/[\/\\]+/).filter((s) => s);
      out.push({ path, name: parts[parts.length - 1], game: parts[0] === "dlc" || parts[0] === "." && parts[1] === "dlc" });
    }
    return out;
  }
  function find(all, cls, rel, skin) {
    const file = kind + "/" + cls + "/" + rel, inside = (root) => ">" + (root ? root.path : "") + file;
    const has = (root) => fileExists(inside(root)) && fileExists(inside(root).replace(/skel$/, "atlas"));
    const picture = kind + "/" + cls + "/" + skin + "/anim/" + rel.substring(rel.lastIndexOf("/") + 1).replace(/skel$/, "png");
    const holder = all.find((r) => fileExists(">" + r.path + picture));
    if (!holder && !fileExists(">" + picture)) return null;
    let want; // a folder, or null for the game's own
    if (!holder || holder.game) want = null;
    else if (has(holder)) want = holder;
    else {
      const source = (sources[cls] || {})[holder.name + "/" + skin];
      if (source === undefined) return null;
      want = source === "" ? null : all.find((r) => r.name === source);
      if (want === undefined) return null;
    }
    if (want === null) want = all.find((r) => r.game && fileExists(inside(r))) || null;
    if (!has(want)) return null;
    // The same file the game took by itself: nothing to change.
    const active = all.find((r) => fileExists(inside(r))) || null;
    return active === want ? null : inside(want);
  }
  // The skeleton to use instead of the class's file `base`, or null to keep that one.
  return function (base, skinRoot) {
    const file = splitClassPath(kind, base), skin = splitClassPath(kind, skinRoot);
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
        known[key] = find(all, file.cls, file.rel, skin.rel);
        if (known[key]) dbg({ m: "classSkeleton", skin: file.cls + "/" + skin.rel, use: known[key] });
      }
      return known[key];
    } catch (e) { dbg({ m: "classSkeletonErr", err: String(e) }); return null; }
  };
}
