# DDMultiSkins

Multi-skin support for Darkest Dungeon (2016, Red Hook Studios) with **per-skin Spine skeletons** - skins can ship their own `.skel`/`.atlas` instead of being limited to texture swaps.

Status: **prototype works for hero skins** (native Linux build, Frida hooks): each skin uses its own skeleton for idle and walk when it ships one, base skeleton otherwise, without affecting other heroes. Known gap: Xelsword's character-panel preview is vertically flipped (root-bone `-1` scale; the panel does not apply the combat flip). Monster multi-skin is designed but not yet implemented.

## The problem

In shipped DD1:

- A skin (`heroes/<class>/<name>_<letter>/`) is only a set of textures. The engine calls `SpineSprite::OverrideAtlasTextures` with `<skin>/anim/`, so every skin must share the class skeleton and atlas.
- Monster classes have **zero** skin entries; `Monster::SetMonsterClass` always calls `Actor::SetColourVariation(0)`. The `_A/_B/_C` monster folders are separate `MonsterClass` definitions, not skins.
- The embedded Spine runtime supports multiple skins per `.skel`, but the game never calls `spSkeleton_setSkinByName`.

## How the prototype works

Two Frida hooks against the game process:

1. `frida/stage1_append_skel.js` - at `ActorClass::CollectRaidAssets`, append each skin-local `<skin>/anim/*.skel` path to the class skeleton path list (`ActorClass+0x5d0`). The game's own loader then loads them.
2. `frida/compensate_swap.js` - when a skin with its own skeleton is selected, find its `PerSpineDataState` in the `SpineSprite` state list, move it to the front, and copy the base skeleton's root-bone scale bytes over it (the UI panel does not apply the combat flip). When another skin is selected: restore the saved root bytes and move the base state back to the front.

Verified behavior in the character panel: each skin uses its own skeleton when it ships one, the default skeleton otherwise, and nothing leaks between skins.

## Layout

- `mod/` - the prototype mod (`ZZPrototype`), symlinked into the game's `mods/` folder. Contains extra crusader skins and `zz_crusader_H`, a skin that ships its own skeleton set.
- `frida/` - the two prototype hooks.
- `frida/research/` - read-only probes used to map the engine (skin list, SpineData states, root bones, activation).
- `docs/re-brief.md` - scope, target, boundary, done criteria.
- `docs/re-result-note.md` - claims with coordinates and Evidence IDs.
- `docs/re-evidence/` - exported REA evidence bundle.

## Target

- Game: Darkest Dungeon 1, Steam app 262060, Linux native build `_linux/darkest.bin.x86_64`
- SHA-256: `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09`
- Analysis: REA 7.1.0 with Hopper Disassembler; runtime hooks via Frida

## Testing

1. Mount `mod/` as `mods/ZZPrototype` (already symlinked on this machine).
2. Close any running game instance, then launch from this repo so the hooks load before the game starts:

   ```bash
   python3 launch_dd.py              # spawn the game under Frida with both hooks
   python3 launch_dd.py --attach PID # or attach to an already running game
   ```

   Requires `frida` for Python (`python3 -m pip install --user frida`).
3. Load a save, open a crusader's character panel and cycle the palette: skin H carries its own skeleton set, other skins fall back to the base skeleton.

## Roadmap

- [ ] Persist the hooks as a single loader script with automatic session setup.
- [ ] Monster multi-skin: populate `MonsterClass+0x600` and select a per-instance variation instead of the hardcoded 0.
- [ ] Handle more than one skin with a custom skeleton, and skeletons with animation sets that differ from the base.
- [ ] Test in combat (actor sprites hold one state per `.skel`).
- [ ] Port to the Windows/Proton build.
