# Changelog

## 0.2.0

New:

- Check your mods for files that will not work: start the program with `--check`, or drop a mod's folder on it on Windows.
- Closing the program's window on Linux leaves the game open. The skins stop working until you start it through the program again.
- `game_path` can also be the game's folder.
- Clear messages when the game is already open, when Steam is not running, and when Proton is missing or the game was never started from Steam.

Changed:

- `once_per_visit` now works on every system. The people in town keep their look until you come back from the next expedition.
- The setting `every_activation` is gone. It was only for testing.
- With Proton, only this program can log in to the part that it loads into the game.
- The log starts anew when it gets too large. The old one is kept once, as `launcher.old.log`.

Fixed:

- When two mods have a skin with the same name, the art file now comes from the mod whose skin the game shows.
- With Proton, the program could wait forever when the game did not start or something else held its port.
- With Proton, it did not work from a folder with a space or a colon in its path.

Good to know:

- Only for the Linux version of the game: mods in the `mods/` folder get their titles back, and have to be enabled again the first time.
- The program was mostly written with AI (Claude), and tested in the game by people.

## 0.1.0

First release as a program: nothing to install.

- Hero skins can have their own skeletons, effects, icons, guild header, camping skill icons and art file.
- Monsters get a random skin each time they appear, with the same options.
- A skin's effect can be only a picture: it is drawn with the skeleton it fits.
- Random looks for curios, the campfire, item icons, the activity log and the people in town, including those of the Comet shop. They can also change each time you switch between two people in a building (`on_person_switch`).
- When a mod replaces a hero's or monster's skeletons, effects or icons, other mods' skins keep the ones they were made for. The same goes for the animations of their skills.
- Warnings about skins whose pictures do not fit.

Good to know:

- It fits one version of the game: the current one on Steam when this was released. After a game update it needs a new version too.
- Most of it was tested in the game under Proton, and a whole quest was played on Windows itself. The Linux version of the game had the least testing.
- New and hardly tested in the game: monsters keeping their own files when another mod replaces them, and merging half stacks of items that have several icons.
