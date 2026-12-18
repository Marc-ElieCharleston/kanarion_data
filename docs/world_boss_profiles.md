# Coffres de boss de monde, 17/12/2026

## Profils de conception

Seule la Wyverne est jouable. Ces profils restent hors du registre de jeu. Les identifiants des deux prochains boss et leurs familles de familiers restent à définir. Les six objets exclusifs attendent leur implémentation. Les rangs ci-dessous sont les codes serveur S et SS, affichés A et S.

```json
{
  "template": "world/world_bosses.json#wb_wyverne_givre/rewards",
  "exclusive_source": "world_boss_chest",
  "source_pending": true,
  "victory_only": true,
  "per_pass": {"relic_piece": 0.01, "exclusive_unique": 0.005},
  "profiles": [
    {
      "boss_id": "wb_wyverne_givre", "level_req": 60, "item_level": 75, "rank": "S",
      "relic": {"name": "Tanin", "slots": ["necklace", "ring_1", "ring_2", "cape"], "armor": "medium"},
      "unique": {"name": "Lev Tanin", "slot": "belt", "armor": "heavy"}
    },
    {
      "boss_id": null, "level_req": 80, "item_level": 90, "rank": "SS",
      "relic": {"name": "Hod", "slots": ["helmet", "chest", "legs", "boots"], "armor": "medium"},
      "unique": {"name": "Keren Or", "slot": "cape", "armor": "light"}
    },
    {
      "boss_id": null, "level_req": 100, "item_level": 100, "rank": "SS",
      "relic": {"name": "Shamayim", "slots": ["necklace", "ring_1", "ring_2", "cape"], "armor": "medium"},
      "unique": {"name": "Netzach", "slot": "chest", "armor": "light"}
    }
  ]
}
```

## Passage en jeu

Reprendre les cinq lignes team_chests, la grille equipment_rarity et les tiers du modèle. Remplacer item_level, les trois matériaux par des ressources de la zone avec recettes actives et la famille par une empreinte enregistree. Ne jamais réutiliser la famille de la Wyverne par defaut. Vérifier chaque couple role et rareté. La victoire autorise trois passes supplémentaires du pool général. Une expiration donne une pièce et les ressources de consolation.

Les reliques et uniques ci-dessus demandent des tirages dédiés au boss, séparés du pool général, hors combat ordinaire. Ne les activer qu'après création des objets et de leurs effets, avec le vrai boss_id et une vérification des sources. Les taux proposés du document de conception du 16/12 donnent, en trois passes indépendantes, 2,9701 % de chance de recevoir au moins une pièce de relique et 1,4925 % pour un exclusif. Pour cent participants, cela représente en moyenne trois pièces de relique et 1,5 exclusif. Aucun tirage exclusif à expiration.

## Volume garanti par victoire

Avec N joueurs et n1, n2, n3 joueurs classés a leur meilleur rang exclusivement, le volume est 4N + 6n1 + 4n2 + 2n3. Le classement départage les égalités par room_id. Deux compositions différentes partageant un joueur restent distinctes. Une permutation des mêmes personnages ne change rien.

| Participants | Trois équipes de quatre sans chevauchement | Pieces par joueur | Legendaires moyens hors bonus |
| --- | --- | --- | --- |
| 12 | 96 | 8 | 4,8 |
| 20 | 128 | 6,4 | 6,4 |
| 40 | 208 | 5,2 | 10,4 |
| 100 | 448 | 4,48 | 22,4 |

Surveiller le nombre de participants, de pièces revendues et de légendaires par événement. Le levier principal est la rareté. Le passage de 1,2 % à 5 % multiplie par 4,17 les légendaires à volume égal.

A 40 participants dont 12 sur le podium, le modèle précédent donnait 64 coffres (40 + 2 x 12) de 5,08 pièces standard en moyenne (4 + 3 x 0,36), soit 325,12 pièces et 3,90 légendaires. Le nouveau donne 208 pièces et 10,4 légendaires. Ces calculs excluent les passes de bonus.
