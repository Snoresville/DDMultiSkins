# Changelog

## 0.2.0

New:

- Check all your mods, also those from the Workshop, for files that will not work: start the program with `--check`, or drop a mod's folder on it on Windows.
- Closing the program's window on Linux leaves the game open. The skins stop working until you start it through the program again.
- A test mod to download, `DDAnimationsUnbound-prototype.zip`: cardboard skins and other simple drawings of our own, one for each feature.
- `game_path` can also be the game's folder.
- Clear messages when the game is already open, when Steam is not running, and when Proton is missing or the game was never started from Steam.

Changed:

- The program is now called Animations Unbound. Its settings folder is `DDAnimationsUnbound`; the old one, `DDMultiSkins`, is moved there at the first start, with your settings.
- `once_per_visit` no longer needs the Linux version of the game. The people in town keep their look until you come back from the next expedition.
- The setting `every_activation` is gone. It was only for testing.
- With Proton, only this program can log in to the part that it loads into the game.
- The log starts anew when it gets too large. The old one is kept once, as `launcher.old.log`.

Fixed:

- When two mods have a skin with the same name, the art file now comes from the mod whose skin the game shows.
- With Proton, the program could wait forever when the game did not start or something else held its port.
- With Proton, it did not work from a folder with a space or a colon in its path.
- A skin that was still loading when its hero disappeared could end up on another character.
- Files that a mod's `modfiles.txt` does not list are no longer used for its skins. The game does not see them either.
- The explanations in your `settings.json` now follow the version of the program. Your settings stay.

Good to know:

- Only for the Linux version of the game: mods in the `mods/` folder get their titles back, and have to be enabled again the first time.
- The program was mostly written with AI (Claude), and tested in the game by people, mostly under Proton. The README lists what was tested where.
- The Linux version of the game was last played before this release, and had the least testing.
- Hardly tested in the game: `once_per_visit` after an expedition, and mods whose `modfiles.txt` lacks some of their skins.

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
