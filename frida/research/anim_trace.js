// Read-only crash aid: appends every animation bind to logs/anim_trace.log and
// flushes each line, so the last line survives a crash.
//   python3 launch_dd.py --crash-log --probe frida/research/anim_trace.js
const out = new File(DD_LOG_DIR + "/anim_trace.log", "w");
function line(s) { out.write(s + "\n"); out.flush(); }
Interceptor.attach(T.fn("SpineSetAnimation"), {
  onEnter(args) {
    try {
      const sprite = T.arg(this, args, 0);
      const states = sprite.add(0x20).readPointer();
      const count = sprite.add(0x28).readPointer().sub(states).toInt32() / 0x30;
      this.what = sprite + " " + T.arg(this, args, 1).readUtf8String() + " states=" + count;
      this.sprite = sprite;
      // The skeleton a slot animates must come from the data it looks animations up in.
      for (let i = 0; i < count; i++) {
        const el = states.add(i * 0x30), res = el.add(8).readPointer();
        if (!res.isNull() && !el.add(0x10).readPointer().readPointer().equals(res.add(0x10).readPointer()))
          this.what += " MISMATCH@" + i;
      }
      line(Date.now() + " > " + this.what);
    } catch (e) { line("trace error " + e); }
  },
  onLeave(ret) {
    try { line(Date.now() + " < " + this.what + " active=" + this.sprite.add(0xc).readS32() + " ok=" + (ret.toInt32() & 0xff)); } catch (e) {}
  }
});
send({ status: "anim_trace armed" });
