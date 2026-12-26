# DDMultiSkins

Multi-skin support for Darkest Dungeon (2016, Red Hook Studios) with **per-skin Spine skeletons** - skins can ship their own `.skel`/`.atlas` instead of being limited to texture swaps.

Status: **prototype works for hero and monster skins** (native Linux build, Frida hooks). Hero skins use their own skeleton per animation slot when they ship one, base skeleton otherwise, surviving save reloads and palette changes, in the world and in the character-panel preview. Monster instances select among multiple skins with per-skin skeletons rebuilt in place at spawn.

## The problem

In shipped DD1:

- A skin (`heroes/<class>/<name>_<letter>/`) is only a set of textures. The engine calls `SpineSprite::OverrideAtlasTextures` with `<skin>/anim/`, so every skin must share the class skeleton and atlas.
- Monster classes have **zero** skin entries; `Monster::SetMonsterClass` always calls `Actor::SetColourVariation(0)`. The `_A/_B/_C` monster folders are separate `MonsterClass` definitions, not skins.
- The embedded Spine runtime supports multiple skins per `.skel`, but the game never calls `spSkeleton_setSkinByName`.

## Features
- Heroes can provide their own `animations`, `fx`, `guild_header.png`, `skill icons`, and `equipment icons`, in addition to their skins and portrait.
- Monsters can now procure a random skin, which may come with their own `animations` and `fx`.
- Town NPCs and the provision NPC can use variant character art, re-rolled on building entry by default (`settings.json` also offers once per visit or on every activation).

### Legacy Skin Support
Certain files in said features are able to fall back to the original path as needed, such as using the base game's animations or guild headers.
Older skin packs are still supported, but do not try to mix them with packs that rely on this launcher.

## How the prototype works

Three Frida hooks against the game process:

1. `frida/hero_inplace_skins.js` - at `Actor::SetColourVariation` (which covers asset load, save restore and every palette click), rebuild each existing `SpineSprite` state slot in place: if the selected skin ships `<skin>/anim/<same basename>.skel`, swap in that SpineData with a fresh skeleton/animation state; otherwise restore the base SpineData. No states are added, removed or reordered, so the game's own active-state bookkeeping stays valid. The character-panel preview sprite is handled the same way at `SpineSprite::OverrideAtlasTextures`, with the base root-bone scale copied over once (the panel does not apply the combat flip).
2. `frida/monster_multiskin.js` - at `Monster::SetMonsterClass`, append mod skin roots to `MonsterClass+0x600`, pick a skin index for the instance, rebuild that skin's SpineData states in place at spawn, and redirect `fx/` SpineData paths and resources when the skin ships its own effects.
3. `frida/town_npc_randomizer.js` - swaps building and provision NPC character textures to a randomly chosen variant folder on entry.

Earlier approaches (`stage1_append_skel.js`, `prefer_skin_group.js`, `compensate_swap.js`) are kept for reference but are no longer loaded by the launcher.

## Layout

- `mod/` - the prototype mod (`ZZPrototype`), symlinked into the game's `mods/` folder. Contains extra crusader skins and monster skins.
- `frida/hero_inplace_skins.js`, `frida/monster_multiskin.js`, `frida/town_npc_randomizer.js` - the active hooks.
- `frida/stage1_append_skel.js`, `frida/prefer_skin_group.js`, `frida/compensate_swap.js` - earlier approaches, kept for reference (not loaded).
- `frida/research/` - read-only probes used to map the engine (skin list, SpineData states, root bones, activation).
- `docs/ROADMAP.md` - roadmap of remaining work.
- `docs/re-brief.md` - scope, target, boundary, done criteria.
- `docs/re-result-note.md` - claims with coordinates and Evidence IDs.
- `docs/re-evidence/` - exported REA evidence bundle.

## Target

- Game: Darkest Dungeon 1, Steam app 262060, Linux native build `_linux/darkest.bin.x86_64`
- SHA-256: `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09`
- Analysis: REA 7.1.0 with Hopper Disassembler; runtime hooks via Frida

## Settings

`settings.json` documents every option with its valid values and a short description (also printed by `launch_dd.py` on startup). Machine-specific overrides — such as `game_path` when auto-detection cannot find your Steam install — go in the git-ignored `settings.local.json` (see `settings.local.json.example`).

Windows/Proton (`Darkest.exe`) is **partially supported**: `mod/` loads normally, `launch_dd.py` preloads Frida's Linux Gadget into the Wine process for hook injection, and hooks are enabled per-target in `frida/targets.json`. Town NPC art and per-skin hero skeletons (actors and character panel) work in-game; hero fx/icons/guild headers and the monster hook are not enabled yet.

## Testing

1. Mount `mod/` as `mods/ZZPrototype` (already symlinked on this machine).
2. Close any running game instance, then launch from this repo so the hooks load before the game starts:

   ```bash
   python3 launch_dd.py              # spawn the game under Frida with all hooks
   python3 launch_dd.py --attach PID # or attach to an already running game
   ```

   Requires `frida` for Python (`python3 -m pip install --user frida`).
3. Load a save, open a crusader's character panel and cycle the palette: skin H carries its own skeleton set, other skins fall back to the base skeleton.
