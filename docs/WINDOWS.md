# Handoff: running on Windows itself

Written on Linux on 2026-12-27. **Step 1 passed on Windows, step 2 works in the character panel, fights are not tested yet.** `docs/HANDOFF.md` has the engine facts and applies to Windows too; this file only covers what is different.

## Goal

1. Find out whether Frida can start and hook the game on Windows (`windows_test.py`).
2. Make `launch_dd.py` work there.
3. Package it as an `.exe` for people without Python.

Do them in this order. Step 1 decides whether the rest makes sense.

## What is known

- Proton runs the Windows `Darkest.exe`, so every address, offset and hook in `frida/targets.json` under `windows` is for the same file. SHA-256 `f9d914ca1d7d9ad3ff4f151a46e4853e532ce1f5f109f700b0c1381a3f7e0d12`. `windows_test.py` stops if Steam has another build.
- The hooks ask for the `win64` calling convention by name and read arguments from registers (`frida/targets.js`), so they should not need changes.
- The exe has no section of Steam's DRM wrapper, and its code is not encrypted. The game folder comes with `steam_appid.txt`, so starting the exe directly should not make Steam start it again.
- Frida 17.32.1 has a Windows package (`win_amd64`, about 62 MB). It was used for all tests so far, so use the same version. `need_frida` in `launch_dd.py` downloads it into `tools\`.

**Result of step 1**, 2026-12-27, a friend's PC: Windows 10 (10.0.19044), Python 3.14.3, game in a library on another drive, no options. All steps passed. The game started frozen, `random_variants.js` loaded before it ran, 4068 pictures were loaded and it stayed alive for the 60 seconds. It was mapped at `0x7ff610d60000`, so relocating the addresses works. The hero, monster and town hooks were not part of that run.

**First run of `launch_dd.py`**, 2026-12-28, the same PC, with Workshop mods and one local mod: all four hooks loaded, no errors. Eight skins of the vestal and plague doctor got the original skeletons back from mods that replace them (`frida/class_files.js`), in the character panel. The log has no raid and no town building.

**Not known:** fights, effects and town characters on Windows, and what antivirus programs say about a packaged `.exe`.

`docs/HANDOFF.md` lists a DLL proxy and a patched exe as failed. Those failed **under Wine**, and say nothing about Windows.

## Set up

1. Back up the saves: `C:\Program Files (x86)\Steam\userdata\<number>\262060\`. Steam Cloud may sync them with the Linux machine, so do not run the game on both at once.
2. Install Darkest Dungeon in Steam, Git, and 64-bit Python from python.org.
3. In PowerShell (`windows_test.py` downloads Frida by itself on the first start):

   ```powershell
   git clone -b windows-native https://github.com/Snoresville/DDMultiSkins.git
   cd DDMultiSkins
   ```
4. Optional, to see random looks: link the example mod into the game and enable it in the save. A junction needs no administrator rights:

   ```powershell
   cmd /c mklink /J "C:\Program Files (x86)\Steam\steamapps\common\DarkestDungeon\mods\ZZPrototype" "$PWD\mod"
   ```

   Icons per stack need `{"item_icon_mode": "per_stack"}` in `settings.local.json`, which is not in the repository.

## Step 1: the test

Start Steam, close the game, then:

```powershell
py windows_test.py
```

It stops at the first step that fails and names it. The log is `logs\windows_test.log`.

| Fails at | Likely cause, and what to try |
|---|---|
| this computer | Not Windows. |
| the game | Not found: set `game_path` in `settings.local.json`, with `\\` or `/` in the path. Another build: compare the hash; if Windows really has another one, all addresses have to be mapped again. |
| nothing in the way | The game is running, or Steam is not. |
| start the game | Read the error. Antivirus may block it. Try `--late`. |
| attach Frida | Same. If Steam or the game runs as administrator, the terminal must too. |
| find the game in memory | The process is not the game, or it is too early. Try `--late`. |
| load the hooks | A hook error is printed above it. Try `--no-hook`, then one hook at a time. |
| let it run | Frida could not let the frozen game go. Try `--late`. |
| hooks are called | "Closed before": it crashed, or Steam started it again as another process (look in Task Manager). "Never": Frida is attached but its hooks do nothing. |
| game stays alive | Crashed or closed within a minute. Compare with `--no-hook`, and with the game started from Steam. |

If all steps pass, load a save and look around, then try the others:

```powershell
py windows_test.py --hook hero_inplace_skins.js --hook monster_multiskin.js --hook town_npc_randomizer.js --hook random_variants.js
```

Write the result down here, with the Windows version and which options were used.

## Step 2: the launcher

`launch_dd.py` now starts the game on Windows the way `windows_test.py` does, with every hook in the profile's `enabled_hooks`. It reads Steam's folder from the registry. Ctrl+C asks the game to close with `taskkill`, without `/F`, because it may be saving. Tested with stand-ins only (`tests/test_windows_launch.py`).

To try in the game: `py launch_dd.py`, load a save, cycle a crusader's skins, fight something, visit the town, then close the game, and once more end it with Ctrl+C. The log is `logs\launcher.log`.

The automated tests need Linux as they are: `tests/common.py` uses `cat` as the host process, and `tests/fake_game.js` takes C functions from the Linux C library. `test_check_mod.py` and `test_skin_warnings.py` may work. Run the rest on Linux after changing a hook.

## Step 3: the release

- PyInstaller, one file, with `launch_dd.py`, `check_mod.py`, `settings.json` and the hooks in `frida/`. The example mod is a separate, optional download.
- `REPO` in `launch_dd.py` is used for hooks (inside the package) and for settings, logs and `tools/` (must stay after closing). A one-file program unpacks into a temporary folder, so these two have to be separated.
- `discover_town_npc_variants` looks only in the repository's `mod/`, so without it nobody gets town characters. It should look in the installed mods, like the other `discover_` functions.
- The Linux program must undo PyInstaller's `LD_LIBRARY_PATH` for the game.
- A packed program that injects into another one is likely to be reported by antivirus programs. Test it early.
- Include `LICENSE` (GPL-3.0) and Frida's licence, and say where the source code is.

## Working on it

Follow `AGENTS.md`. `CLAUDE.md` is a symlink to it, which Git on Windows usually checks out as a small text file with only the name in it, so Claude Code does not load the instructions by itself there: read `AGENTS.md` first. Do not commit a changed `CLAUDE.md`. The user plays and looks; read the log for the rest. Commit and push when the user asks, on `windows-native`. Say in every result whether it was Windows itself, Proton or Linux.
