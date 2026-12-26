# Roadmap

- [x] Persist the hooks as a single loader script with automatic session setup.
- [x] Monster multi-skin: populate `MonsterClass+0x600` and select a per-instance variation instead of the hardcoded 0.
- [x] Test in combat (actor sprites hold one state per `.skel`).
- [ ] Give monster skin selection a real per-instance index source instead of the random test index.
- [x] Handle more than one skin with a custom skeleton.
- [x] Let monster skins ship their own art file (animations, effects and offsets per skill).
- [ ] Confirm animations only a skin has, and `defending_area_pos_offset`, in game: the SnoresLewds siren (Cove boss) uses new animations.
- [ ] Test monster art files on Windows/Proton.
- [x] Let hero skins ship their own art file (`frida/skin_art.js`).
- [ ] Test hero art files on Windows/Proton, and ripostes in the game on both builds.
- [ ] Let hero skins choose their `act_out_display` and `combat_move_skill` art.
- [ ] Handle hero skins with animation sets that differ from the base.
- [x] Port to the Windows/Proton build.
- [x] Warn about skin pictures that do not fit the atlas they are drawn with.
- [x] Confirm monster skins in combat on Windows/Proton.
- [x] Run the shared hooks on the Linux build again.
- [x] Give local mods their titles back on the Linux build.
- [ ] Test a Workshop skin that ships its own skeleton, and a mod with a `modfiles.txt`.
