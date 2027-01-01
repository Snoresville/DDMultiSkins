Animations Unbound - Darkest Dungeon 1 skins with their own skeletons and animations

HOW TO USE
First time: start the game once from Steam, so that Steam sets it up.
1. Install your skin mods and enable them in your save, as usual.
2. Close the game if it is open, and start Steam.
3. Start DDAnimationsUnbound. It finds the game and starts it.
4. Keep its window open while you play. Close the game as usual when you are done.

Nothing in the game's folder is changed. Start the game from Steam to play without it.
The program does not write to your saves, but back them up before you use a tool like this.
With Steam Cloud they are in userdata/<number>/262060 in Steam's folder, otherwise in:
  Windows                  Documents\Darkest
  Linux version            ~/.local/share/Red Hook Studios/Darkest
  Windows version, Proton  steamapps/compatdata/262060/pfx/drive_c/users/steamuser/Documents/Darkest
Closing its window switches the hooks off, and the game stays open.

This program contains no skins. It fits one version of the game: the one on Steam when
it was released. After a game update it says so and starts the game without the hooks.

CHECKING A MOD
Start the program with --check to check every mod. On Windows you can also drop a
mod's folder on it.

REMOVING IT
Delete the program, and the folder with its settings and log (see below).
On Linux, Frida also leaves a small folder: ~/.config/idun

WINDOWS
"Windows protected your PC" appears because the program is not signed: choose
"More info", then "Run anyway". Antivirus programs can also object, because it
changes the game while it runs. If you are unsure, build it yourself from the source.

LINUX
Both versions of the game work: the Linux one, and the Windows one with Proton.
Unpack the .tar.gz, then double-click DDAnimationsUnbound or start it in a terminal.
Ctrl+C in its window can end the game by force, even while it saves: close the game
itself instead.
Flatpak Steam and GE-Proton are not supported.
Only for the Linux version of the game: it forgets the titles of mods in its mods/ folder
(not Workshop ones), and this program gives them back. The game remembers mods by title,
so enable those mods again the first time. Back up your saves before, and check the mod
list again if you later start the game without this program. It was not tested what a
save does then.

SETTINGS AND LOG
The window shows where they are when the program starts:
  Windows  %LOCALAPPDATA%\DDAnimationsUnbound
  Linux    ~/.local/share/DDAnimationsUnbound
settings.json explains every setting. The window shows which values are used.
They stay when you replace the program with a newer one. Version 0.1.0 was called
DDMultiSkins: its folder is moved to the new name at the first start.
If the game is not found, set "game_path" in settings.json there to its folder.

SOMETHING IS WRONG?
Send the end of logs/launcher.log from that folder. It can contain the names of
your mods and folders.

Source code, documentation and new versions:
https://github.com/Snoresville/DDAnimationsUnbound

Licence: GNU GPL version 3, see LICENSE.txt. The program contains Frida, Python
and the libraries they use, see licences/. Not made by or connected to Red Hook Studios.
