// Read-only check of the hero hook's functions and struct offsets (either target).
//   python3 launch_dd.py --probe frida/research/hero_layout_probe.js
// Writes nothing to game memory. Each check reports the first few results, and
// a running pass/fail tally, so a wrong offset shows up before the hook uses it.
const tally = {}, details = {};
let dirty = false;
function check(name, ok, info) {
  const t = tally[name] || (tally[name] = { pass: 0, fail: 0 });
  t[ok ? "pass" : "fail"]++;
  dirty = true;
  const k = name + ok;
  details[k] = (details[k] || 0) + 1;
  if (details[k] <= (ok ? 2 : 6)) send({ m: "probe", check: name, ok, info });
}
function text(p, max) {
  try {
    if (p.isNull()) return null;
    const a = new Uint8Array(p.readByteArray(max));
    let s = "";
    for (let i = 0; i < a.length && a[i] !== 0; i++) s += String.fromCharCode(a[i]);
    return s;
  } catch (e) { return null; }
}
function vec(at, stride) {
  const begin = at.readPointer(), end = at.add(8).readPointer();
  return { begin, count: begin.isNull() ? 0 : end.sub(begin).toInt32() / stride };
}
function paths(cls, field) {
  const v = vec(cls.add(T.off(field)), 512), out = [];
  if (!Number.isInteger(v.count) || v.count < 0 || v.count > 512) return null;
  for (let i = 0; i < v.count; i++) out.push(text(v.begin.add(i * 512), 512));
  return out;
}
function heroClasses() {
  const v = vec(T.g("HeroClasses"), 8), out = [];
  if (!Number.isInteger(v.count) || v.count < 0 || v.count > 256) return null;
  for (let i = 0; i < v.count; i++) out.push(v.begin.add(i * 8).readPointer());
  return out;
}

let walked = false;
function walkClasses() {
  if (walked) return;
  const classes = heroClasses();
  if (classes && classes.length === 0) return; // not loaded yet
  walked = true;
  check("heroList", classes !== null, classes && classes.length);
  for (const cls of classes || []) {
    const name = text(cls.add(0x48), 64);
    const root = "heroes/" + name + "/";
    const skel = paths(cls, "ActorClass.skeletons");
    const fx = paths(cls, "ActorClass.fx");
    const skins = paths(cls, "ActorClass.skins");
    const all = (list, re) => list !== null && list.every((p) => p && p.indexOf(root) >= 0 && re.test(p));
    check("class.skeletons", all(skel, /\/anim\/.*\.skel$/) && skel.length > 0, { name, n: skel && skel.length, first: skel && skel[0] });
    check("class.fx", all(fx, /\/fx\/.*\.skel$/), { name, n: fx && fx.length, first: fx && fx[0] });
    check("class.skins", all(skins, /\/$/) && skins.length > 0, { name, n: skins && skins.length, last: skins && skins[skins.length - 1] });
  }
}

// These relations are set by SpineSprite::AddSpineData, so they only hold when
// every offset involved is right.
function checkSprite(kind, sprite) {
  const v = vec(sprite.add(0x20), 0x30);
  const sane = Number.isInteger(v.count) && v.count >= 0 && v.count < 200;
  check(kind + ".stateVector", sane, v.count);
  if (!sane) return;
  for (let i = 0; i < v.count; i++) {
    const el = v.begin.add(i * 0x30);
    const res = el.add(8).readPointer(), skel = el.add(0x10).readPointer(), st = el.add(0x18).readPointer();
    if (res.isNull()) continue; // resolved lazily by the game
    check(kind + ".skeletonData", skel.readPointer().equals(res.add(0x10).readPointer()), i);
    check(kind + ".sharedMixData", st.readPointer().equals(res.add(0x18).readPointer()), i);
    check(kind + ".listener", st.add(0x10).readPointer().equals(T.fn("SpineListener")), i);
    check(kind + ".listenerOwner", st.add(0x28).readPointer().equals(sprite), i);
    const flipX = skel.add(0x64).readS32(), flipY = skel.add(0x68).readS32();
    check(kind + ".flipFlags", (flipX | flipY) >= 0 && flipX <= 1 && flipY <= 1, { flipX, flipY });
    const root = skel.add(0x18).readPointer();
    check(kind + ".rootBone", root.equals(skel.add(0x10).readPointer().readPointer()), i);
  }
}

const FileExists = new NativeFunction(T.fn("FileExistsOnDevice") || T.fn("FileExists"), "uint8",
  T.fn("FileExistsOnDevice") ? ["pointer", "pointer", "pointer"] : ["pointer", "int", "pointer"], T.abi);
let filesChecked = false;
function checkFiles() {
  if (filesChecked) return;
  filesChecked = true;
  const sm = T.g("StorageManager").readPointer();
  const mount = T.fn("FileExistsOnDevice") ? sm.add(T.off("StorageManager.dataDevice")).readPointer() : 1;
  const exists = (p) => FileExists(sm, mount, Memory.allocUtf8String(p)) !== 0;
  for (const [p, want] of [
    ["heroes/crusader/anim/crusader.sprite.idle.skel", true],
    ["heroes/crusader/xelsword_crusader_H/anim/crusader.sprite.idle.skel", true], // mod-only file
    ["heroes/crusader/anim/ddmultiskins_no_such_file.skel", false],
  ]) check("fileExists", exists(p) === want, { p, want });
}

function guarded(name, f) {
  return function (args) { try { f.call(this, args); } catch (e) { check(name + ".exception", false, String(e)); } };
}
Interceptor.attach(T.fn("SetColour"), {
  onEnter: guarded("SetColour", function (args) {
    walkClasses(); checkFiles();
    const actor = T.arg(this, args, 0);
    this.index = T.arg(this, args, 1).toInt32();
    this.hero = null;
    const cls = actor.add(T.off("Actor.class")).readPointer();
    if (!(heroClasses() || []).some((c) => c.equals(cls))) { check("actor.notHero", true, null); return; }
    this.hero = actor;
    const skins = paths(cls, "ActorClass.skins");
    check("actor.class", this.index < skins.length, { cls: text(cls.add(0x48), 64), index: this.index, skin: skins[this.index] });
    const sprite = actor.add(T.off("Actor.sprite")).readPointer();
    if (!sprite.isNull()) checkSprite("actorSprite", sprite);
  }),
  onLeave() {
    try {
      if (this.hero) check("actor.colourIndex", this.hero.add(0xb68).readS32() === this.index, this.index);
    } catch (e) { check("SetColour.exception", false, String(e)); }
  }
});
Interceptor.attach(T.fn("SpineOverrideAtlasTextures"), {
  onEnter: guarded("Override", function (args) {
    const path = T.arg(this, args, 1);
    check("override.path", path.isNull() || /\/anim\/$/.test(text(path, 512) || ""), text(path, 512));
    checkSprite("overrideSprite", T.arg(this, args, 0));
  })
});
for (const [name, index] of [["LoadSpineData", 1], ["SpineDataCreate", 1]]) {
  Interceptor.attach(T.fn(name), {
    onEnter: guarded(name, function (args) {
      const p = text(T.arg(this, args, index), 512);
      check(name + ".path", /\.skel$/.test(p || ""), p);
    })
  });
}
setInterval(() => { if (dirty) { dirty = false; send({ m: "probeTally", tally }); } }, 5000);
send({ status: "hero_layout_probe armed (read-only)", target: T.target });
