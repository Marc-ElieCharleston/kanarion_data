# Ajouter un donjon ouvert

Premier donjon livré sur ce modèle : **Égouts de Havreden** (`dungeon_rat_den`, difficulté `fissure_1`, 5 étages), le 2026-09-23.

## Paliers de difficulté

Chaque difficulté (`fissure_1`, `fissure_2`, ...) est un palier distinct, avec ses propres zones d'étage et son propre jeu de monstres. Les paliers durs appliquent des multiplicateurs écrits dans la data, rien d'autre : `difficulties.<palier>.mob_level_offset`, `hp_multiplier` / `atk_multiplier` (tous les monstres de tous les étages, lus par presence `world/dungeon_fixed_groups.cpp`), `floor_overrides`, et côté récompenses le palier `fissure_*` envoyé au combat (`config/rewards.json` / `items/loot_tables.json`, flux COMBAT). Pour les Égouts, `fissure_1` est la **version facile**, celle que propose Varn (contenu 8-12, `level_range` de la data). Les paliers plus durs viendront avec leurs zones. Le jeu est volontairement exigeant : ne pas affaiblir un palier pour le rendre « faisable ».

Un camp compte au plus **10 entités**, mercenaires et invocations compris. Un groupe de monstres en compte donc au plus 10, et le validateur le vérifie. Les invocations d'un boss respectent ce plafond (`Room::summon_monsters`).

**Le premier de `members` est le SEUL monstre pose dans la salle (17/12).** Presence ne pose qu une entite par groupe, celle de `members[0]` ; les sept autres ne sont que la composition affichee dans l infobulle (client `monster_spawner.gd` : « Leader (slot 0) = this world monster »). Donc le premier membre est ce que le joueur voit et clique, et son sprite decide si la salle est jouable. Deux regles qui en decoulent :

- **Jamais un petit sprite en tete de tous les groupes d un etage.** Le 17/12, les etages 3 et 4 de la Caldeira et du Coeur du Marais avaient la Fee rouge (56 px) ou la Grenouille de Faille (34 px a l echelle 0,4, le plus petit sprite du jeu) en `members[0]` de leurs TROIS groupes : salle vide a l ecran, donjon injouable au-dela de l etage 2, rapporte par deux joueurs. Temoin : la Caldeira etage 2 et etage 4 ont les memes positions et le meme nombre de groupes, seul l etage 4 etait bloque. Un petit sprite en tete d UN groupe ne gene pas (le Blaireau fletri, 36 px, mene un groupe de l etage 1 du Bois Fletri) tant que les autres groupes de l etage sont menes par un gros monstre.
- **Jamais le sprite le plus lourd en tete non plus.** La file de pose du client est bloquante en tete avec 3 ms par image : rien n apparait dans la salle tant que le chef et ses sept membres ne sont pas charges. La Fee rouge (288 images) et la Grenouille (328) sont de loin les plus lourdes du jeu, contre 40 a 136 pour tous les autres chefs de groupe.
- **Poids des planches d un groupe (20/12).** Le client pose un groupe quand les planches de TOUTES ses especes (chef et membres) sont chargees, et son cache de planches est borne a 24 Mo (`kanarion_front/scripts/data/sprite_sheet_cache.gd`). Jusqu a la version client du correctif (branche `draft/caldeira-marais-groupes`, `monster_spawner.gd`), un groupe de 4 a 6 especes lourdes qui depasse ce budget (Caldeira et Marais salles 3 et 4 : 26 a 37 Mo) bloquait la file pour toujours : un seul groupe visible par salle alors que presence en annoncait 3. Le correctif tient les planches du groupe en tete jusqu a sa pose ; le test client `tests/test_dungeon_room_groups_visible.gd` joue la vraie file sur les groupes de cette data, salle par salle.

La taille des sprites vit dans le client (`resources/monsters/<espece>_data.tres`, `sprite_scale`), pas dans la data : le controle automatique de cette regle a donc sa place dans la suite de tests du client, pas dans `scripts/dungeon_content.py`.

**Groupes (Charleston, 2026-09-24).** 8 monstres par groupe, 3 à 5 groupes par salle. L'étoile d'un groupe n'est pas écrite : presence la tire à chaque apparition et réapparition selon `structure.star_weights` (Égouts : 30 % 3★, 40 % 4★, 30 % 5★). Un groupe qui écrit `stars` (le boss, 5★) n'est pas tiré ; un groupe peut aussi porter ses propres `star_weights`.

## Le modèle en une phrase

Un donjon ouvert est une suite de zones d'étage **partagées** (plusieurs joueurs s'y croisent). La progression, elle, est **individuelle** : le serveur la tient en base (`character_dungeon_progress`) et décide de tout. Le client affiche le résultat et se rend là où le serveur l'envoie.

## Règles de parcours (Charleston, 2026-09-23)

| Situation | Effet |
|---|---|
| Victoire contre un groupe de l'étage | Étage validé pour **tous les participants de l'équipe gagnante**, morts compris. Téléportation automatique à l'étage suivant. |
| Dernier étage | Validé seulement si `boss.id` figure parmi les monstres tués. |
| Défaite | Retour au village, reprise à l'étage 1. |
| Sortie volontaire (quitter un étage vers une zone hors donjon) | Reprise à l'étage 1. |
| Déconnexion | Progression conservée. Au retour, entrer à nouveau reprend l'étage atteint. |
| Joueur hors du combat, spectateur | Rien. |

### Paliers et clés (Charleston, 2026-10-15)

| Règle | Où |
|---|---|
| **Une seule clé par donjon**, valable pour tous ses paliers à clé. La difficulté vient des monstres, pas de la clé. | `difficulties.<palier>.key_required`, la même sur chaque palier à clé |
| Une clé par joueur, consommée à l'entrée d'un nouveau parcours (pas à la reprise). | dungeon service |
| **Un palier s'ouvre quand le joueur a fini le palier d'avant** (boss tué au moins une fois). | `difficulties.<palier>.requires_cleared: "<palier d'avant>"` |
| La clé tombe sur les monstres d'un rang (tranche de niveau des monstres), **jamais sous le niveau du donjon** (depuis le 2026-10-30, `rank_drops` a remplacé `level_band_drops`). | `items/loot_tables.json` `dungeon_key_drops.rank_drops` |
| La clé tombe aussi sur le **boss** du donjon, **dans son donjon seulement** (combat d'un étage de palier `fissure_*`, monstre à l'état de butin BOSS : contrat C1/C2 de l'audit du butin 2026-12-02) : un tirage par joueur, personnel, jamais dans le pot commun, jamais deux clés d'un même modèle sur un même combat. Le même monstre croisé en monde ouvert n'en donne pas. Les monstres sans butin (`no_loot`) n'en donnent pas. | `dungeon_key_drops.boss_drops` |
| Seconde source : une recette par clé, avec les ressources de la tranche (Runiste). | `items/profession_recipes.json` |
| Le client ne compte pas les clés : la fenêtre d'entrée demande au serveur (0x0B2A) la clé de chaque palier, combien le joueur en a, si le palier d'avant est fini. | dungeon service |

Une règle de drop dont aucun palier déclaré ne demande la clé attend dans `_pending_rank_drops` (ou `_pending_boss_drops`) : sinon la clé tomberait sans rien ouvrir. `scripts/dungeon_content.py` vérifie tout ça ; `scripts/validate_cross_references.py` vérifie que chaque clé nommée (porte, butin, recette) existe.

### Entrée, butin et fin de parcours (audit du butin, décision 2026-12-02 (loot audit))

| Règle | Où |
|---|---|
| **`min_level` est vérifié** à l'entrée d'un nouveau parcours (`characters.level`), avant toute clé. Champ **obligatoire** (le service dungeon refuse de démarrer sans lui). La reprise d'un parcours actif n'est jamais refusée. | `min_level` ; `services/dungeon` `dungeon/entry_flow.cpp` |
| **La clé exigée vient de `difficulties.<palier>.key_required` et de nulle part ailleurs** (champ obligatoire sur chaque palier, `null` = libre). Les lignes `dungeon_templates` (migrations, `scripts/dungeon_content.py --sql`) sont comparées au démarrage : un écart (clé ou `min_level`) et le service dungeon refuse de démarrer. | `dungeon/dungeon_catalog.cpp`, `DungeonService::validate_templates` |
| **Une entrée = au plus une clé.** Deux clics ENTRER rapides n'en consomment qu'une et ne remettent jamais le parcours à l'étage 1. Une réponse tardive d'economy ne fait jamais perdre la clé : le clic suivant réutilise la même tentative (même clé d'idempotence), sinon la clé est rendue (sac plein = courrier). Une erreur après le retrait de la clé la rend aussi. | tentatives `dungeon_entry_attempts` (migration 184) |
| **Un parcours = une mort du boss.** La victoire sur le boss termine le parcours : presence ferme alors **tous** les étages au joueur (engager un groupe d'étage exige un parcours actif sur CET étage) et le renvoie au point de fin (`post_boss_zone` + `post_boss_position`, sinon `exit_zone` + `exit_position`). Refaire le boss = un nouveau parcours, donc une nouvelle clé sur un palier à clé. Il n'y a **pas** de délai de 24 h (l'ancien `dungeon_systems.loot_system.boss_loot_cooldown` n'a jamais été lu ; retiré). | presence `world/dungeon_floor_grants.hpp`, événement `kanarion.presence.dungeon.progress` |
| **Le boss paie comme un boss dans son donjon.** Presence envoie au combat l'état de butin BOSS pour `boss.id` sur les étages du donjon (MINI_BOSS pour un boss de zone du monde ouvert), sans toucher à ses PV. | presence `world/loot_state.hpp` |
| Un donjon qui ne suit pas le contrat `fixed_groups` porte `"status": "not_live"` : il n'est jamais ouvert (liste au démarrage). Sans ce marqueur, le service dungeon refuse de démarrer. Aujourd'hui : `dungeon_bandit_fort`, `dungeon_asher_tower`, `dungeon_lvl20_bandit_den` (aucun contenu inventé ; leurs champs morts `modifiers`, `lockout_type`, `loot_table_id` vers des tables `lt_*` inexistantes ont été retirés). | `dungeon/dungeon_catalog.cpp` |

Les champs `lockout_type`, `difficulties.*.modifiers` et les blocs `dungeon_systems` / `substat_system` n'existent plus : aucun code ne les lisait.

Toute nouvelle règle (durée de conservation après déconnexion, verrouillage) se décide avec Charleston avant d'être codée.

## Mécanique de boss (catalogue, 2026-11-17)

Un boss peut porter une mécanique du catalogue `entities/boss_mechanics.json` (source unique des nombres, par échelle : `story`, `normal`, `hard`, `tower_1` à `tower_4`). Le donjon ne dit que **laquelle** et **à quelle échelle** :

```jsonc
"boss": { "id": "boss_xxx", "mechanic_id": "zones_annoncees_gardien" },
"difficulties": {
  "fissure_1": { "mechanic_scale": "story", ... },
  "fissure_2": { "mechanic_scale": "normal", ... },
  "fissure_3": { "mechanic_scale": "hard", ... }
}
```

Le combat (server-combat) attache la mécanique au boss quand il apparaît dans la zone d'étage du boss de ce donjon et de ce palier. Une mécanique inconnue, une échelle absente ou un paramètre manquant : le service de combat refuse de démarrer, et `scripts/dungeon_content.py` le refuse en CI. Premier donjon à mécanique : Racines du Bois Flétri (`dungeon_bois_fletri`, zones annoncées sans limite de portée).

**Plusieurs mécaniques, lave au sol, réglage du boss par mode (Caldeira de Braise, 2026-12-09).**

| Règle | Où |
|---|---|
| `boss.mechanic_ids` peut porter **plusieurs** `telegraphed_zones` : la première est la principale (elle prend l'incantation du boss, tous ses groupes) ; les suivantes ne portent que `hit_status`, `hit_stacks`, `second_wave`, `lava`, `enabled` (annonce et impact résolus par le serveur, pose `cast_eruption`). Toute autre brique au plus une fois. | `server-combat` `content/boss_mechanic_catalog.cpp`, `scripts/dungeon_content.py` |
| Groupe `enabled` : `false` à une échelle = la mécanique ne tourne pas à ce mode (ses autres valeurs peuvent être `null`). | idem |
| Brique `lava_ground` : cases de lave tenues par le combat (`BOSS_SCRIPT` `lava_cell` / `lava_cell_end` / `boss_lava`), boss épinglé sur la première rangée de son camp, invulnérable mais ciblable sur la lave, soin, DoT qui soignent, pluie de feu. Une `telegraphed_zones` qui laisse de la lave exige cette brique sur le même boss. | `server-combat/src/combat/room_lava_ground.cpp` |
| `difficulties.<palier>.boss_stat_multipliers` `{hp, atk, mag, def, magic_resist}` : le **boss seul**, dans la salle du boss du palier, appliqué en dernier (après niveau, étoiles et tout autre multiplicateur). Les cinq clés, chacune dans [0,1 ; 50]. Absent = x1, les autres donjons ne changent pas. | `server-combat` `RoomManager::apply_boss_stat_multipliers` |

## Où vit chaque donnée

`world/dungeons.json` est la **seule** source des monstres d'un donjon. `world/zones.json` ne porte que les zones d'étage (porte d'entrée, contour, décor) et **ne redéclare jamais** de monstres.

### Dans `world/dungeons.json`

```jsonc
{
  "id": "dungeon_xxx",
  "type": "open_instance",
  "zone_prefix": "dungeon_xxx",
  "zone_id_pattern": "{zone_prefix}_f{floor}_{difficulty}",
  "min_level": 1,                      // porte d'entrée (vérifiée par le serveur)
  "recommended_party_size": [3, 5],   // affichage seulement
  "exit_zone": "village",              // où l'on revient (sortie, boss vaincu)
  "exit_position": [x, y],             // point d'arrivée dans exit_zone
  "structure": {
    "floor_count": 5,
    "groups_needed_to_advance": 1,
    "boss_floor_index": 4,             // = floor_count - 1
    "spawn_model": "fixed_groups",     // active le contrat décrit ici
    "star_weights": {"3": 30, "4": 40, "5": 30}  // tirage de l'étoile de chaque groupe
  },
  "difficulties": {
    "fissure_1": { "key_required": null },
    "fissure_2": { "key_required": "key_xxx", "requires_cleared": "fissure_1" }
  },
  "floors": [
    {
      "floor": 1,
      "mob_level_range": [8, 9],       // niveau des monstres de l'étage
      "entry_position": [x, y],        // point d'arrivée dans la salle
      "monster_groups": [
        { "id": "f1_...", "position": [x, y],        // étoile tirée (structure.star_weights)
          "members": ["mob_leader", "mob_b", "mob_c"] }   // members[0] = chef du pack
      ]
    },
    // ... dernier étage : un groupe "is_boss": true dont members[0] == boss.id
  ],
  "boss": { "id": "mob_boss", ... }
}
```

### Dans `world/zones.json`, une zone par étage et par difficulté

```jsonc
{
  "id": "dungeon_xxx_f1_fissure_1",
  "type": "dungeon_open",
  "dungeon_id": "dungeon_xxx",
  "floor": 1,
  "level_range": [1, 9],        // [0] = porte joueur = min_level du donjon. Jamais le niveau des monstres.
  "map_path": "res://scenes/world/donjons/xxx/dungeon_xxx_f1.tscn",
  "area_limit": [[x, y], ...],  // contour RoomBounds de la scène
  "combat_backdrop": "xxx_backdrop",
  "respawn_zone": "village"
  // PAS de spawn_areas, PAS de mobs
}
```

## Procédure

1. **Data** (`kanarion_database`) : écrire le donjon et ses zones comme ci-dessus.
2. **Valider** : `python scripts/dungeon_content.py --front ../kanarion_front`. Le script refuse notamment :
   - un boss absent du dernier étage ;
   - une porte d'entrée différente de `min_level` ;
   - des `spawn_areas` dans une zone d'étage ;
   - un point d'arrivée ou un groupe hors du contour de la salle ;
   - un monstre inconnu ;
   - une scène manquante ;
   - deux clés différentes dans un même donjon, une clé qui n'ouvre pas ce donjon, un `requires_cleared` qui boucle ;
   - une règle de drop de clé active sans palier qui la demande, ou une tranche sous le niveau du donjon.

   La CI le relance à chaque push.
3. **Hash** puis commit (voir `CLAUDE.md`, section Windows).
4. **Template SQL** : `python scripts/dungeon_content.py --dungeon dungeon_xxx --sql out.sql`, puis copier la sortie dans une **nouvelle** migration de `kanarion_back/tools/db-migrate/` (lister le dossier avant de choisir le numéro). Ne jamais réécrire une migration déjà appliquée. Le test `test_templates_ship_with_the_migrations` vérifie la correspondance avec `--check-sql`.
5. **Client** (`kanarion_front`) :
   - une scène par étage, avec un `RoomBounds` qui correspond à `area_limit` et le nœud `Player` placé sur `entry_position` ;
   - l'image du décor de combat déclarée dans `scripts/combat/visuals/combat_backdrop.gd` (`PATHS`), importée en compression avec perte comme les autres décors peints. Partir de `kanarion_front/tools/combat_backdrops/compose_rat_den_sewer.py` : il calcule le décor depuis le cadrage réel du combat (dalles alignées sur les cases, trottoir fin, espace avant le bord). Les générations IA ne respectent pas cette géométrie ;
   - un point d'entrée dans le monde (un interactable avec `metadata/dungeon_id`).
6. **Pins** : pousser `kanarion_database`, puis aligner `kanarion-meta` dans `kanarion_back` et `kanarion_front`.
7. **Tests** : adapter les constantes de `kanarion_back/tests/integration/test_dungeon_open_run.py` (ou dupliquer le fichier) et lancer la campagne services démarrés (`GATEWAY_TEST_MODE=1`) : `python -m pytest -m dungeon`.

## Pièges connus

- **Niveau de zone et niveau de monstre sont deux choses.** Le `level_range[0]` d'une zone d'étage est lu par presence comme niveau minimal du joueur. Les Égouts l'avaient à 8-13 et refusaient donc les bas niveaux en plein parcours.
- **`is_boss` d'un groupe de donjon est un marqueur de data, pas un drapeau de combat.** Le groupe du boss du dernier étage porte `"is_boss": true` dans `world/dungeons.json` (exigé par `scripts/dungeon_content.py`, et presence vérifie que son chef est bien `boss.id`). Presence ne l'envoie **pas** comme `is_boss` au combat : ce drapeau-là déclenche le variant « field boss » du monde ouvert (PV ×2,2), qui s'ajouterait au palier de menace `boss`. Le boss est reconnu par son identifiant (`boss.id`), pour la fin du parcours comme pour son butin (état BOSS, audit du butin 2026-12-02).
- **Portée et dernier rang.** Un lanceur ennemi placé au rang 0 est à 5 cases de la première ligne des joueurs. Les kits de portée 4 (mage, soigneur) ne l'atteignent qu'en se déplaçant. Un groupe boss composé uniquement de soigneurs et de lanceurs au fond peut devenir très long.
- **Réapparition.** Elle se règle dans `config/game.json` `spawner.respawn_seconds.dungeon_and_scripted` (60 à 180 s), une seule fenêtre pour tous les donjons, distincte de celle du monde ouvert (`world`) ; elle ne se règle pas par donjon. Avec 2 ou 3 groupes par étage partagés, un étage peut se vider temporairement.
