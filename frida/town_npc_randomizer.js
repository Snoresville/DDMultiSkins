// Random town NPC character art from arbitrarily named variant folders.
// Variant folders and the re-roll mode are posted by launch_dd.py as
// {"type": "town_npcs", "payload": {"variants": {...}, "mode": "..."}}.
//
// Each building can have variant folders under
// campaign/town/buildings/<building>/<variant>/ containing the paired
// <building>.character.png and <building>.dd.character.png. On town activation
// one folder is picked uniformly at random and the two base texture resources
// have their ResourceEntry+0x8 Resource* swapped to that folder's textures.
// With no variant folders, the base files remain in place. Two buildings hold two people
// each, with pictures of their own (TOWN_PEOPLE in launch_dd.py).
function attachNamed(name, cb) {
  const addr = T.fn(name);
  if (addr) Interceptor.attach(addr, cb);
  else dbg({ m: "missingTarget", target: name });
}
const TexLoad = T.fn("TexLoad") ? new NativeFunction(T.fn("TexLoad"), "pointer", ["pointer", "pointer", "int"], T.abi) : null;
const GetRes = T.fn("GetRes") ? new NativeFunction(T.fn("GetRes"), "pointer", ["pointer", "pointer"], T.abi) : null;
function rm() { const g = T.g("ResourceManager"); return g ? g.readPointer() : ptr(0); }

const spine = makeSpine();
let variants = {}; // person -> [folder, ...], from every installed mod
let npcPaths = {}; // person -> base game dir
let people = {};   // person -> { building, pictures, button }, for those who share a building
let mode = "on_building_enter"; // "on_building_enter" | "on_person_switch" | "once_per_visit" | "every_activation"
const onEntering = () => mode === "on_building_enter" || mode === "on_person_switch";
function setMode(m) {
  mode = m;
  if (!onEntering() && !T.fn("TownSetInputActive")) {
    send({ m: "modeUnsupported", requested: mode, using: "on_building_enter", target: T.target });
    mode = "on_building_enter";
  }
}
let lastTownInstance = null;
let currentBuilding = null;
let lastBuildingRoll = {}; // building -> timestamp (ms)
let dbgCount = 0;
function dbg(o) { if (dbgCount < 400) { dbgCount++; try { send(o); } catch (e) {} } }

function hexBytes(p, n) {
  try {
    const a = new Uint8Array(p.readByteArray(n));
    let s = "";
    for (let i = 0; i < a.length; i++) s += ("0" + a[i].toString(16)).slice(-2);
    return s;
  } catch (e) { return null; }
}
function resourceEntry(handleHex) {
  if (!handleHex || handleHex.length < 16) return null;
  const idx = parseInt(handleHex.substring(6, 8) + handleHex.substring(4, 6) +
                       handleHex.substring(2, 4) + handleHex.substring(0, 2), 16) | 0;
  const gen = parseInt(handleHex.substring(14, 16) + handleHex.substring(12, 14) +
                       handleHex.substring(10, 12) + handleHex.substring(8, 10), 16) | 0;
  const entries = rm().add(T.off("ResourceManager.entries")).readPointer();
  if (entries.isNull() || idx < 0) return null;
  const entry = entries.add(idx * 0x120);
  if (entry.add(0x114).readS32() !== gen) return null;
  return entry;
}
// OBTAINASync returns the current ResourceEntryHandle for path.
function currentHandleBuf(path) {
  try {
    if (!TexLoad) return null;
    const h = Memory.alloc(16); h.writeByteArray(new Uint8Array(16));
    TexLoad(h, Memory.allocUtf8String(path), 0);
    return h;
  } catch (e) { return null; }
}

const handles = {}; // base character path -> its current 16-byte handle hex
const origRes = {}; // base character path -> original Resource* pointer (string)

// Pick a look for everyone in a building at once: the game shows the button that switches
// to the next person before that person, so both must be known when the building opens.
// onlyWho: just this person.
function rerollTownNpcs(onlyBuilding, onlyWho) {
  for (const who in variants) {
    if (onlyWho && who !== onlyWho) continue;
    const person = people[who] || { building: who, pictures: [who + ".character.png", who + ".dd.character.png"] };
    if (onlyBuilding && person.building !== onlyBuilding) continue;
    const prefix = (npcPaths[who] || ("campaign/town/buildings/" + person.building)) + "/";
    // Asked every time: the mod may be disabled in this save.
    const opts = variants[who].filter((d) => person.pictures.every((file) => spine.fileExists(prefix + d + "/" + file)));
    const folder = opts.length ? opts[Math.floor(Math.random() * opts.length)] : null;
    for (const file of person.pictures.concat(person.button || [])) lend(who, prefix, folder, file);
  }
}
// Show a look's picture in place of the original. A look without its own button gets the original one.
function lend(who, prefix, folder, file) {
  const basePath = prefix + file, chosen = prefix + folder + "/" + file, mgr = rm();
  try {
    if (!spine.fileExists(basePath)) return; // from a DLC that is not there
    const hBase = currentHandleBuf(basePath);
    if (!hBase) return;
    const cur = hexBytes(hBase, 16);
    if (handles[basePath] !== cur) { // loading a save builds the entry anew
      handles[basePath] = cur;
      delete origRes[basePath];
    }
    // Wait for the load: a pending one would overwrite the swap when it lands.
    if (GetRes(mgr, hBase).isNull()) return;
    const entry = resourceEntry(cur);
    if (!entry) return;
    const resPtr = entry.add(0x8);
    if (!(basePath in origRes)) origRes[basePath] = resPtr.readPointer().toString();
    let targetRes = null;
    const hChoice = folder && spine.fileExists(chosen) && currentHandleBuf(chosen);
    if (hChoice) {
      try { targetRes = GetRes(mgr, hChoice); } catch (e) {}
    }
    const target = (targetRes && !targetRes.isNull()) ? targetRes : ptr(origRes[basePath]);
    if (!target.isNull()) resPtr.writePointer(target);
    // The log draws with the game's own handle, which remembers the first picture it got.
    if (who === "activity_log") T.g("ActivityLogPage").add(8).writePointer(ptr(0));
    dbg({ m: "npcArt", building: who, suffix: file, folder, ok: !!(targetRes && !targetRes.isNull()) });
  } catch (e) { dbg({ m: "npcErr", basePath, err: String(e) }); }
}

// NoveltyTracker::visitBuilding(BuildingType const&): fired once when the
// player clicks a building. args[1] is the building name string.
attachNamed("NoveltyVisitBuilding", { // NoveltyTracker::visitBuilding
  onEnter(args) {
    try {
      if (!onEntering()) return;
      const building = text(T.arg(this, args, 1), 64);
      if (!building) return;
      const now = Date.now();
      if (lastBuildingRoll[building] && now - lastBuildingRoll[building] < 800) return;
      lastBuildingRoll[building] = now;
      currentBuilding = building;
      dbg({ m: "buildingEnter", building });
      rerollTownNpcs(building);
    } catch (e) { dbg({ m: "buildingErr", err: String(e) }); }
  }
});

attachNamed("ActivityLogOnEnterStart", { // TownUI::Panel::ActivityLog::OnEnterStart()
  onEnter() {
    if (!onEntering()) return;
    dbg({ m: "buildingEnter", building: "activity_log" });
    rerollTownNpcs(null, "activity_log");
  }
});
// The button that shows the next person in a building. TownUI::Panel::ItemContainerDisplay::
// IncrementActiveItemDisplay(); on Windows it is part of the button's callback, which holds the display.
// The next one is on their way already: only who leaves is picked again, and with it the
// button that leads back.
attachNamed("SwitchPerson", {
  onEnter(args) {
    try {
      if (mode !== "on_person_switch") return;
      let display = T.arg(this, args, 0);
      if (T.target === "windows") display = display.add(T.off("SwitchPerson.container")).readPointer();
      const shown = display.add(T.off("PeopleDisplay.people")).readPointer()
        .add(8 * display.add(T.off("PeopleDisplay.shown")).readU32()).readPointer();
      // Only the second person brings a picture of their own; the usual one is the building's.
      const usual = shown.readPointer().add(T.off("Person.vtable.character")).readPointer().equals(T.fn("PersonDefaultCharacter"));
      this.leaves = Object.keys(people).find((who) => people[who].building === currentBuilding && (who === currentBuilding) === usual);
    } catch (e) { dbg({ m: "switchErr", err: String(e) }); }
  },
  onLeave() {
    if (!this.leaves) return;
    dbg({ m: "personSwitch", leaves: this.leaves });
    rerollTownNpcs(null, this.leaves);
  }
});

let lastNpcRoll = {}; // npc -> timestamp (ms)
attachNamed("ProvisionOnEnterStart", { // TownUI::Panel::ProvisionSelect::OnEnterStart()
  onEnter(args) {
    try {
      if (!onEntering()) return;
      const now = Date.now();
      if (lastNpcRoll.provision && now - lastNpcRoll.provision < 800) return;
      lastNpcRoll.provision = now;
      dbg({ m: "buildingEnter", building: "provision" });
      rerollTownNpcs("provision");
    } catch (e) { dbg({ m: "buildingErr", err: String(e) }); }
  }
});

attachNamed("TownSetInputActive", { // TownController::SetInputActive(bool)
  onEnter(args) {
    try {
      if ((T.arg(this, args, 1).toInt32() & 0xff) === 0) return;
      if (onEntering()) return;
      const tc = T.g("TownController");
      if (!tc) return;
      const inst = tc.readPointer(); // TownController::s_Instance
      if (mode === "once_per_visit" && lastTownInstance && inst.equals(lastTownInstance)) return;
      lastTownInstance = inst;
      rerollTownNpcs();
    } catch (e) { dbg({ m: "activationErr", err: String(e) }); }
  }
});

// Filter by type: recv() fires once, and the launcher posts "skins" first.
recv("town_npcs", function (m) {
  if (m && m.type === "town_npcs" && m.payload) {
    variants = m.payload.variants || {};
    npcPaths = m.payload.paths || npcPaths;
    people = m.payload.people || {};
    setMode(m.payload.mode || "on_building_enter");
    const counts = {};
    for (const b in variants) counts[b] = variants[b].length;
    send({ m: "npcConfig", mode, counts });
  }
});
send({ status: "town_npc_randomizer armed" });
