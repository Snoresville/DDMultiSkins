# Animations Unbound

![Preview of skins with their own skeletons and animations](previews/preview0.gif)

![Second preview of skins with their own skeletons and animations](previews/preview1.gif)

*One class, many skeletons.*

Skins for Darkest Dungeon (2016, Red Hook Studios) with **their own Spine skeletons and animations** - multiple skins can be used per target, each allowed to ship their own `.skel`/`.atlas`, instead of being limited to texture swaps.

## The problem

When creating a large compilation of skins, a hard limitation forms based on what valid skins it can contain due to animations modded skins may or may not have, preventing it from truly having a large realm of various skins randomly tailored to every playthrough. This causes some users to use alternate programs to cope with differently animated skins by stitching skeletons together, though too much time will be lost in continuous iterations.

The lack of allowed variety when it comes to the skins of monsters and curios can also devalue the novelty of gameplay too quickly for repeat encounters, or cause frustration in decision over which to use.

## Download
### On GitHub

The releases on GitHub hold a program with everything inside: nothing to install, not even Python. Unpack the one for your system and read its `README.txt`:

- **windows**: for the game on Windows
- **linux**: for the Linux version, and the Windows version with Proton
- **prototype**: optional, a mod with simple drawings of our own to see every feature with. Unpack it into the game's `mods/` folder and enable it in your save

Run the executable; normally it will run Darkest Dungeon.

It keeps its settings and log in `%LOCALAPPDATA%\DDAnimationsUnbound` (Windows) or `~/.local/share/DDAnimationsUnbound` (Linux). It fits one version of the game: after a game update, it starts the game without the hooks until there is a new release.

### Source

This repository may also be downloaded, started with `python3 launch_dd.py` at the root. Python 3.9 or newer is required here.

## Before you start

- **On Steam**: if your Darkest Dungeon copy is on Steam, make sure Steam is running, otherwise it will show no saves.
- **Your files:** nothing in the game's folder is changed. The program changes the game in memory while it runs. Start the game from Steam to play without it.
- **Your saves:** it does not write to them, but back them up before you use any tool like this. With Steam Cloud they are in `userdata/<number>/262060` in Steam's folder. Otherwise they are in `Documents\Darkest` on Windows, `~/.local/share/Red Hook Studios/Darkest` for the Linux version, and `Documents/Darkest` inside `steamapps/compatdata/262060/pfx/drive_c/users/steamuser/` with Proton.
- **Antivirus:** the program is not signed, and changing another program while it runs is also what some malware does. Windows can show "Windows protected your PC", and an antivirus can object. The source is here, and `release/build.py` builds the program from it.
- **Closing its window** switches the hooks off, and the game stays open. Ctrl+C asks the game to close on Windows, but can end it by force on Linux, even while it saves. Close the game itself instead.
- **Removing it:** delete the program and the settings folder named above. On Linux, Frida also leaves a small folder, `~/.config/idun`.
- **Only for the Linux version of the game:** it forgets the titles of mods in its `mods/` folder (not Workshop ones), and this program gives them back. The game remembers mods by title, so enable those mods again the first time, and check the mod list if you later start the game without this program. What a save does then was not tested.
- **Not supported:** other versions of the game than the one on Steam at the time of the release, other stores, Flatpak Steam and GE-Proton. Launch options set in Steam are not used for the Proton game.

## Features

- Heroes can provide their own `animations`, `fx`, `guild_header.png`, `skill icons`, `camping skill icons`, and `equipment icons`, in addition to their skins and portrait.
- Monsters can now procure a random skin, which may come with their own `animations`, `fx` and art file.
- Town NPCs and the provision NPC can use variant character art, re-rolled on building entry by default. In a building with two people, they can also be re-rolled when you switch between them. The activity log can have several looks too.
- Curios, obstacles, traps, the campfire and item icons can have several looks.

### Making a skin

A skin is a folder with pictures named like the game's own, inside a mod: a folder in the game's `mods/` with a `project.xml` ([the one here](mod/project.xml) is an example). Names are case-sensitive on Linux. **Bold is new with this launcher**, the rest also works without it.

| Hero skin: `heroes/crusader/my_crusader_E/` | |
|---|---|
| `anim/crusader.sprite.<animation>.png` | One picture for each animation of the class: `idle`, `walk`, `combat` ... |
| **`anim/crusader.sprite.<animation>.skel` and `.atlas`** | Its own skeleton, for the animations that need one |
| `crusader_portrait_roster.png` | Portrait |
| **`fx/crusader.sprite.<effect>.png`, `.skel`, `.atlas`** | Effects |
| **`crusader.ability.one.png`** ... `seven` | Skill icons |
| **`icons_equip/eqp_weapon_0.png`** ... `4`, **`eqp_armour_0.png`** ... `4` | Equipment icons |
| **`crusader_guild_header.png`** | Header in the guild |
| **`camping/camp_skill_<skill>.png`** | Camping skill icons |
| **`crusader.art.darkest`** | Art file |

The folder's name must end with `<class>_` and one capital letter.

| Monster skin: **`monsters/siren/<any name>/`** | |
|---|---|
| `anim/siren.sprite.<animation>.png`, `.skel`, `.atlas` | As for heroes |
| `fx/siren.sprite.<effect>.png`, `.skel`, `.atlas` | Effects |
| `siren.art.darkest` | Art file |

A `.skel` always needs its `.atlas`. Whatever a skin leaves out comes from the class.

### Details

<details>
<summary><b>Legacy skin support</b></summary>

Certain files in said features are able to fall back to the original path as needed, such as using the base game's animations or guild headers.

A mod can replace the skeletons, effects, icons or guild header of a whole hero class, or the look of a monster. Its files then go to its own skins, and skins of other mods keep the ones they were made for: those of their own mod, else the game's. The same goes for its art file, which can send a skill to an animation that only its own skins have. The launcher compares picture sizes to tell which skeletons a skin was drawn for. A mod that has no skins or skeletons for the class, such as an icon pack, still changes them for everyone.

A picture without its own `.skel` and `.atlas` is drawn with the class's, so it must keep the original layout. If it was drawn for another layout, it looks squashed or sideways: ship the matching `.skel` and `.atlas` next to it. The launcher warns about these.

An effect in a skin's `fx/` can be only a picture too. It is drawn with the class's skeleton that has the same picture size: that of the skin's own mod, the game or another installed mod. If none has, the class's normal effect is shown, and `check_mod.py` warns about it.

Older skin packs are still supported, also next to packs that rely on this launcher.

</details>

<details>
<summary><b>Monster art files</b></summary>

A monster skin can hold its own `<class>.art.darkest`, for example `monsters/siren/siren_A/siren.art.darkest`, to choose animations, effects and offsets for each skill:

- A `skill:` or `riposte_skill:` line replaces the original line as a whole. A field it leaves out is empty, and an offset it leaves out is `0 0`.
- Skills and lines the file does not list stay original. To remove the original `defending_area_pos_offset`, write `defending_area_pos_offset: .offset 0 0`.
- Skills can use animations and effects that only this skin has. These need both a `.skel` and an `.atlas`.
- Only `skill:`, `riposte_skill:` and `defending_area_pos_offset:` lines are read. Others, such as `commonfx:`, are ignored.
- A folder with an `.info.darkest`, or an art file named after the folder (`siren_A.art.darkest`), is one of the game's own monster variants, not a skin.

</details>

<details>
<summary><b>Hero art files</b></summary>

A hero skin can hold its own `<class>.art.darkest` too, for example `heroes/crusader/crusader_X/crusader.art.darkest`:

```
combat_skill: .id "smite" .anim "attack_axe" .fx "axe" .targchestfx "blood_splatter" .area_pos_offset -50 0
riposte_skill: .id "smite" .anim "attack_axe" .fx "axe"
```

- Only `combat_skill:` and `riposte_skill:` lines are read, and of those the animation, effects and offsets. A listed skill is taken as a whole: what its line leaves out is empty. Skills that are not listed keep the class's values.
- An animation or effect with a new name works if the skin has its `.skel`, `.atlas` and `.png` in `anim/` or `fx/`.
- A riposte line only changes how a riposte looks. The class still needs a `riposte_skill:` in its own `.info.darkest`, and the `.id` must match it. It can be the same as a normal skill's.
- `mod/heroes/crusader/zz_paper_crusader_B/crusader.art.darkest` is an example: Smite plays an animation and an effect that only this skin has. Its two riposte lines play the Holy Lance animation. They need a mod that gives the crusader a riposte: Lustiest Lair calls it `riposte1`, another gameplay mod `smite`.
- Moving, acting out while afflicted, icons and tooltips are not read from this file. Icons already follow the skin by file name.

</details>

<details>
<summary><b>Camping skill icons</b></summary>

A hero skin can bring its own, named like the game's in `raid/camping/skill_icons/`:

```
heroes/crusader/zz_paper_crusader_B/camping/camp_skill_stand_tall.png
```

- They are shown for heroes who wear that skin, at camp and in the character panel. That also goes for skills that several classes share, such as `encourage`.
- An icon the skin does not have comes from `raid/camping/skill_icons/`. A mod that replaces files there changes them for every skin.
- The Survivalist in town shows the icons of the hero whose character panel was drawn last, and follows when you change their skin.

</details>

<details>
<summary><b>Random looks for props and items</b></summary>

Put variants in a folder with the name of the original. If an enabled mod has any, one is picked at random and the original is not used.

```
props/shared/curios/chest/<any name>/chest.png        with or without chest.skel and chest.atlas
props/shared/obstacles/rubble/<any name>/rubble.png
props/shared/traps/spikes/<any name>/spikes.png
props/shared/campfire/<any name>.png
props/shared/campfire_log/<any name>.png
panels/icons_equip/trinket/inv_trinket+ring/<any name>.png
```

- **Curios, obstacles and traps:** each one gets its own look and keeps it until the raid ends or the save is reloaded. With only a picture, the original skeleton is used, so the picture must keep the original layout. Other folders in `props/`, such as doors, work the same way.
- **Some curios are drawn with another one's files:** `travellers_tent_tutorial` uses `travellers_tent`. The second column of `curios/curio_props.csv` tells which, and `check_mod.py` warns about it.
- **Campfire and log:** picked separately, when a raid starts.
- **Item icons:** set `item_icon_mode` in `settings.json`:
  - `same_for_all`: picked when the game loads the icons. Every copy of an item shows the same one.
  - `per_stack` (default): every stack gets its own. A stack keeps it when it is moved or sold back to the provision shop, and stacks that are merged take the one of the stack they join. Icons are picked again when a save is loaded, and for the provision shop on every visit. Lists that only know the kind of item, such as raid rewards, show one icon for all.
- Variants of all enabled mods are mixed.

</details>

<details>
<summary><b>Random looks for the people in town</b></summary>

Every enabled mod can bring some. As soon as a person has one, only these are picked, not the original. Each needs both pictures:

```
campaign/town/buildings/<building>/<any name>/<building>.character.png and <building>.dd.character.png
campaign/town/provision/<any name>/provision.character.png and provision.dd.character.png
```

With the Color of Madness DLC, two buildings hold a second person. A folder can have the pictures of one or both, and each person is picked separately:

| Person | Folder in `campaign/town/buildings/` | Pictures | Button that switches to them |
|---|---|---|---|
| Nomad wagon | `nomad_wagon/<any name>/` | `nomad_wagon.character.png`, `nomad_wagon.dd.character.png` | `comet_trinket_supply_switch.png` |
| Comet shop | `nomad_wagon/<any name>/` | `comet_trinket_supply_character.png` | `trinket_supply_switch.png` |
| Stage coach | `stage_coach/<any name>/` | `stage_coach.character.png`, `stage_coach.dd.character.png` | `comet_hero_recruit_switch.png` |
| Comet recruits | `stage_coach/<any name>/` | `comet_hero_recruit_character.png` | `hero_recruit_switch.png` |

By default everyone in a building is picked when you enter it. With `"town_npc_reroll_mode": "on_person_switch"` in `settings.json`, someone you switch away from is also picked again for when you come back, and the button already shows who it will be. It can be the same look again.

The game names the buttons after the screen they are on, not after the person they show. A look without its button works, but the button then shows the original person.

The page behind the activity log can have looks too, picked each time it is opened: `campaign/town/activity_log/<any name>/activitylog_bg.png`.

</details>

## How it works

<details>
<summary><b>What the original game does</b></summary>

- A skin (`heroes/<class>/<name>_<letter>/`) is only a set of textures. The engine calls `SpineSprite::OverrideAtlasTextures` with `<skin>/anim/`, so every skin must share the class skeleton and atlas.
- Monster classes have **zero** skin entries; `Monster::SetMonsterClass` always calls `Actor::SetColourVariation(0)`. The `_A/_B/_C` monster folders are separate `MonsterClass` definitions, not skins.
- The embedded Spine runtime supports multiple skins per `.skel`, but the game never calls `spSkeleton_setSkinByName`.

</details>

<details>
<summary><b>The five hooks</b></summary>

Five Frida hooks against the game process:

1. `frida/hero_inplace_skins.js` - at `Actor::SetColourVariation` (which covers asset load, save restore and every palette click), rebuild each existing `SpineSprite` state slot in place: if the selected skin ships `<skin>/anim/<same basename>.skel`, swap in that SpineData with a fresh skeleton/animation state; otherwise restore the base SpineData. No states are added, removed or reordered, so the game's own active-state bookkeeping stays valid. The character-panel preview sprite is handled the same way at `SpineSprite::OverrideAtlasTextures` (on Linux the base root-bone scale is also copied over once). Each hero's own effects sprite is given its skin's `fx/` just before an animation plays. Skill icons, equipment icons and the guild header are swapped for the whole class.
2. `frida/monster_multiskin.js` - at `Monster::SetMonsterClass`, append mod skin roots to the monster class's (normally empty) skin list, pick a random skin for the instance, rebuild that skin's SpineData states in place at spawn, and give that monster's own effects sprite the skin's `fx/`. At `Battle::Actor_DoSkill`, write the acting monster's own art file values into the skill, or put the originals back.
3. `frida/town_npc_randomizer.js` - gives the people in town, their buttons and the page of the activity log a randomly chosen look when a building, the provision screen or the log opens, and with `on_person_switch` when you switch to the other person in a building.
4. `frida/linux_mod_titles.js` - Linux only: gives mods in the game's `mods/` folder their titles back. The Linux game never stores the title from `project.xml`, so without this they are nameless in the mod list and cannot be told apart. Workshop mods are not affected.
5. `frida/random_variants.js` - when the game asks for a prop, a campfire picture or an item icon, hands it a randomly chosen variant's file instead.

Addresses, struct offsets and calling conventions for each build live in `frida/targets.json`, with shared helpers in `frida/targets.js`.

</details>

### Known limits

- Effects shown **on the target** of an attack, skill icons and the guild header are shared by the whole class: the last skin applied wins. Effects on the attacker are individual.
- Skeletons that a hook replaces stay in memory until the game closes. How much that adds up to in a long session was not measured.
- Monster skins are chosen at random at spawn and re-rolled when a save is reloaded. They replace the original look, which is only used for files a skin does not have.
- When one attack hits several monsters of the same class, they share the first one's `defending_area_pos_offset`. A target redirected by a guard may use the original one.

## Layout

<details>
<summary><b>Files in this repository</b></summary>

- `launch_dd.py` - starts the game with the hooks loaded.
- `windows_test.py` - checks whether the hooks can work on Windows itself.
- `check_mod.py` - checks a mod folder, see [Checking a mod](#checking-a-mod).
- `release/` - builds the download.
- `demo/` - draws everything in `mod/`.
- `settings.json` - options, see [Settings](#settings).
- `mod/` - the prototype mod (`ZZPrototype`), to be symlinked into the game's `mods/` folder. Something of our own to test each feature with, see [Testing](#testing).
- `frida/hero_inplace_skins.js`, `frida/monster_multiskin.js`, `frida/town_npc_randomizer.js`, `frida/random_variants.js`, `frida/linux_mod_titles.js` - the active hooks.
- `frida/skin_art.js`, `frida/class_files.js` - shared by the hero and monster hooks: art files, and which mod's files belong to a skin.
- `frida/targets.json`, `frida/targets.js` - per-build addresses and offsets, and the helpers that use them.
- `tests/` - automated tests, see [Testing](#testing).
- `frida/research/` - probes used to map the engine, plus `anim_trace.js`, which records every animation the game plays.
- `docs/ROADMAP.md` - roadmap of remaining work.
- `docs/HANDOFF.md` - engine facts, design decisions and test results.

</details>

## Target

Darkest Dungeon 1, Steam app 262060. Addresses are specific to these builds:

| Build | File | SHA-256 |
|---|---|---|
| Windows, via Proton 11.0 | `_windows/win64/Darkest.exe` | `f9d914ca1d7d9ad3ff4f151a46e4853e532ce1f5f109f700b0c1381a3f7e0d12` |
| Linux native | `_linux/darkest.bin.x86_64` | `3676b45190f71c6cbb0c8f79f0ff4e557571359dd5eb2b588cc76c12c1705e09` |

<details>
<summary><b>What has been tested in game</b></summary>

Linux was last played before 0.2.0, which changed how all skins are found.

| Feature | Windows/Proton | Linux native |
|---|---|---|
| Hero skeletons, character panel | Yes | Yes |
| Skins next to a mod that replaces the hero's skeletons | Yes | Not yet |
| The same for effects, icons and the guild header | Yes | Not yet |
| Hero effects and skill icons | Yes | Yes |
| Monster skins | Yes | Yes |
| Monster skins next to a mod that replaces the monster's look | Ran without errors, looks not confirmed | Not yet |
| Monster art files: replaced animations, effects and offsets | Simulated only | Yes |
| Monster art files: animations only the skin has, `defending_area_pos_offset` | Simulated only | Not yet |
| Hero art files: replaced animations | Yes | Yes |
| Hero art files: ripostes, animations only the skin has | Simulated only | Not yet |
| Town and provision NPCs | Yes | Yes |
| Two people in a building with `on_person_switch`, activity log | Yes | Not yet |
| `once_per_visit` | The same look all visit long; a new one after an expedition is simulated only | Not yet |
| Mods with a `modfiles.txt` that lacks some of their skins | Simulated only | Not yet |
| Camping skill icons of a skin | Yes | Yes |
| Random looks for curios | Yes | Yes |
| Random looks for the campfire | Simulated only | Yes |
| Random looks for item icons, `per_stack` | Yes | Yes |
| Random looks for obstacles and traps | Simulated only | Not yet |
| Local mod titles | Not needed | Yes |

On Windows itself, a whole quest was played with the program on 2026-12-28, before 0.1.0. If it does not start there, `windows_test.py` names the step that fails. See `docs/WINDOWS.md`.

- Analysis: REA 7.1.0 with Hopper Disassembler; runtime hooks via Frida

</details>

## Settings

Every option is explained in `settings.json`, and the values in use are shown at the start.

- **The program:** edit `settings.json` in its own folder, `%LOCALAPPDATA%\DDAnimationsUnbound` or `~/.local/share/DDAnimationsUnbound`.
- **The source:** put your changes in `settings.local.json`, which Git ignores (see `settings.local.json.example`).

| Option | Values |
|---|---|
| `town_npc_reroll_mode` | `on_building_enter` (default), `on_person_switch`, `once_per_visit` |
| `item_icon_mode` | `per_stack` (default), `same_for_all` |
| `game_path` | The game's program or folder, if it is not found by itself |

For `Darkest.exe` under Proton, `launch_dd.py` loads Frida's Linux Gadget into the game (the source downloads it into `tools/` on first use). It listens on this computer only, and refuses web pages and programs without the token that the launcher makes for each start.

## Mods and Workshop

The game loads enabled Workshop and local mods itself, and the hooks look skins up through the game, so skins from either should work. A Workshop skin with its own skeleton has not been tested yet. If a mod has a `modfiles.txt`, the game only sees the files listed in it, so new `.skel`, `.atlas` and `.png` files must be added there too.

## Checking a mod

```bash
python3 check_mod.py                   # every installed mod, also from the Workshop
python3 check_mod.py mod <mod_name>    # a folder, or a name inside mods/
python3 check_mod.py --llm mod         # one line per problem, for scripts and LLMs
```

The downloaded program can do it too, without Python: start it with `--check` for all mods, or on Windows drop a mod's folder on it.

<details>
<summary><b>What it reports</b></summary>

Lists the skins and town characters in a mod, whether a skin replaces one of the game's or is added, and what it brings along. Then it lists the problems:

- **Errors** do not work: a `.skel` without its `.atlas`, an `.atlas` whose picture is missing, a hero skin folder the game cannot find (its name must end with `<class>_` and one capital letter), a skill, animation or effect in an art file that does not exist, half a pair of town pictures, monster pictures that are not in an `anim/` folder, files not listed in `modfiles.txt`.
- **Warnings** need a look: stretched pictures (as in [Skin warnings](#skin-warnings)), missing pictures, files nothing uses, files in places the launcher does not read.

It compares with the game and the other installed mods, only reads files, and does not need the game to be closed. The exit code is 1 when there are errors. With `--llm` the first line is `OK`, `WARN` or `FAIL` with totals, followed by `level<TAB>path<TAB>problem` lines. It cannot tell whether something looks good.

</details>

## Skin warnings

The launcher compares each skin picture with the atlas it will be drawn with, in every installed mod (enabled or not). It prints a short summary before the game starts, and details after it closes for the skins used in that session. Both are also in `logs/launcher.log`. Differences in shape under 5% are not reported. `--no-hooks` skips the check.

## Testing

<details>
<summary><b>Automated tests, without playing</b></summary>

```bash
python3 tests/run.py           # everything, about half a minute
python3 tests/run.py monster   # only the files with "monster" in their name
```

| File | Checks |
|---|---|
| `test_hero_skins.py` | Skeletons, panel preview, effects, skill, camping and equipment icons follow the skin and are restored; two heroes of one class keep their own effects |
| `test_class_art.py` | Skins keep the skill animations and effects they were made for when a mod replaces the class's art file |
| `test_class_files.py` | Skins keep the skeletons, effects and icons they were made for when a mod replaces the class's |
| `test_hero_loading.py` | Heroes: files that load late, entries a save builds anew, memory the game reuses |
| `test_town_npcs.py` | The people in town, their buttons and the activity log get a random look, from enabled mods only |
| `test_launcher.py` | Mistakes in the settings files, finding Proton, no hooks for an unknown build |
| `test_hero_art.py` | Hero art files: skills, ripostes, new animations and effects, two heroes taking turns |
| `test_monster_skins.py` | Random skins, their skeletons and effects; disabled mods are skipped |
| `test_monster_class_files.py` | A mod replaces a monster's look: other mods' skins keep their skeletons, effects and skill animations |
| `test_monster_art.py` | Reading art files; each skin's own animations, effects and offsets per skill, and ripostes |
| `test_random_variants.py` | Random looks: every variant is used, props keep theirs when the party comes back, disabled mods are skipped |
| `test_check_mod.py` | `check_mod.py`: one mistake of each kind is reported, a good mod is not |
| `test_skin_warnings.py` | Warnings about pictures that do not fit their `.atlas` |
| `test_frida_install.py` | A missing `frida` package is downloaded once, and a failed download is explained |
| `test_demo_skin.py` | The test mod: skeletons can be read by the game and match their pictures, and there is something for each feature |
| `test_packed.py` | The downloadable program: its own settings folder, first start, and a window that waits after an error |
| `test_proton_launch.py` | Starting through Proton: nobody else can log in to the gadget, what the player is told without hooks, closing the window |
| `test_windows_launch.py` | `launch_dd.py` on Windows: finding, starting and closing the game, with a stand-in for Frida |
| `test_windows_test.py` | `windows_test.py` names the step that fails, with a stand-in for starting the game |
| `test_linux_mod_titles.py` | Local mod titles, with the Linux game's own `project.xml` reader |

The hero and monster tests load the unmodified hooks on top of the real `Darkest.exe` code in a helper process, with files, graphics and Steam faked. The title test starts the Linux game frozen and never lets it run. No test opens the game or touches a save, so it can stay open.

They need the mapped build of `Darkest.exe` or `darkest.bin.x86_64`, from the Steam library or a copy in the git-ignored `source/windows/` or `source/linux/` (the Linux one with its `lib64/` folder). Steam removes the Linux files when the game is switched to Proton. A test without its executable is reported as skipped. **GitHub does not have the game**, so its builds skip the tests that need it: only a run on a computer with the game tests the hooks. They cannot tell whether something *looks* right, and the hero and monster hooks are only tested against the Windows build, so changes still need a run in the game.

</details>

<details>
<summary><b>Testing in the game</b></summary>

1. Symlink `mod/` into the game's `mods/` folder as `ZZPrototype`, and enable the mod in your save.
2. Close any running game instance, then launch from this repo so the hooks load before the game starts:

   ```bash
   python3 launch_dd.py              # start the game with the hooks
   python3 launch_dd.py --attach PID # or attach to a running game (not under Proton)

   # when hunting a crash (Windows build): record Wine exceptions and every animation
   python3 launch_dd.py --crash-log --probe frida/research/anim_trace.js
   ```

   Requires Python with pip. If the `frida` package is missing, the launcher downloads it into `tools/` on the first start (about 60 MB) and leaves the rest of your Python alone.
3. Load a save and look for these. Everything has its name written on it or a colour of its own, so a wrong one is easy to spot. While the mod is on, its looks replace the original ones.

   | In `mod/` | What it tests |
   |---|---|
   | `zz_paper_crusader_A` (cardboard) | Own skeletons, everything else from the class |
   | `zz_paper_crusader_B` (blue) | Everything a hero skin can have: also effects, skill, camping and equipment icons, guild header. Its art file gives Smite an animation and an effect of its own |
   | `zz_crayon_crusader_C` (green) | Only pictures, on the game's skeletons: idle is made of cards with the names of the parts. One effect that is only a picture |
   | Cultists and skeletons, `paper` | Own skeletons; for the brawler and the common skeleton own effects, for the latter also an art file |
   | The same and the shambler, `crayon` | Only pictures |
   | Blacksmith, stage coach, nomad wagon, provisions, activity log: `red`, `blue` | Random looks, also for the second person in a building and the button |
   | Curios `alchemy_table`, `ancient_coffin`, `travellers_tent`: `paper`, `crayon` | Random looks with and without a skeleton |
   | Campfire, bandages, torches | Random pictures |

   `python3 demo/make_mod.py` draws them again (needs Pillow and the game).

</details>

<details>
<summary><b>Making a release</b></summary>

1. Run `python3 tests/run.py` on a computer with the game: no test may fail, and only `test_linux_mod_titles.py` may be skipped.
2. Set the number in `VERSION` and describe the changes at the top of `CHANGELOG.md`.
3. Push `master` and a tag with that number, such as `v0.1.0`. GitHub builds both programs, starts each one's self-test and makes a draft release. A failed test on Windows does not stop it: look at the run before you publish. The test mod in `mod/` is a download of its own.
4. Try the downloads, then publish the draft by hand.

`release/build.py` builds the program for your own system, and `DDAnimationsUnbound --self-test` checks one without the game.

</details>

## Licence

Copyright (C) 2026 Snoresville

The code, the documentation and the drawings in `mod/` are licensed under the GNU General Public License, version 3 (`LICENSE`). They come without any warranty.

This does not cover material from others: Darkest Dungeon's own files and anything made from them. Those belong to their owners.
