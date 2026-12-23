// Prefer the selected skin's skeleton per animation, without reordering states.
// Hooks spSkeletonData_findAnimation during SpineSprite::SetAnimation:
// - base selected: H skeletons answer nothing (never borrowed);
// - H selected: base answers nothing for animations H provides, so the search
//   falls through to H; animations H lacks still resolve to the base skeleton.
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
const FindAnim = new NativeFunction(va(0x1250120), "pointer", ["pointer", "pointer"]);

const handleBuf = Memory.alloc(16); handleBuf.writeByteArray(new Uint8Array(16));
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));
const idlePath = Memory.allocUtf8String(H_IDLE);

let requested = false;
let hSd = null;
const isHState = {};   // SpineData ptr -> bool
const selectedH = {};  // sprite ptr -> bool
const savedRoot = {};  // sprite ptr -> { root, bytes }
const groupOfData = {}; // spSkeletonData ptr -> bool isH
const seeded = {};     // sprite ptr -> bool

let inSetAnim = false;
let inNested = false;
let curSelectedH = false;
let curHDataList = [];
let dbgCount = 0;
function dbg(o) { if (dbgCount < 200) { dbgCount++; try { send(o); } catch (e) {} } }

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
// Classify once per sprite from creation order (base half, then skin half),
// corrected when the root-scale fingerprint says the halves are inverted.
function seed(sprite) {
  const key = sprite.toString();
  if (seeded[key]) return;
  const { begin, count } = stateCount(sprite);
  if (count < 2 || (count % 2) !== 0) return;
  const half = count / 2;
  let firstNeg = 0, secondNeg = 0;
  for (let i = 0; i < count; i++) {
    if (rootScale(begin.add(i * 0x30)) < 0) { if (i < half) firstNeg++; else secondNeg++; }
  }
  const hIsSecond = firstNeg <= secondNeg;
  for (let i = 0; i < count; i++) {
    const sd = begin.add(i * 0x30 + 8).readPointer();
    if (!sd.isNull()) isHState[sd.toString()] = hIsSecond ? (i >= half) : (i < half);
  }
  seeded[key] = true;
  send({ step: "seeded", count, half, firstNeg, secondNeg, hIsSecond });
}

// Suppress the wrong skeleton during animation lookup.
Interceptor.attach(va(0x1250120), { // spSkeletonData_findAnimation
  onEnter(args) { this.data = args[0]; this.name = args[1]; },
  onLeave(retval) {
    if (!inSetAnim || inNested) return;
    try {
      const isH = groupOfData[this.data.toString()];
      if (isH === undefined) return;
      if (!curSelectedH && isH) { dbg({ sup: "H", anim: text(this.name, 64) }); retval.replace(ptr(0)); return; }
      if (curSelectedH && !isH) {
        inNested = true;
        let found = null;
        try {
          for (const data of curHDataList) {
            found = FindAnim(data, this.name);
            if (found && !found.isNull()) break;
          }
        } finally { inNested = false; }
        if (found && !found.isNull()) { dbg({ sup: "base", anim: text(this.name, 64) }); retval.replace(ptr(0)); }
      }
    } catch (e) {}
  }
});

Interceptor.attach(va(0xa74b30), { // SpineSprite::SetAnimation
  onEnter(args) {
    try {
      const sprite = args[0];
      seed(sprite);
      inSetAnim = true;
      curSelectedH = selectedH[sprite.toString()] === true;
      curHDataList = [];
      const { begin, count } = stateCount(sprite);
      for (let i = 0; i < count; i++) {
        const st = begin.add(i * 0x30);
        const skel = st.add(0x10).readPointer();
        if (skel.isNull()) continue;
        const data = skel.readPointer();
        if (data.isNull()) continue;
        const isH = classify(st);
        groupOfData[data.toString()] = isH;
        if (isH) curHDataList.push(data);
      }
      dbg({ setAnim: text(args[1], 64), sel: curSelectedH, hSkeletons: curHDataList.length, states: count });
    } catch (e) {}
  },
  onLeave() { inSetAnim = false; }
});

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
      try {
        const animName = GetAnimName(sprite);
        if (animName && !animName.isNull()) SetAnim(sprite, animName, 1, 0);
      } catch (e) {}
      // Panel-only flip compensation.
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
send({ status: "prefer_skin_group armed (v6 lookup suppression, all H skeletons)" });
