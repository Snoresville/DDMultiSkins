// A skin's own <class>.art.darkest: animations, effects and offsets per skill.
// Shared by the hero and monster hooks; injected by launch_dd.py after targets.js.
//
// The game keeps these values once per class, so they are written into the skill just
// before the game reads them for an actor, and put back for one whose skin has none.
//
// kind:  "heroes" or "monsters"
// skins: class name -> [[root, sample file, art or null], ...], as sent by the launcher
// classArt(name, root): skills and ripostes of the art file this skin was made for, or null when
// that is the one the game uses (class_files.js)
function makeSkinArt(kind, spine, skins, dbg, classArt = () => null) {
  const CLASS = kind === "heroes" ? "Actor.class" : "Monster.class";
  const NAMES = 8, NAME_SIZE = 0x40; // .anim, .fx, .targfx ... .misstargchestfx
  const PATH = 512;
  const native = (name, ret, args) => new NativeFunction(T.fn(name), ret, args, T.abi);
  const GetRes = native("GetRes", "pointer", ["pointer", "pointer"]);
  const Load = native("LoadSpineData", "pointer", ["pointer", "pointer", "int", "pointer"]);
  // Shared effects (blood_splatter ...) are loaded per class from its own skills only.
  // AddCommonFx itself skips names the class has in its fx/ folder.
  const AddCommonFx = native("AddCommonFx", "void", ["pointer", "pointer"]);
  // The game frees the vectors we install, so they must come from its allocator.
  // libstdc++ uses plain malloc; MSVC's std::allocator adds a header to big blocks.
  const allocate = T.fn("VectorAllocate")
    ? native("VectorAllocate", "pointer", ["size_t"])
    : new NativeFunction(Module.getGlobalExportByName("malloc"), "pointer", ["size_t"]);
  const noCallback = Memory.alloc(64); noCallback.writeByteArray(new Uint8Array(64)); // empty std::function

  const wearers = {};    // Actor ptr -> { cls, name, art }
  const written = {};    // skill ptr -> { cls, orig, now } of the bytes below
  const commonFx = {};   // ActorClass ptr -> { size, names } of its shared effect list with ours in it
  const pictures = {};   // <class>.sprite.<anim>.png only some skins have -> one that exists

  const exists = (path) => { try { return spine.fileExists(path); } catch (e) { return false; } };
  const trim = (path) => path.replace(/\/+/g, "/").replace(/\/$/, "");
  const base = (path) => path.substring(path.lastIndexOf("/") + 1);
  // Only skins whose mod is enabled in this save: the sample file must resolve.
  const withArt = (name) => (skins()[name] || []).filter((s) => s[2] && exists(s[1]));

  // ---- values per skill
  const hexOf = (bytes) => Array.from(bytes, (b) => ("0" + b.toString(16)).slice(-2)).join("");
  function read(skill) {
    const out = new Uint8Array(NAMES * NAME_SIZE + 16);
    out.set(new Uint8Array(skill.add(T.off("CombatSkill.anim")).readByteArray(NAMES * NAME_SIZE)));
    out.set(new Uint8Array(skill.add(T.off("CombatSkill.areaOffsets")).readByteArray(16)), NAMES * NAME_SIZE);
    return out;
  }
  function write(skill, bytes) {
    skill.add(T.off("CombatSkill.anim")).writeByteArray(bytes.slice(0, NAMES * NAME_SIZE));
    skill.add(T.off("CombatSkill.areaOffsets")).writeByteArray(bytes.slice(NAMES * NAME_SIZE));
  }
  function bytesOf(a) {
    const out = new Uint8Array(NAMES * NAME_SIZE + 16);
    a.names.forEach((s, i) => { for (let k = 0; k < s.length; k++) out[i * NAME_SIZE + k] = s.charCodeAt(k) & 0xff; });
    out.set(new Uint8Array(new Float32Array(a.offsets).buffer), NAMES * NAME_SIZE);
    return out;
  }
  function wearer(actor) {
    const d = wearers[actor.toString()];
    // Actor addresses are reused, by heroes and monsters alike.
    return d && actor.add(T.off(CLASS)).readPointer().equals(d.cls) ? d : null;
  }
  // The class's riposte skill, or null. It can have the id of a normal skill.
  function riposteOf(cls) {
    const vtable = cls.readPointer();
    const method = (name, ret, types) => new NativeFunction(vtable.add(T.off(name)).readPointer(), ret, types, T.abi);
    if (method("ActorClass.vtable.riposteCount", "uint", ["pointer"])(cls) === 0) return null;
    return method("ActorClass.vtable.riposteAt", "pointer", ["pointer", "uint"])(cls, 0);
  }
  function dress(actor, skill) {
    const d = wearer(actor);
    if (!d || skill.isNull()) return;
    const key = skill.toString(), id = skill.add(T.off("CombatSkill.id")).readUtf8String();
    const riposte = d.art && riposteOf(d.cls);
    const own = d.art && d.art[riposte && riposte.equals(skill) ? "ripostes" : "skills"][id];
    let s = written[key];
    if (!own && !s) return; // never touched
    const cur = read(skill);
    if (!s || s.now !== hexOf(cur)) s = written[key] = { cls: d.cls, orig: cur, now: hexOf(cur) }; // new, or reloaded by the game
    const want = own ? bytesOf(own) : s.orig;
    if (hexOf(want) === s.now) return;
    write(skill, want);
    s.now = hexOf(want);
    if (own) dbg({ step: "skill-art", class: d.name, skill: id, anim: own.names[0], fx: own.names[1], offsets: own.offsets });
  }
  // The game asks each target's class for its offset, so of several targets of one
  // class only the first one's value can be used.
  function applyDefendOffsets(targets) {
    const undo = [], seen = {};
    for (let p = targets.readPointer(), end = targets.add(8).readPointer(); p.compare(end) < 0; p = p.add(8)) {
      const d = wearer(p.readPointer());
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
        dress(T.arg(this, args, 1), T.arg(this, args, 2));
        this.undo = applyDefendOffsets(T.arg(this, args, 3));
      } catch (e) { dbg({ skillArtErr: String(e) }); }
    },
    onLeave() { for (const [at, bytes] of this.undo || []) at.writeByteArray(bytes); }
  });
  // Ripostes do not go through Actor_DoSkill. The riposting stance reads the animation,
  // and applying the attack's result reads the effects.
  Interceptor.attach(T.fn(kind === "heroes" ? "HeroUpdateStance" : "MonsterUpdateStance"), { // (Hero|Monster)::UpdateStanceAnimation()
    onEnter(args) {
      try {
        const actor = T.arg(this, args, 0), d = wearer(actor);
        const riposte = d && riposteOf(d.cls);
        if (riposte) dress(actor, riposte);
      } catch (e) { dbg({ riposteArtErr: String(e) }); }
    }
  });
  Interceptor.attach(T.fn("BattleApplyResult"), { // Battle::ApplyResult(Battle::Attack*)
    onEnter(args) {
      try {
        const attack = T.arg(this, args, 1);
        const actor = attack.add(T.off("Attack.actor")).readPointer();
        if (!actor.isNull()) dress(actor, attack.add(T.off("Attack.skill")).readPointer());
      } catch (e) { dbg({ attackArtErr: String(e) }); }
    }
  });

  // ---- files only a skin has (new animation and effect names)
  // They join the class's own lists when the game builds the class, before it loads
  // them; every sprite of the class then gets a slot for them.
  function join(cls, list, paths) {
    const v = cls.add(T.off(list)), begin = v.readPointer();
    const n = v.add(8).readPointer().sub(begin).toInt32() / PATH;
    const have = {};
    for (let i = 0; i < n; i++) have[base(begin.add(i * PATH).readUtf8String())] = true;
    const add = paths.filter((p) => !have[base(p)] && (have[base(p)] = true));
    if (!add.length) return add;
    const buf = allocate((n + add.length) * PATH);
    if (n > 0) Memory.copy(buf, begin, n * PATH);
    add.forEach((p, i) => {
      const e = buf.add((n + i) * PATH);
      e.writeByteArray(new Uint8Array(PATH));
      e.writeUtf8String(p);
    });
    const end = buf.add((n + add.length) * PATH);
    v.writePointer(buf); v.add(8).writePointer(end); v.add(16).writePointer(end);
    return add;
  }
  Interceptor.attach(T.fn("CollectRaidAssets"), { // ActorClass::CollectRaidAssets(bool)
    onEnter(args) { this.cls = T.arg(this, args, 0); },
    onLeave() {
      try {
        const cls = this.cls, name = cls.add(0x48).readUtf8String();
        const list = cls.add(T.off("ActorClass.skeletons")), first = list.readPointer();
        if (first.equals(list.add(8).readPointer())) return; // a class without skeletons
        const at = splitClassPath(kind, first.readUtf8String());
        if (!at || at.cls !== name) return; // the other kind
        delete commonFx[cls];
        for (const key in written) if (written[key].cls.equals(cls)) delete written[key];
        const found = withArt(name);
        if (!found.length) return;
        const files = (sub) => [].concat(...found.map((s) => s[2][sub].map((f) => trim(s[0]) + "/" + sub + "/" + f)));
        const anim = join(cls, "ActorClass.skeletons", files("anim")), fx = join(cls, "ActorClass.fx", files("fx"));
        for (const p of anim) pictures[base(p).replace(/skel$/, "png")] = p.replace(/skel$/, "png");
        dbg({ step: "skin-art-assets", class: name, anim: anim.length, fx: fx.length });
      } catch (e) { dbg({ skinArtAssetsErr: String(e) }); }
    }
  });
  // Every slot asks for its picture in the worn skin's anim/. A skin without that
  // animation has none: load the one from the skin that added it, not a missing file.
  Interceptor.attach(T.fn("TexLoad"), { // TextureFactory::CreateTexture(outHandle, path, flags)
    onEnter(args) {
      if (!Object.keys(pictures).length) return;
      try {
        const path = T.arg(this, args, 1).readUtf8String(), other = pictures[base(path)];
        if (!other || !/\/anim\/+[^\/]+$/.test(path) || !splitClassPath(kind, path) || exists(path)) return;
        this.path = Memory.allocUtf8String(other);
        T.setArg(this, args, 1, this.path);
      } catch (e) { dbg({ pictureErr: String(e) }); }
    }
  });
  // The class's list is emptied with its other raid assets, so look at its size.
  function loadCommonFx(cls, name, art) {
    const list = cls.add(T.off("ActorClass.commonFx"));
    const size = () => list.add(8).readPointer().sub(list.readPointer()).toInt32();
    if (cls in commonFx && size() < commonFx[cls].size) delete commonFx[cls];
    const had = cls in commonFx ? commonFx[cls].names : {}, names = {};
    for (const a of withArt(name).map((s) => s[2]).concat(art || []))
      for (const list of [a.skills, a.ripostes])
        for (const id in list) list[id].names.slice(2).forEach((n) => { if (n) names[n] = true; });
    // The game reads the names from the skills, which may still hold a skin's.
    if (Object.keys(names).some((n) => !had[n]))
      for (const key in written) if (written[key].cls.equals(cls))
        for (let i = 2; i < NAMES; i++) {
          const n = String.fromCharCode(...written[key].orig.slice(i * NAME_SIZE, (i + 1) * NAME_SIZE)).split("\0")[0];
          if (n) names[n] = true;
        }
    for (const n in names)
      if (!had[n] && exists("fx/" + n + "/" + n + ".sprite.skel")) AddCommonFx(cls, Memory.allocUtf8String(n));
    commonFx[cls] = { size: size(), names: Object.assign(names, had) };
  }

  return {
    allocate,
    // An actor put on a skin. loaded: the class's raid assets are in memory.
    wear(actor, cls, name, root, loaded) {
      const s = root && (skins()[name] || []).find((s) => trim(s[0]) === trim(root));
      const own = (s && s[2]) || null, lent = root && classArt(name, root);
      // What the skin's own file does not list comes from the file it was made for.
      const art = !lent ? own : !own ? lent : Object.assign({}, own, {
        skills: Object.assign({}, lent.skills, own.skills), ripostes: Object.assign({}, lent.ripostes, own.ripostes) });
      wearers[actor.toString()] = { cls, name, art };
      if (loaded) loadCommonFx(cls, name, art);
    },
    // The skin's own version of an effect that another skin added, or null.
    ownFx(path, root) {
      const m = splitClassPath(kind, path);
      if (!root || !m || m.rel.startsWith("fx/")) return null; // the class's own effect
      const own = trim(root) + "/fx/" + base(path);
      return own !== path && exists(own) ? own : null;
    },
    // Same for effects shown on the target, which use the class's own handles. Call
    // after spine.forgetFx: a handle keeps the Resource* it finds at +0x8.
    lendFx(cls, root) {
      const paths = cls.add(T.off("ActorClass.fx")).readPointer(), handles = cls.add(T.off("ActorClass.fxData"));
      const count = handles.add(8).readPointer().sub(handles.readPointer()).toInt32() / 16;
      for (let i = 0; i < count; i++) {
        const own = this.ownFx(paths.add(i * PATH).readUtf8String(), root);
        if (own) handles.readPointer().add(i * 16 + 8).writePointer(this.load(own).res);
      }
    },
    load(path) {
      const handle = Memory.alloc(16); handle.writeByteArray(new Uint8Array(16));
      Load(handle, Memory.allocUtf8String(path), 1, noCallback); // 1: effects need their textures
      return { handle, res: GetRes(T.g("ResourceManager").readPointer(), handle) };
    },
  };
}
