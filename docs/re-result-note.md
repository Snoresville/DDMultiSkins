# RE result note: Darkest Dungeon skins, skeletons and mod support

Target: `_linux/darkest.bin.x86_64`, SHA-256 `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09`
Date: 2026-12-21
Provider: Hopper Disassembler (REA 7.1.0)
Evidence bundle: `agents/re-evidence/darkest-dd-skins-2026-12-21` (146 records, 2,016,288 bytes)

All claims below are static-analysis observations from the shipped binary plus the shipped data files. No runtime was observed.

## 1. Extent of mod support

| Claim | Coordinate | Evidence ID |
|---|---|---|
| Local mods are folders under `mods/` containing `project.xml` (or `project.json`); the game scans `mods/.*/%s` for it, then loads the mod's file manifest and project parameters. | `DefaultUserServices::InitializeLocalUserGeneratedContent` @ `0xc4ccb0`; strings `0x1825b2a` (`mods/.*/%s`), `0x1825b3b` (`mods/%s/`) | `ev_8ae376469f39b35e46cb530f8ab3db289cb040266510a11bccf62cf5754fd7d5`, `ev_ed91789f746a2acbb7ec4b850453095befcba984b3d3441c61fbab62adb2feba`, `ev_ff366b5448448161962c6df613f346e241b5199195234e49b08e1934fb16fc42` |
| The manifest is a text file of relative paths; `project.xml`/`project.json` is parsed by `UGCProjectMetadata` ("Couldn't find <project> root node"). | `AdditionalGameContent::LoadFileList` @ `0xc4c8a0`; `UserGeneratedContent::LoadProjectParameters` @ `0xc51d60`; `UGCProjectMetadata::ReadXMLFile` @ `0xc505c0` | `ev_56d9de693dea63151addceb977c4ea1244ae5824afc1ddf507c87f59fea3e628`, `ev_14faaaeb1ff1d2b9ddd1aa5c0af3d7c077cf308d9a20bae61a00410478a1d186`, `ev_5c2bb33fe9b4b0bc07c50fdae1073f0384dc3026af998fe2909ecd58de6d0a82` |
| Mods are enabled per save/profile (`ProfileGameFile::GetUGCIdList`), with a `-mod_profile` JSON override (`mods[]` of `{name, source}`). | `Darkest::SetupUserGeneratedContent` @ `0xcbb130`; `Darkest::IsModLoadoutOverrideValid` @ `0xca9070`; `Darkest::ApplyModLoadoutOverride` @ `0xcba5c0` | `ev_74462b751d6f01290d9bd4cbabc2c7627aa1f00c571cec256e30079b262489f6`, `ev_42597da1cd9e8c1fd2c5b682605340ec90bde7953e24fac12bea5330a3e9e53c`, `ev_ce28a48079e1ae0106f0d24bc1d6a49d5fe66da376c304887cde97b89c48bf70` |
| Every enabled mod's root folder is added as an alternate folder on the main storage mount (`StorageManager::AddStorageMountAlternateFolder(1, root)`), appended to the device's alternate-root list. | `Darkest::SetupUserGeneratedContent` @ `0xcbb130`; `StorageDevice::AddAlternateRootDirectory` @ `0xa45d50`; `StorageManager::IO_AddAlternateDirectory` @ `0xa62e50` | `ev_74462b751d6f01290d9bd4cbabc2c7627aa1f00c571cec256e30079b262489f6`, `ev_0130039c2bd3494757e0b718dacfdd54c672f908a46054bbde733e1a14262b3d`, `ev_437ba1846ee9fe043ab29f87147c799bc227885fa8c18971bfbc39d733bc4509` |
| File lookup checks the alternate roots before the base game path; the first alternate root (first listed mod) that contains the file wins. | `StorageManager::IO_GetFileInfo` @ `0xa61ae0`; `StorageManager::FindFileRelativePath` @ `0xa601f0` | `ev_31e8ac437c91eac76443e08692e098ca1876901fa1e1dde4a0f5f2427c6257d4`, `ev_b473d1599ec9f4aed9aba1762a4fa15c3fd131c0b303b938519efc2238b6281b` |

Consequence (derived): a mod can override or add **any file by relative path** - `.darkest` data, `.json`, `.skel`, `.atlas`, `.png`, localization, audio - and can add new hero/monster/dungeon definitions referenced by data. There is even a dedicated hero override hook, `heroes/%s/%s.override.darkest` (string `0x18390b3`). Mods cannot change engine code or behavior. Steam Workshop UGC is also integrated (`SteamUserServices::InitializeSteamUserGeneratedContent` @ `0x120d780`).

## 2. Can monsters use multiple skins?

**Answer: no, not per monster instance in the shipped engine.**

| Claim | Coordinate | Evidence ID |
|---|---|---|
| Monster appearance variants are separate `MonsterClass` definitions, each loaded from `monsters/<base>/<variant>/<variant>.info.darkest` and `.art.darkest`; `MonsterClass::CreateVariant` builds them by name. On disk `brigand_cutthroat_A/_B/_C` each have their own `.info.darkest`, `.art.darkest` and `tint.png`. | `MonsterClass::CreateVariant` @ `0xdb4b60`; strings `0x1839eca`, `0x1839ee9`; `MonsterClass::CreateVariantFromHeroes` @ `0xdb4d80` | `ev_dab222b38a472838e3d2e0e6e3298953ea2ed7d06459c48fd0f826c3abd873f6`, `ev_27b116a90b3729770a4dc0e36127475d3d7a9f523937ceb5c388f7b5e04c2441`, `ev_993924c47558eb2c24c7a40f77c6793a4b11ec78b0341ef8cae216f19190902d` |
| A variant can have a tint texture `%s/%s/%s/tint.png`, loaded in the shared actor asset collection. | `ActorClass::CollectRaidAssets` @ `0xd82600`; string `0x18377c5` | `ev_3142c646b510c7f697665a04f4845552d38a86d3d86ca9a6c1f4ee202936cdda`, `ev_caf5963d89935782b2234a42d19daac0116265f9616d28af15d6f6b7a929c968` |
| When a monster class is set, the engine calls `Actor::SetColourVariation` with index **0**, hardcoded (`xor esi, esi`), guarded by one class flag. There is no monster skin selector. | `Monster::SetMonsterClass` @ `0xf3cae0`, call site `0xf3d295` | `ev_8689d125e3674788cb30d50a20c19fc89e1f750a3843bb888011a81ab7f4fa4a`, `ev_d2090b82829741cb25eded9e67ee0b5706cecbf412061e5d17acff1e6e1ca773` |
| The palette/skin cycle UI exists only for heroes. | `UI::Panel::CharacterDisplay::ShowCharacterPaletteButton` @ `0x11bb5e0` | `ev_45d1ea2f6023e2dd31d03a4984891e14ad4ae491aaec45fd02f67dbdd30dfca7` |

So a mod can add more monster classes/variants (new definitions, new tint, even new skeletons by overriding the base anim files), but one monster cannot switch among several skins without engine changes. (`MonsterClass` does parse a `.variation_count` field at `0xdb6e8c`, but it lands in an ambience/audio block at `+0x10fc`; it is not established as a visual skin count - `ev_0f962378dae7b9136bbef59cc0b12e6a304cfba80e6356592fcd3d56b7499708`.)

## 3. Can hero skins each serve their own skeleton file?

**Answer: no. Hero skins are texture overrides over one shared skeleton/atlas set.**

| Claim | Coordinate | Evidence ID |
|---|---|---|
| Skin selection calls `ActorClass::GetColourVariationPath(index)`, formats `"%sanim/"`, then calls `SpineSprite::OverrideAtlasTextures` - it never loads a Spine skeleton. | `Actor::SetColourVariation` @ `0xd70670`; string `0x1836627` | `ev_07b853a9bd37857299239150c6ced44a15a8c862408faebcc4ff112c092e02e7`, `ev_f2967d4865bb88536aeea343f2dc3d8e34e3c3012f89aa34bf1cb6eca12c5df5` |
| `OverrideAtlasTextures` only reloads atlas page textures as `"%s%s"` (passed directory + texture basename). | `SpineSprite::OverrideAtlasTextures` @ `0xa76650`; format string `0x1884ef3` | `ev_472d98559e6beaa5621f8a64b5b98b4f568d957c3a84e3d1d0cc871237f014e3`, `ev_2088baf5abffc3b803957d32ea3b0eb9478e15a776117def11076d676dbb891f` |
| The skin path array is indexed dynamically: count = `(end-begin)/512`, path = `begin + index*512`. The palette button cycles `index+1` modulo the count. | `ActorClass::GetColourVariationCount` @ `0xd840d0`; `ActorClass::GetColourVariationPath` @ `0xd840f0`; palette lambda @ `0x11cda90` | `ev_2fe41291d6f038bd2629287bf7e5eb02a25266eef727e64f8d8f7f5d75065081`, `ev_bebd26811de2b979570f862b5d805bc298cab4c38619691625977295757df41a`, `ev_47ea31a59403c402d2d394c7e3b042033dbbeb6e2dcaf794fe8db70ab800b729` |
| On disk, all 15 hero classes have exactly four skin folders (`_A`..`_D`) and they contain **only** `.png` files; every `.skel`/`.atlas` in the hero tree is under the base `<hero>/anim/`. (Filesystem observation, `heroes/<hero>/<hero>_[A-D]/`) | path coordinate | - |
| The embedded Spine runtime supports multiple skins inside one `.skel` (`SpineDataBinaryLoader::ReadSkins`), but the game never calls the skin-switch API: xrefs to `spSkeleton_setSkinByName` and `spSkeleton_setSkin` are empty. | `SpineDataBinaryLoader::ReadSkins` @ `0xa6e210`; `spSkeleton_setSkinByName` @ `0x124faa0`; `spSkeleton_setSkin` @ `0x124fb50` | `ev_deff694b3f2a51ce6225ff40510d930a0a8684c2e02c17a9fa96cfd62cd9aac0`, `ev_27fdc39405d5167dd1066a1113f1a7b28ed7f864822f0a410e9a436d655fb9d6`, `ev_0363123464689cb88244cce5dff5089da90d46bbc88c3b6e80c50fe6c420f03f` |

The skin folder convention is `heroes/<class>/<class>_<letter>/anim/` (string `0x186136d`, `ev_61616d90a187162fa84839d6aeb20e0d60a10b0b4dca67552b9c422bbf1bf8c8`); it is referenced from `RaidResultsUI::Screen::PrestigeAnim::HeroData::Init(uint, char)` @ `0x11490e0` (`ev_d78df80bf7a4db96fe5d52cbdd3a173bd514ac1af78331755ae231ecfd63294e`). Even if a mod shipped a `.skel` inside a skin folder, the skin path only ever reaches `OverrideAtlasTextures`, so it would not be loaded for that skin.

## 4. Feasibility verdict for the mod idea

- **As a pure data mod: partial.** A mod can add new hero/monster classes, new variants, new dungeons and override shared `.skel`/`.atlas`/`.png` files by path. It cannot give one character several independently-skeletoned skins, nor give a monster a skin selector, because those are engine behaviors.
- **Both requested features need engine-level changes** (or an injection/loader mod that patches behavior). The good news from the binary: the underlying capability largely exists - the Spine runtime supports multiple skins per skeleton, and `SpineSprite` already supports holding several `SpineData` (vector constructor @ `0xa73860`, `SpineSprite::AddSpineData` @ `0xa73100`), with `ActorClass::LoadRaidAssets` @ `0xd80430` loading a SpineData per path into a per-class vector (`ev_4e71f23bd39698750a434f1d29c8e573aba572121c28be98c08463c63a302230`). What is missing is selection logic: key a SpineData set to each skin index and switch skeletons/skins when the palette or monster variant changes.
- The hero palette UI already cycles over a dynamic count, so extending the variation path list is the natural hook for "skin = own skeleton".

## Prototype progress (added 2026-12-23)

- Extra hero skins are discovered from a mounted mod when the folder follows the `<class>/<name>_<single uppercase letter>/` convention and contains the usual skin payload (`anim/*.png` plus `<class>_portrait_roster.png`). Demonstrated with `mods/ZZPrototype/heroes/crusader/zz_crusader_E/` - the crusader's palette gained the extra red-tinted skin in the running game.
- A skin folder named without the `_<letter>` suffix (`zz_test_skin`) was registered by the mod system but never picked up as a skin. Observation from the running game.
- Still open: per-skin skeleton (the engine only calls `SpineSprite::OverrideAtlasTextures` for a skin) and a per-instance monster skin selector (`Actor::SetColourVariation(0)` is hardcoded in `Monster::SetMonsterClass`).

## Runtime observations (native Linux build, Frida, 2026-12-23)

- With `ZZPrototype` mounted, the crusader's skin list is 10 entries in this order: `crusader_A`, `crusader_B`, `crusader_C`, `crusader_D`, `zz_crusader_E`, `zz_crusader_H`, `zz_ll_crusader_A`, `zz_ll_crusader_B`, `zz_snores_crusader_F`, `zz_snores_crusader_G` (each stored with a trailing `//`). Frida attach to `_linux/darkest.bin.x86_64`.
- `SpineSprite::OverrideAtlasTextures` is called with `<skin root>/anim/` for every palette change. The display `SpineSprite` holds one `PerSpineDataState`, and its SpineData pointer is identical for all skins - including `zz_crusader_H`, which ships 14 of its own `.skel`/`.atlas` files. Runtime observation: skin-local skeletons are never loaded.
- Monster classes hold zero skin-path entries; `Monster::SetMonsterClass` calls `Actor::SetColourVariation(0)` (static evidence).
- Stage 1 prototype (Frida, native Linux): at `ActorClass::CollectRaidAssets` the crusader class skeleton list was extended from 14 to 28 entries by appending `heroes/crusader/zz_crusader_H/anim/*.skel` (skin-local skeletons from the Xelsword Replacer set). The game accepted the modified vector; selecting the matching skin currently renders mismatched base-skeleton + skin textures, which is the gap stage 2 (SpineData selection) must close.

- Stage 2 prototype (Frida, native Linux): selecting a skin that ships its own skeleton moves that `PerSpineDataState` to the front of the `SpineSprite` list and compensates the root-bone scale bytes copied from the base skeleton; leaving the skin restores the saved bytes and the base state. Observed cycle in the live game: `compensated` x2, `rootRestored` x2, `baseFront` x2. User-verified: each skin uses its own skeleton when shipped, default otherwise, with no leakage between skins.
- The Xelsword crusader skeleton's root bone carries `-1` scale fields (offsets 0x44/0x48) where the base skeleton has `0`/`+1`; this is why it renders upside down in the character panel until compensated.

- In-dungeon behavior (user-observed): with the H state left in front, other skins display H's idle skeleton, while the Xelsword skin falls back to the base skeleton as soon as the character moves. This follows from `SpineSprite::SetAnimation` searching states in vector order by animation name: a skin's skeleton is used for any animation it provides, and missing animations (e.g. movement) resolve to the base skeleton. Skeleton choice is therefore per animation lookup, not per skin.
- Restarting the game is not required to observe hook changes (scripts reload into a live session); it is only required for class-load hooks (stage 1), because hero classes are cached once created. The earlier upside-down back-and-forth was not caused by a stale game state - the swap/restore logic and the H root-bone `-1` scale were the actual causes.

- Final prototype state (v8, 2026-12-23): per-skin skeletons resolve correctly for idle and walk (combat sprite seeded 14 skin skeletons on first Xelsword selection; base idle suppressed 28 times; Highwayman/Vestal unaffected). Remaining defects: the skin switch does not force an immediate animation rebind (`SpineSprite::SetAnimation` is a no-op when the requested animation is already current), and the character-panel preview of Xelsword is vertically flipped (root-bone `-1` scale; the panel does not apply the combat flip).

- Monster multi-skin (Frida, native Linux, 2026-12-23): all 383 shipped `MonsterClass` objects have an empty skin list at `+0x600`. Appending mod skin roots at runtime (0 -> 3 for `skeleton_common`) and calling `Actor::SetColourVariation(index)` per spawned instance produced the expected random tint selection: applied indices 1, 2, 2 across three spawns, matching the magenta/yellow/yellow skeletons observed by the user.

- Rebind fix (2026-12-23): after a skin change, clearing the sprite's stored current-animation pointer, re-running `SpineSprite::SetAnimation` and then `SpineSprite::Update(0)` makes the new skin's idle appear immediately. Validation records (400-capped, `{m:"validate", anim, sel, chosenH, hHas, ok}`) show `ok: true` for both directions, including `idle` with `sel: true, chosenH: true, hHas: true`. The final `Update(0)` was required because the UI display sprite is not updated every frame.

## Unresolved / not established

- Exactly what populates `ActorClass+0x600` in the shipped build. `ActorClass::CollectRaidAssets` builds entries from matched animation files and appends `"/"` (`0xd82e53`, `ev_23ba323b422645f7c021f6fcb55438bd03bf4b7f826ac0138d1b048eb0442804`); whether adding a new skin folder automatically extends the palette count is not established statically.
- Whether the multi-SpineData `SpineSprite` API is actually used anywhere in shipped gameplay code (the xref scan was aborted; not established).
- `.variation_count` on monsters: not established as a visual skin count.
