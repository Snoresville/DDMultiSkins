// Shared target profile resolution for DDMultiSkins hooks.
// Injected by launch_dd.py before each hook script as:
//   var DD_TARGET = "linux" | "windows";
//   var DD_PROFILE = { image_base: "...", functions: {...}, globals: {...} };
const T = (function () {
  const target = (typeof DD_TARGET !== "undefined") ? DD_TARGET : "linux";
  const profile = (typeof DD_PROFILE !== "undefined") ? DD_PROFILE : { functions: {}, globals: {} };
  const base = ptr(profile.image_base || (target === "windows" ? "0x140000000" : "0x400000"));

  // Linux ELF VAs are relative to the ELF image base (0x400000 in file offsets).
  const elfBase = (target === "linux") ? Process.enumerateModules()[0].base : base;
  function va(a) { return target === "linux" ? elfBase.add(a - 0x400000) : base.add(a - 0x140000000); }
  function fn(name) {
    const addr = profile.functions[name];
    return addr ? ptr(addr) : null;
  }
  function g(name) {
    const addr = profile.globals[name];
    return addr ? ptr(addr) : null;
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
  return { target, base, va, fn, g, fnBySymbol, profile };
})();
