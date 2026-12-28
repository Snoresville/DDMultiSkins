// Random town NPC character art from arbitrarily named variant folders.
// Variant folders and the re-roll mode are posted by launch_dd.py as
// {"type": "town_npcs", "payload": {"variants": {...}, "mode": "..."}}.
//
// Each building can have variant folders under
// campaign/town/buildings/<building>/<variant>/ containing the paired
// <building>.character.png and <building>.dd.character.png. On town activation
// one folder is picked uniformly at random and the two base texture resources
// have their ResourceEntry+0x8 Resource* swapped to that folder's textures.
// With no variant folders, the base files remain in place.
function attachNamed(name, cb) {
  const addr = T.fn(name);
  if (addr) Interceptor.attach(addr, cb);
  else dbg({ m: "missingTarget", target: name });
}
const TexLoad = T.fn("TexLoad") ? new NativeFunction(T.fn("TexLoad"), "pointer", ["pointer", "pointer", "int"], T.abi) : null;
const GetRes = T.fn("GetRes") ? new NativeFunction(T.fn("GetRes"), "pointer", ["pointer", "pointer"], T.abi) : null;
function rm() { const g = T.g("ResourceManager"); return g ? g.readPointer() : ptr(0); }

const spine = makeSpine();
let variants = {}; // npc -> [folder, ...], from every installed mod
let npcPaths = {}; // npc -> base game dir
let mode = "on_building_enter"; // "on_building_enter" | "once_per_visit" | "every_activation"
function setMode(m) {
  mode = m;
  if (mode !== "on_building_enter" && !T.fn("TownSetInputActive")) {
    send({ m: "modeUnsupported", requested: mode, using: "on_building_enter", target: T.target });
    mode = "on_building_enter";
  }
}
let lastTownInstance = null;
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

// Pick a variant folder once per building, then apply it to both the regular
// and .dd.character.png resources of that building.
function rerollTownNpcs(onlyBuilding) {
  const mgr = rm();
  for (const building in variants) {
    if (onlyBuilding && building !== onlyBuilding) continue;
    const prefix = (npcPaths[building] || ("campaign/town/buildings/" + building)) + "/";
    const pair = [building + ".character.png", building + ".dd.character.png"];
    // Asked every time: the mod may be disabled in this save.
    const opts = variants[building].filter((d) => pair.every((file) => spine.fileExists(prefix + d + "/" + file)));
    const folder = opts.length ? opts[Math.floor(Math.random() * opts.length)] : null;
    for (const suffix of pair) {
      const basePath = prefix + suffix;
      const chosen = prefix + folder + "/" + suffix;
      try {
        const hBase = currentHandleBuf(basePath);
        if (!hBase) continue;
        const cur = hexBytes(hBase, 16);
        if (handles[basePath] !== cur) { // loading a save builds the entry anew
          handles[basePath] = cur;
          delete origRes[basePath];
        }
        // Wait for the load: a pending one would overwrite the swap when it lands.
        if (GetRes(mgr, hBase).isNull()) continue;
        const entry = resourceEntry(cur);
        if (!entry) continue;
        const resPtr = entry.add(0x8);
        if (!(basePath in origRes)) origRes[basePath] = resPtr.readPointer().toString();
        let targetRes = null;
        const hChoice = folder && currentHandleBuf(chosen);
        if (hChoice) {
          try { targetRes = GetRes(mgr, hChoice); } catch (e) {}
        }
        const target = (targetRes && !targetRes.isNull()) ? targetRes : ptr(origRes[basePath]);
        if (!target.isNull()) resPtr.writePointer(target);
        dbg({ m: "npcArt", building, suffix, folder, ok: !!(targetRes && !targetRes.isNull()) });
      } catch (e) { dbg({ m: "npcErr", basePath, err: String(e) }); }
    }
  }
}

// NoveltyTracker::visitBuilding(BuildingType const&): fired once when the
// player clicks a building. args[1] is the building name string.
attachNamed("NoveltyVisitBuilding", { // NoveltyTracker::visitBuilding
  onEnter(args) {
    try {
      if (mode !== "on_building_enter") return;
      const building = text(T.arg(this, args, 1), 64);
      if (!building) return;
      const now = Date.now();
      if (lastBuildingRoll[building] && now - lastBuildingRoll[building] < 800) return;
      lastBuildingRoll[building] = now;
      dbg({ m: "buildingEnter", building });
      rerollTownNpcs(building);
    } catch (e) { dbg({ m: "buildingErr", err: String(e) }); }
  }
});

let lastNpcRoll = {}; // npc -> timestamp (ms)
attachNamed("ProvisionOnEnterStart", { // TownUI::Panel::ProvisionSelect::OnEnterStart()
  onEnter(args) {
    try {
      if (mode !== "on_building_enter") return;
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
      if (mode === "on_building_enter") return;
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
    setMode(m.payload.mode || "on_building_enter");
    const counts = {};
    for (const b in variants) counts[b] = variants[b].length;
    send({ m: "npcConfig", mode, counts });
  }
});
send({ status: "town_npc_randomizer armed" });
