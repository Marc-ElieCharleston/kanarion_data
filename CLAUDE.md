# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

KanarionDB (`kanarion_data`) is a JSON-based game database for "Kanarion Online" (a 2D MMORPG). This repo contains **only the JSON data** — no application code. The web editor lives at sibling directory `../kanarion-tool/` (separate git repo). Both the C++ backend and Godot frontend consume this data as a git submodule (`kanarion-meta/`), pinned to the same commit.

> **AGENTS.md mirror:** A Codex-facing `AGENTS.md` exists at the workspace root. Codex is currently scoped to data review only — when editing this `CLAUDE.md`, you do NOT need to re-edit `AGENTS.md` unless the data conventions themselves change.

> **Active design state lives in auto-memory.** Before assuming current behavior, check these entries:
> - `project_familiar_system_v1` — Familiar V1 design (4 roles, rat species, Le Lien, Colette, level-based slots)
> - `project_stats_integration_audit`, `project_stats_consumers_audit`, `project_passive_tier_audit` — stats/passives authority
> - The "Status Effects — Option A" contract below (CTO 2026-04-30)

## Commands

```bash
# Regenerate content hash after editing any gameplay JSON
./scripts/gen_hash.sh

# Tag a release (reads version from _meta/version.json, creates db-vX.Y.Z tag)
./scripts/tag_release.sh

# Install pre-commit hook (one-time setup, NOT auto-installed)
cp scripts/pre-commit .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit

# Workflow: edit JSON → regenerate hash → commit
./scripts/gen_hash.sh && git add . && git commit -m "feat: add mob_dragon"
```

## Delivering data and releases — read `origin/master` and the backend's `main` first

Releases are cut by Charleston. An agent never decides on its own that a version is released, and never pushes to `master` without the owner of the work saying so in the current conversation.

Before delivering, find out where the release stands. Read it from git, not from memory:

```bash
git fetch origin
git log origin/master --format='%h %ad %an | %s' --date=short -20   # recent merge(X.Y.Z) / chore(X.Y.Z) commits
git -C ../kanarion_back log origin/main --format='%h %s' -15 | grep 'pin kanarion-meta'   # commit the backend pins
```

- The player-facing version (`0.23.NN`) is the first entry of `_meta/changelog.json`. `_meta/version.json` (`4.x.y`) is this repo's own version: bump it and regenerate `content_hash` on every data change (see Content Hash System).
- While a version is being assembled (changelog entry still moving, `merge(X.Y.Z)` commits arriving), do not push unrelated data to `master`: it gets reverted and postponed. Keep it on a branch.
- Once the version is closed, rebase or re-merge your branch on the current `origin/master`, adapt to what changed (ids, renamed fields, values rebalanced since your branch started), regenerate the hash on the merged result, and target the next version.
- A data change the backend reads is delivered in two steps: push here, then pin the new commit in `kanarion_back` (`data(X.Y.Z): pin kanarion-meta <short sha> (<why>)`). Never leave the backend pinned to a commit that is not on `origin/master`.
- Postponed work is delivered later by reverting its revert on top of the current `master`, not by cherry-picking the old commits.
- Player-visible changes need a `_meta/changelog.json` line (FR and EN) under the version they ship in. Doc-versus-code mismatches go in `_meta/DISCREPANCIES.md`.
- Releases (README, "Release pipeline"): run `tools/release_state.sh` (kanarion_back) first. Work on `draft/<short-description>`; reserve the next number by pushing `rc/X.Y.Z` (next free = highest `release/*` or `rc/*` of the four repos plus one; the push is the reservation) after rebasing on the latest version and testing; create `release/X.Y.Z` only when the previous version has landed (one deploy at a time, in number order), rebase and test again, push, deploy, then delete the rc and drafts; `tools/release_chain.sh` (kanarion_back, README "Release chain runner") does that step, run only on its owner's go. Never deploy from `draft/*` or `rc/*`.
- Commit messages never name an AI model.

## Content Hash System

Every gameplay JSON edit requires regenerating `content_hash` in `_meta/version.json` via `gen_hash.sh`. The hash is SHA-256 of all JSON file paths + contents (sorted, deterministic), **excluding** metadata files: `version.json`, `statistics.json`, `index.json`, `changelog.json`, `ideas_to_integrate.json`.

Validation happens at three levels:
- **Pre-commit hook** (local, must be manually installed — see Commands above)
- **CI** (`.github/workflows/validate.yml`) — also validates JSON syntax, cross-reference integrity (loot table item IDs, skill effect IDs), and enforces `version.json` bump on PRs with gameplay changes
- `gen_hash.sh` requires Python in PATH

**Trap:** If `content_hash` is set to a placeholder like `"sha256:merged"`, CI will fail. Always run `gen_hash.sh` to compute the real hash.

## Règles du changelog joueur (`_meta/changelog.json`)

- Une entrée par version posée, datée du jour de la pose, avec un titre court en FR et en EN.
- Une ligne par modification, deux au grand maximum, en français (source) puis en anglais.
- Tutoiement (« tu ») et ton neutre : ce qui change pour le joueur, jamais comment c'est codé.
- Types : `content`, `feat`, `balance`, `fix`, `perf` ; rien d'interne (refactor, tests, outils, journaux).
- Jamais de tiret cadratin, de nom de code, d'identifiant, de chemin de fichier ni de chiffre « à valider ».
- Boutique : une ligne neutre au plus, jamais de prix réel, jamais dire que le web est moins cher.
- Vocabulaire du jeu : Souffle / Breath (jamais Mana), noms de classe en anglais, rangs affichés D à S.
- Ne jamais réécrire l'entrée d'une version déjà posée : une correction va dans la version suivante.
- Avant de choisir un numéro : `git fetch`, puis vérifier `origin/release/*` et la prod, car un autre développeur pose en parallèle.
- Le changelog est hors `content_hash` : le modifier ne demande pas de régénérer le hash.
- Discord : une note par version, silencieuse, avec ces mêmes lignes courtes.

## Database Structure

- **`_meta/`** — Version info (`version.json`), changelog joueur (`changelog.json`), ideas backlog (`ideas_to_integrate.json`), 14 design suggestions in `suggestions/` (`.txt`), carnet de conception (`carnet/`, `conception_*/`). Pas de `ROADMAP.md` (absent du depot ; `_meta/index.json` le cite encore). Les plans et audits livres sortent vers l'archive hors depot (`Old_fichier_md_a_ne_pas_suivre/cleanup_<date>/`).
- **`classes/`** — 6 base classes (warrior, mage, healer, archer, rogue, artisan), each with `skills.json`, `passives.json` and one `<subclass>_passives.json` per subclass (since 0.25: ONE active subclass passive `subclass_passive`, always on, with a variant per tier3; format and shared rules in `systems/subclass_passives.json`; the old 3 stat passives per subclass are gone). Also `common_passives.json` (10 universal passives) and `_classes_index.json` (6 classes x 4 subclasses x 2 tier3 = 48 tier3 specs)
- **`combat/`** — Targeting system (`targeting.json` : patterns de zone. Seule la clé `patterns` est lue par le moteur, le reste du fichier est documentaire), LoS mechanics, ability ideas
- **`config/`** — Combat formulas (`combat.json`), game constants (`game.json`), monster AI (`monster_ai.json`), skill system (`skill_system.json`), role tags (`roles.json`), monster skill scaling, **monster scaling model (`monster_scaling_model.json`: derived-stats architecture — see Monster Structure)**, **récompenses (`rewards.json`: propriétaire unique XP/or/drop — voir « Récompenses »)**
- **`entities/`** — Monsters (`monsters.json`), NPCs, boss mechanics, summons (`summons.json`: max 6/team), monster variants, healer/support monsters
- **`items/`** — Equipment (10 slots, 5 rarities, T1-T5 scaling), consumables, materials, panoplies (25 sets with intentional Hebrew names), loot tables, currencies. No equipment affixes since 2026-12-15: a piece = base stats (template x rarity power_mult, rolled 80-100 %) + main stat + 1 to 4 substats (`equipment_scaling.json` `line_weights`, `roll_max_percent`, `tier_system.sub_ranks_per_tier`; `equipment_stats.json` `roll_spread`)
- **`stats/`** — 40+ stat definitions, class base stats, growth rates, status effect definitions with IDs (`stats/status_effects.json` is the single canonical source for all status effects — definitions, balance rules, durations, stacking, formulas)
- **`systems/`** — Economy, guilds, achievements, PvP, leaderboards, enhancement, keystones (stigmates : objets equipables, 4 emplacements niv. 30/50/70/100 ; une variante ne s'equipe qu'une fois, deux variantes d'une meme famille peuvent se porter ensemble, decision Charleston 22/11), Koro cards (cross-class skills, C/B/A/S/SS ranks ; AUCUNE carte pour les manoeuvres de specialisation niveau 60, decision Charleston 11/11, `systems/koro.json card_generation.excluded_tier3_signature_movement`), encounter stars (0-5 difficulty), boutique/battle pass, daily rewards, social, progression
- **`ui/`** — Cosmetics (`cosmetics.json`), emotes (`emotes.json`)
- **`world/`** — Zones, quests, dungeons, lore, whispers (found-text), world map
  - **Donjons ouverts** (`dungeons.json` `spawn_model: fixed_groups`) : procédure, règles de parcours et pièges dans `world/DONJONS_OUVERTS.md` ; validateur `scripts/dungeon_content.py` (lancé par la CI).

## JSON Conventions

### Bilingual Text (i18n)
- FR is the **source language**; EN is the translation
- Fields: `name_fr` / `name_en`, `description_fr` / `description_en`
- **Skill descriptions** (player and companion skills): follow `docs/SKILL_DESCRIPTIONS.md` (plain words, the target named, numbers from the data, exact status names, no cost/cooldown/cast time).
- `correction_traduction.md` contains the canonical FR/EN glossary for stats, status effects, and internal terms — internal code terms (e.g. `row_3`, `rect_2x3`) must NEVER appear in player-facing text
- Panoplies' Hebrew names are intentional lore — do not translate
- **Resource:** The universal resource is called **Souffle** (FR) / **Breath** (EN), NOT "Mana". Field key `mp` and `mana_cost` remain as technical abbreviations but all player-facing text uses Souffle/Breath.

### Lore-Aligned Class Naming
The game is Bible-inspired but NOT preachy — dark themes exist (Occultist, Cardmaster) because the message is about love and grace, not avoidance. The lore shows consequences and redemption, not condemnation.

| Old name | New name | Reason |
|----------|----------|--------|
| Soulreaper (Healer) | **Martyr** | Self-sacrifice healing, not blood magic — fits the "no greater love" theme |

Classes kept as-is (game-sounding names, nuanced lore):
- **Occultist** — Studies the Abyss, walks a fine line between mastery and ruin
- **Cardmaster** — Reads probability patterns the Rifts introduced, card visual identity is core to the class (NOT linked to Koros)

Three sources of power in the lore:
1. **Martial mastery** (training, discipline) — Warrior, Archer, Rogue, Artisan
2. **Arcane study** (understanding Rift/Abyss forces, risky path) — Mage (Occultist is the most dangerous)
3. **Sacred gift** (inherited from the Creator's Alliance) — Healer

### Subclass Design Fields
Each subclass in `_classes_index.json` has two design-only fields:
- **`fissure_relation`** (EN) — How the subclass relates to the Fissures/Rifts. Each subclass represents a different response.
- **`souffle_usage`** (EN) — How the subclass channels Breath. Informs the writing style of player-facing descriptions.

These fields are **NOT player-facing**. They are internal design notes used to maintain lore coherence when writing `description`, `lore`, `wiki_intro`, and skill descriptions.

### Le Lien / The Bond
The thematic opposite of the Fissures. Fissures = separation, corruption, isolation. Lien = connection between beings, the Creator's other gift.

**CRITICAL:** Le Lien must NEVER be named as a game system, a stat, or an explicit mechanic. It is a narrative undercurrent woven naturally into descriptions. Examples of natural Lien expression:
- Warlord: "Avec les leurs, ils sont invincibles"
- Martyr: "donner sa vie pour ceux qu'on protège"
- Healer passive "Lien de Vie" / "Life Bond" (already exists)

### Faction System (Level 60)
Players choose a faction at level 60. Subclass lore must NOT lock players into a "good" or "bad" alignment. Descriptions should focus on technique and approach, not morality. The moral dimension comes from the faction choice.

### ID Conventions
| Entity | Prefix | Example |
|--------|--------|---------|
| Monster | `mob_` | `mob_rat` |
| Skill | `skill_<class>_` | `skill_warrior_heavy_strike` |
| Passive (class) | `p_<abbr>_` | `p_war_fortified_resolve` |
| Passive (common) | `p_common_` | `p_common_resilience` |
| Zone | `zone_` | `zone_forest` |
| Item (equipment) | `item_` | `item_iron_sword` |
| Weapon | `wpn_<type>_b<bracket>` | `wpn_sword_b1` |
| Material | `mat_` | `mat_rat_tail` |
| Consumable | `cons_` | `cons_health_potion` |
| NPC | `npc_` | `npc_merchant` |

### Rank letters: internal vs displayed

- **⚠️ LETTRE INTERNE ≠ LETTRE AFFICHÉE (décision produit 2026-10-01)** : en data, en base et dans les ids, les rangs restent `C/B/A/S/SS` (ou 1..5) et ne changent JAMAIS (`koro_<x>_c..ss`, `book_<x>_rank_c..ss`, `ks_<x>_*`, champs `rank` / `quality_cap` / `contract_rank`, `custom_data.rank`) : ces objets sont dans les inventaires en prod. Le joueur lit **D, C, B, A, S** (C→D, B→C, A→B, S→A, SS→S). Tout texte joueur écrit en data (noms `(X)`, `au rang X`, titres de contrat, suffixes de variantes de ressource) porte la lettre AFFICHÉE ; règle et table dans `systems/professions.json` `quality.display_letters`, garde CI `validate_cross_references.py` étape 7b. Les générateurs (`generate_koro_catalog.py`, `gen_pet_books.py`) écrivent déjà la lettre affichée. Les rangs I..V (équipement, pierres, arène) ne sont pas des lettres. Côté client : `RankDisplay.letter()`.

### Keystones (stigmates) : rangs, identifiants, règles

Trois écritures d'un même rang, à ne JAMAIS renommer (objets en inventaire en prod, décision Charleston du 23/11 : on documente le décalage, on ne touche ni au code ni aux noms) :

| Suffixe d'id d'objet (`items/keystone_items.json`) | Rang interne (`rank`, runtime `@C..@SS`) | `rank_index` | `level_req` | Lettre affichée au joueur |
|---|---|---|---|---|
| `ks_<famille>_a` | C | 1 | 1 | D |
| `ks_<famille>_b` | B | 2 | 21 | C |
| `ks_<famille>_c` | A | 3 | 41 | B |
| `ks_<famille>_s` | S | 4 | 61 | A |
| `ks_<famille>_ss` | SS | 5 | 81 | S |

- **Piège propre aux stigmates** : leur suffixe suit l'ORDRE des rangs (`_a` = 1er rang = C), pas la lettre interne. `ks_x_c` est donc le rang interne **A** (affiché B), alors que chez les cartes Koro (`koro_<x>_c`) et les grimoires de familier (`book_<x>_rank_c`) le suffixe EST la lettre interne (`_c` = C, affiché D). Lettres internes C..SS et lettres affichées D..S sont, elles, communes aux trois familles (section précédente).
- **Emplacements** : 4, débloqués aux niveaux 30 / 50 / 70 / 100 (`systems/keystones.json rules.slots_unlock_levels`, `max_active` 4).
- **Équipement** : une variante ne s'équipe qu'une fois ; deux variantes d'une même famille se portent ensemble (décision du 22/11, `rules.one_per_variant`, index `uq_keystone_family` retiré par la migration back 152).
- **Valeurs par rang** : `runtime` = rang C, `runtime_scaling` = bornes [C, SS] par pointeur JSON, B/A/S interpolés linéairement (`shared/domain/keystone_runtime.hpp`). ⚠️ Le serveur ARRONDIT à l'entier une valeur écrite en entier (`15`), le client (`keystone_catalog.gd`) n'arrondit que si `runtime_ui.integer` est vrai : écrire une recharge ou une durée en virgule (`15.0`) pour que serveur et fiche affichent la même valeur aux rangs intermédiaires.
- **Plus de `class_keystones`** (retiré le 23/11, six paniers vides) : toutes les familles vivent dans `common_keystones`.

### Equipment & Icon Contract (rework C→SS)

**130 items de base** = 30 armes (6 types × 5 rangs) + 90 armures (6 slots × 3 poids × 5 rangs) + 10 bijoux (anneau/collier × 5 rangs). Déployé prod (`bb4ced2`).

- **Nomenclature d'ID** : armes `wpn_<type>_b<N>` (bow/dagger/scepter/staff/sword/tool), armures `<slot>_<poids>_b<N>` (ex `cape_light_b2`, `chest_heavy_b4` ; poids = light/medium/heavy), bijoux `acc_*`.
- **Rang = bracket = band de niveau** : `b1`=C=lv1-20, `b2`=B=21-40, `b3`=A=41-60, `b4`=S=61-80, `b5`=SS=81-100. Le `b<N>` de l'ID EST le rang.
- **La rareté (common→legendary) est un axe SÉPARÉ** (puissance de base `power_mult`, nombre de sous-stats `line_weights`), à ne pas confondre avec le rang.
- **Niveau requis = bas du sous-rang** (refonte du 2026-12-15) : chaque rang de 20 niveaux a `tier_system.sub_ranks_per_tier` (4) sous-rangs de 5 niveaux ; une pièce niv. 75 requiert 71. Le serveur l'écrit dans `custom_data.level_req`, avec `item_level` et `lines {used, max}`.
- **Rareté d'un objet FABRIQUÉ : UN seul bloc**, `systems/professions.json` `quality` (poids, décalages, `max_shift`, puis le plafond `quality_cap` de la recette ; AUCUN plancher par rang de métier depuis le 2026-10-16, `min_rarity_by_profession_rank` est refusé par la CI et le serveur ; ancien modèle et anciens planchers gardés sous `_superseded` pour comparaison), lu par un seul module serveur (economy `crafting/crafted_rarity`) pour TOUT lieu de fabrication. La Forge du village ne fabrique plus d'équipement (2026-10-16) : `items/recipes.json` = fusions de pierres seulement. Ne jamais recréer un bloc `crafting` dans `equipment_scaling.json` (la CI le refuse).
- **⚠️ CONTRAT ICÔNE : l'icône = l'ID de l'item.** `base_items` = squelettes d'IDs (contrat icône) ; les items ont `icon: null` et se résolvent par ID côté client. **Un asset d'icône DOIT être nommé exactement comme l'item** (`wpn_bow_b3.png` pour `wpn_bow_b3`). Ne JAMAIS renommer un item sans renommer son asset (et inversement) — c'est ce qui a cassé les capes (items renommés `light/medium/heavy`, assets restés `cloth/silk`) et les 30 armes (assets en français `arc_rank_a`). Mapping de migration : `_meta/icon_migration.json`.
- **Stats dérivées, pas hand-authored** : `base_items.base_stats` est vestigial (jamais lu). Le `StatRoller` roll depuis `items/equipment_stats.json` (QUOI + magnitude) × `items/equipment_scaling.json` (COMBIEN, level→mult). Voir mémoire `project_equipment_loot_rework`.
- **CI** : `scripts/validate_cross_references.py` étape 6 valide que tout `recipes.json` `output_item` existe (sinon item fantôme : id brut affiché, icône vide, pas de stats). Étape 7 : les 5 bandes de rang C→SS sont **recopiées dans 3 fichiers** (`panoplies.json _meta.rank_system`, `uniques.json _meta.rank_system`, `equipment_scaling.json tier_system.tiers`), chacun lu par des consommateurs distincts et aucun ne lisant celui d'un autre. L'étape vérifie que bornes, `rank_label` et `stat_multiplier` concordent — le vrai risque n'est pas le désordre mais la dérive silencieuse (écart de multiplicateur invisible en test, rang non résolu côté client). ⚠️ `recipes.json` a un **homonyme** : `_meta.craft_ranks` (ex-`rank_system`, renommé 2026-08-13) = rangs de **craft** par bandes de 10 niveaux, sémantique incompatible — l'étape 7 échoue si le nom `rank_system` y revient. Le rangement propre (un `_meta/item_ranks.json` unique) reste à faire : il touche 6 lecteurs sur 2 dépôts, la garde CI rend son absence sans danger en attendant.

### Skill Structure
- **Tiers:** `filler` (low CD, always usable), `basic`, `advanced`, `ultimate`
- **Per character:** 15 skills (5 base + 5 subclass + 5 tier3) in the original layout, max 100 skill points, 150 needed to max all (intentional -50 deficit forcing build choices). Since 2026-11-12 (decision Charleston, a valider): skills are ADDED, none removed. Every subclass has 6 subclass skills (the 6th sits before the ultimate) and the Falconer has 7 (Great Falcon summon + Blinding Dive), so 16 skills (17 for the Falconer), 160 (170) points to max all, budget still 100, deficit -60 (-70). Never assume a fixed subclass kit size in code: derive it from `classes/<class>/skills.json`
- **Skill levels:** 0-10, 1 point each
- **Skills added on 2026-11-12 (a valider):** Healer: Holy Nova (Lightbringer), Living Brambles (Lifewarden), Shared Breath (Cantor), Transfusion (Martyr). Warrior: Hammering (Guardian), Quarry (Berserker), Breach (Weaponmaster), Kill Order (Warlord). Mage: Frost Nova (Elementalist), Blood Pact (Occultist), Support Card (Cardmaster), Arcane Rampart (Spellblade). Rogue: Silencing Strike (Shadowblade), Piercing Thrust (Duelist), Hook (Corsair), Scramble (Trickster). Artisan: Whetting (Blacksmith), Healing Potion (Alchemist), Pan Toss (Chef), Breath Song (Musician). Archer: Marking Arrow (Ranger), Great Falcon summon + Blinding Dive (Falconer), Glue Ball (Ballmaster), Covering Fire (Gunslinger).
- **Base skills added on 2026-11-13 (a valider):** every class has 6 base skills, the new one appended at the end of `base_skills`: Raise Shield (Warrior), Heavy Arrow (Archer), Breath Orb (Mage), Blessing (Healer), Poisoned Dagger (Rogue), Crafted Bomb (Artisan). So 17 skills per character (18 for the Falconer), 170 (180) points to max all, budget still 100, deficit -70 (-80). Never assume a fixed base kit size either (services/character `tournament_loadout.hpp` required exactly 5 on release/0.21.10; branch `fix/tournament-loadout-base-skills-0211` puts EVERY base skill in the tournament kit, 6th and 7th included, Charleston 2026-11-15). **7th base skill, combo (2026-11-15, a valider):** Eviscerate (Rogue), Tool Finisher (Artisan), Deadly Shot (Archer), Arcane Detonation (Mage), Overflowing Grace (Healer), Challenge Punish (Warrior, its x2 needs `challenged`, which Taunting Shout applies too since 2026-11-15), appended after the 6th. Expose Flaw (Artisan) also applies 5 Armor Down stacks (armor broken). So 18 skills per character (Falconer 19), 180 points to max all (190), budget still 100, deficit -80 (-90), kept on purpose.
- **Trickster Scramble:** Scramble (skill_rogue_trickster_scramble, target `any`, movement `scramble`) moves an ally, an enemy or the caster to a random free cell exactly `scramble_distance` steps away (server-drawn; no such cell = it stays; any half of the board), +1 cell at ranks 5 and 10 (`rank_milestones` bonus `movement_distance`).
- **Formula:** `damage = base_power + (scaling_percent% * scaling_stat)`
- **Required fields:** `id`, `name_fr`, `name_en`, `tier`, `target`, `pattern`, `damage_type`, `scaling_stat`, `base_power`, `scaling_percent`, `mana_cost`, `cooldown`, `description_fr`, `description_en`, `tags`
- **Optional fields:** `effect`, `effect_duration`, `buff`, `debuff`, `heal_power`, `shield_value`, `vfx_type`
- Skill `effect`/`buff`/`debuff` values must reference valid IDs in `stats/status_effects.json` (CI validates this)

### Portée d'un sort

La portée est portée par le **PERSONNAGE**, pas par le sort : `config/roles.json` `base_range`, en
distance Manhattan sur le plateau 12x6 (diagonale = 2). Un sort sans champ `range` hérite du
`base_range` de son lanceur. Un `range` explicite est une **dérogation, volontairement rare** :
remplir `range` partout figerait chaque sort et casserait l'héritage.

Échelle en vigueur (revue 2026-09-02, depuis le rang de front, rang 5 sur l'ancien 10x6 et 6 sur le 12x6, qui est la position par défaut car les
joueurs remplissent les slots front-to-back) :

| portée | qui | cases ennemies atteintes sur 36 (12x6) |
|---|---|---|
| 2 | warrior et ses 4 sous-classes, rogue et ses 4, martyr, blacksmith | 4 |
| 3 | spellblade, artisan, alchemist, chef, musician | 9 |
| 4 | mage, elementalist, occultist, cardmaster, healer, lifewarden, lightbringer, cantor | 15 |
| 5 | archer, ranger, falconer, ballmaster, gunslinger | 21 |

Sur le 12x6 (depuis le 2026-10-17, six rangs par camp) ces chiffres sont inchangés jusqu'à 5 : seules les
cases du sixième rang s'ajoutent, et elles sont hors d'atteinte. 6 couvre 27 cases sur 36, 7 en couvre 32.
Les portées n'ont PAS été montées avec la grille (décision Charleston) : le déplacement est au cœur
du jeu, on peut fuir, et un archer resté dans un coin ne touche plus personne, c'est voulu.

Sur l'ancien 10x6, 6 couvrait 26 cases sur 30, soit 87 % du
plateau ennemi, et le placement ne se jouait plus.

**Deux règles du moteur à connaître avant d'écrire un chiffre :**

1. **Plancher AOE.** Une zone SANS `range` explicite est placée à `max(base_range, 5)`, le 5 venant de
   `config/game.json` `combat_reach.aoe_placement_floor`
   (`room.cpp`). Une classe sous 5 ne verra donc sa réduction s'appliquer qu'à ses sorts
   mono-cible. Conservé sur décision produit, mais c'est lui qui décide de l'ampleur réelle d'un
   changement de `base_range`, pas le chiffre écrit.
2. **Sorts bénéfiques sur allié.** Ils sautent entièrement le test de portée (`room.cpp`), donc
   soins, boucliers, buffs et auras ne sont pas concernés par `base_range` aujourd'hui.
   Ticket BE-S10 ouvert pour changer ça.

#### Nova centrée sur le lanceur : c'est `target` qui tranche, jamais la description

Un sort de zone dont le texte dit « autour de lui », « tourbillon », « rayonne » doit porter
`range: 0`, sinon le plancher AOE le rend posable à 5 cases (un Berserker à portée 2 projetait
son tourbillon d'acier à 5 cases). Le moteur prévoit ce cas.

Mais **ne jamais se fier au texte seul** pour décider :

- `target: self_and_enemies`, ou un texte qui dit « autour d'**elle** » en parlant du lanceur
  → centré sur le lanceur → `range: 0`
- `target: allies` ou `ally` avec une **cible désignée** (« l'allié visé », « la cible et les
  alliés autour d'elle ») → centré sur la CIBLE → la portée reste **héritée**

Poser `range: 0` sur le second cas casse le sort : le soigneur ne peut plus bénir que lui-même.
Erreur commise puis rattrapée le 2026-09-02, trois sorts sur neuf étaient des faux positifs.

#### Dérogations en vigueur

Sept sorts portent un `range` explicite parce que l'ARME du sort n'est pas celle de la classe :
`skill_artisan_grapple` (7, treuil), et la ligne Corsair/Gunslasher du Rogue (4 à 5, armes à feu
greffées sur une classe de contact). Ces tirs **ignorent volontairement la ligne de vue** : c'est
le seul outil du Rogue contre ce qu'il ne peut pas atteindre, la LoS les viderait de leur intérêt
(décision 2026-09-03). Six autres sorts portent `range: 0` au titre de la règle nova ci-dessus.

### Passive Structure
- **Per character:** 10 class-specific + 10 common = 20 passives, max level 20 each
- **Effect ops:** `add_percent`, `add_flat`
- **Fields:** `id`, `name_fr`, `name_en`, `max_level`, `description_fr`, `description_en`, `effects[]` (each with `stat`, `op`, `value_per_level`)

### Monster Structure
- **Required fields:** `id`, `name_fr`, `name_en`, `category`, `base_level`, `danger_level`, `tags[]`, `ai_role`, `stat_archetype`, `threat_tier`, `rarity`, `base_xp` (XP of this monster at level 1, multiplied by its real level: `config/rewards.json` `combat_xp`; integer >= 1, 0 only with `no_loot: true`), `gold_weight` (0.0-3.0), `base_stats{}`, `drops[]`
- **Stats DÉRIVÉES, plus de hand-authoring (pivot 2026-07-31) :** `stat(mob, lvl) = base_lv1[stat_archetype] × curve(lvl) × tier_mult × rarity_mult`. Source de vérité = **`config/monster_scaling_model.json`**. Le tuning des stats à la main par niveau est mort (il causait une dérive non-monotone lv60-100 : un mob lv72 plus faible qu'un lv61). `base_stats{}` reste dans le fichier comme cache/legacy le temps de la transition — le moteur bascule vers la dérivation au spawn (scaler `combat_host`). **Ne plus tuner `base_stats` à la main : ajuster `base_lv1[archetype]`, `tier_multipliers`, `rarity_multipliers`, ou la `level_curve` du modèle.**
- **`stat_archetype` (7)** : tank / brute / assassin / archer / mage / controller / support. Pilote les STATS (ratios lv1 + profil crit). **Distinct de `ai_role`** (qui pilote l'IA + le kit de skills). Split archer (physique) vs mage (magique). Mapping des 11 `ai_role` → 7 archétypes dans le modèle (`archetype_consolidation`).
- **`inert: true` (optionnel, 2026-10-19)** : cible inerte (aujourd'hui seulement `mob_training_dummy`). Le combat garde ses `base_stats` (exempte du modèle de scaling) et ne lui donne ni IA, ni auto-attaque, ni le `basic_attack` de repli qu'un kit vide recevait. Sans ce drapeau, un monstre sans sort frappe quand même avec `basic_attack`.
- **`threat_tier` (5)** : fodder / standard / tough / elite / boss — multiplicateur de menace (hp/atk/def par tier). **`rarity` (4)** : normal / magic / rare / champion — overlay variant (défaut `normal`). Multiplicateurs dans le modèle. (Les mults de STATS vivent dans `monster_scaling_model.json` ; le mult d'**XP** par palier vit dans `config/rewards.json` famille `monster_threat_tier`.)
- **Les monstres portent du crit « comme les joueurs » :** `crit` / `crit_damage` / `armor_pen` viennent de l'archétype (assassin/archer élevés, tank quasi nul). Le moteur les applique au calcul mob→joueur. Ces 3 stats **ne scalent PAS** avec la courbe (ce sont des taux). Seuls hp/atk/def/mr/mp/speed scalent.
- **Un seul stat offensif `atk`** (pas de `mag` séparé) ; le `damage_type` du skill route vers `def` ou `magic_resist` du JOUEUR. Le `def`/`mr` du MOB gère sa propre mitigation.
- Un boss signature peut porter un `stat_override` / `stat_scalar` optionnel pour se démarquer sans casser le modèle.
- **`roster_status` (2026-08-02)** : `active` (défaut) = le monstre est dans le roster jouable ; `shelved` = parqué hors rotation (scaffolding endgame lv50-100 + échelle bosses Fissure pas encore dessinée). Le layer de spawn/presence ne sort QUE les `active`. **`art_pending: true`** = le sprite n'existe pas encore côté client (`kanarion_front/assets/monsters/`), tourne sur le fallback silhouette grise. **État courant : 107 active(art ok) + 16 active(art_pending, dont chaîne Edric = Acte 1 prioritaire) + 54 shelved.** Rien n'est supprimé (préserve refs quêtes/donjons + lore). Voir mémoire `project_monster_affix_refactor`. Le système préfixe/suffixe (affixe) sera rebâti proprement plus tard sur cette base saine.
- **Tags catalog:** beast, humanoid, undead, elemental, demon, corrupted, ranged, melee, caster, tank, swarm, elite, boss, assassin, healer, support, artillery
- Loot table `item_id` references must exist in items files (CI validates this)

### Mercenary Structure (`entities/mercenaries.json`)
Bots IA hires par les joueurs, jouent les classes du jeu en combat (1 par character max v1, persiste 24h Redis cote backend). Reutilises pour bots PvP futurs (juste `source_mode` et `balance_profile` differents).

- **Required fields:** `id`, `archetype_id`, `name_fr`, `name_en`, `class_id`, `level_offset_from_player`, `skill_loadout[]`, `ai_profile`, `balance_profile`, `cost_gold`, `icon`, `description_fr`, `description_en`
- **Optional:** `subclass_id` (null si base class uniquement)
- **ID convention :** `merc_<class>` (ex: `merc_warrior`)
- **Class IDs valides :** warrior / mage / healer / archer / rogue / artisan
- **Skill loadout :** 3-5 skills basiques par classe (filler / basic / advanced). Le serveur les pre-resout au ROOM_SETUP (pas de DataDB lookup en combat). Cross-ref valide par CI : chaque skill_id doit exister dans `classes/<class>/skills.json`
- **Balance profile :** doit exister dans `config/mercenary_balance.json` (ex: `solo_helper_v1`)
- **AI profile = un ROLE, jamais un nom de classe ni un nom invente.** La valeur doit etre
  une cle de `config/monster_ai.json` `ai_roles` : `artillery`, `assassin`, `berserker`,
  `bruiser`, `brute`, `caster`, `controller`, `healer`, `support`, `tactician`, `tank`.
  Meme table que les monstres et les familiers, il n'y en a pas d'autre.

  ⚠️ **Cette ligne disait le contraire jusqu'au 2026-09-22** (« Valeurs : warrior / mage /
  healer / archer / rogue / artisan »), et la data avait suivi : **29 archetypes sur 30**
  portaient un nom de classe ou un `bot_ai_*_v1` invente. Aucun n'existe dans la table, donc
  `get_role` rendait nul et TOUS les mercenaires du jeu — arene comprise — se battaient en
  `brute` par defaut. Rien ne le signalait : un mercenaire agit, simplement pas comme sa
  fiche l'annonce. Les 134 familiers, eux, avaient toujours utilise les vrais roles.

  Le service combat **refuse maintenant de demarrer** si un archetype nomme un role inconnu
  (garde de demarrage `combat_host`, meme famille que la validation des loadouts). Un role
  faux est desormais une panne au lancement, plus un comportement discretement faux.

**Cost design rule (CTO 2026-05-05) :** Les 6 archetypes de base ont `cost_gold=0` (anti-frustration nouveaux joueurs sans tuto). Augmenter uniquement sur tiers avances post-MVP (ex: `merc_ranger_elite`, `merc_occultist`).

### Mercenary Balance (`config/mercenary_balance.json`)
Profils de balance applique au spawn d'un mercenaire en combat. Format :
```json
{
  "profiles": {
    "solo_helper_v1": {
      "level_offset": -2,
      "damage_multiplier": 0.85,
      "healing_multiplier": 0.95,
      "shield_multiplier": 0.95,
      "hp_multiplier": 0.95,
      "mp_multiplier": 1.0,
      "ai_intelligence_level": 3,
      "aggro_bias": 1.0,
      "uses_high_skill_synergies": false,
      "uses_consumables": false
    }
  }
}
```
**Profils prevus :**
- `solo_helper_v1` (LIVE) : aide solo PvE, plus faible qu'un joueur correct
- `pvp_filler_v1` (FUTURE) : bot PvP, stats ≈ joueur reel (level_offset=0, multipliers=1.0)

### Mercenary Potions (`items/consumables.json`)
Potions dediees au merc (le joueur les boit, l'effet va sur son merc actif). **Echelle 5 tiers** (miroir des potions familier), **re-declaree 2026-08-16** apres une suppression accidentelle (le merc avait ete cru remplace par le familier — il ne l'est pas, cf section Familiar) :
- `cons_hp_potion_merc_t1..t5` : `effect_type=heal_merc_hp_flat`, values 40/120/280/550/900
- `cons_mp_potion_merc_t1..t5` : `effect_type=restore_merc_mp_flat`, values 30/90/200/380/600
- Prix : achat 10/30/80/200/500, vente 4/10/28/70/175

Vendues chez Milo (`npc_vendor_milo`, categorie `mercenary_potions`, tiers t1/t3/t5) comme les potions familier. ⚠️ **Depend de l'emetteur** `heal_merc_hp_flat`/`restore_merc_mp_flat` dans `economy_service.cpp handle_use_item` : sans lui les potions sont **inertes** (le recepteur `kanarion.mercenary.event.potion_applied` cote mercenary_service est intact, c'est l'emetteur economy qui avait ete supprime).

### Familiar Structure (`entities/familiars.json`)

Compagnons de combat persistants attaches au compte. ⚠️ **Le familier ne remplace PAS le mercenaire** (decision produit 2026-08-16) : le mercenaire reste recrutable par les joueurs (potions dediees, slot actif), son usage comme bot de remplissage PvP/PvE est supplementaire. Les deux coexistent cote joueur. Ne pas supprimer la ligne merc en se fiant a une ancienne doc « remplace » : c'est ce qui a orphelin 79 sacs en aout 2026. Fondation narrative : `world/lore.json` section `les_familiers` (Le Lien, les Ames, Colette).

**Runtime : 100% PostgreSQL.** Service `services/familiar/`, tables `familiars` + `character_familiar_loadouts` (migrations 050 a 067). Pas de Redis, pas de TTL, `instance_id` = UUID brut de la cle primaire. Combat lit via NATS request/reply (`FamiliarCombatGetRequest` / `Response`). Cap de niveau combat = niveau du proprietaire.

**Boucle :** drop de trace en combat -> depot chez Colette -> incubation PG minutee -> claim -> familier lv1 account-bound.

**Contenu mesure dans la data (2026-09-21) :** `entities/familiars.json` contient **134 archetypes** couvrant **65 especes**.

- **Champs d'un archetype :** `id`, `archetype_id`, `class_id`, `name_fr`, `name_en`, `description_fr`, `description_en`, `species`, `role`, `base_stats`, `growth`, `skill_loadout`, `signature_template`, `ai_profile`, `balance_profile`, `icon`
- **Convention d'ID :** `familiar_<espece>_<role>` (ex. `familiar_rat_attaque`, `familiar_belier_tank`)
- **Roles :** `attaque` / `tank` / `heal` / `utilitaire`
- **Skills :** `classes/familiar/skills.json` `base_skills` (**133 skills**). Le loadout d'une instance est tire au claim ; voir la memoire de design pour le modele de roll.
- **Balance profile :** doit exister dans `config/familiar_balance.json` `profiles` (`familiar_v1`)
- **AI profile :** meme regle que le mercenaire ci-dessus — une cle de `config/monster_ai.json`
  `ai_roles`. Les 134 archetypes sont conformes ; la garde de demarrage les verifie aussi.

**Slot progression (level-based) :** 2 slots lv1 -> 3 lv20 -> 4 lv50 -> 5 lv100, dans `config/familiar_balance.json` `slot_progression.by_level`.

**Rarete = multiplicateur de stats + poids de roll a la capture**, dans `config/familiar_balance.json` `rarity_multipliers` : common ×1.00 (poids 60) / uncommon ×1.06 (25) / rare ×1.12 (10) / epic ×1.20 (4) / legendary ×1.30 (1). Pas de bonus loot, pas de slot bonus, pas de passif dependant de la rarete.

### Familiar Skills (`classes/familiar/skills.json`)
133 skills dans `base_skills`. Phase 3 Option A canonical (`stacks_to_apply` sur effets de `canonical_grid`, `value`/`duration` uniquement sur effets non-canonical comme stun/taunt/cleanse).
### Familiar Souls (`pets/pet_souls.json`)
Items tradeable a l'HDV qui contiennent le potentiel d'un familier (rarete + role) sans son experience. Une Ame ne devient un familier qu'apres invocation chez le Maitre des Liens. Une fois invoquee, le familier est lie au compte du buyer et ne peut plus etre cede.

- **ID convention :** `pet_soul_<rarity>_<role>` (16 archetypes V1 : 4 raretes × 4 roles)
- **Required fields :** `id`, `name_fr`, `name_en`, `description_fr`, `description_en`, `rarity`, `role`, `item_type: "pet_soul"`, `summon_archetype_id`, `summon_level_gate`, `stat_multiplier`, `tradeable: true`, `hdv_listable: true`
- **Cross-ref CI :** `summon_archetype_id` doit exister dans `entities/pets.json` `pets[].id`
- **Level gate par rarete :** commun lv1, rare lv20, epique lv40, legendaire lv60 (anti-abuse pay-to-win)

**Anti-abuse stack 4 couches :**
1. Reset level=1 a l'invocation (pas de transfert de progression)
2. Reroll skills a l'invocation (pas de transfert de loadout)
3. Level gate par rarete (anti-P2W lv1+legendaire)
4. Level cap to owner en combat (`pet_balance.json` `level_cap_to_owner: true`)

### Familiar Potions & Reroll Items (`items/consumables.json`)
Potions familier (le joueur les utilise via inventaire, l'effet va sur son familier actif) :
- `cons_hp_potion_pet_small` : `effect_type=heal_pet_hp_flat`, `value=50`
- `cons_mp_potion_pet_small` : `effect_type=restore_pet_mp_flat`, `value=30`

Items de reroll skill (rerolls des skills aleatoires deja attribues) :
- `cons_pet_skill_reroll_one` : `effect={type: "pet_reroll_skill", target: "random_one"}` (uncommon, 200g)
- `cons_pet_skill_reroll_choose` : `effect={type: "pet_reroll_skill", target: "player_choice"}` (rare, 600g)

### Coffres à choix (`items/consumables.json` section `choice_chests`, 03/12)
Objet du sac (`item_type: "choice_chest"`, `effect.type: "choice_chest"`) qui liste des options ; le joueur en prend UNE, le serveur economy livre (aperçu `CHOICE_CHEST_PREVIEW` 0x04C0 -> 0x04C1, ouverture `CHOICE_CHEST_OPEN` 0x04C2 -> 0x04C3 ; USE_ITEM refusé, rien consommé ; sac plein : le contenu part au courrier, le coffre est quand même ouvert). Conception : `_meta/carnet/packs_uniques.md`.
- Option : `choice_id` (jamais `id`, réservé aux objets : le validateur ramasse tous les `id`), `name_fr/en`, `description_fr/en`, `icon_item_id` (l'icône de la carte = celle de cet objet), `grants`.
- Grant fixe : `item_id`, `quantity`, `rarity` (équipement seulement : la pièce est tirée à cette rareté, sinon rareté de la data), `bound: true` (OBLIGATOIRE : tout objet livré est lié, indicateur `bound` du sac, pas de variante d'objet).
- Grant au rang du niveau : `rank: "by_character_level"` + `item_ids_by_rank` (un objet par rang I..V, dans l'ordre de `items/equipment_scaling.json tier_system.tiers` : b1 = niv. 1-20 ... b5 = 81-100, la table des rangs d'équipement, pas une deuxième). Le serveur prend le rang du niveau de celui qui OUVRE.
- Garde CI : `validate_cross_references.py` étape 12h2 (objets existants, 5 rangs, tout lié, pas de coffre dans un coffre, rareté seulement sur un équipement ou un outil).
- Une SEULE option = coffre à contenu fixe (`cons_chest_gathering_tools_r1_rare`, `cons_chest_crafting_tools_r1_rare`, 08/12) : même fenêtre, une carte. Outil (`tool_*`) avec `rarity` = qualité tirée comme une fabrication (sous-stats `tool_substats`).

### Boutique : packs et consommables (`systems/shop_packs.json`, 08/12)
Packs à achat unique par COMPTE (registre `shop_pack_purchases`, migration back 197, qui survit au wipe et garde `refund_value_diamonds`), livrés par courrier du compte, tout lié. `price.currency` = `diamonds` (prix ici) ou `store` (produit Play `systems/store_products.json` de `grant.type: pack`, AUCUN prix en argent réel dans la data). Contenus : `item`, `familiar_imprint` (poids de rareté, chances affichées), `pet_book` (rôle de l'empreinte), `premium` (jours), `bank_slots`, `bag_slots` (pas codé : pack fermé seulement). `enabled: false` = pack fermé, jamais envoyé au client. Onglet Consommables : `consumables.offers` (potions vendues en or chez les marchands, jamais de nourriture). Garde CI : étape 12h3.

### Familiar Binding Modes (lore + technique)
Deux modes coexistent V1 :
- **`character`** : seul cas = rat du tutoriel (lien narratif specifique au perso liberant la creature des Fissures). Jamais transferable, ni au compte ni a un autre perso. Voir `world/lore.json` `les_familiers.le_tutoriel_du_rat`.
- **`account`** : tous les autres familiers (drops, events, achats HDV, V3 taming). Stockes au niveau compte, accessibles a tous les persos via le Maitre des Liens (PNJ V2). Une fois invoque, jamais transferable hors du compte.

**Anti-pattern interdit :** convertir un familier `character` en `account` ou vice-versa. Le mode est immutable a la creation. Voir `entities/pets.json` `_meta.instance_fields.immutable_after_summon`.

## Game Systems Knowledge

### Récompenses (XP / or / drop) — propriétaire unique

**`config/rewards.json` est le seul endroit où l'on tune une récompense.** Toute quantité qui dépend du *contexte* d'un combat y vit : palier de menace, variante du monstre, étoiles, difficulté de donjon, acte, taille de groupe, événements, écart de niveau, cap global. La formule réelle y est écrite noir sur blanc, avec l'ordre des facteurs et la règle d'arrondi.

Le critère de rangement est le **verbe** :

| | Fichier | Contenu |
|---|---|---|
| ce que la rencontre **rapporte** | `config/rewards.json` | tous les multiplicateurs xp / or / drop |
| ce que la rencontre **est** | `entities/monster_variants.json` `star_system` | stats, IA, crit/ténacité, composition, nombre de mobs, poids de tirage |
| ce qui **drop** | `items/loot_tables.json` | tables, raretés, chances de base |

**Granularité du butin (2026-09-28).** Le commun (matériaux, consommables, pierres d'amélioration de tous rangs, chacun sur sa seule tranche de niveau de monstre depuis le 2026-11-23, `bonus_roll`, empreintes) tombe **par monstre tué**, multiplié par les familles de `multiplier_families`. Le rare (équipement, pièce de panoplie, unique, grimoire, keystone) tombe **une fois par combat et par joueur** : chance de base `base_chance_per_fight` dans `loot_tables.json`, multiplicateurs dans le bloc `fight_loot` de `rewards.json` (étoiles + bonus de présence élite/boss borné), qui n'est **pas** une famille de `multiplier_families` : voir `formula.fight_drop_chance`. Les uniques tombent d'un pool global (`unique_drops.pool_exclusions` pour en retirer un). Niveau et rang de ce qui tombe = monstre le plus haut du combat, jamais le joueur.

**Ajouter une famille** (donjons, contrats du Maître Combat, Failles) : une entrée dans `multiplier_families`, son nom dans `formula.families_order`, et c'est tout — le moteur itère l'ordre, il n'a pas de ligne par famille. Procédure complète dans `extension_procedure` du fichier.

**L'XP de combat ne passe pas par `multiplier_families`** (bascule des 248 fiches, 2026-12-18) : chaque monstre porte sa valeur de niveau 1, `base_xp` (`entities/monsters.json`), et un monstre tué rapporte `base_xp` × son niveau réel (`config/rewards.json` `combat_xp`, source `monster_base_xp_per_level`). `threat_tier` ne choisit plus que les pools de butin ; `xp_multiplier` et la courbe par niveau ne sont plus lus (le chargeur du combat et la CI refusent `xp_multiplier`). `base_xp` vaut au moins 1, sauf sur un monstre `no_loot: true`. Les contrats du tableau ont leur propre barème : `rewards.base_xp` × min(niveau du joueur, haut de tranche), `world/quests.json` `contract_xp`.

**Anti-pattern :** écrire un multiplicateur de récompense ailleurs, « juste pour ce donjon ». C'est exactement comme ça que les quatre sources précédentes sont nées — jusqu'à trois valeurs contradictoires pour l'XP à 5★ (14.0 / 3.0 / 2.3), dont une seule était lue.

**Migration en cours (étape 1/2, 2026-08-14) :** les blocs d'origine sont encore là, marqués `_deprecated_moved_to`, avec des valeurs identiques, le temps que le backend bascule ses lecteurs. L'étape 8 de `validate_cross_references.py` vérifie l'égalité tant que les deux coexistent. Étape 2 = suppression des blocs, et la garde devient anti-retour.

### Budget de puissance des objets (2026-09-28) : modèle Dofus horizontal

Trois familles, trois rôles : le **classique** à gros jet est la référence ; une **pièce de panoplie** seule vaut un peu moins (sa force vient du set complet) ; un **unique** a des stats modestes et un effet qui fait un build (fort seulement dans ce build). Tous les boutons sont dans la data, avec un défaut serveur = ancien comportement si la clé manque.

| Bouton | Fichier / clé | Valeur |
|---|---|---|
| Rareté du classique ET des pièces de panoplie | `items/loot_tables.json` `equipment_drops.rarity_weights_by_tier` + `rarity_tier_bonus_if_elite_or_boss` | par palier de niveau du combat (T1 1-20 … T5 81-100), légendaire 2 % (T1) → 8 % (T5) ; un élite ou un boss dans le combat = ligne du palier suivant (+1, plafond T5, à valider). Une ligne par palier, sinon le combat refuse de démarrer. Remplace `rarity_weights_by_danger` (Charleston 2026-10-26) |
| Stats des pièces de panoplie | `panoplie_drops.piece_stat_scale` | × 0.85 (stat principale, sous-stats et bornes affichées ; base du modèle intacte). `piece_rarity` / `piece_rarity_by_band` (légendaire fixe) supprimés le 2026-10-26 et refusés au chargement |
| Chance de panoplie par combat | `panoplie_drops.base_chance_per_fight` | 0.015 (un set de 6 pièces de sa bande en ~100 / 32 / 14 jours Casual / Regular / Hardcore) |
| Ressources de faille | `rift_drops.by_rank` | par monstre tué dans un intérieur de faille, chance fixe par rang (Griffe, Plaque, Éclat de Fissure ; pas les Braises, réservées au Chasseur de Failles), jamais en purification (2026-10-26, à valider) |
| Stats des uniques | `unique_drops.stat_rarity` / `stat_scale` | `legendary` × 0.80 ; l'unique reste affiché légendaire |
| Poids d'armure d'un set | `items/panoplies.json` `armor_type`, `pieces.<slot>.weight` (sets `mixed`), `pieces.weapon.weapon_type` | le serveur tire le modèle de base sur ce poids / ce groupe d'arme |
| Poids d'armure d'un unique | `items/uniques.json` `armor_weight` (emplacements d'armure) | tank / défensif → heavy ; physique, esquive, saignement, poison → medium ; magie, soin, soutien, Souffle → light |
| Substats pondérées par rôle | `items/equipment_stats.json` `<catégorie>.substat_weight_multipliers` | clé = poids d'armure ou essence de l'arme ; hors rôle × 0.25 (plus rare, jamais interdit) ; absent = poids du pool |

**Bonus de set** (valeurs figées dans `panoplies.json`, `_meta.notes.power_budget`) : passe 1 × un facteur k par set **mesuré en combat réel** (banc `kanarion_back/server-combat/tests/item_power_combat_probe.cpp`, hors CI) pour qu'un set complet vaille 1.05-1.15 × le classique légendaire MOYEN des mêmes emplacements dans son rôle (DPS : 0.75 × dégâts par seconde + 0.25 × survie ; tank : pression supportée 45 s ; soin : soins + boucliers par seconde). Le modèle AEP de la passe 2 sous-évaluait les pourcentages : k va de 0.02 à 1.5. Plafonds **par set** sur les pourcentages : `atk_percent` / `mag_percent` / `def_percent` / `hp_percent` ≤ 40, `crit_dmg` ≤ 60 ; plafond de jeu `crit_dmg` 300 (x3.0, `stats/definitions.json`, appliqué par `DamageCalculator::kCritDamageCap`). **Aucun set n'atteint seul un plafond du jeu** : total par stat ≤ ~la moitié du plafond runtime (crit 40, CDR 20, durées de buff / debuff 25, blocage 30, soins reçus 50, esquive 30, pénétrations 35, réduction des dégâts 37, chance d'effet 42, épines 50, vitesse d'incantation 25, vol de sort / vol de vie 25, résistance aux effets 42, dégâts 50). Garde : `FightLootTest.PowerBudget_NoSetReachesAGameCapAlone`. Sets de tournoi hors budget.

**Uniques** : un effet paie l'état que sa famille de keystone crée (`payoff_family`), passe par les statuts canoniques partagés (`damage_percent_up`, `atk_up`, `mag_up`, `crit_chance_up`… : un seul seau, plafond de charges commun), charges 1/1/2/2/3, courbe linéaire C → SS = 2 × C, `rank_scaling_map` et jetons `[R]` cohérents (tests `C3_RankTablesFollowTheLinearCurve`). Cibles mesurées au même banc (emplacement de l'unique face au classique légendaire moyen de cet emplacement) : unique de payoff 1.0-1.1 dans son build (keystone de la famille équipée), 0.7-0.85 hors build ; unique générique 0.9-1.05.

**Stats mortes interdites dans la data lootable** : `def` plat (aucune mitigation depuis le modèle de défense B, remplacé par `armor`) et `hit` (sans effet au-dessus de 100 de précision). Gardes : `FightLootTest.NoDeadStatInLootableItemData`, `NoDeadStatInAnySetBonus`, economy `StatKeyInvariant.NoDeadDefOrHitInLootableData`.

### Combat System
- **Grid:** 12x6 (depuis le 2026-10-17, tous les modes) : 12 rangs de 6 colonnes, soit 6 rangs et 36 cases par equipe. rows/cols sont serveur-autoritaires (le serveur lit `config/game.json` `combat_grids.default` et l'envoie au ROOM_JOINED). Each room supports up to 32 entities total (backend `combat.json` `max_entities_per_room`).
- **Sorts « toute la carte » retires** (2026-10-17) : un sort hostile ne couvre plus tout le plateau, il pose une zone 4x4 ou 5x5 (`rect_4x4` / `rect_5x5`). Seuls les buffs et soins purement allies gardent le motif `all`.
- **Rows:** front, mid_front, mid_back, back (positioning matters for tanks/healers)
- **Type:** Real-time with 2.0s Global Cooldown (GCD), drag-and-drop targeting
- **Line of Sight (LoS):** Auto-attacks blocked if target has units in front (same column on target's grid)
- **Damage types:** Physical (ATK-based, reduced by armor) and Magical (MAG-based, reduced by magic_resist) — no elemental rock-paper-scissors
- **AOE patterns:** single, row, column, rect, cross, ring, diagonal, chain, random, positional (front_row, back_row, mid_rows), t_pattern, v_pattern, etc.
- **Damage pipeline:** base -> crit -> damage% -> penetration -> armor/mr -> damage_reduction -> block/parry -> shield -> HP -> lifesteal/reflect

### Stats System
- 40+ stats across 6 categories: resources, offensive, defensive, precision, support, special
- Bonus types: flat, percent, or both
- Stat caps: crit 100%, armor_pen 70%, damage_reduction 75%, CDR 40%, etc.
- **A new stat (or a new source of a stat: food, rune, set...) needs a backend test proving it changes a fight**, in the same change. The backend guard `server-combat/tests/unit/test_stat_effectiveness_matrix.cpp` reads `stats/definitions.json` and fails on a stat with no test and no declared reason for being inert; the testing rules are in the backend `CLAUDE.md` ("Testing stats and effects"). Known mismatches between this data and the code: `_meta/DISCREPANCIES.md`.
- **World buffs (`stats/world_buffs.json`)**: `mode: percent` only for stats with a large total (atk, mag, hp, mp, regen). A rate stat (crit, lifesteal, hit, cdr, damage_reduction, tenacity, heal_power, healing_received, attack_speed) is `flat`: +1% crit = +1 point. In percent, +1% of 5 crit gave 0 (audit 2026-12-02).

### Status Effects — Option A (CTO 2026-04-30, contrat strict)

**Regle absolue.** Pour les `stat_modifier` stackables generiques listes dans `stats/status_effects.json` `_meta.canonical_grid`, la puissance d'un buff/debuff vient UNIQUEMENT du nombre de stacks appliques. Les champs `value` et `value_override` sont INTERDITS sur ces effets.

**Skills doivent utiliser :**
```json
{ "effect": "armor_down", "stacks_to_apply": 3, "duration": 8 }
```
**JAMAIS :**
```json
{ "effect": "armor_down", "value": 25, "duration": 8 }
```

**Mapping value originale → stacks_to_apply** (regle de migration) :
- `value` proche de `value_per_stack × N` → `stacks_to_apply: N`
- Exemple : `armor_down value=25` avec `value_per_stack=5` → `stacks_to_apply: 5`
- Si la value souhaitee depasse le total_max canonique, c'est une violation : creer un nouvel `effect_id` dedie (non-stackable custom).

**Grille canonique.** Voir `stats/status_effects.json` `_meta.canonical_grid` pour la table complete. Resume :
- Offensifs (atk/mag/damage_percent/accuracy) : 5%/stack × 5 = ±25%
- Crit chance : 5%/stack × 3 = ±15%. Crit damage : 10%/stack × 3 = ±30 (additif sur 150% base)
- Defensifs (armor/MR) : 5%/stack × 5 = ±25%
- damage_reduction : 5%/stack × 3 = ±15% (multiplicatif post-armor donc effet fort)
- evasion : 3%/stack × 5 = ±15%
- Tempo (atk_speed/cast_speed) : 5%/stack × 5 = ±25%
- Heal power : 5%/stack × 5 = ±25%. Heal reduction : 15%/stack × 3 = -45%
- DoT (bleed/burn/chill/poison/corruption/toxin) : 1 stack = formule existante. toxin reduit a 5 stacks max (etait 10).

**Comportement overflow stack.** Si `stacks_to_apply + current_stacks > max_stacks`, on applique ce qu'on peut jusqu'au cap, les stacks excedentaires sont perdus. Duree refresh selon `refresh_on_apply`.

**Enforcement strict (pas de dual-mode legacy) :**
- **CI** (`validate.yml`) : fail si une skill utilise `value`/`value_override` sur un effet de `canonical_grid`
- **Backend** (`SkillResolver` au load combat) : fail-fast, le combat service ne demarre pas si une skill viole le contrat
- **Runtime** : `apply_effect()` n'accepte plus `value_override` pour ces effets

**Exceptions ou `value` reste autorise :**
- Shields (absorb amount via `shield_value`)
- Heal flat ponctuels (`heal_power` skill field)
- DoT/HoT scaling (`caster_max_hp`, declare dans runtime de l'effet)
- Effets non-stackables custom listes dans `_meta.canonical_grid.non_stackable_special_effects` (shield_wall, hunter_mark, assassin_mark, guardian_breath, etc.)

**Anti-pattern critique :** ne JAMAIS reintroduire `value` libre pour donner une variante de classe a un effet stackable. Si le Hunter veut un mark plus fort que le mark generique, creer `hunter_mark` comme effect_id distinct, pas `marked` avec `value=15`. Le cumul `vulnerable + exposed + marked + berserk` ne doit pas atteindre +100% damage_taken en pratique normale (voir `_meta.rules_anti_amplification_chain`).

**Categories non-stackables (regle inchangee) :**
- Hard CC : stun, freeze, sleep, petrify, knockdown (refresh, max 1)
- Soft CC : slow, silence, blind, taunt, root, fear, confusion, disarm
- DoTs : poison (% max HP), bleed (ATK-based), burn (MAG-based) — chacun avec son max_stacks
- Counter effects : heal_reduction, heal_block, shield_block
- Immunity : evasion, invulnerable, untargetable, cc_immune

### Skill Description Conventions (alignment Option A)

**Resume court des infobulles (2026-10-29) :** `ui/skill_summaries.json` est GENERE par `scripts/gen_skill_summaries.py` a partir des `description_fr/en` (competences, passifs, arbre, familiers, Koro, keystones, sorts de monstre). Il ne fait qu'EXTRAIRE : phrases chiffrees, details entre parentheses retires, coupe sur une virgule avec `…` si la phrase depasse 140 caracteres. Le client l'affiche par defaut et garde la description complete derriere le bouton `+`. **Apres toute modification d'une description : `python scripts/gen_skill_summaries.py`**, puis ajouter `ui/skill_summaries.json` au commit (la CI `--check` refuse un fichier perime, une entree sans resume, un mot absent de la description, un tiret long). Ne jamais l'editer a la main. Un resume insatisfaisant se corrige dans la DESCRIPTION : mettre l'effet principal chiffre dans la premiere phrase.

Les `description_fr` / `description_en` reflètent la VALEUR EFFECTIVE appliquée, pas le nombre de stacks. Le joueur pense en % pour les buffs, en stacks pour les DoTs.

**Buffs / debuffs canonical (stat_modifier avec stacks_to_apply) :**
- Annoncer le % effectif (`stacks_to_apply × value_per_stack`)
- `atk_up stacks_to_apply: 5` (5×5%) → "+25% ATK"
- `damage_reduction_up stacks_to_apply: 3` (3×5%) → "+15% réduction de dégâts"
- `def_down stacks_to_apply: 4` (4×5 flat) → "-20 DEF" (PAS "-20%", def est flat)
- Optionnel : ajouter "(max +25%)" pour expliciter le cap quand utile (ex: Frenzy, War Anthem)

**DoTs (bleed/burn/chill/poison/corruption/toxin) :**
- Annoncer en stacks ET nom de l'effet (icônes en jeu affichent le compteur)
- `bleed stacks_to_apply: 1` → "Applique 1 charge de Saignement (max 3)"
- `toxin stacks_to_apply: 2` → "2 charges de Toxine (max 5)"
- Ne PAS annoncer en dégâts absolus (varie avec ATK/MAG)
- "(max N)" optionnel sur ultimate qui appliquent déjà le max, recommandé sur fillers

**Effets custom non-stackables nommés (iron_stance_shield, hunter_mark, steady_aim_amplifier, etc.) :**
- Souligner comme effet nommé avec parenthèse explicative
- "Active Posture de Fer (-50% dégâts subis) pendant 5s"
- "Applique Marque du Chasseur (+15% dégâts subis) pendant 8s"
- "Active Visée Stable (+50 dégâts critiques) pendant 5s"
- Le joueur doit comprendre que c'est un buff distinct avec icône/durée propre, pas un buff générique

**Scaling per-level — ce qui reste vs ce qui a disparu :**
- ✅ GARDER `(+X%/niv)` sur le scaling damage (`percent_per_level` sur `scaling_percent`)
- ✅ GARDER `(+X.Xs/niv)` sur la durée (`duration_per_level`)
- ✅ GARDER `(+X/niv)` sur le scaling heal (`heal_scaling_per_level`, `power_per_level`)
- ❌ RETIRER `(+X%/niv)` sur les valeurs d'effets canonical_grid (`value_per_level` supprimé en Phase 2 Option A)

**Unités (canonical_grid) :**
- **Percent** : atk_up/down, mag_up/down, damage_percent_up/down, accuracy_up/down, crit_chance_up/down, armor_up/down, magic_resist_up/down, damage_reduction_up/down, evasion_up/down, atk_speed_up/down, cast_speed_up/down, heal_power_up/down, heal_received_down, heal_reduction, crit_resistance_down, vulnerable, exposed, marked, berserk, lifesteal
- **Flat** : `def_up/down` (5 par stack, PAS %)
- **Crit damage** : additif sur 150% base (`crit_damage_up`: +10/stack additif, PAS %)
- **HoT** : `heal_over_time` = 1% maxHP/s par stack (scaling=max_hp)

**Skills multi-effets :**
- Lister tous les effets avec leurs valeurs effectives
- Frenzy (atk_up s.5, atk_speed_up s.4, def_down s.3) → "+25% ATK et +20% vitesse d'attaque pendant 10s. -15% DEF pendant 8s."
- Si deux effets canonical s'additionnent (Marqué + Exposé), expliciter le total : "(+20% dégâts subis cumulés)"

**Terminologie :**
- "Mana" INTERDIT en texte joueur. Utiliser "Souffle" (FR) / "Breath" (EN). Les clés techniques `mp` et `mana_cost` restent.
- Codes internes (`row_3`, `rect_2x2`, noms de patterns) JAMAIS dans les descriptions. Utiliser "ligne", "zone 2x3", "diagonale", etc.
- Voir `correction_traduction.md` pour le glossaire FR/EN canonique.

**Style :**
- Bilingue : FR source, EN traduction. Synchroniser les deux.
- Pas de tirets cadratins (—). Utiliser virgules, points, parenthèses.
- Garder l'intro narrative (lore) avant la partie mécanique (pattern existant).
- Pour DoTs avec multi-types (Brûlure + Frisson), éviter de cumuler "(max 3)" pour ne pas alourdir.

**Anti-patterns descriptions à corriger systématiquement :**
- "(+1%/niv)" sur un effet canonical_grid (le scaling per-level n'existe plus pour ces effets)
- "-25% DEF" alors que def est flat (écrire "-25 DEF")
- "Vulnérable (-15% résistances)" alors que vulnerable = +X% dégâts subis (écrire "+15% dégâts subis")
- "+50% dégâts critiques" pour `crit_damage_up` (additif, écrire "+50 dégâts critiques")
- Description annonçant +30% alors que canonical max = +25% (Frenzy avant migration : atk_up cap à +25%)

## Le content_hash se calcule sur les octets de git, jamais sur le disque

`scripts/hash_content.py` est la seule implementation. `scripts/gen_hash.sh` n'est
plus qu'une facade qui l'appelle, et le hook de pre-commit le verifie.

```bash
git add .                          # les modifications entrent dans l'index
python scripts/hash_content.py     # ecrit _meta/version.json
git add _meta/version.json
git commit
```

**L'ORDRE COMPTE, et il a change le 2026-09-28** : le script lit l'INDEX, donc
`git add` doit passer AVANT. L'ancienne version lisait le disque et pouvait donc
tourner avant.

### Pourquoi, et ce qui a casse avant

Le hash doit decrire les octets que git **stocke**, pas ceux du repertoire de
travail. Sous Windows git convertit les fins de ligne a l'extraction : le
2026-09-28, **51 fichiers sur 123** etaient en CRLF sur le disque et en LF dans
l'index. Deux commits data ont ete pousses avec un hash decrivant l'arbre local et
non la livraison, et la CI Linux les aurait rejetes.

Le piege etait double, et c'est ce qui le rendait insoluble : **le hook de
pre-commit lisait AUSSI le disque**. Il validait donc le hash que la CI refusait,
et refusait celui qu'elle attendait. Sur ce poste, aucun commit de data ne pouvait
satisfaire les deux.

### Ce qu'il ne faut PAS faire

Ajouter un `.gitattributes` avec `*.json text eol=lf` parait etre le correctif
evident. Ce n'en est pas un : **73 des 128 blobs commites contiennent du CRLF**.
Normaliser les reecrirait tous, ce qui produirait un diff de fichier entier sur
chacun et changerait le hash de toute la base. Le depot melange les deux
conventions parce qu'il a ete alimente depuis Windows et depuis Linux ; lire les
octets de git rend cette heterogeneite sans consequence, la normaliser serait une
migration a part entiere.

Les autres `.sh` du depot gardent leur fragilite CRLF connue : sous Windows,
appeler Python directement les contourne.

## Commit Workflow on Windows

```
1. Edit JSON files
2. Regenerate hash via the Python snippet above (NOT gen_hash.sh)
3. git add <specific files>   # avoid `git add .` to keep diffs clean
4. git commit -m "feat(data): short message"
5. git push origin master     # only when asked
```

Avoid `git add -i` / `git rebase -i` (no interactive support in this harness).

## Notes

- Review `config/combat.json` before modifying damage calculations — formulas are complex
- The web editor (`../kanarion-tool/kanarion-editor/`) reads this data via the `DB_ROOT` env var pointing to this repo
- Frontend & backend consume this repo as a git submodule `kanarion-meta/` — after a push here, the consumer repos must update their submodule pin (see root `CLAUDE.md` → "Windows Development Gotchas → Submodule update")
