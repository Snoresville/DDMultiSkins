// Repair: ensure a base (non-H) state is first in the sprite's state list, then rebind idle.
const MAIN = Process.enumerateModules()[0];
const BASE = MAIN.base;
function va(a) { return BASE.add(a - 0x400000); }
const H_SD = ptr("0x7fa7684393b0"); // SpineData resolved for zz_crusader_H idle in this process
const SetAnim = new NativeFunction(va(0xa74b30), "int", ["pointer", "pointer", "int", "int"]);
const idle = Memory.allocUtf8String("idle");
Interceptor.attach(va(0xa76650), {
  onEnter(args) {
    try {
      const sprite = args[0];
      const begin = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(begin).toInt32() / 0x30;
      const sds = [];
      let j = -1;
      for (let i = 0; i < count; i++) {
        const sd = begin.add(i * 0x30 + 8).readPointer();
        sds.push(sd.toString());
        if (j < 0 && !sd.equals(H_SD)) j = i;
      }
      send({ step: "repair", count, sds, baseIndex: j });
      if (j > 0) {
        const tmp = Memory.alloc(0x30);
        tmp.writeByteArray(new Uint8Array(begin.readByteArray(0x30)));
        begin.writeByteArray(new Uint8Array(begin.add(j * 0x30).readByteArray(0x30)));
        begin.add(j * 0x30).writeByteArray(new Uint8Array(tmp.readByteArray(0x30)));
        SetAnim(sprite, idle, 1, 0);
        send({ step: "repaired", movedFrom: j });
      } else if (j === 0) {
        SetAnim(sprite, idle, 1, 0);
      }
    } catch (e) { send({ step: "repairError", error: String(e) }); }
  }
});
send({ status: "repair armed", hsd: H_SD.toString() });
