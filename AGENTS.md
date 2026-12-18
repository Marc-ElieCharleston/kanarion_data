# AGENTS.md

This file provides guidance to Codex (Codex.ai/code) when working with code in this repository.

## Project Overview

KanarionDB (`kanarion_data`) is a JSON-based game database for "Kanarion Online" (a mobile 2D MMORPG). This repo contains **only the JSON data** — no application code. The web editor is in a separate repo: [`kanarion-tool`](https://github.com/Marc-ElieCharleston/kanarion-tool). Both the C++ backend and Godot frontend consume this data as a git submodule (`kanarion-meta/`), pinned to the same commit.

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
- **`combat/`** — Targeting system (`targeting.json`), LoS mechanics, ability ideas. Le plateau courant est un **12x6** ; les grilles nommees de `targeting.json` sont ecrites a la main et toute grille absente retombe sur les dimensions de `config/game.json`
- **`config/`** — Combat formulas (`combat.json`), game constants (`game.json`), monster AI (`monster_ai.json`), skill system (`skill_system.json`), role tags (`roles.json`), monster skill scaling, **monster scaling model (`monster_scaling_model.json`: derived-stats architecture — see Monster Structure)**
- **`entities/`** — Monsters (`monsters.json`), NPCs, boss mechanics, summons (`summons.json`: max 6/team), monster variants, healer/support monsters
- **`items/`** — Equipment (10 slots, 5 rarities, T1-T5 scaling), consumables, materials, panoplies (25 sets with intentional Hebrew names), loot tables, currencies. No equipment affixes since 2026-12-15: a piece = base stats (template x rarity power_mult, rolled 80-100 %) + main stat + 1 to 4 substats (`equipment_scaling.json` `line_weights`, `roll_max_percent`, `tier_system.sub_ranks_per_tier`; `equipment_stats.json` `roll_spread`)
- **`stats/`** — 40+ stat definitions, class base stats, growth rates, status effect definitions with IDs (`stats/status_effects.json` is the single canonical source for all status effects — definitions, balance rules, durations, stacking, formulas)
- **`systems/`** — Economy, guilds, achievements, PvP, leaderboards, enhancement, keystones (stigmates : objets equipables, 4 emplacements niv. 30/50/70/100 ; une variante ne s'equipe qu'une fois, deux variantes d'une meme famille peuvent se porter ensemble, decision Charleston 22/11), Koro cards (cross-class skills, C/B/A/S/SS ranks ; AUCUNE carte pour les manoeuvres de specialisation niveau 60, decision Charleston 11/11, `systems/koro.json card_generation.excluded_tier3_signature_movement`), encounter stars (0-5 difficulty), boutique/battle pass, daily rewards, social, progression
- **`ui/`** — Cosmetics (`cosmetics.json`), emotes (`emotes.json`)
- **`world/`** — Zones, quests, dungeons, lore, whispers (found-text), world map

## JSON Conventions

### Bilingual Text (i18n)
- FR is the **source language**; EN is the translation
- Fields: `name_fr` / `name_en`, `description_fr` / `description_en`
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

### Portée d un sort

La portée est portée par le PERSONNAGE, pas par le sort : `config/roles.json` `base_range`, en
distance Manhattan sur le plateau 12x6 (diagonale = 2). Un sort sans champ `range` hérite du
`base_range` de son lanceur. Un `range` explicite est une dérogation, volontairement rare.

Échelle : 2 (warrior et rogue et leurs sous-classes, martyr, blacksmith) | 3 (spellblade, artisan,
alchemist, chef, musician) | 4 (mage et healer et leurs sous-classes hors martyr) | 5 (archer et
ses sous-classes). Depuis le rang de front, cela couvre respectivement 4, 9, 15 et 21 des 36 cases
ennemies du 12x6. Les portées n'ont pas été montées avec la grille (décision 2026-10-17) : on peut fuir.

Deux règles du moteur : une zone SANS `range` explicite est placée à `max(base_range, 5)`
(plancher AOE, `config/game.json` `combat_reach.aoe_placement_floor`), et les sorts bénéfiques sur allié sautent entièrement le test de portée.

Nova centrée sur le lanceur : `target: self_and_enemies` (ou un texte disant « autour d elle » en
parlant du lanceur) doit porter `range: 0`. En revanche `target: allies` avec une cible désignée
(« l allié visé ») est centré sur la CIBLE et garde sa portée héritée. Ne jamais trancher sur la
description seule : trois sorts sur neuf étaient des faux positifs le 2026-09-02.

### Passive Structure
- **Per character:** 10 class-specific + 10 common = 20 passives, max level 20 each
- **Effect ops:** `add_percent`, `add_flat`
- **Fields:** `id`, `name_fr`, `name_en`, `max_level`, `description_fr`, `description_en`, `effects[]` (each with `stat`, `op`, `value_per_level`)

### Monster Structure
- **Required fields:** `id`, `name_fr`, `name_en`, `category`, `base_level`, `danger_level`, `tags[]`, `ai_role`, `stat_archetype`, `threat_tier`, `rarity`, `base_xp` (XP of this monster at level 1, multiplied by its real level: `config/rewards.json` `combat_xp`; integer >= 1, 0 only with `no_loot: true`), `gold_weight` (0.0-3.0), `base_stats{}`, `drops[]`
- **Stats DÉRIVÉES, plus de hand-authoring (pivot 2026-07-31) :** `stat(mob, lvl) = base_lv1[stat_archetype] × curve(lvl) × tier_mult × rarity_mult`. Source de vérité = **`config/monster_scaling_model.json`**. Le tuning des stats à la main par niveau est mort (dérive non-monotone lv60-100). `base_stats{}` reste comme cache/legacy le temps de la transition — le moteur bascule vers la dérivation au spawn (scaler `combat_host`). **Ne plus tuner `base_stats` à la main : ajuster `base_lv1[archetype]`, `tier_multipliers`, `rarity_multipliers`, ou la `level_curve` du modèle.**
- **`stat_archetype` (7)** : tank / brute / assassin / archer / mage / controller / support. Pilote les STATS (ratios lv1 + profil crit). **Distinct de `ai_role`** (IA + kit skills). Split archer (physique) / mage (magique). Mapping 11 `ai_role` → 7 archétypes dans `archetype_consolidation`.
- **`inert: true` (optionnel, 2026-10-19)** : cible inerte (aujourd'hui seulement `mob_training_dummy`). Le combat garde ses `base_stats` (exempte du modèle de scaling) et ne lui donne ni IA, ni auto-attaque, ni le `basic_attack` de repli qu'un kit vide recevait. Sans ce drapeau, un monstre sans sort frappe quand même avec `basic_attack`.
- **`threat_tier` (5)** : fodder / standard / tough / elite / boss (mult hp/atk/def). **`rarity` (4)** : normal / magic / rare / champion (overlay variant, défaut `normal`). Mults dans le modèle. Les mults de STATS vivent dans `monster_scaling_model.json`, le mult d'XP par palier dans `config/rewards.json`.
- **Crit « comme les joueurs » :** `crit` / `crit_damage` / `armor_pen` viennent de l'archétype (assassin/archer élevés, tank quasi nul). Le moteur les applique mob→joueur. Ces 3 stats **ne scalent PAS** avec la courbe (taux). Seuls hp/atk/def/mr/mp/speed scalent.
- **Un seul stat offensif `atk`** (pas de `mag`) ; le `damage_type` du skill route vers `def` ou `magic_resist` du JOUEUR.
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
Potions dediees au merc (le joueur les boit, l'effet va sur son merc) :
- `cons_hp_potion_merc_small` : `effect_type=heal_merc_hp_flat`, `value=50`
- `cons_mp_potion_merc_small` : `effect_type=restore_merc_mp_flat`, `value=30`

Drops dans `items/loot_tables.json` `common_consumables.drops` chance 5%.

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

### Familiar Binding Modes (lore + technique)
Deux modes coexistent V1 :
- **`character`** : seul cas = rat du tutoriel (lien narratif specifique au perso liberant la creature des Fissures). Jamais transferable, ni au compte ni a un autre perso. Voir `world/lore.json` `les_familiers.le_tutoriel_du_rat`.
- **`account`** : tous les autres familiers (drops, events, achats HDV, V3 taming). Stockes au niveau compte, accessibles a tous les persos via le Maitre des Liens (PNJ V2). Une fois invoque, jamais transferable hors du compte.

**Anti-pattern interdit :** convertir un familier `character` en `account` ou vice-versa. Le mode est immutable a la creation. Voir `entities/pets.json` `_meta.instance_fields.immutable_after_summon`.

## Game Systems Knowledge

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
- **Grid:** 12x6 (depuis le 2026-10-17, tous les modes) : 12 rangs de 6 colonnes, soit 6 rangs et 36 cases par equipe. rows/cols sont serveur-autoritaires (le serveur lit `config/game.json` `combat_grids.default`) et envoyes au ROOM_JOINED
- **Sorts « toute la carte » retires** (2026-10-17) : un sort hostile pose une zone `rect_4x4` / `rect_5x5` ; seuls les buffs et soins purement allies gardent le motif `all`.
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

## Codex on Windows — Known Issues & Workarounds

This project runs on **Windows 11** with Git Bash. Codex's Bash tool has specific quirks on this platform. Follow these rules strictly to avoid wasting time on broken commands.

### Bash Tool Behavior

| Issue | Detail |
|-------|--------|
| **Output swallowed** | Many commands return empty stdout/stderr even on success. `pwd`, `echo`, `ls` are unreliable. |
| **Exit code 1 on success** | The Bash tool often reports `exit code 1` for commands that actually succeeded. Don't retry blindly — check the actual state. |
| **HEREDOC syntax broken** | `$(cat <<'EOF'...)` and multi-line heredocs **do not work**. Always use simple inline `-m "message"` for git commits. |
| **Piped commands fragile** | Complex pipelines (`find | sort | while read`) may silently fail or return no output. |

### Shell Scripts (.sh) — CRLF Problem

All `.sh` files have CRLF line endings (`\r\n`) because Git checks them out on Windows. Bash cannot execute them directly:
```
scripts/gen_hash.sh: line 6: $'\r': command not found
```

**Never run shell scripts directly** (`bash scripts/gen_hash.sh` → FAILS). Use the Python workaround below.

### gen_hash.sh — Use Python Replacement

The `gen_hash.sh` script **does not work** on this Windows setup (CRLF + `dirname` issues). Use this pure-Python equivalent instead:

```bash
python -c "
import hashlib, json, os, datetime
os.chdir(r'C:\Users\Charl\Documents\Kanarion Online\kanarion_database')
exclude_files = {'./_meta/version.json', './_meta/statistics.json', './_meta/index.json', './_meta/changelog.json', './_meta/ideas_to_integrate.json'}
exclude_dirs = {'.git', 'kanarion-editor', 'scripts'}
json_files = []
for root, dirs, files in os.walk('.'):
    dirs[:] = [d for d in dirs if d not in exclude_dirs]
    for f in files:
        if f.endswith('.json'):
            path = os.path.join(root, f).replace(os.sep, '/')
            if path not in exclude_files:
                json_files.append(path)
json_files.sort()
content = b''
for fp in json_files:
    content += (fp + '\n').encode()
    with open(fp, 'rb') as fh:
        content += fh.read()
h = hashlib.sha256(content).hexdigest()
with open('_meta/version.json', 'r', encoding='utf-8') as f:
    v = json.load(f)
v['content_hash'] = f'sha256:{h}'
v['last_updated'] = datetime.date.today().isoformat()
with open('_meta/version.json', 'w', encoding='utf-8') as f:
    json.dump(v, f, indent=2, ensure_ascii=False)
    f.write('\n')
print(f'Updated content_hash: sha256:{h}')
"
```

### Git Commands — What Works

**Works reliably:**
```bash
git status
git add <file1> <file2>
git commit -m "short message"
git push
git push origin master
git log --oneline -5
git diff --name-only
git rm --cached <file>
```

**Does NOT work (avoid):**
```bash
# HEREDOC commit messages — BROKEN
git commit -m "$(cat <<'EOF'
message
EOF
)"

# Complex pipelines — OUTPUT SWALLOWED
git log --oneline | head -5

# Interactive flags — NOT SUPPORTED
git add -i
git rebase -i
```

### Commit Workflow (Correct Sequence)

```bash
# 1. Regenerate hash (Python — NOT gen_hash.sh)
python -c "... (see above) ..."

# 2. Stage files explicitly
git add _meta/version.json classes/warrior/skills.json  # list specific files

# 3. Commit with simple -m
git commit -m "feat(data): add new warrior skills"

# 4. Push if requested
git push origin master
```

### When Bash Fails — Use Python as Fallback

For any command where the Bash tool returns empty output or unexplained exit code 1, wrap it in Python:
```bash
python -c "
import subprocess
r = subprocess.run(['git', 'status'], capture_output=True, text=True)
print(r.stdout)
print(r.stderr)
"
```

## Notes

- Review `config/combat.json` before modifying damage calculations — formulas are complex
- The web editor reads this data via `DB_ROOT` env var
- `gen_hash.sh` uses `sha256sum` (Linux/Git Bash) and `python` — both must be available but **the script itself fails on Windows due to CRLF** — use the Python replacement above
- On Windows, shell scripts require CRLF stripping before execution — prefer Python alternatives
