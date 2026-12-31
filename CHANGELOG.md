# Changelog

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
