# RE brief: Darkest Dungeon mod support for multi-skin monsters and per-skin hero skeletons

Status: confirmed
Created: 2026-12-21
Last updated: 2026-12-21

Scope amendment 2026-12-21: the user asked the agent to build the mod, not only answer. Success changes from answer to artifact (prototype patch, Linux, runtime testing approved). Question and target are unchanged.

## Question

We are determining how Darkest Dungeon loads skins and skeleton files for heroes and monsters because it decides whether a mod can give monsters multiple skins and let each hero skin use its own skeleton.

Confirmed: 2026-12-21

## Target

| Artifact | Path | SHA-256 | Version | Provenance |
|---|---|---|---|---|
| Linux game executable | `_linux/darkest.bin.x86_64` | `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09` | Steam app 262060, DD1 (all DLC present) | User's Steam copy |
| Windows debug-build executable | `__build/x64_Debug/Darkest.exe` | `8eea00937ebca66f3a97425fa62c73e6016bb2b323c88090de14e49a82f0b112` | same install | User's Steam copy |
| Game data tree | `.` (`heroes/`, `monsters/`, `mods/`, `scripts/`, `shared/`, `raid/`, `dlc/`) | n/a (directory) | same install | User's Steam copy |

Owner / authorization: user owns this copy; analysis is read-only on the shipped files.
Confirmed: 2026-12-21

## Lay of the land

| Path | Format | Size | Role | Prior notes / evidence |
|---|---|---|---|---|
| `_linux/darkest.bin.x86_64` | ELF 64-bit x86-64, not stripped | 41,483,352 B | Game logic / engine | Links SDL2, OpenGL, FMOD, Steam API; custom C++ engine |
| `__build/x64_Debug/Darkest.exe` | PE32+ x86-64 | 98,364,928 B | Windows debug build | Same install; possibly richer symbols for comparison |
| `mods/` | Directory | 172,822 B (one PNG) | Mod root | Only `preview_icon.png`; no mods installed |
| `heroes/` | 15 class dirs | ~ | Hero data + art | Each class has `anim/<class>.sprite.<anim>.skel/.atlas/.png`, skin dirs `<class>_A`..`_D` containing only PNG overrides, plus `<class>.info.darkest` / `<class>.art.darkest` |
| `monsters/` | 101 monster dirs | ~ | Monster data + art | Variants are subdirs such as `brigand_cutthroat_A/_B/_C`, each with its own `.info.darkest`, `.art.darkest`, `tint.png`; base `anim/` has the skeleton/atlas/PNG |
| `scripts/`, `shared/`, `raid/`, `campaign/`, `dungeons/` | `.darkest` / `.json` | ~ | Gameplay data | JSON-like data consumed by the engine |
| `dlc/` | 3 DLC dirs | ~ | Crimson Court, Shieldbreaker, Color of Madness | 580100, 702540, 735730 |

Existing docs: none found in the install for modding.
Existing REA evidence: none (fresh session).
Confirmed: 2026-12-21

## Foundation

Knowledge inside the artifact, documented before hypothesis testing:

- [ ] Entry points and call graph
- [ ] Modules and data flow
- [ ] Glossary of structures, states, protocols

## Hypotheses

1. Skins are texture-only overrides: the engine recognizes `<unit>_A`..`_D` folders as alternate PNGs for one shared skeleton/atlas, so a skin that ships a different bone structure cannot be used. | Cheapest check: locate skin-path construction and skin-index loading in the binary (symbols/strings such as `skin`, `_A`, atlas/skeleton loading), and compare skin folder contents. | Status: open
2. Monsters have no per-monster skin-index concept: the `_A/_B/_C` monster variants are separate monster definitions selected by encounter/ID, not alternate skins of one monster. | Cheapest check: locate monster definition loading and any skin field in monster `.info`/`.art` parsing; compare hero vs monster skin handling in the binary. | Status: open
3. Mods work by path-based file override/merge (project manifest + virtual paths), so a mod can add new skeletons and new monster definitions but true multi-skin / per-skin-skeleton behavior needs engine support or data-level duplication. | Cheapest check: locate mod loading and manifest parsing in the binary; inspect path resolution and override semantics. | Status: open

## Boundary

In scope: mod loading and file-override semantics; skin selection and skeleton/atlas loading for heroes and monsters; what the shipped engine supports vs. what a mod can add.
Out of scope: modifying game files, building or running the mod, balance/content changes, DLC story content.
Runtime: declared - run the installed Linux game on this host under instrumentation (Frida via REA or an equivalent local harness) to observe skin/skeleton selection; may start the game process and attach, read-only, with user approval. Patch testing may modify copies of shipped files under /tmp/opencode, never the Steam install in place.
Confirmed: 2026-12-21

## Definition of done

Success is: both

- [x] Explain the extent of Darkest Dungeon mod support (what a mod can override or add) with a coordinate per claim.
- [x] Answer whether monsters can use multiple skins, with a coordinate and REA Evidence ID.
- [x] Answer whether hero skins can each ship their own skeleton file, with a coordinate and REA Evidence ID.
- [x] Give a feasibility verdict for the mod idea, listing what needs engine changes vs. data-level workarounds.
- [x] Write a result note mapping every claim to a coordinate and Evidence ID.
- [x] Demonstrate extra hero skins from a mod (data-level): `mods/ZZPrototype/heroes/crusader/zz_crusader_E/` appears in the crusader palette. (Recorded in the result note.)
- [ ] Prototype (Linux): a runtime hook/patch that lets a hero skin select its own SpineData set (skeleton + atlas) instead of only atlas textures.
- [ ] Prototype (Linux): a runtime hook/patch that lets a monster instance select among multiple skin/SpineData sets.
- [ ] Reproduce the prototype on this install and record the commands, patch sites and observed output.
- [ ] Package the prototype (patch tool/scripts + notes) under `agents/prototype/` and update the result note.

Coordinate types: address | offset | symbol | path:line | request number | REA Evidence ID

## Evidence checkpoint

Export path: agents/re-evidence/darkest-dd-skins-2026-12-21
Target digest at export: 3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09
Exported: 2026-12-21 (146 records, 2,016,288 bytes)

## Result note

| Claim | Coordinate | Evidence ID | Confidence |
|---|---|---|---|
| | | | |

Final answer or artifact path: `agents/re-result-note.md`
Unresolved questions: exact population of `ActorClass+0x600`; whether multi-SpineData `SpineSprite` API is used in gameplay; whether monster `.variation_count` is visual.
Result note path: `agents/re-result-note.md`

## Handoff prompt

> reverse-engineer-anything: use target `/home/snoresville/.local/share/Steam/steamapps/common/DarkestDungeon/_linux/darkest.bin.x86_64` (SHA-256 `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09`).
> Answer this question: how does Darkest Dungeon load skins and skeleton files for heroes and monsters, and can a mod give monsters multiple skins and let each hero skin use its own skeleton?
> Hypotheses to test: (1) skins are texture-only overrides over one shared skeleton; (2) monsters have no per-monster skin index, variants are separate definitions; (3) mods are path-based overrides, so both ideas need engine changes or data-level duplication.
> Boundary: static analysis of the shipped game files.
> Done when: mod support extent explained; multi-skin monster and per-skin skeleton answered with coordinates and Evidence IDs; feasibility verdict given.
> Brief: `/home/snoresville/.local/share/Steam/steamapps/common/DarkestDungeon/agents/re-brief.md`.
