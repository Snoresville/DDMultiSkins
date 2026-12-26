// Give local mods their titles back on the native Linux build.
//
// UGCProjectMetadata::ReadXMLFile finds <Title> in project.xml there but never
// stores it. The game uses the title as a local mod's id, so every mod in mods/
// gets the same empty id: the list shows no names, and looking up any of them
// finds the first. Workshop mods get both from Steam. Windows is not affected.
//
// The game's XML parser works in place: afterwards the buffer holds the tag name
// and its decoded text as C strings, so the title is read from there.
(function () {
  const READ_XML = T.fn("ReadProjectXml");
  if (T.target !== "linux" || READ_XML === null) return;
  const TITLE = T.off("ProjectMetadata.title"), TITLE_SIZE = 0x200;
  const TAG = "3c 54 69 74 6c 65 00"; // "<Title\0"
  const strlen = new NativeFunction(Module.getGlobalExportByName("strlen"), "size_t", ["pointer"]);

  Interceptor.attach(READ_XML, {
    onEnter(args) {
      this.meta = args[0];
      this.xml = args[1];
      this.size = Number(strlen(args[1]));
      this.source = new Uint8Array(args[1].readByteArray(this.size)); // before parsing changes it
    },
    onLeave() {
      try {
        const field = this.meta.add(TITLE);
        if (field.readU8() !== 0) return; // a build that stores it itself
        const hit = Memory.scanSync(this.xml, this.size, TAG)[0];
        if (!hit) { send({ m: "modTitle", err: "no <Title> in project.xml" }); return; }
        // <Title/> and <Title></Title> have no text for the parser to terminate.
        const at = hit.address.sub(this.xml).toInt32() + 6;
        if (this.source[at] === 0x2f || this.source[at + 1] === 0x3c) {
          send({ m: "modTitle", err: "empty <Title> in project.xml" });
          return;
        }
        // Copy bytes, not text, so a title cut to size stays terminated.
        const from = hit.address.add(7), n = Math.min(Number(strlen(from)), TITLE_SIZE - 1);
        Memory.copy(field, from, n);
        field.add(n).writeU8(0);
        send({ m: "modTitle", title: from.readUtf8String() });
      } catch (e) { send({ m: "modTitle", err: String(e) }); }
    },
  });
  send({ status: "linux_mod_titles armed" });
})();
