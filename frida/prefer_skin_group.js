// Prefer the selected skin's skeleton per animation, without reordering states.
// Skin states are identified strictly by resource identity: SpineData loaded
// from a zz_crusader_H path. Other heroes/monsters are never touched.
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

const H_MARK = "zz_crusader_H";
const H_ROOT = "heroes/crusader/zz_crusader_H//";
const H_IDLE = "heroes/crusader/zz_crusader_H/anim/crusader.sprite.idle.skel";
const PANEL_MAX_STATES = 6;

const Load = new NativeFunction(va(0xa691d0), "void", ["pointer", "pointer", "int", "pointer"]);
const AddSpine = new NativeFunction(va(0xa73100), "void", ["pointer", "pointer", "int"]);
const GetRes = new NativeFunction(va(0xc44c60), "pointer", ["pointer", "pointer"]);
const SetAnim = new NativeFunction(va(0xa74b30), "int", ["pointer", "pointer", "int", "int"]);
const GetAnimName = new NativeFunction(va(0xa75ed0), "pointer", ["pointer"]);
const FindAnim = new NativeFunction(va(0x1250120), "pointer", ["pointer", "pointer"]);
const AnimSet = new NativeFunction(va(0x124d480), "void", ["pointer", "int", "pointer", "int"]);
const SpriteUpdate = new NativeFunction(va(0xa74cc0), "void", ["pointer", "float"]);

const handleBuf = Memory.alloc(16); handleBuf.writeByteArray(new Uint8Array(16));
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));
const idlePath = Memory.allocUtf8String(H_IDLE);

const hIds = {};       // resource id -> true (loaded from an H path)
const hSd = {};        // SpineData ptr -> true (resolved from an H id)
const selectedH = {};  // sprite ptr -> bool
const savedRoot = {};  // sprite ptr -> { root, bytes }
const groupOfData = {}; // spSkeletonData ptr -> bool isH
let requested = false;
let dbgCount = 0;
function dbg(o) { if (dbgCount < 200) { dbgCount++; try { send(o); } catch (e) {} } }

let inSetAnim = false;
let inNested = false;
let curSelectedH = false;
let curHDataList = [];

function stateCount(sprite) {
  const begin = sprite.add(0x20).readPointer();
  const end = sprite.add(0x28).readPointer();
  return { begin, count: end.sub(begin).toInt32() / 0x30 };
}
function isHState(state) {
  try {
    const sd = state.add(8).readPointer();
    return !sd.isNull() && hSd[sd.toString()] === true;
  } catch (e) { return false; }
}
function rootScale(state) {
  try {
    const skel = state.add(0x10).readPointer();
    if (skel.isNull()) return 0;
    const root = skel.add(0x18).readPointer();
    return root.isNull() ? 0 : root.add(0x48).readFloat();
  } catch (e) { return 0; }
}
// Only for a sprite on which Xelsword has actually been selected: its H group
// is the appended half. Never runs for other heroes, so they cannot be affected.
const spriteSeeded = {};
function seedForSprite(sprite) {
  const key = sprite.toString();
  if (spriteSeeded[key] || selectedH[key] !== true) return;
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
    if (!sd.isNull()) hSd[sd.toString()] = hIsSecond ? (i >= half) : (i < half);
  }
  spriteSeeded[key] = true;
  dbg({ step: "seeded", count, half, firstNeg, secondNeg, hIsSecond });
}
// Force a rebind even when the requested animation is already current:
// pick the state that should answer, set the animation on it directly, and
// mirror the bookkeeping SpineSprite::SetAnimation does on success.
function forceRebind(sprite) {
  try {
    const name = GetAnimName(sprite);
    if (!name || name.isNull()) return;
    const sel = selectedH[sprite.toString()] === true;
    const { begin, count } = stateCount(sprite);
    let targetIdx = -1, anim = null;
    for (let pass = 0; pass < 2 && targetIdx < 0; pass++) {
      const wantH = sel ? (pass === 0) : (pass === 1);
      for (let i = 0; i < count; i++) {
        const st = begin.add(i * 0x30);
        if (isHState(st) !== wantH) continue;
        const skel = st.add(0x10).readPointer();
        if (skel.isNull()) continue;
        const data = skel.readPointer();
        if (data.isNull()) continue;
        const a = FindAnim(data, name);
        if (a && !a.isNull()) { targetIdx = i; anim = a; break; }
      }
    }
    if (targetIdx < 0) { dbg({ rebind: "not-found", anim: text(name, 64), sel }); return; }
    const animState = begin.add(targetIdx * 0x30 + 0x18).readPointer();
    AnimSet(animState, 0, anim, 1);
    sprite.add(0x18).writeU64(targetIdx);
    sprite.writePointer(anim);
    sprite.add(0x10).writePointer(ptr(0));
    SpriteUpdate(sprite, 0);
    dbg({ rebind: "done", anim: text(name, 64), sel, idx: targetIdx });
  } catch (e) { dbg({ rebindError: String(e) }); }
}

// Record resource ids that come from H paths.
Interceptor.attach(va(0xa691d0), { // new_SpineData_FromFile
  onEnter(args) { this.out = args[0]; this.path = text(args[1], 512); },
  onLeave() {
    try {
      if (this.path && this.path.indexOf(H_MARK) >= 0) {
        const id = this.out.readU64().toString();
        if (id !== "0") hIds[id] = true;
      }
    } catch (e) {}
  }
});
// Mark the SpineData objects those ids resolve to.
Interceptor.attach(va(0xa73100), { // SpineSprite::AddSpineData
  onEnter(args) {
    try {
      const h = args[1];
      if (hIds[h.readU64().toString()]) {
        const sd = h.add(8).readPointer();
        if (!sd.isNull()) hSd[sd.toString()] = true;
      }
    } catch (e) {}
  }
});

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
      inSetAnim = true;
      curSelectedH = selectedH[sprite.toString()] === true;
      seedForSprite(sprite);
      curHDataList = [];
      const { begin, count } = stateCount(sprite);
      for (let i = 0; i < count; i++) {
        const st = begin.add(i * 0x30);
        const skel = st.add(0x10).readPointer();
        if (skel.isNull()) continue;
        const data = skel.readPointer();
        if (data.isNull()) continue;
        const isH = isHState(st);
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
      // Request the skin's idle skeleton early so the first switch is ready.
      if (!requested) { requested = true; Load(handleBuf, idlePath, 0, fnBuf); }
      const res = GetRes(ptr(0x31d7c58).readPointer(), handleBuf);
      if (!res.isNull()) hSd[res.toString()] = true;
      if (path.indexOf(H_ROOT) === 0) {
        selectedH[key] = true;
        if (!res.isNull()) {
          const { begin, count } = stateCount(sprite);
          let found = false;
          for (let i = 0; i < count; i++) if (begin.add(i * 0x30 + 8).readPointer().equals(res)) { found = true; break; }
          if (!found) AddSpine(sprite, handleBuf, 1);
        }
      } else {
        selectedH[key] = false;
        if (savedRoot[key]) {
          savedRoot[key].root.add(0x40).writeByteArray(savedRoot[key].bytes);
          delete savedRoot[key];
        }
      }
      forceRebind(sprite);
      // Panel-only flip compensation.
      const sc = stateCount(sprite);
      if (selectedH[key] && sc.count <= PANEL_MAX_STATES) {
        let hIdx = -1, baseIdx = -1;
        for (let i = 0; i < sc.count; i++) {
          const st = sc.begin.add(i * 0x30);
          if (isHState(st)) { if (hIdx < 0) hIdx = i; } else if (baseIdx < 0) baseIdx = i;
        }
        if (hIdx >= 0 && baseIdx >= 0) {
          const hRoot = sc.begin.add(hIdx * 0x30 + 0x10).readPointer().add(0x18).readPointer();
          const bRoot = sc.begin.add(baseIdx * 0x30 + 0x10).readPointer().add(0x18).readPointer();
          if (!savedRoot[key]) savedRoot[key] = { root: hRoot, bytes: new Uint8Array(hRoot.add(0x40).readByteArray(16)) };
          hRoot.add(0x40).writeByteArray(new Uint8Array(bRoot.add(0x40).readByteArray(16)));
        }
      }
    } catch (e) { dbg({ error: String(e) }); }
  }
});
send({ status: "prefer_skin_group armed (v8 identity + per-sprite seed)" });
