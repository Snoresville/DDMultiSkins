# AGENTS.md / CLAUDE.md

Consult the adjacent README.md for the purpose of this repository.

## Development

This project places emphasis on thorough verification through logging of the game and the human-in-the-loop.
Act liberally in creating logging for the feature under test, and use the agentic questioning method to allow the human to resolve actions that must be done for them.

## At the Top-level

- launch_dd.py: Launches Darkest Dungeon. Currently hard-coded to launch the author's location. Close any running game instance first (single-instance, shared saves); hook output goes to `logs/launcher.log`.
- docs: Project-level documentation
- frida: Program hooks onto the game, intercepting and requesting textures and animations
- logs: Not present upon initial clone. 
- mod: A prototype mod that demonstrates the minimum amount of verifiable work.

## Requirements

- [frida-python](https://github.com/frida/frida-python) (via pip install): Modifies the running instance of Darkest Dungeon, without modification of the game's files itself.

## Roadmap

Consult the roadmap in `docs/ROADMAP.md` for remaining work.
