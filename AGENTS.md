# AGENTS.md / CLAUDE.md

Consult the adjacent README.md for the purpose of this repository.

## Development

This project places emphasis on thorough verification through logging of the game and the human-in-the-loop.
Act liberally in creating logging for the feature under test, and use the agentic questioning method to allow the human to resolve actions that must be done for them.

## At the Top-level

- launch_dd.py: Launches Darkest Dungeon. Finds the Steam install automatically; override it with `game_path` in `settings.local.json`. Close any running game instance first (single-instance, shared saves); hook output goes to `logs/launcher.log`. Run with `--help` for the debugging options.
- settings.json: Documented options; machine-specific overrides go in the git-ignored `settings.local.json` (see `settings.local.json.example`). The options are described in `OPTION_DOCS` in `launch_dd.py`; keep both the same.
- docs: Project-level documentation. `docs/HANDOFF.md` holds the engine facts, design decisions and failed approaches; read it before changing a hook.
- frida: Program hooks onto the game, intercepting and requesting textures and animations. Addresses and struct offsets belong in `frida/targets.json`, never in a hook; read hook arguments and build native functions through the `T` helpers in `frida/targets.js`.
- frida/research: Probes, loaded with `launch_dd.py --probe`. Older ones hardcode Linux addresses.
- logs: Not present upon initial clone. Git-ignored.
- tools: Not present upon initial clone. Git-ignored; holds the downloaded Frida Gadget.
- source: Not present upon initial clone. Git-ignored; copies of the game's programs for both systems, to read with `objdump` and for the tests. Never commit them.
- windows_test.py: Checks on Windows itself whether Frida can start and hook the game. `docs/WINDOWS.md` is the handoff for that work; read it when running on Windows.
- check_mod.py: Checks a mod folder for files that will not work. Run `python3 check_mod.py --llm <mod folder>` after changing `mod/` or when a skin misbehaves; the first line is `OK`, `WARN` or `FAIL`.
- tests: Automated tests, run with `python3 tests/run.py` in about half a minute. GitHub does not have the game and skips most of them. Run them after changing a hook, `frida/targets.json`, `launch_dd.py` or `check_mod.py`, and add a check for each bug fixed. They do not replace testing in the game.
- mod: The test mod: one thing for each feature, with its name written on it or a colour of its own. Everything in it is drawn by `demo/`; never add art of the game or of other people. For a new feature, add something to `demo/make_mod.py`.
- demo: `make_demo.py` draws the first paper crusader, `make_mod.py` everything else in `mod/`.
- release, VERSION, CHANGELOG.md: The downloadable program. The README describes how to make a release; add changes that players notice to `CHANGELOG.md`.

## Git

Work happens on `master`; use a branch for something bigger and merge it back. Check the current branch before committing: the human switches too. Pushing to `master` builds the downloads on GitHub, a `v*` tag also makes a draft release. Commit and push only when asked.

## Targets

The Windows build under Proton is the main target; the Linux build is unstripped, so use it to identify functions. Struct offsets differ between the two: never reuse one unverified. The hooks are shared, so say which build a change was tested on. The addresses fit one exact version of each program (`sha256` in `frida/targets.json`); on another one the launcher warns and starts the game without hooks.

## Requirements

- [frida-python](https://github.com/frida/frida-python) (downloaded into `tools/` by the launcher if missing; the tests need it installed with pip): Modifies the running instance of Darkest Dungeon, without modification of the game's files itself.
- Proton, for the Windows build.

## Roadmap

Consult the roadmap in `docs/ROADMAP.md` for remaining work.
