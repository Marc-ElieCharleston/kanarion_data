# Loot: documentation vs implementation

Log of mismatches between what the data/docs say and what the server does, for loot and
rewards. Written during the loot audit shipped in 0.23.40 (2026-12-03). Same format as the
stats log (`_meta/DISCREPANCIES.md`, on `fix/stats-audit-0.23.37`, not merged yet).
Status: OPEN, DESIGN (needs a decision), STALE-DOC (doc to update), FIXED.

| # | Sev | Where | Expected (doc/data) | Actual (code/world) | Status |
|---|-----|-------|---------------------|---------------------|--------|
| 1 | Med | data `items/loot_tables.json` `monster_loot_tables`, `world/zones.json`, `world/dungeons.json` | `goblin_king`, `goblin_warlord`, `forest_guardian`, `cursed_champion`, `edric_tower`, `inquisitor_edric` have a loot table, so players can farm them | None of the six is placed in a zone or a dungeon: their tables (and the recipe materials listed only there) cannot drop | OPEN (place the bosses, or move their materials to live monsters) |
| 2 | Low | data `items/loot_tables.json` (emote scroll "Bandit Mask") | 0.4 % on the Bandit Den monsters | The Bandit Den is not live. The scroll only drops from the outlaws of Rochebourg Road and the Cutthroat Relay, at 0.3 % | DESIGN (which rate is the intended one) |
| 3 | Low | data `config/rewards.json` `fight_loot.dungeon._decision` | Text quotes the curve 1.0 / 1.2 / 1.5 / 1.8 / 2.2 for normal..inferno | The values of the block are `open_world` 1.0, `fissure_1` 1.0, `fissure_2` 2.0, `fissure_3` 2.4, `tower` 1.8, `tower_guardian` 2.2; the `dungeon_normal`..`dungeon_inferno` rows are gone | STALE-DOC |
| 4 | Low | data `config/rewards.json` world event `treasure_hunt` (`rarity_boost: 1`) | A rarity boost during the event | Loaded and validated (`shared/gameplay/world_events.hpp`), never read by the loot code. `rarity_boost` is retired everywhere else | DESIGN (remove the key, or give the event a real effect) |
| 5 | Low | data `scripts/validate_cross_references.py:785`, `:3102` | Validator lists the keys the server reads | Still lists `rarity_boost` as a multiplier key | STALE-DOC |
| 6 | Low | data `items/materials.json` (`sources`) | Every monster that drops a material | Lists are incomplete after the 0.23.40 material moves; `monster_loot_tables` is the truth | STALE-DOC |
| 7 | Low | data CI: `balance/apply_armor_base_stats.py --check`, `balance/skill_timing.py --check` | Both checks pass on master | Both fail on `origin/master` (4.97.37) before any 0.23.40 change, with the same output after | OPEN (not caused by 0.23.40) |
| 8 | Med | back `server-combat/src/loot/loot_roller.cpp` (guaranteed dungeon boss piece) | Changelog 0.23.39: "every dungeon boss leaves you a piece of gear" | The shared-pot rework first put the piece in the common pot (one player could get every piece) | FIXED in 0.23.40 (pieces are `personal_items`, like keys; test `FightLootTest.DungeonBossPiecesIgnoreCountFactorPenaltyAndGroup`) |
