// Per-skin skeleton selection with root-scale compensation and full restore.
// Resolves the skin's idle SpineData at runtime, so it survives game restarts.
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

const Load = new NativeFunction(va(0xa691d0), "void", ["pointer", "pointer", "int", "pointer"]);
const AddSpine = new NativeFunction(va(0xa73100), "void", ["pointer", "pointer", "int"]);
const SetAnim = new NativeFunction(va(0xa74b30), "int", ["pointer", "pointer", "int", "int"]);
const GetRes = new NativeFunction(va(0xc44c60), "pointer", ["pointer", "pointer"]);

const handleBuf = Memory.alloc(16); handleBuf.writeByteArray(new Uint8Array(16));
const fnBuf = Memory.alloc(32); fnBuf.writeByteArray(new Uint8Array(32));
const idlePath = Memory.allocUtf8String(H_IDLE);
const idle = Memory.allocUtf8String("idle");

let requested = false;
let hSd = null;
let saved = null;

function swap(begin, i, j) {
  if (i === j) return;
  const tmp = Memory.alloc(0x30);
  tmp.writeByteArray(new Uint8Array(begin.add(i * 0x30).readByteArray(0x30)));
  begin.add(i * 0x30).writeByteArray(new Uint8Array(begin.add(j * 0x30).readByteArray(0x30)));
  begin.add(j * 0x30).writeByteArray(new Uint8Array(tmp.readByteArray(0x30)));
}
function rootOf(begin, i) {
  return begin.add(i * 0x30 + 0x10).readPointer().add(0x18).readPointer();
}
function scan(begin, count) {
  let hIdx = -1, baseIdx = -1;
  for (let i = 0; i < count; i++) {
    const sd = begin.add(i * 0x30 + 8).readPointer();
    if (hSd && sd.equals(hSd)) { if (hIdx < 0) hIdx = i; }
    else if (baseIdx < 0) baseIdx = i;
  }
  return { hIdx, baseIdx };
}

Interceptor.attach(va(0xa76650), { // SpineSprite::OverrideAtlasTextures(char const*)
  onEnter(args) {
    try {
      const sprite = args[0];
      const path = text(args[1], 512) || "";
      const begin = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      if (count < 1) return;
      if (path.indexOf(H_ROOT) === 0) {
        if (!requested) {
          requested = true;
          Load(handleBuf, idlePath, 0, fnBuf);
          send({ step: "requested", id: handleBuf.readU64().toString() });
        }
        if (!hSd) {
          const res = GetRes(ptr(0x31d7c58).readPointer(), handleBuf);
          if (!res.isNull()) { hSd = res; send({ step: "resolved", hSd: hSd.toString() }); }
        }
        if (!hSd) { send({ step: "waiting" }); return; }
        let s = scan(begin, count);
        if (s.hIdx < 0) {
          AddSpine(sprite, handleBuf, 1);
          s = scan(begin, count);
          send({ step: "added", hIdx: s.hIdx, count });
        }
        if (s.hIdx < 0 || s.baseIdx < 0) return;
        swap(begin, 0, s.hIdx);
        s = scan(begin, count);
        const baseRoot = rootOf(begin, s.baseIdx);
        const hRoot = rootOf(begin, s.hIdx);
        if (!saved) saved = { root: hRoot, bytes: new Uint8Array(hRoot.add(0x40).readByteArray(16)) };
        hRoot.add(0x40).writeByteArray(new Uint8Array(baseRoot.add(0x40).readByteArray(16)));
        SetAnim(sprite, idle, 1, 0);
        send({ step: "compensated", hIdx: s.hIdx, baseIdx: s.baseIdx });
      } else {
        if (saved) {
          saved.root.add(0x40).writeByteArray(saved.bytes);
          saved = null;
          send({ step: "rootRestored" });
        }
        if (hSd) {
          const s = scan(begin, count);
          if (s.hIdx === 0 && s.baseIdx >= 0) {
            swap(begin, 0, s.baseIdx);
            SetAnim(sprite, idle, 1, 0);
            send({ step: "baseFront", baseIdx: s.baseIdx });
          }
        }
      }
    } catch (e) { send({ step: "error", error: String(e) }); }
  }
});
send({ status: "compensate armed (dynamic)" });
