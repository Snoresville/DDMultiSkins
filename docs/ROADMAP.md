# Roadmap

- [x] Persist the hooks as a single loader script with automatic session setup.
- [x] Monster multi-skin: populate `MonsterClass+0x600` and select a per-instance variation instead of the hardcoded 0.
- [x] Test in combat (actor sprites hold one state per `.skel`).
- [ ] Give monster skin selection a real per-instance index source instead of the random test index.
- [ ] Let monsters also spawn with their original look.
- [x] Handle more than one skin with a custom skeleton.
- [ ] Handle skeletons with animation sets that differ from the base.
- [x] Port to the Windows/Proton build.
- [x] Warn about skin pictures that do not fit the atlas they are drawn with.
- [ ] Confirm monster skins and their effects in combat on Windows/Proton (attack, hit, death).
- [ ] Run the shared hooks on the Linux build again.
- [ ] Test a Workshop skin that ships its own skeleton, and a mod with a `modfiles.txt`.
