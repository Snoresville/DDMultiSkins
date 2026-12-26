// Shared target profile resolution for DDMultiSkins hooks.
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
  // On the unstripped Linux ELF, symbols can resolve functions even after a game update.
  const linuxSyms = {};
  if (target === "linux") {
    try {
      const m = Process.getModuleByName(Process.enumerateModules()[0].name);
      for (const s of m.enumerateSymbols()) {
        if (s.address && s.name) linuxSyms[s.name] = s.address;
      }
    } catch (e) {}
  }
  function fnBySymbol(substr) {
    for (const k in linuxSyms) if (k.indexOf(substr) >= 0) return linuxSyms[k];
    return null;
  }
  return { target, base, va, fn, g, off, abi, arg, fnBySymbol, profile };
})();
