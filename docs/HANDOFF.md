# Handoff: Animations Unbound

The project was called DDMultiSkins up to 0.1.0.

Date: 2026-12-23, last updated 2027-01-01
Target: Darkest Dungeon 1 (2016, Red Hook Studios), Steam app 262060
Main target: `_windows/win64/Darkest.exe`, under Proton and on Windows. The Linux build has the names of its functions, so it is used to find them. The SHA-256 of both is in `frida/targets.json`.
How to read this: the newest sections describe the current state. Everything before [Windows hook port](#windows-hook-port-2026-12-26) is history, with addresses of the Linux build.
Tools: REA 7.1.0 (Hopper Disassembler provider, Frida runtime), frida-python 17.32.1, ImageMagick

The tests below name skins that are no longer in `mod/`.

## Goal

Multi-skin support for DD1 with **per-skin Spine skeletons**: skins may ship their own `.skel`/`.atlas` instead of only textures, and monsters may have multiple skins. Shipped DD1 supports neither.

## Repo layout

| Path | Contents |
|---|---|
| `mod/` | Prototype mod `ZZPrototype`, symlinked into the game's `mods/` folder. Our own drawings, one thing for each feature; made by `demo/make_mod.py`. |
| `frida/hero_inplace_skins.js` | Current hero-side script: in-place SpineData rebuild per skin slot (actor sprite, panel preview). |
| `frida/monster_multiskin.js` | Adds mod skins to monster classes and dresses each monster in a random one at spawn. |
| `frida/targets.json`, `frida/targets.js` | Per-build addresses, offsets and shared helpers. |
| `frida/research/` | Probes used to map the engine; `anim_trace.js` records every animation bind. |
| `launch_dd.py` | Spawns/attaches the game under Frida with all hooks preloaded; writes `logs/launcher.log`. |

## How to run

```bash
# close any running game/launcher first (single instance, shared saves)
python3 launch_dd.py                # spawn with hooks
python3 launch_dd.py --attach PID   # attach to a running game (Linux build only)
```

Hook output goes to `logs/launcher.log` (the launcher also prints it).

Important: **class-load hooks only run when the game creates classes.** Hero and monster classes are cached for the process lifetime, so changes to skin folders require a full game restart. The simplest reliable cycle is always: edit scripts -> restart via `launch_dd.py` -> load save.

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
- Per-skin skeleton selection for hero idle and walk: each skin uses its own skeleton when it has one, base otherwise, without affecting other heroes. Now implemented by in-place SpineData rebuild (`hero_inplace_skins.js`), which survives save reloads and palette changes, and also fixes the inspect-panel preview (its idle state is rebuilt from the skin's own idle skeleton with root-bone flip compensation).
- Stage 1 successfully extends a class's skeleton list at load (14 -> 28 observed; the game loads the skin-local skeletons).
- Monster multi-skin (runtime): no MonsterClass in the shipped game has skin entries (scanned all 383), so `monster_multiskin.js` appends mod skin roots to `MonsterClass+0x600` on first spawn and applies a random index per instance. Verified in the ruins: `skeleton_common` list 0 -> 3, spawns applied 1, 2, 2 (magenta, yellow, yellow as seen by the user).

## Known gaps / failed approaches (do not repeat blindly)

- **Immediate rebind on skin switch (RESOLVED)**: `SpineSprite::SetAnimation` no-ops when the requested animation is already current. The fix: clear the sprite's stored current-animation pointer, call the game's own `SetAnimation`, then call `SpineSprite::Update(0)` once - the UI display sprite is not updated every frame, so without that final update the newly chosen state is never posed. Direct active-state writes had failed earlier; this approach leaves the bookkeeping to the game.
- **Character-panel preview of Xelsword vertically flipped (RESOLVED)**: its root bone has `-1` scale fields (`bone+0x44`, `bone+0x48`) where the base has `0`/`+1`; the panel does not apply the combat flip. The in-place rebuild saves the base root-bone bytes from the original preview state and writes them into the rebuilt skin skeleton once - no per-frame writes, so the animation is not corrupted.
- **Vector reordering** of `PerSpineDataState` entries to prefer a skin disturbs the game's animation bookkeeping (stray battle-heal pose, cross-skin leakage). Use lookup suppression instead.
- **Halves-based state classification** without per-sprite gating mislabels other heroes (Highwayman/Vestal stuck in afflicted pose). Only seed a sprite's skin group after Xelsword has been selected on that sprite.
- **Resource-id matching** covered only the idle skeleton in the combat sprite; the per-sprite seed was added to cover the rest.
- (The fx part of this item is superseded, see the Windows section below.) Monster multi-skin is verified for texture-level skins and per-skin skeletons (in-place SpineData rebuild at spawn). Monster skins can also ship their own `fx/` folder with `.skel`/`.atlas`/`.png` files, like hero skins: `monster_multiskin.js` rewrites `ActorClass+0x5e8` fx path strings to `<skinRoot>/fx/<file>` when the selected skin provides the file (restoring the class-root path otherwise) and swaps the class-root fx SpineData `ResourceEntry+0x8` `Resource*` (re-resolving handles via `SpineDataFactory::CreateSpineData` at `0xc3fab0`, re-applied on `ActorClass::CollectRaidAssets` at `0xd82600`). Note: fx paths/resources are per `ActorClass`, so with multiple instances of the same monster class on different skins, the most recently spawned instance's skin determines that class's fx. `hero_inplace_skins.js`'s `rewriteRaidFxPaths` is gated to `heroes/` paths so CollectRaidAssets on monster classes no longer corrupts `monsters/<class>/fx/...` into nonexistent `heroes/<class>/fx/...` paths (which caused `Couldn't read file heroes/shambler/fx/shambler.sprite.howl.skel`).

## Active-state index (RESOLVED 2026-12-23)

The earlier runtime panel probe could not identify the field `SpineSprite::Update` uses to choose the active state (`sprite+0x18` read implausible values). This is now moot: the in-place rebuild never adds, removes or reorders states, so whatever index the game uses stays valid and points at the rebuilt skeleton. No direct active-state writes are needed.

## Reload behaviour (RESOLVED 2026-12-23)

- Monster skins (in-place SpineData rebuild at spawn) survive save reloads and use their own skeleton animations.
- Hero skins now use the same pattern (`hero_inplace_skins.js`), hooked at `Actor::SetColourVariation`, which covers `Hero::LoadAssetsInternal`, `Hero::Restore` and every palette click. Each state slot is decided independently: `<selected skin>/anim/<basename>.skel` if it exists, base skeleton otherwise, restoring the original SpineData when a skin has none.
- Rebuilds are applied synchronously in the `SetColourVariation` `onLeave` (palette changes are immediate), with a lazy retry on `SpineSprite::SetAnimation` for resources that are still loading. Stale queued entries for a slot are dropped when a newer selection supersedes them; a stale `ResourceHandle` is re-requested when it no longer resolves.
- The character-panel preview sprite (`UI::Panel::CharacterDisplay`, a separate 1-state SpineSprite not attached to an Actor) is rebuilt from the skin's idle skeleton in `SpineSprite::OverrideAtlasTextures`; the double-`anim/` in the path passed to that function must be normalized before building the skin path.
- Verified in the running game: initial load, full palette cycle, save reload, and the inspect panel all keep each skin on its respective skeleton, including Xelsword upright in the panel.

## Skin count / naming experiment (2026-12-24)

Added candidate skin folders to `mod/heroes/crusader/`: `zz_crusader_Z`, `zz_crusader_Q`, `zz_crusader_T` (valid single-uppercase-letter names, copies of `zz_crusader_E`) plus invalid ones: `zz_crusader_AA`, `zz_crusader_x`, `zz_crusader_1`, `zz_crusader` (no letter). After a game restart none were discovered: the crusader skin list stayed at 10 entries (vanilla A-D + `zz_crusader_E`, `zz_crusader_H`, `zz_ll_crusader_A/B`, `zz_snores_crusader_F/G`).

- Binary string `heroes/%s/%s_%c/anim/` (file offset `0x146136d`) shows the engine builds skin anim paths as `<class>/<name>_%c/anim/`, i.e. the folder name is expected to end with a single `%c` character.
- No hard cap of 26 is visible in the palette cycling code: the palette lambda (`0x11cda90`) does `index+1` and wraps modulo the discovered count (`cmp count; cmovl`), so the limit is whatever the discovery produces.
- Open: what makes a folder discoverable beyond the name (all observed accepted names contain the class name as a substring and a single uppercase letter suffix; my test names also had that shape yet were rejected, so an additional registration step is likely missing).

## Shared-resource per-skin selection (2026-12-24)

`zz_crusader_H` now also carries the class's shared resources: `fx/*`, `icons_equip/*`, the `crusader.ability.*.png` icons and `crusader_guild_header.png`.

The game loads these shared resources once at class-load time under **class-root** paths (`heroes/<class>/...`) and holds their 16-byte `ResourceEntryHandle` for the lifetime of the class; it never re-loads them on a palette switch, nor does it resolve them via `Resource_Ref` or `Resource_Reload`.

Final implementation in `frida/hero_inplace_skins.js`:
- `TextureFactory::CreateTexture(outHandle, path, flags)` (`0xc49120`) is intercepted to record the class-root PNG paths and their initial handles.
- On every skin change (`Actor::SetColourVariation`, and as a fallback `SpineSprite::OverrideAtlasTextures` for the panel), `swapClassTextures(clsName)` calls `CreateTexture(classPath)` to re-resolve the **current** `ResourceEntryHandle` (save reloads rebuild the ResourceManager entry table), resolves the `ResourceEntry` (`entries = *(rm()+0x68)`, stride `0x120`, generation at `+0x114`, `Resource*` at `+0x8`), loads the skin's copy via `CreateTexture(skinPath)` + `ResourceManager::GetResource`, and writes that `Resource*` into `entry+0x8`. Skins without a copy restore the originally recorded class `Resource*`.

Verified in the running game: initial load, palette switching to Xelsword, save reload, and inspecting an already-Xelsword crusader all show Xelsword's guild header (and the other shared PNGs swap the same way), including the renamed `rosaura_crusader_A/B` skins.

### fx (`.skel` / `.atlas` / `.png`)

**Superseded 2026-12-26:** paths are no longer rewritten and `rewriteRaidFxPaths` is gone; see the Windows section below.

`ActorClass::CollectRaidAssets` (`0xd82600`) scans `heroes/<class>/fx/*.skel` via FileMatch `.*%s%s\.sprite\..*\.skel$` and stores the resulting paths as 512-byte `FixedLengthString` entries in the vector at `ActorClass+0x5e8` (begin `+0x5e8`, end `+0x5f0`, capacity `+0x5f8`). These are the raid fx SpineData paths used when entering a dungeon; the `.atlas` and `.png` are loaded as dependencies relative to them.

`rewriteRaidFxPaths(clsName)` rewrites each slot to `heroes/<class>/<skin>/fx/<file>` when the selected skin provides the file, or back to the class-root path otherwise. It runs on `Actor::SetColourVariation`, on `SpineSprite::OverrideAtlasTextures` (panel fallback), and on `ActorClass::CollectRaidAssets` `onLeave` (since CollectRaidAssets refreshes the vector on raid entry). Additionally, class-root SpineData `.skel` handles recorded from `SpineDataFactory::CreateSpineData` (`0xc3fab0`) get their `ResourceEntry+0x8` swapped the same way as textures.

Verified in the log: crusader's 9 fx paths are rewritten to the selected skin's `fx/` folder for `zz_crusader_H`, `zz_crusader_I`, `rosaura_crusader_A` and `rosaura_crusader_B`. Visual verification inside a raid is still pending.

## Town NPC character variant randomizer (2026-12-24)

Town building NPCs are static PNGs, not Spine skeletons (see above). Implemented in `frida/town_npc_randomizer.js` + `launch_dd.py`:
- Under `mod/campaign/town/buildings/<building>/`, users add arbitrarily named variant folders — one per variant, e.g. the prototype's `ip_blacksmith/` and `od_blacksmith/`. A folder only qualifies if it contains **both** `<building>.character.png` and `<building>.dd.character.png` (strict pairing; no partial variants).
- `launch_dd.py` discovers qualifying folders on startup and injects the map plus `town_npc_reroll_mode` from `settings.json` into the hook source. Buildings with no qualifying folders keep the base files (compatibility with older skin compilations).
- On entering a building (`NoveltyTracker::visitBuilding(BuildingType const&)`, `0xf6e6f0` — fired once when the player clicks a building, with the building name in `args[1]`), one folder is chosen uniformly at random for that building and both base character `ResourceEntry+0x8` `Resource*` entries are swapped to that folder's PNGs (same mechanism as `swapClassTextures`). An 800 ms debounce prevents duplicate rolls for a single click.
- `settings.json` -> `town_npc_reroll_mode`: `"on_building_enter"` (default, re-roll on building click), `"on_person_switch"`, or `"once_per_visit"`: a look is kept until `AreaEnter` runs, which is in a dungeon (`visitOver` in the log). In the game under Proton (2027-01-01) the nomad wagon kept its look for 12 openings in one town visit; the change after an expedition is only simulated so far. Until 2026-12-31 it used `TownController::SetInputActive`, which is inlined on Windows, so it only worked on Linux. `every_activation`, a leftover for testing, was removed: you only see a person after opening their building, so it looked like the default.
- Verified in the log: blacksmith's regular and `.dd.` character PNGs swap together between `ip_blacksmith` and `od_blacksmith` with `ok: True` and zero hook errors. Visual confirmation in-game pending.
- Standalone town NPCs (e.g. `campaign/town/provision/`) use the same variant-folder layout and `ResourceEntry+0x8` swap; `launch_dd.py` passes a `paths` map so the hook can resolve their base directories. The provision screen is entered via `TownUI::Panel::ProvisionSelect::OnEnterStart()` (`0x1002980`), **not** `ProvisionsTownControllerState::OnEnter()` (`0xd22330`, which never fires on provision-panel clicks). Verified visually: entering the provision screen swaps both `provision.character.png` and `provision.dd.character.png` between `belfast` and `guild` with `ok: True` and zero hook errors.
- **Two people in one building (2026-12-31).** The Color of Madness DLC adds the Comet shop to the nomad wagon and the Comet recruits to the stage coach. `TOWN_PEOPLE` in `launch_dd.py` lists their pictures. `TownUI::Assets::Load` (`0xf86b88` and around, Windows `0x140631b37` and around) loads them once per town. `GetNextItemDisplayButtonTexture` and `GetGetCharacterBackgroundTextureOverride` copy the handle on every call, so swapping the `Resource*` works like for the others. The button is shown on the other person's screen, so everyone in a building is picked when it opens. The game never asks for `comet_trinket_supply.dd.character.png`. The user saw both people of the wagon change in the game under Proton.
- **`on_person_switch`** picks the person you leave again; it can be the same look. `ItemContainerDisplay::IncrementActiveItemDisplay` (`0xfe98b0`) hides the shown person and shows the next at once. On Windows it is inlined in the button's callback (`0x140692140`, display at `+0x8`). The order of the people is not assumed: only the second one overrides `GetGetCharacterBackgroundTextureOverride` (vtable `+0xd8`, Windows `+0xd0`). Tested in the game under Proton (2026-12-31): 11 switches in the wagon, no errors.
- **The activity log's page** changes at `TownUI::Panel::ActivityLog::OnEnterStart` (`0xf9f1a0`, Windows `0x140657980`). It is drawn with the global handle itself (`ActivityLogPage`), not a copy, and `Texture_GetSize` stores the `Resource*` in it at `+0x8`. So that is cleared after each swap, or the first page would stay. Tested in the game under Proton (2026-12-31).
- Animated `.skel` for town NPCs is explicitly out of scope for this mod.

## Windows/Proton status (2026-12-25)

Steam's Windows build (`_windows/win64/Darkest.exe`, PE32+, ImageBase `0x140000000`, no PDB shipped but MSVC RTTI and `.pdata` present) runs under Proton 11.0-100. The existing `mods/ZZPrototype -> mod/` symlink is picked up by the Windows build, so **data-only mod content works under Proton** (verified in-game).

Approaches that failed with Frida 17.32.1:
- Linux-side attach to the Wine PE process (`Darkest.exe`) fails with `bootstrapper crashed with signal 11` on both `native` and default realms; `emulated` realm is not built.
- Frida's child gating on a Proton spawn only surfaces `wineserver`, not the `wine64`/PE process at creation.
- A hand-built PE64 `WINMM.dll` proxy (forwarding `timeBeginPeriod`/`timeEndPeriod`/`timeGetTime` + loading `frida-gadget.dll`) required `WINEDLLOVERRIDES=winmm=n,b` and crashed under Wine.
- Building a patched **copy** of `Darkest.exe` with an extra PE import for `frida-gadget.dll` loads the Windows Gadget at process start with no launch options and no edits to original game files, but `frida-gadget.dll` itself faults inside Wine (`Unhandled exception c0000005` at gadget+`0x36404d`) with both `on_load: resume` and `wait`.

**Superseded:** preloading Frida's *Linux* Gadget into the Wine process (`LD_PRELOAD`) avoids all of the above, and is what `launch_dd.py` now does for `Darkest.exe`.

## Windows hook port (2026-12-26)

Mapped statically from `Darkest.exe` SHA-256 `f9d914ca1d7d9ad3ff4f151a46e4853e532ce1f5f109f700b0c1381a3f7e0d12`, by matching against the unstripped Linux ELF. Confirmed in the running game under Proton 11.0 on 2026-12-26: blacksmith, stage coach and provision art all switched visually, with every swap logged `ok: True` and zero hook errors.

| Name | Windows VA | Evidence |
|---|---|---|
| `TexLoad` | `0x140385ed0` | called by the `%s/%s/%s.character.png` / `.dd.character.png` builder with `(out, path, 0)`; same handle initialisation and refcounting |
| `GetRes` | `0x140384620` | same stride `0x120`, generation `+0x114`, ready flag `+0x11c`, returns entry `+0x8` |
| `NoveltyVisitBuilding` | `0x14061b580` | copies a 32-byte name from arg 1, sets `+0x40`, resizes from arg1 `+0x48`, then saves `novelty_tracker.json`; 3 callers on both builds |
| `ProvisionOnEnterStart` | `0x140694df0` | assert names `TownUI::Panel::ProvisionSelect::OnEnterStart`, line `0x8b` on both builds |
| `SpineSetAnimation` | `0x1402581f0` | called from the above with `"provision"`, matching the Linux call site |
| `ResourceManager::s_Instance` | `0x14118dfd8` | loaded by `TexLoad` and passed to the handle release function |

Differences every ported hook must handle (use the `T` helpers in `frida/targets.js`):
- **ASLR**: addresses are preferred-base VAs; `T.fn`/`T.g` rebase them onto the mapped image.
- **ABI**: Frida runs as a Linux process, so `NativeFunction` needs `T.abi` and hooks must read `T.arg(this, args, i)`; plain `args[i]` returns System V registers.
- **Struct offsets differ**: the resource entry table is at `ResourceManager+0x98` (Linux `+0x68`). Never reuse a Linux offset unverified; `T.off` throws when one is missing.
- **Inlining**: `TownController::SetInputActive` has no standalone body. No hook needs it any more.

**Keep the gadget out of `wineserver`.** It forks to daemonise, which kills the gadget's threads; `exit()` then hangs in the gadget's destructor (seen with `eu-stack`) while still holding the prefix lock, so the next launch blocks forever with no window. `launch_dd.py` starts `wineserver` without `LD_PRELOAD` first, and refuses to launch while hung servers from older runs exist.

### Hero hook (2026-12-26)

`hero_inplace_skins.js` now takes everything from `frida/targets.json`, and `hero_features` selects which parts run per target. Both builds now run `skeletons`, `panel` and `shared` (fx, icons, guild header).

- Offsets were checked in-game with `frida/research/hero_layout_probe.js` (`launch_dd.py --probe`): no failures across all 20 hero classes. On Windows `Actor` holds its sprite at `+0x10c0` and class at `+0x1320`; `ActorClass` lists are at `+0x5b0` (skeletons), `+0x5c8` (fx), `+0x5e0` (skins).
- In-game result: the user confirmed it looks right. The log shows skins H (14 skeletons) and I (3) rebuilt and restored over repeated palette cycles, plus the panel, with no errors. A save reload was not seen in that log.
- Rebuilt slots now match `SpineSprite::AddSpineData` on both builds: mix data from `SpineData+0x18`, the listener at `spAnimationState+0x10` with its owner at `+0x28`, and flip flags at `spSkeleton+0x64/0x68`.
- Saved originals are only trusted while the slot still holds the skeleton this script built, because sprite addresses are reused.
- The panel root-bone workaround runs on Linux only. It writes computed world values (`spBone+0x40..0x4c`) that `UpdateWorld` overwrites, and Windows looks right without it.
- The shared script has since been run on Linux without hook errors (2026-12-26).

### Effects, icons and monsters on Windows (2026-12-26)

**Loading.** The third argument of `LoadSpineData` decides whether the `.atlas` textures are loaded too. The game passes 1 for fx and 0 for actor animations, which are drawn with override textures. The first load of a file decides for good. Loading fx with 0 leaves a null texture and crashes in `SpineSprite::Draw` (`0x1402587d2`); this was the Bulwark of Faith crash.

**Effects.** Each actor has its own fx sprite (`Actor.spriteFx`: Windows `+0x10c8`, Linux `+0x10e8`), built once per raid load from the class's handles (`ActorClass.fxData`, `+0xf8` on both), one slot per fx path, and reused for every skill. So:
- Class fx paths are never rewritten.
- Each actor's fx sprite is dressed individually with `dressFx`: heroes just before an animation bind, monsters at spawn.
- The class entry's `Resource*` is also swapped, and cached pointers in the class handles are cleared with `forgetFx`. A handle is 16 bytes: id, generation, cached `Resource*` at `+8`.
- Effects on the **target** build a new sprite from the class handles on each play, so the last skin applied wins. Making these per attacker was considered and declined.

**Icons.** Skills the hero has active keep their own icon handles, so `refreshSkillIcons` updates those as well as the class's.

**Monsters.** `monster_multiskin.js` uses `targets.json` and is enabled on Windows. The skin list it installs is freed by the game, so it must come from the game's allocator (`VectorAllocate`). The launcher supplies the skin folders; only skins whose files the game can find are used. The list is normally empty, so a class with mod skins never shows its original look, and a save reload re-rolls.

**Mods.** The game mounts Workshop mods itself. With a `modfiles.txt`, only the listed files are visible.

**Skin warnings.** A picture without its own `.skel` and `.atlas` is drawn with the class's. Texture coordinates are relative, so a rescaled picture fits but one with another shape looks squashed or sideways. `check_skin_maps` in `launch_dd.py` reports these with a 5% tolerance.

**Test results on Windows/Proton**

| What | Result |
|---|---|
| Bulwark of Faith after several save loads | User confirmed: no crash |
| Active skill icons after a skin change | User confirmed |
| Zealous Accusation effect after a skin change | User confirmed |
| `xelsword_futa_crusader_I` camp and attack poses, after adding its missing `.atlas`/`.skel` | User confirmed |
| Monster skins | 9 spawns of 5 classes in the last session, no hook errors, no access violations; user confirmed they work well |
| Workshop skin with its own skeleton | Not tested |
| Shared hooks on the Linux build | See the next section |

**Debugging aids.** `--crash-log` writes Wine exceptions to `logs/wine_crash.log`. `--probe frida/research/anim_trace.js` writes every animation bind to `logs/anim_trace.log`, flushed per line so it survives a crash; `ok=0` means the animation was not found.

**Not our bug:** when a gameplay mod gives a class a riposte without an art file, the riposte does damage but shows no animation unless some `<class>.art.darkest` has a matching `riposte_skill` line. A skin's own art file can supply it, see [Hero art files and ripostes](#hero-art-files-and-ripostes-2026-12-26).

**Open issues:** skeletons and handles replaced by the hooks are never freed.

### Monster art files and Linux mod titles (2026-12-26)

**Art files.** The game reads `monsters/<class>/<variant>/<variant>.art.darkest` only, so a skin's `<class>.art.darkest` is parsed by the launcher (`read_skin_art`) and sent to the hook.
- Skill art is stored once per class, in each skill: eight 0x40-byte names from `+0x9c` (`.anim`, `.fx`, `.targfx`, `.targheadfx`, `.targchestfx`, then the three `.misstarg*`), and `.area_pos_offset` and `.target_area_pos_offset` at `+0x370`. The defend offset is at `ActorClass+0x258`. These are the same on both builds.
- `Battle::Actor_DoSkill` reads the offsets itself, and the names are read later from the same skill. The hook therefore writes the acting monster's values, or the originals, as each skill starts. It does not undo them afterwards. The defend offset is only needed during the call and is restored on return.
- A save reload loads the skills anew. The hook notices that the bytes are not what it last wrote and takes them as the new originals.
- Animations and effects only a skin has are appended to the class lists after `ActorClass::CollectRaidAssets`, before the game loads them. Shared effects from the game's `fx/` are added with `ActorClass::AddCommonFx`.

**Linux mod titles.** `UGCProjectMetadata::ReadXMLFile` on Linux finds `<Title>` but never stores it (`ReadJSONFile` does). `InitializeLocalUserGeneratedContent` uses the title as the mod's id, so all local mods get an empty id and every lookup returns the first. `linux_mod_titles.js` copies the title from the XML buffer, which the game's parser has already decoded in place, to `UGCProjectMetadata+0x800`. Workshop mods get their id and title from Steam. A mod enabled under the empty id has to be enabled again.

**Test results on Linux**

| What | Result |
|---|---|
| Hero palettes, Zealous Accusation, blacksmith, stage coach and provision art | User confirmed; palettes and building art also in the log |
| Monster skins, with and without their own skeletons | User saw one; 14+ spawns in the log, no hook errors |
| Art file: replaced animation and effect | Temporary test file on arbalist skin D: user saw `crossbow_shot` play `attack_bayonet` |
| Art file: `.area_pos_offset` | Temporary test file on arbalist skin E: applied by log, and the user saw a difference from skin I after a save reload |
| Art file: animations only the skin has, defend offset | Simulated with the siren's files; not seen in game |
| Local mod titles | User confirmed; the game's own reader gave 33 of 33 right titles with the hook, 0 without |

Monster art files have not been confirmed on Windows/Proton, only simulated against `Darkest.exe`. Those of heroes were tested there later, see below.

## Next steps

See `docs/ROADMAP.md`. The superseded `stage1_append_skel.js`, `prefer_skin_group.js` and `compensate_swap.js`, which the history below mentions, were deleted on 2026-12-28; they are in Git up to `d2a0e2c`.

## Before removing a line of a hook

Many lines guard against rare cases: a file that is still loading, an entry a save built anew, a sprite whose memory is reused. On 2026-12-28, 31 of them were removed one at a time from a copy, and the tests notice 30. The exception is the check for `>` in `isSharedPath` of `hero_inplace_skins.js`: Frida does not run a hook for calls made inside it, so such paths do not get there. It stays as a precaution.

This found two faults: choosing the base skin while another skin's skeleton was still loading left that one queued, and the town hook could put back a picture of the previous save. Neither had been seen in the game.

Checked in the game on Windows/Proton afterwards: the blacksmith and the provision shop change their looks, and three rounds through all 11 crusader skins in the character panel gave each its own skeleton. Neither fault can be provoked on purpose there, so those two fixes are only shown by the tests.

A save can crash without the hooks too: one with a mod's `musketeer.info.darkest` but without the Musketeer DLC reports missing files, then "buffer too small!" (`BinaryReader::ReadString`, `0x14025164f`), and dies reading a skeleton at `0x1402507c4`. Compare with `--no-hooks --crash-log` before looking for a fault in a hook.

## Working notes

- REA analysis is slow on this 41 MB binary: prefer `search_procedures`/`search_strings`/`xrefs` over full decompiles; request `detail: "summary"` first; heavy decompiles can take minutes.
- The binary is not stripped - `nm -C -n` on the ELF is often faster than decompiling for mapping addresses to symbols.
- Keep the brief and result note updated on disk; they are the authority after any context compaction.

### Hero art files and ripostes (2026-12-26)

`frida/skin_art.js` holds everything about a skin's own art file, for heroes and monsters. It is injected into both hooks; each only handles its own kind of actor. Hero skins with an art file are found by `discover_hero_art` and sent as `hero_skins`. Tested on Linux on 2026-12-27 with the example in `mod/heroes/crusader/xelsword_futa_crusader_I/`: the user saw the replaced animation, and the log shows Smite and a riposte skill with the same id each getting their own values, without errors. A riposte playing its new animation, animations only a skin has, two heroes of one class taking turns, and Windows/Proton have not been confirmed in the game.

- `HeroCombatSkill` and `MonsterSkill` share the `ActorCombatSkill` layout, so names and offsets sit at the same place.
- **Ripostes bypass `Battle::Actor_DoSkill`.** `Battle::RiposteAttempt` sets the stance and calls `ApplyResult` itself. `UpdateStanceAnimation` reads the animation from the class's first riposte skill, `ApplyResult` reads the effects from the attack's skill. `Actor::GetRiposteSkill` would be one hook for both, but it is inlined on Windows.
- A riposte skill can have the id of a normal skill (seen in a gameplay mod), so the two are kept apart by comparing with the class's riposte skill, not by id.
- Classes are built (`CollectRaidAssets`) when a campaign loads, not on every raid. `LoadRaidAssets`/`UnloadRaidAssets` count users, and the last one out empties the class's effect handles and shared effects (`+0x240`), while skills keep what was written into them. So shared effects are added again whenever that list shrank, including the original names. Before this, monsters lost the shared effects of skins from the second raid after loading a save.
- `OverrideAtlasTextures` asks for `<skin>/anim/<name>.png` for every slot without checking that it exists. For an animation another skin added, `CreateTexture` is redirected to that skin's picture.
- Two skins can add an effect with the same name; each uses its own file.

### File names read past their end (2026-12-27)

The hooks used to read 512 bytes for every file name. A name in front of unreadable memory failed, and the file was silently left out: an effect, icon or guild header that did not follow the skin, at random and rarely (about 1 in 250 simulated runs). `text` in `targets.js` now stops at the end of the string. The tests hand over such names on purpose.

The simulated `Darkest.exe` also needs a read-only first page, as in the game. Without it the page sometimes merged with the memory before it and the hooks did not find the image.

### Random looks for props, campfire and item icons (2026-12-27)

`frida/random_variants.js`. Tested on Linux on 2026-12-27 with the traveller's tent: the user saw both variants, one with its own skeleton and one that is only a picture, also after looting it, and the log has 5 picks without errors. The user has seen the campfire variants as well. Obstacles, traps, a prop keeping its look when the party comes back, and Windows/Proton have not been confirmed. The game asks for a file and gets another path, so no loaded resource is swapped. On Windows/Proton the user saw both tents too, before and after looting (10 picks in the log, no errors).

- `Prop::SetPropTypeData` loads the prop type's file (`PropType+0x288`) and builds a sprite (`Prop+0x28`) for that one prop, so props of a kind can differ. A variant with its own skeleton replaces the path given to `new_SpineData_FromFile`. A picture alone is applied to the finished sprite with `OverrideAtlasTextures`, like a skin.
- A curio's file comes from the `Sprite Reference` column of `curios/curio_props.csv` and can belong to another curio. The hook logs each file the game asks for once, as `propFile`.
- `Area::Enter` builds an area's props anew on every visit. Looks are remembered by area, file and order within the area. If an earlier prop of the same kind is gone on a later visit, the ones after it can change.
- `Panel_DungeonView` loads both campfire pictures when a raid screen is made. That is also where looks of other areas are forgotten.
- `UI::CampaignAssets::Instance::LoadItems` loads `panels/icons_equip/<type>/inv_<type>+<id>.png` for all items. The pick is kept until it runs again.
- On Windows, `SetPropTypeData` was found by its use of `PropType+0x288` next to `LoadSpineData`, and `Area::Enter` as the function that calls `CreateProp` three times and is called once.

### An icon per stack (2026-12-27)

`item_icon_mode: per_stack` in `frida/random_variants.js`. An `Inventory::Item` has no id, and moving one builds new items, so its address says nothing.

- A tag (magic, random number) sits at `+0x30` in the 64-byte type text (`Item+0x4`, "supply"), which every copy takes in full. The game compares types by hash or `strncmp` and saves the text up to its first zero, so it never sees the tag.
- **Failed first:** the end of `previous_trinket_id` in the trinket log. The copy constructor and the assignments copy the log, but `Item(Item const*)`, used to pick up and drop a stack, does so only for trinkets. The user saw stacks change on every move; running that constructor in the frozen Linux game showed the tag gone there and kept in the type.
- `System::AddToItem` only adds the amount to the stack that is already there, so that one keeps its tag.
- The provision shop makes a new item from the item class for what is sold back (`AttemptItemSellBackProvision`, then `System::AddItem`), so the hook copies the tag over during that call. If the shop still has some, it adds to those.
- The tag is written when an item is first drawn, in `Item::GetIcon`. On return, only the `Resource*` at `+0x8` of the returned handle is replaced. The handle itself stays, because the game releases it.
- `GetIcon` is a member function that returns a struct: on Windows the item comes first and the returned handle second, on Linux the other way round.
- Confirmed in the game on Linux: stacks with their own look, also in the provision shop and while dragging, and keeping it when bought and sold back. Leaving the provision screen and coming back picks new looks, which the user likes. Not confirmed: merging two partial stacks.
- On Windows/Proton the user saw dragged stacks switch to the shared icon. `Display::GetIconTexture(Item const*)`, which draws them, is not inlined there as first noted: it is `0x1407e47e0`, called by the `Render` of the drag objects (found through their RTTI names) and by the battle trinkets. It is static, so the returned handle comes first, unlike in `GetIcon`. Hooked since; the test runs the real function, and the user confirmed dragging in the game on Windows/Proton.

### Camping skill icons (2026-12-27)

`<skin>/camping/camp_skill_<id>.png`, in `frida/hero_inplace_skins.js` (feature `camping`). Confirmed in the game on Linux and Windows/Proton on 2026-12-27: the icons follow the skin in the character panel, at camp and at the Survivalist, which refreshes while it is open because the panel next to it is drawn from the same entries.

- The icons belong to no class: `HeroDisplay::App` loads `raid/camping/skill_icons/camp_skill_%s.png` for every skill into one map, with a save. Every screen copies the handle from there and looks it up again on each draw, so unlike combat skill icons nothing has to be refreshed.
- On Windows the function that returns an icon is inlined into `Panel_Banner::ShowCamp`, so the picture behind the resource entry is swapped instead, as for the other class-wide files, just before a screen draws for one hero.
- `ShowCamp` first calls `Panel_Banner::SetCurrentHero(Hero*, unsigned int)`, on both builds. The battle screen calls it too, which is harmless. The character panel uses `ShowCampingSkillGrid(vec2, Hero*, HeroClass const*)`; on Windows the `vec2` takes an integer register, so the hero is one argument later.
- The camp screen and the character panel can show different heroes at the same time, so the icons are swapped back and forth every frame. Each skin's pictures are remembered until the game loads the icons again.
- The hero's skin is read from `Actor+0xb68`, the same on both builds.

### Skins next to a mod that replaces class skeletons (2026-12-27)

A mod that ships `heroes/<class>/anim/*.skel` changes them for every skin, so skins drawn for the original ones look scrambled. `frida/class_files.js` gives each skin the file it was drawn for. Confirmed by the user on Windows/Proton with the vestal, SnoresLewds (new skeletons) and LustiestLair (original ones) enabled together: `ll_vestal_B`, `C` and `D` took the game's 12 skeletons each, on the hero and in the panel, and the log has no errors.

- **Paths starting with `>`** skip all mods and DLC and are read from the game's folder without the `>`: `StorageManager::IO_GetFileInfo` (`0xa61ae0`, Windows `0x14024a000`). `>` + a mod's folder + path reads that one mod's file. Resources are kept by path, so both versions can be loaded at once.
- **Enabled mods and DLC features**, in lookup order: a vector at `StorageDevice+0x8` with elements of `0x210` bytes, folder text first. The same on both builds. A mod with a file list also has a `StorageDeviceArchive*` at `+0x200`. The game then asks that list and not the disk (`FindFileEntry` `0xa46a70`, Windows `0x14023b300`, on the archive's `+0x200`; the first number of the result is the file's size). A `>` path skips the list, so `listed` in `class_files.js` asks it first.
- The mod that holds a skin's picture is the first folder with it, as for the game. If that mod has the class's skeleton, it is used. Otherwise the launcher's `discover_class_files` says whose map fits most of the skin's pictures. On 128 installed skins this was clear: 12 to 15 of all pictures fit the right map, 0 to 5 the others.
- A skin is left alone when nothing fits, and when the right file is the one the game uses anyway.
- File names in a resource list are cut at 255 characters (`0x1403811f0`).
- **Effects, icons and the guild header** follow the same decision: the skin's own mod, the one it was drawn for, then mods without skins or skeletons for the class, then the game. Of 385 class effects in the installed mods, 52 are only a picture, drawn for the game's skeleton.
- For those, the game's effect is loaded under a second name (`>./heroes/...`, more `./` for the next mod), which makes it a resource of its own, and its picture is replaced: `SpineData+0x8` -> `spAtlas`, first field -> first page, page `+0x28` -> 256-byte path, handle at `+0x100` with its cached `Resource*` at `+0x108`; next page at `+0x38`. The same on both builds (`SpineDataFactory::BindAtlasDependencies` `0xc3f740`, inlined at `0x140380110` on Windows).
- Tested in the game on Windows/Proton on 2026-12-28, with SnoresLewds above LustiestLair and in an earlier run the other way round: icons and header switched in the panel, and in fights the log shows LustiestLair's pictures on the game's effects for `ll_vestal_B`, SnoresLewds' own for `vestal_G` and `vestal_J`, and the game's for `crusader_A`. No errors.
- `heroFx` in the log names each effect's file. `changed: 0` is normal at the start of a raid: `Hero::LoadAssetsInternal` (`0xf0cea0`) sets the skin and then builds the fx sprite, which so gets the skin's effects at once. It is above 0 after a skin change in the raid.
- Log messages are limited per kind (`dbg` in `hero_inplace_skins.js`). With one limit for all, browsing skins in town left nothing for the raid.
- Effect pictures are loaded as dependencies of the skeleton, not through `CreateTexture`, so hooking that does not see them.
- **Mods that clash in name follow the load order** (the user's decision): when two mods have the same skin folder or the same monster, the one higher in the mod list wins. So a personal pack can be laid over another mod that updates by itself. Do not offer the covered version as a random skin.
- Art files and monsters came later, see below.

### A mod's art file for the whole class (2026-12-29)

Reported on Windows with the packaged program: the plague doctor turned into a white shape when using Noxious Blast, wearing a skin of another mod than Workshop item 3301414652. That item's `plague_doctor.art.darkest` sends the skill to a new animation, `attack_blast0`, and Plague Grenade to `attack_blast1`. The game gives each slot one picture, `<skin>/anim/` + the file name in the `.atlas`, and a skin without that picture is drawn white.

`class_files.js` now also decides whose art file a skin uses, by the rules for effects, and `skin_art.js` applies it like a skin's own. This also brings back effects that such a file leaves out. Simulated with `tests/test_class_art.py`.

Tested in the game under Proton (2026-12-29): with mod 3301414652 above, a skin made for the game's skeletons used `attack_grenade` for Plague Grenade instead of that mod's `attack_blast1`, and looked right.

### Classes move when a save is loaded (2026-12-29)
Loading another save frees all `ActorClass` objects and makes new ones. The hero hook used to remember them (`clsByClass`, `heroClasses`), so the character panel could read and write freed memory, and a new class at an address seen before could be taken for the wrong kind. `findHeroClass` now looks in the game's own list (`HeroClasses`) every time. Do not keep an `ActorClass*` between calls without checking it there. Covered by `test_hero_skins.py`; seen once in a log (`swapErr` with `'cls': None`), the fix itself is not tested in the game yet.

### Hero effects that are only a picture (2026-12-30)
The game draws an effect with the picture next to its `.atlas`, never one from the skin's folder, so a skin used to need copies of the class's `.skel` and `.atlas`. Now `discover_class_files` lists such pictures (`lone`) with whose skeleton they fit, by size within 1%, and `findLone` in `class_files.js` loads that skeleton once more under a path of its own and `paint`s it with the skin's picture. The path differs only in its number of `./`: before `heroes/` and after it (at least one there, which keeps it apart from the copies `findShared` makes). Pictures that fit nothing are left out, and the class's effect is shown.

Two layouts with the same picture size cannot be told apart.

Tested in the game under Proton (2026-12-30): `hazu_crusader_D`, which has five pictures and no skeletons, got all five effects by the log, and the user cast Battle Heal with it and with `xelsword_crusader_A`, which has its own skeletons. No hook errors.

### Monsters next to a mod that replaces their look (2026-12-30)
Reported by the user: a shambler skin of pictures only, drawn for the game's skeletons, was scrambled because another mod held `monsters/shambler/anim/` for the whole class. `monster_multiskin.js` now asks `class_files.js` like the hero hook does, for skeletons, effects (also those that are only a picture) and art files. The launcher sends it `discover_class_files(game_dir, "monsters")`.

- Monsters have one art file per variant, `monsters/siren/siren_A/siren_A.art.darkest`. The variant's name is at `ActorClass+0x8` (`ActorClass.variant`), read from `MonsterClass::CreateVariant` on both builds (`0xdb4b60`, Windows at `0x1404d88a2`). The class name at `+0x48` is that name without its last two characters.
- An art file that is used instead of the class's also brings its `defending_area_pos_offset`, for heroes too.
- A monster is dressed once, when it appears. An effect whose picture is still loading then keeps the class's look (`waiting` in the log); heroes never needed a second try in the game.
- A class-wide look is not one of the random skins: once a monster has any skin, only skins are picked.

Simulated with `tests/test_monster_class_files.py`. In the game under Proton it ran without errors with the cultists (2026-12-30), but nobody confirmed the looks.

### The launcher and Proton (2026-12-31)

- The gadget listens on a port of this computer, and whoever can talk to it can run code in the game. The launcher makes a new token at each start and writes it to the gadget's config file, which only the player can read. A web page is refused by its origin. The launcher only shows the token to ports of the player's own processes that have the gadget loaded (`gadget_ports`), and waits 5 seconds for an answer: a process that forked can hold a port without answering.
- The game's version is checked before Proton starts. An unknown one starts without the gadget.
- The game runs in a session of its own: closing the launcher's window (SIGHUP) leaves it open, Ctrl+C ends it.
- Two mods can have a skin folder of the same name. The launcher sends the art of both, each with its mod, and `uses` in `class_files.js` picks the one whose files the game takes.

Tested with `tests/test_proton_launch.py` and `tests/test_monster_art.py`.

In the game under Proton (2026-12-31, by its log, looks not confirmed): the launcher started and hooked the game with the new login and port search. All three test crusaders were switched through without errors: A and B got all 14 own skeletons and went back to the base ones, B also its 9 effects, header and camping icons, and C the class's skeleton for its one picture effect. B's riposte got the art of `riposte_skill` `smite`. Two arbalist fights, the nomad wagon's switch button 12 times, the activity log and the stage coach also ran without errors. Not in that log: a normal Smite by B, two mods with the same skin, `once_per_visit`, the stage coach's switch button, closing the window and Ctrl+C.
