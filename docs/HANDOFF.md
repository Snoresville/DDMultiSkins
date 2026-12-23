# Handoff: DDMultiSkins

Date: 2026-12-23
Target: Darkest Dungeon 1 (2016, Red Hook Studios), Steam app 262060
Primary artifact: `_linux/darkest.bin.x86_64`
SHA-256: `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09`
Tools: REA 7.1.0 (Hopper Disassembler provider, Frida runtime), frida-python 17.32.1, ImageMagick

## Goal

Multi-skin support for DD1 with **per-skin Spine skeletons**: skins may ship their own `.skel`/`.atlas` instead of only textures, and monsters may have multiple skins. Shipped DD1 supports neither.

## Repo layout

| Path | Contents |
|---|---|
| `mod/` | Prototype mod `ZZPrototype`, symlinked into the game's `mods/` folder. Extra crusader skins plus a monster skin. |
| `frida/stage1_append_skel.js` | Appends skin-local `<skin>/anim/*.skel` paths to `ActorClass+0x5d0` at class load. |
| `frida/prefer_skin_group.js` | Best hero-side script (v8): identity-based skin classification and animation-lookup suppression. |
| `frida/monster_multiskin.js` | Applies a monster class's skin 0 after `Monster::SetMonsterClass`. |
| `frida/research/` | Read-only probes used to map the engine. |
| `launch_dd.py` | Spawns/attaches the game under Frida with all hooks preloaded; writes `logs/launcher.log`. |
| `docs/re-brief.md` | RE brief: question, target, boundary, done criteria. |
| `docs/re-result-note.md` | Claims with addresses/symbols and REA Evidence IDs. |
| `docs/re-evidence/` | Exported REA evidence bundle (146 records). |

## How to run

```bash
# close any running game/launcher first (single instance, shared saves)
python3 launch_dd.py                # spawn with hooks
python3 launch_dd.py --attach PID   # attach to a running game
```

Hook output goes to `logs/launcher.log` (the launcher also prints it).

Important: **class-load hooks only run when the game creates classes.** Hero and monster classes are cached for the process lifetime, so changes to `stage1_append_skel.js` or to skin folders require a full game restart. Runtime hooks (`prefer_skin_group.js`, `monster_multiskin.js`) can be reloaded into a live Frida session, but the launcher holds its own session - the simplest reliable cycle is always: edit scripts -> restart via `launch_dd.py` -> load save.

## Engine facts established (static + runtime)

### Mod system

- Local mods are folders in `mods/` with `project.xml` (or `.json`), discovered by `DefaultUserServices::InitializeLocalUserGeneratedContent` (`0xc4ccb0`), which scans `mods/.*/%s` for `project.xml` and reads `mods/%s/modfiles.txt` if present (`AdditionalGameContent::LoadFileList` `0xc4c8a0`).
- Enabled mods come from the save/profile (`ProfileGameFile::GetUGCIdList`), with a `-mod_profile` JSON override (`Darkest::IsModLoadoutOverrideValid` `0xca9070`, `ApplyModLoadoutOverride` `0xcba5c0`).
- Each enabled mod's root is added as an alternate folder on the main data mount (`Darkest::SetupUserGeneratedContent` `0xcbb130` -> `StorageManager::AddStorageMountAlternateFolder(1, root)` -> `StorageDevice::AddAlternateRootDirectory` `0xa45d50`).
- File lookup checks alternate roots before the base game (`StorageManager::IO_GetFileInfo` `0xa61ae0`). The first listed mod wins on conflicts.
- Consequence: a mod can override or add **any file by relative path** (`.darkest`, `.json`, `.skel`, `.atlas`, `.png`, audio...). It cannot change engine behavior. There is a dedicated hero override hook: `heroes/%s/%s.override.darkest`.
- Mod-folder metadata quirks learned the hard way: a mod only shows up/loads reliably when `project.xml` is complete and well-formed; skin folders must be named `<prefix>_<single uppercase letter>` and should include the class roster portrait.

### Actor / skin / skeleton model

Class data (`ActorClass`):

| Offset | Meaning |
|---|---|
| `+0x08` | variant name (e.g. `skeleton_common_A`) |
| `+0x48` | base class name (e.g. `skeleton_common`, `crusader`) |
| `+0x5d0/5d8/5e0` | `std::vector<FixedLengthString<512>>` of main skeleton paths (`<class>/anim/*.skel`) |
| `+0x5e8/5f0/5f8` | same, for effect skeletons (`<class>/fx/*.skel`) |
| `+0x600/608/610` | same, for skin roots (`<class>/<skin>/`) |

- Hero skins are discovered dynamically from `<class>/<name>_<letter>/` folders that contain `anim/` (vanilla `_A.._D`, mod skins such as `ll_crusader_A..D`, `zz_crusader_E`). The count is not fixed: with LustiestLair loaded a crusader had 10 entries.
- A skin only changes **textures**: `Actor::SetColourVariation(int)` (`0xd70670`) takes `ActorClass::GetColourVariationPath(index)` (`0xd840f0`), formats `"%sanim/"`, and calls `SpineSprite::OverrideAtlasTextures` (`0xa76650`), which reloads each atlas page texture as `"%s%s"` (skin dir + texture basename). It never loads a skeleton or atlas.
- On disk, every hero skin folder ships only `.png` files; `.skel`/`.atlas` live only in the base `anim/` folder. Even a skin shipping its own skeletons (e.g. `zz_crusader_H`) is never loaded for that skin.
- `SpineSprite` state list at `+0x20/0x28/0x30`, element size `0x30`:

| Element offset | Meaning |
|---|---|
| `+0x08` | `SpineData*` (cached) |
| `+0x10` | `spSkeleton*` |
| `+0x18` | `spAnimationState*` |

- `SpineSprite::SetAnimation` (`0xa74b30`) scans the state list in order, calls `spSkeletonData_findAnimation` on each, and plays the first match on that element's animation state. It stores the chosen index at `sprite+0x18`, the animation pointer at `sprite+0`, and calls `SpineSprite::Update(0)`.
- The embedded Spine runtime supports multiple skins per `.skel` (`SpineDataBinaryLoader::ReadSkins` `0xa6e210`), but the game never calls `spSkeleton_setSkinByName` / `spSkeleton_setSkin` (zero xrefs).
- Multiple SpineData per sprite are supported by design: `SpineSprite` has a `vector<ResourceHandle<SpineData>>` constructor (`0xa73860`), `AddSpineData` (`0xa73100`), and `ActorClass::LoadRaidAssets` (`0xd80430`) loads one SpineData per path in `+0x5d0`.

### Monsters

- Monster variants (`_A/_B/_C`) are separate `MonsterClass` definitions loaded from `monsters/<base>/<variant>/<variant>.info.darkest` (`MonsterClass::CreateVariant` `0xdb4b60`).
- `Monster::SetMonsterClass` (`0xf3cae0`) calls `Actor::SetColourVariation` with a hardcoded index **0**, and only when the class byte at `+0x15b8` is 1.
- Baseline for the ruins monster `skeleton_common`: three variants, 4 main skeletons + 1 fx each, `+0x600` empty, `+0x15b8` = 0.
- `monster_multiskin.js` applies `SetColourVariation(0)` whenever a monster class has skin entries. A monster skin folder `mod/monsters/<class>/<name>_<letter>/anim/*.png` was created to test whether the collector picks it up (unverified at handoff).

### Globals / addresses

| Symbol | Address |
|---|---|
| `g_hero_classes` | `0x36baae0` |
| `g_monster_classes` | `0x36bde20` |
| `g_arena_monster_classes` | `0x36bde38` |
| `ResourceManager::s_Instance` | `0x31d7c58` |

## What works

- Extra hero skins from mods (data-level), including a consolidated prototype mod with skins from LustiestLair and Snores Lewds.
- Per-skin skeleton selection for hero idle and walk in the v8 script: each skin uses its own skeleton when it has one, base otherwise, without affecting other heroes.
- Stage 1 successfully extends a class's skeleton list at load (14 -> 28 observed; the game loads the skin-local skeletons).
- Monster multi-skin (runtime): no MonsterClass in the shipped game has skin entries (scanned all 383), so `monster_multiskin.js` appends mod skin roots to `MonsterClass+0x600` on first spawn and applies a random index per instance. Verified in the ruins: `skeleton_common` list 0 -> 3, spawns applied 1, 2, 2 (magenta, yellow, yellow as seen by the user).

## Known gaps / failed approaches (do not repeat blindly)

- **Immediate rebind on skin switch (RESOLVED)**: `SpineSprite::SetAnimation` no-ops when the requested animation is already current. The fix: clear the sprite's stored current-animation pointer, call the game's own `SetAnimation`, then call `SpineSprite::Update(0)` once - the UI display sprite is not updated every frame, so without that final update the newly chosen state is never posed. Direct active-state writes had failed earlier; this approach leaves the bookkeeping to the game.
- **Character-panel preview of Xelsword is vertically flipped**: its root bone has `-1` scale fields (`bone+0x44`, `bone+0x48`) where the base has `0`/`+1`; the panel does not apply the combat flip. Copying the base values once works visually but is fragile. Writing them every frame corrupts the animation.
- **Vector reordering** of `PerSpineDataState` entries to prefer a skin disturbs the game's animation bookkeeping (stray battle-heal pose, cross-skin leakage). Use lookup suppression instead.
- **Halves-based state classification** without per-sprite gating mislabels other heroes (Highwayman/Vestal stuck in afflicted pose). Only seed a sprite's skin group after Xelsword has been selected on that sprite.
- **Resource-id matching** covered only the idle skeleton in the combat sprite; the per-sprite seed was added to cover the rest.
- Monster multi-skin is verified for texture-level skins; combining it with per-skin monster skeletons is not yet tested.

## Open question at handoff (active-state index)

Runtime panel probe (Frida, 2026-12-23) on a crusader display sprite:

- On every palette click `SpineSprite::OverrideAtlasTextures` runs twice: once on the 28-state actor sprite and once on a 2-state display sprite.
- The 2-state sprite holds the base idle skeleton and the appended Xelsword idle skeleton (different `skelData` pointers), so the skin skeleton is present.
- `SpineSprite::Update` (`0xa74cc0`) updates/applies exactly one state: it reads an index, scales it by `0x30`, then calls `spSkeleton_update`, `spAnimationState_update` and `spAnimationState_apply` on that element's `+0x10` skeleton and `+0x18` animation state.
- Reading the candidate index field (`sprite+0x18`) returned implausible 64-bit values, so the field width/offset is not yet confirmed. Switching back to the base skin does work today; switching to the skin skeleton does not.
- Next: hook `spSkeleton_update` and match the skeleton pointer it receives against the state vector's `+0x10` pointers to identify the real active-state field, then write it the way `SetAnimation` does.

## Reload behaviour (2026-12-23)

- Monster skins (in-place SpineData rebuild at spawn) survive save reloads and use their own skeleton animations. This is the robust pattern.
- Hero Xelsword skin after a save reload still renders the base idle even though the validation records report `sel: true, chosenH: true, ok: true`. The lookup is correct; what is drawn/updated for the UI display sprite is not the state the lookup selected.
- Suggested next step for heroes: apply the same spawn/restore-time in-place rebuild at `Hero::Restore` / `Hero::LoadAssetsInternal` instead of rebinding lazily from the palette hook.

## Next steps

1. Verify the monster skin scan: after a restart, check `logs/launcher.log` for `monster: skeleton_common, skins: N` and whether the skeleton renders tinted in the ruins.
2. If the scan works, select among several monster skins per instance (needs an index source: spawn data, save field, or a global test counter).
3. Revisit the hero rebind with a different mechanism (e.g. resetting the animation state instead of writing sprite fields).
4. Port to the Windows/Proton build (`_windows/win64/Darkest.exe`) once the Linux prototype is stable - the mod UI behaves better there, but instrumentation is harder.

## Working notes

- REA analysis is slow on this 41 MB binary: prefer `search_procedures`/`search_strings`/`xrefs` over full decompiles; request `detail: "summary"` first; heavy decompiles can take minutes.
- The binary is not stripped - `nm -C -n` on the ELF is often faster than decompiling for mapping addresses to symbols.
- Keep the brief and result note updated on disk; they are the authority after any context compaction.
