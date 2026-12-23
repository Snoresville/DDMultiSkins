// Prefer the selected skin's skeleton per animation request, with base fallback.
// Skin states are classified once per sprite from creation order (base half
// first, appended skin half second), validated against the root-scale
// fingerprint so an already-reordered vector cannot invert the labels.
const MAIN = Process.enumerateModules()[0];
const BASE = MAIN.base;
function va(a) { return BASE.add(a - 0x400000); }
function text(p, max) {
  try {
    if (!p || p.isNull()) return null;
    const a = new Uint8Array(p.readByteArray(max));
    let s = "";
    for (let i = 0; i < a.length && a[i] !== 0; i++) s += String.fromCharCode(a[i]);
    return s;
  } catch (e) { return null; }
}

const H_ROOT = "heroes/crusader/zz_crusader_H//";
const H_IDLE = "heroes/crusader/zz_crusader_H/anim/crusader.sprite.idle.skel";
const PANEL_MAX_STATES = 6;

const Load = new NativeFunction(va(0xa691d0), "void", ["pointer", "pointer", "int", "pointer"]);
const AddSpine = new NativeFunction(va(0xa73100), "void", ["pointer", "pointer", "int"]);
const GetRes = new NativeFunction(va(0xc44c60), "pointer", ["pointer", "pointer"]);
const SetAnim = new NativeFunction(va(0xa74b30), "int", ["pointer", "pointer", "int", "int"]);
const GetAnimName = new NativeFunction(va(0xa75ed0), "pointer", ["pointer"]);

const handleBuf = Memory.alloc(16); handleBuf.writeByteArray(new Uint8Array(16));
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));
const idlePath = Memory.allocUtf8String(H_IDLE);

let requested = false;
let hSd = null;
const isHState = {};   // SpineData ptr -> bool
const selectedH = {};  // sprite ptr -> bool
const seeded = {};     // sprite ptr -> bool
const savedRoot = {};  // sprite ptr -> { root, bytes }

function stateCount(sprite) {
  const begin = sprite.add(0x20).readPointer();
  const end = sprite.add(0x28).readPointer();
  return { begin, count: end.sub(begin).toInt32() / 0x30 };
}
function rootScale(state) {
  try {
    const skel = state.add(0x10).readPointer();
    if (skel.isNull()) return 0;
    const root = skel.add(0x18).readPointer();
    return root.isNull() ? 0 : root.add(0x48).readFloat();
  } catch (e) { return 0; }
}
function classify(state) {
  try {
    const sd = state.add(8).readPointer();
    if (sd.isNull()) return false;
    if (hSd && sd.equals(hSd)) return true;
    const key = sd.toString();
    if (isHState[key] !== undefined) return isHState[key];
    return rootScale(state) < 0;
  } catch (e) { return false; }
}
function seed(sprite) {
  const key = sprite.toString();
  if (seeded[key]) return;
  const { begin, count } = stateCount(sprite);
  if (count < 2 || (count % 2) !== 0) return;
  const half = count / 2;
  let firstNeg = 0, secondNeg = 0;
  for (let i = 0; i < count; i++) {
    if (rootScale(begin.add(i * 0x30)) < 0) {
      if (i < half) firstNeg++; else secondNeg++;
    }
  }
  const hIsSecond = firstNeg <= secondNeg; // creation order unless evidence says inverted
  for (let i = 0; i < count; i++) {
    const sd = begin.add(i * 0x30 + 8).readPointer();
    if (!sd.isNull()) isHState[sd.toString()] = hIsSecond ? (i >= half) : (i < half);
  }
  seeded[key] = true;
  send({ step: "seeded", count, half, firstNeg, secondNeg, hIsSecond });
}
function preferredFirst(sprite, hFirst) {
  try {
    seed(sprite);
    if (!seeded[sprite.toString()]) return;
    const { begin, count } = stateCount(sprite);
    const flags = [];
    for (let i = 0; i < count; i++) flags.push(classify(begin.add(i * 0x30)));
    const want = [];
    for (let i = 0; i < count; i++) if (flags[i] === hFirst) want.push(i);
    for (let i = 0; i < count; i++) if (flags[i] !== hFirst) want.push(i);
    let same = true;
    for (let i = 0; i < count; i++) if (want[i] !== i) { same = false; break; }
    if (same) return;
    const blocks = [];
    for (let i = 0; i < count; i++) blocks.push(new Uint8Array(begin.add(i * 0x30).readByteArray(0x30)));
    for (let i = 0; i < count; i++) begin.add(i * 0x30).writeByteArray(blocks[want[i]]);
  } catch (e) {}
}

Interceptor.attach(va(0xa76650), { // SpineSprite::OverrideAtlasTextures
  onEnter(args) {
    try {
      const sprite = args[0];
      const key = sprite.toString();
      const path = text(args[1], 512) || "";
      if (path.indexOf(H_ROOT) === 0) {
        selectedH[key] = true;
        if (!requested) { requested = true; Load(handleBuf, idlePath, 0, fnBuf); }
        if (!hSd) {
          const res = GetRes(ptr(0x31d7c58).readPointer(), handleBuf);
          if (!res.isNull()) hSd = res;
        }
        if (!hSd) return;
        const { begin, count } = stateCount(sprite);
        let found = false;
        for (let i = 0; i < count; i++) if (begin.add(i * 0x30 + 8).readPointer().equals(hSd)) { found = true; break; }
        if (!found) AddSpine(sprite, handleBuf, 1);
      } else {
        selectedH[key] = false;
        if (savedRoot[key]) {
          savedRoot[key].root.add(0x40).writeByteArray(savedRoot[key].bytes);
          delete savedRoot[key];
        }
      }
      preferredFirst(sprite, selectedH[key] === true);
      try {
        const animName = GetAnimName(sprite);
        if (animName && !animName.isNull()) SetAnim(sprite, animName, 1, 0);
      } catch (e) {}
      const sc = stateCount(sprite);
      if (selectedH[key] && sc.count <= PANEL_MAX_STATES) {
        let hIdx = -1, baseIdx = -1;
        for (let i = 0; i < sc.count; i++) {
          const st = sc.begin.add(i * 0x30);
          if (classify(st)) { if (hIdx < 0) hIdx = i; } else if (baseIdx < 0) baseIdx = i;
        }
        if (hIdx >= 0 && baseIdx >= 0) {
          const hRoot = sc.begin.add(hIdx * 0x30 + 0x10).readPointer().add(0x18).readPointer();
          const bRoot = sc.begin.add(baseIdx * 0x30 + 0x10).readPointer().add(0x18).readPointer();
          if (!savedRoot[key]) savedRoot[key] = { root: hRoot, bytes: new Uint8Array(hRoot.add(0x40).readByteArray(16)) };
          hRoot.add(0x40).writeByteArray(new Uint8Array(bRoot.add(0x40).readByteArray(16)));
        }
      }
    } catch (e) { send({ step: "skinHookError", error: String(e) }); }
  }
});

Interceptor.attach(va(0xa74b30), { // SpineSprite::SetAnimation
  onEnter(args) {
    try { preferredFirst(args[0], selectedH[args[0].toString()] === true); } catch (e) {}
  }
});
send({ status: "prefer_skin_group armed (v4 validated order)" });
