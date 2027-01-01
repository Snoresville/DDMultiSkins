// Shared target profile resolution for Animations Unbound hooks.
// Injected by launch_dd.py before each hook script as:
//   var DD_TARGET = "linux" | "windows";
//   var DD_PROFILE = { image_base: "...", functions: {...}, globals: {...} };
const T = (function () {
  const target = (typeof DD_TARGET !== "undefined") ? DD_TARGET : "linux";
  const profile = (typeof DD_PROFILE !== "undefined") ? DD_PROFILE : { functions: {}, globals: {} };
  const preferred = ptr(profile.image_base || (target === "windows" ? "0x140000000" : "0x400000"));

  // Darkest.exe has ASLR enabled and Wine maps it outside the ELF module list,
  // so find it by its PE header rather than by name or preferred address.
  function findPe() {
    for (const r of Process.enumerateRanges("r--")) {
      try {
        if (r.size < 0x400 || r.base.readU16() !== 0x5a4d) continue;
        const e = r.base.add(0x3c).readU32();
        if (e + 0x60 > r.size) continue;
        const pe = r.base.add(e);
        if (pe.readU32() === 0x4550 && pe.add(8).readU32() === profile.pe_timestamp &&
            pe.add(0x50).readU32() === profile.pe_size_of_image) return r.base;
      } catch (e) {}
    }
    return null;
  }
  // The Linux ELF is non-PIE, so its module base is already the preferred base.
  const base = (target === "linux") ? Process.enumerateModules()[0].base : findPe();
  if (base === null) throw new Error("Darkest.exe image not found in this process");
  function va(a) { return base.add(ptr(a).sub(preferred)); }
  function fn(name) {
    const addr = profile.functions[name];
    return addr ? va(addr) : null;
  }
  function g(name) {
    const addr = profile.globals[name];
    return addr ? va(addr) : null;
  }
  // Struct field offsets differ between the two builds; never guess one.
  function off(name) {
    const o = (profile.offsets || {})[name];
    if (o === undefined) throw new Error("no " + target + " offset for " + name);
    return parseInt(o, 16);
  }
  // Frida runs as a Linux process even under Proton, so its default ABI (and
  // Interceptor's args[]) is System V. PE code needs win64 for both.
  const abi = (target === "windows") ? "win64" : "default";
  const WIN_REGS = ["rcx", "rdx", "r8", "r9"];
  function arg(inv, args, i) {
    if (target !== "windows") return args[i];
    if (i >= WIN_REGS.length) throw new Error("win64 stack arguments are not supported");
    return inv.context[WIN_REGS[i]];
  }
  function setArg(inv, args, i, value) {
    if (target !== "windows") args[i] = value;
    else inv.context[WIN_REGS[i]] = value;
  }
  // A ResourceEntryHandle as text, and the entry it stands for: null when it was rebuilt since.
  function hexBytes(p, n) {
    try {
      return Array.from(new Uint8Array(p.readByteArray(n)), (b) => ("0" + b.toString(16)).slice(-2)).join("");
    } catch (e) { return null; }
  }
  function resourceEntry(handleHex) {
    if (!handleHex || handleHex.length < 16) return null;
    const idx = parseInt(handleHex.substring(6, 8) + handleHex.substring(4, 6) +
                         handleHex.substring(2, 4) + handleHex.substring(0, 2), 16) | 0;
    const gen = parseInt(handleHex.substring(14, 16) + handleHex.substring(12, 14) +
                         handleHex.substring(10, 12) + handleHex.substring(8, 10), 16) | 0;
    const entries = g("ResourceManager").readPointer().add(T.off("ResourceManager.entries")).readPointer();
    if (entries.isNull() || idx < 0) return null;
    const entry = entries.add(idx * 0x120);
    if (entry.add(0x114).readS32() !== gen) return null;
    return entry;
  }
  return { target, base, va, fn, g, off, abi, arg, setArg, hexBytes, resourceEntry, profile };
})();

// A C string, or null when there is none. Never reads past its end: a short one can sit
// right in front of memory that cannot be read, and would look like a missing file name.
function text(p, max) {
  try { return !p || p.isNull() ? null : p.readUtf8String().slice(0, max); } catch (e) { return null; }
}

// Split a resource path into its class and the part below the class folder. Files
// that come from a mod can carry its root in front, such as mods/<name>/heroes/...
function splitClassPath(kind, path) {
  const m = /^(?:.*\/)?(heroes|monsters)\/([^\/]+)\/(.+)$/.exec(path);
  return m && m[1] === kind ? { cls: m[2], rel: m[3] } : null;
}

// Shared SpineSprite helpers for the hero and monster hooks.
function makeSpine() {
  const native = (name, ret, args) => new NativeFunction(T.fn(name), ret, args, T.abi);
  const SkeletonCreate = native("SkeletonCreate", "pointer", ["pointer"]);
  const AnimStateCreate = native("AnimStateCreate", "pointer", ["pointer"]);
  const SetToSetupPose = native("SetToSetupPose", "void", ["pointer"]);
  const UpdateWorld = native("UpdateWorld", "void", ["pointer"]);
  const SetAnim = native("SpineSetAnimation", "uint8", ["pointer", "pointer", "int", "int"]);
  // Windows inlined FileExists(mount, path); its helper takes the device instead.
  const byDevice = T.fn("FileExistsOnDevice") !== null;
  const FileExists = byDevice
    ? native("FileExistsOnDevice", "uint8", ["pointer", "pointer", "pointer"])
    : native("FileExists", "uint8", ["pointer", "int", "pointer"]);
  return {
    fileExists(path) {
      const sm = T.g("StorageManager").readPointer();
      const mount = byDevice ? sm.add(T.off("StorageManager.dataDevice")).readPointer() : 1;
      return FileExists(sm, mount, Memory.allocUtf8String(path)) !== 0;
    },
    // Point one state element at another SpineData, building the slot the way
    // SpineSprite::AddSpineData does: shared mix data, the sprite's event
    // listener, and the flip flags of the slot it replaces. The live slot is only
    // touched once everything is built. Returns the new skeleton, or null when
    // the resource holds no usable skeleton.
    replaceSlot(sprite, el, res, handleBytes) {
      const data = res.add(0x10).readPointer(), mix = res.add(0x18).readPointer();
      if (data.isNull() || mix.isNull()) return null;
      const oldSkel = el.add(0x10).readPointer();
      const skel = SkeletonCreate(data);
      const state = AnimStateCreate(mix);
      state.add(0x10).writePointer(T.fn("SpineListener"));
      state.add(0x28).writePointer(sprite);
      if (!oldSkel.isNull()) skel.add(0x64).writeByteArray(oldSkel.add(0x64).readByteArray(8));
      SetToSetupPose(skel);
      UpdateWorld(skel);
      el.writeByteArray(handleBytes);
      el.add(8).writePointer(res);
      el.add(0x10).writePointer(skel);
      el.add(0x18).writePointer(state);
      return skel;
    },
    // An actor's fx sprite is built once from its class's fx, one slot per path in
    // ActorClass.fx, and reused for every skill. Give each slot the data pick(path)
    // chooses, as { handle, res }. Returns how many slots changed.
    dressFx(sprite, cls, pick) {
      const list = cls.add(T.off("ActorClass.fx")), paths = list.readPointer();
      const count = list.add(8).readPointer().sub(paths).toInt32() / 512;
      const slots = sprite.add(0x20).readPointer();
      if (sprite.add(0x28).readPointer().sub(slots).toInt32() / 0x30 !== count)
        throw new Error("fx sprite does not match its class");
      let changed = 0;
      for (let i = 0; i < count; i++) {
        const el = slots.add(i * 0x30), want = pick(paths.add(i * 512).readUtf8String());
        if (!want || want.res.isNull() || el.add(8).readPointer().equals(want.res)) continue;
        if (this.replaceSlot(sprite, el, want.res, want.handle.readByteArray(8)) !== null) changed++;
      }
      // The current animation belonged to a replaced skeleton: look it up afresh.
      if (changed) sprite.writePointer(ptr(0));
      return changed;
    },
    // Fx shown on the target are built from the class's own handles. Those cache
    // their Resource* at +0x8, so clear it after a swap to make them resolve anew.
    forgetFx(cls) {
      const list = cls.add(T.off("ActorClass.fxData")), end = list.add(8).readPointer();
      for (let h = list.readPointer(); h.compare(end) < 0; h = h.add(16)) h.add(8).writePointer(ptr(0));
    },
    // Re-pose the sprite through the game's own binding after a rebuild.
    rebind(sprite) {
      const anim = sprite.readPointer();
      if (anim.isNull()) return;
      const name = anim.readPointer();
      sprite.writePointer(ptr(0));
      SetAnim(sprite, name, 1, 0); // ends with SpineSprite::Update(0)
    },
  };
}
