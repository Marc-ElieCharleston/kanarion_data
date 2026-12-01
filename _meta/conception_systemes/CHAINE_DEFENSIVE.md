# Chaine defensive : ce que le code fait deja, et ou sont les trous

Releve du 2026-12-01, lu dans `server-combat/src/combat/damage_calculator.cpp` et
`server-combat/src/entities/components.hpp`. Les plafonds viennent de `stats/definitions.json`.

Ce document existe parce que la defense SEMBLE absente alors qu'elle est entierement codee.
Le probleme n'est pas le moteur, c'est la data qui n'en distribue presque pas.

## Regle d'equilibrage en vigueur (decision Charleston du 2026-12-01)

**On ne baisse JAMAIS les degats globaux du jeu.** Des joueurs installes ont l'habitude de leurs
chiffres, un nerf se vit comme une perte. Pour rapprocher le temps de tuer, on monte la DEFENSE.
Avant de proposer un nerf d'offense, chercher le levier defensif et le proposer dans ce sens.

## 1. Les deux chaines, cote a cote

### Offense : multiplicative, quatre etages

Mesure avec 1000 ATQ (ce que portent les meilleurs joueurs) :

| etape | facteur | degats |
|---|---|---|
| coefficient du sort (Tir d'execution, le plus gros du jeu) | x4,20 | 4 200 |
| son rang 10 (`percent_per_level`, `BE1_PER_LEVEL_SCALING=1` est dans le .env de prod) | x7,14 | 7 140 |
| x coup critique (`crit_dmg`, plafond 300) | x3,00 | 21 420 |
| x `damage_percent` (plafond 200) | x3,00 | **64 260** |

Le crit a 31 500 dont un joueur a envoye la capture est donc atteint BIEN AVANT les plafonds
(714 % x crit 3,0 x dp 1,5 = 32 130). Le plafond reel est le double.

### Defense : sept etages, tous multiplicatifs, tous branches

Dans l'ordre exact de `DamageCalculator::calculate` :

| etape | ce qu'elle fait | plafond | atteignable par un joueur |
|---|---|---|---|
| 1. armure / RM | diviseur `100 / (100 + x)`, rendements decroissants | **aucun** | 1 513 |
| 2. esquive (`flee`) | le coup fait zero | 40 | 40 |
| 3. blocage | tirage de chance x `block_reduction` (50 %) | 75 | **14** |
| 4. parade | annule le coup entierement (sortie anticipee) | 30 | **12** |
| 5. `damage_taken_percent` / `damage_reduction` | x (1 - dr) | 75 | ~25 |
| 6. `reflect` | renvoie une part, borne pour que dr + reflect <= 75 | 50 | 0 si dr au plafond |
| 7. bouclier | absorbe avant les PV (`shield_pierce`, `shield_break`) | aucun | selon `shield_power` |

Le blocage porte sur le physique ET le magique depuis le 2026-11-26 (decision du 19/11). La parade
annule tout. Il n'y a donc **aucune mecanique defensive a inventer** : il y a des valeurs a donner.
La "defense critique" imaginee le 01/12 EST le blocage, deja code.

### Le vrai ecart

Comparer les deux dernieres colonnes du tableau defensif. Le blocage est plafonne a 75 et un tank
au maximum de ce qui est CONSTRUCTIBLE en atteint 14. La parade est plafonnee a 30, il en atteint 12.
Tout ce que la data accorde aujourd'hui :

- blocage : arbre 8 + 6, une panoplie 20, quelques uniques 4 a 8, un passif Guardian 0,3 par rang
- parade : arbre 8 + 4, les passifs Duelist 0,8 par rang
- reduction : arbre jusqu'a 25, buffs de monde 2 a 10, recettes de metier 3 a 8

## 2. Un defaut a corriger : `block_reduction` est en dur dans le C++

`server-combat/src/entities/components.hpp:314` :

```cpp
int32_t block_reduction = 50;  // % damage reduced when blocking (default 50%)
```

**Zero occurrence dans tout le depot de data.** Le blocage divise donc le coup par deux, mais
aucune construction ne peut ameliorer ce chiffre, et une valeur de gameplay vit hors de son
proprietaire, contre la regle du projet. A faire descendre dans `stats/definitions.json`. Ca ouvre
au passage un levier : un blocage qui reduirait de 70 % sur un Guardian.

## 3. Pourquoi une stat de resistance PLATE ne reglera pas le plafond

Question de Charleston : une resistance plate qui reduirait les degats AVANT la multiplication.

Le calcul est sans ambiguite. Une soustraction de `R` placee a un endroit de la chaine retire la
fraction `R / valeur_a_cet_endroit`, et cette fraction traverse tous les multiplicateurs suivants.
Donc :

- **placee avant les multiplicateurs** (sur le brut), elle retire `R / brut`. Contre le crit a
  31 500, le brut etait 7 140 : une resistance plate de 500 retire 7 %, le crit tombe a 29 300 ;
- **placee a la fin**, elle retire exactement `R` : 31 500 devient 31 000 ;
- **contre une attaque de base** de 1 000 (coefficient 0, le brut EST l'ATQ), la meme resistance de
  500 retire la moitie du coup.

Une stat plate est donc, par construction, **forte contre les petits coups et nulle contre les
gros**. C'est l'inverse de l'effet cherche, et l'endroit ou on la place ne change que l'ampleur de
l'erreur. C'est aussi pour cela que le terme plat `defense x 0,5` a ete retire le 2026-10-20 au
profit de la seule cote en pourcentage.

Ce que Charleston veut d'une stat plate, `damage_reduction` le fait deja : un pourcentage net, hors
diviseur, plafonne a 75, atteignable a 25 aujourd'hui.

**Le seul usage honnete d'une stat plate** serait un deuxieme axe defensif contre le GRIGNOTAGE :
multi-coups (`double_hit_chance` 50, `triple_hit_chance` 30, `attack_speed` 1,6), degats sur la
duree, petites zones. Si on l'ajoute un jour, il faut un plancher (par exemple au moins 10 % du coup
passe toujours), sinon un degat sur la duree de 50 par tic devient une immunite pure. A noter qu'un
terme plat existe deja cote OFFENSE, `bonus_magic_flat` (Lame enchantee), ajoute APRES la
mitigation : le precedent technique est la.

**Ce qui baisse reellement le plafond**, par ordre de cout :

1. baisser les plafonds de penetration (FAIT le 2026-12-01 : 70 -> 40) ;
2. monter armure, RM et PV (FAIT le 2026-12-01 : 1 PV = 20, 1 DEF = 3 armure et 3 RM, arbre x5) ;
3. distribuer blocage et parade a la hauteur de leurs plafonds (A FAIRE, le plus rentable) ;
4. baisser les multiplicateurs d'offense (`crit_dmg` 300, `damage_percent` 200) : exclu par la regle ;
5. un plafond de degats par coup en % des PV max : refuse le 2026-11-19.

## 4. Ce qu'un tank reellement constructible encaisse

148 points en DEF, 149 en PV, tout l'arbre dans Defense, panoplie lourde b5 :
**6 574 PV, 932 armure, blocage 14, parade 12, reduction 25**.

Contre le crit mesure de 31 500 :

| | chaine | degats | coups avant la mort |
|---|---|---|---|
| penetration au plafond de 70 (avant le 01/12) | x0,162 | 5 095 | 1,3 |
| penetration au plafond de 40 (apres) | x0,093 | 2 934 | 2,2 |
| sans penetration du tout | x0,060 | 1 874 | 3,5 |
| blocage 75 et parade 30 en plus | x0,050 | 1 569 | 4,2 |

La chaine theorique tous plafonds atteints (x0,0041, le crit reduit a 128) **n'est PAS
constructible** : 297 points de stats et 99 points d'arbre ne paient pas a la fois l'armure,
l'esquive, le blocage, la parade et la reduction. Ne jamais la citer comme une realite. C'est
aussi ce qui rend sans danger une distribution plus genereuse de blocage et de parade.

## 5. Mesure : les degats du boss de monde (Wyverne de givre, niveau 60)

Stats derivees du modele (`config/monster_scaling_model.json`, archetype propre `wyverne_givre`
x courbe commune x tier boss x espece cristal) :

**MAG 1 080, ATQ 432, armure 92, RM 109, 1 000 000 PV, crit 13 % x1,5, penetration magique 25,
aucun `damage_percent`.**

Ses sorts, en % de sa MAG (`skills/monster_skills.json`, pool `wyverne_givre`) :

| sort | coefficient | brut | sur crit |
|---|---|---|---|
| Pique de glace (sur la cible principale) | 340 % | 3 672 | 5 508 |
| Rayon de givre | 175 % | 1 890 | 2 835 |
| Glacons | 110 % | 1 188 | 1 782 |
| Griffe (attaque de base, physique) | 100 % | 438 | 657 |

Ce qu'un joueur encaisse selon sa RM (penetration 25, donc RM utile = RM x 0,75) :

| RM du joueur | facteur | Pique | Pique crit | Rayon | Glacons |
|---|---|---|---|---|---|
| 110 (reference "equilibre" niveau 70) | 0,548 | 2 012 | 3 018 | 1 036 | 651 |
| 200 | 0,400 | 1 469 | 2 203 | 756 | 475 |
| 400 | 0,250 | 918 | 1 377 | 472 | 297 |
| 900 (tank apres le 01/12) | 0,129 | 474 | 711 | 244 | 153 |
| 1 513 (tout en DEF au niveau 100) | 0,081 | 297 | 446 | 153 | 96 |

**Deux enseignements, et ils sont le coeur du sujet :**

1. **Le contenu le plus dur du jeu frappe six fois moins fort qu'un joueur.** Le plus gros coup du
   boss de monde fait 3 672 (5 508 sur crit) ; un joueur a 1 000 ATQ en envoie 31 500 mesures et
   peut aller a 64 260. L'asymetrie n'est donc pas entre l'offense et la defense en general : elle
   est entre l'offense des JOUEURS et tout le reste. En PvE, investir en defense ne se voit pas
   parce que presque rien ne menace ; en PvP, la meme defense ne suffit jamais.
2. **La Pique vise la cible principale, normalement le tank**, qui a une RM haute : 474 a 711 chez
   un tank, contre 2 012 a 3 018 chez un joueur de reference. Le kit est donc bien concu, MAIS si
   la cible principale devient un personnage fragile (1 500 a 2 500 PV au niveau 60), la Pique
   l'emporte en un ou deux coups. A surveiller en jeu.

## 6. Journal des decisions appliquees

- **2026-11-19** : pas de plafond de degats par coup ; la RM est decouplee de la MAG ; blocage et
  parade sur le physique ET le magique.
- **2026-11-25** : `allocation_also.def = ["magic_resist"]` (un point de DEF donne armure ET RM),
  `player_growth.hp = 10` par niveau pour tous.
- **2026-11-26** : `stat_scaling.derived` vide, la RM n'est plus tiree de la MAG.
- **2026-12-01** : 1 point de PV donne **20** PV (etait 10), 1 point de DEF donne **3** armure et
  **3** RM (etait 1 et 1) ; refonte defensive de l'arbre (armure et RM x5, PV plats x3,75) ;
  plafonds d'`armor_pen` et de `magic_pen` **70 -> 40**.

## 7. Ouvert, en attente de decision

- faire descendre `block_reduction` du C++ vers `stats/definitions.json` ;
- distribuer blocage et parade a la hauteur de leurs plafonds (arbre Defense, sous-stats du lourd,
  panoplies de tank) : le levier le plus rentable qui reste ;
- `point_value` d'`armor` et de `magic_resist` (2) est maintenant ecrase par celui de `hp` (20) :
  a revoir si on ouvre l'allocation directe ;
- une stat plate anti-grignotage, seulement avec un plancher, et seulement apres les trois points
  ci-dessus.

## 8. Les invocations, audit du 2026-12-01 : le Golem de forge est hors echelle

Une invocation frappe avec le `StatsComponent` de son proprietaire
(`room_invocations.cpp` `apply_invocation_effect`) : son coup passe par la chaine offensive
COMPLETE du lanceur, crit, `crit_dmg` et `damage_percent` compris, et ses degats sont credites au
lanceur. `overrides.is_aoe` ne reduit QUE le vol de vie (x0,33), jamais les degats. Il n'y a donc
aucune penalite de zone sur une invocation.

Coefficient total de chaque invocation sur sa duree de vie (coefficient par coup x nombre de coups) :

| invocation | par coup | coups | total | recharge |
|---|---|---|---|---|
| **Golem de forge** (Forgemaster) | **600 %** | 15 | **9 000 %** | 180 s, 0 Souffle |
| Gelee d'ectoplasme (Summoner, rang 10) | 60 % | 10 | 600 % | 30 s |
| Loup d'echo (Summoner, rang 10) | 80 % | 6 | 480 % | 30 s |
| Gardien de l'Abysse (Summoner, rang 10) | 70 % | 6 | 420 % | 45 s |
| Loup de la meute (familier) | 40 % | 5 | 200 % | 18 s |
| Tornade de glace | 18 % | 8 | 144 % | sort de boss |
| Baril de poudre, Marmite, Orbe, Faucon | 15 a 120 % | 1 a 8 | 120 % | 240 s |

Pour comparaison, le plus gros coefficient de SORT du jeu est 714 % (Tir d'execution au rang 10),
une fois. Le golem en fait **douze fois plus en un seul lancer**, gratuitement.

**Pourquoi : les 600 % sont un INSTANTANE, pas une formule** (decision du 2026-11-30, note
`_pourquoi` du gabarit). Charleston voulait que la frappe du golem vaille l'ARMURE du Forgemaster.
Les deux clefs necessaires n'existent pas (`effect.damage.scaling_stat: "armor"` et
`body.owner_armor_percent`), donc les chiffres ont ete cales sur le build mesure de Smither
(atk 0 / def 198, donc ATK 78) : 600 % x 78 = 468, soit son armure de 466. Mais le gabarit lit
l'**ATK**, et le coefficient reste a 600 % pour tout le monde :

| ATK du Forgemaster | par coup | sur crit x1,5 | total 15 coups |
|---|---|---|---|
| 78 (Smither, le point de calage) | 468 | 702 | 7 020 |
| 200 | 1 200 | 1 800 | 18 000 |
| 400 | 2 400 | 3 600 | 36 000 |
| 700 | 4 200 | 6 300 | 63 000 |
| 1 000 | 6 000 | 9 000 | 90 000 |

Avec la chaine offensive complete (crit x3 et `damage_percent` x3), **un seul coup de golem
atteint 54 000** a 1 000 ATQ. Un coup de golem peut donc a lui seul expliquer une capture de crit a
31 500 (ATQ 700 x 600 % x crit 3,0 x dp 2,5 = 31 500).

Rapporte au temps : 9 000 % sur les 30 s de vie du golem, soit 300 % d'ATQ par seconde, quand le
lanceur lui-meme fait environ 50 % par seconde en attaque de base. **Le golem vaut six fois son
proprietaire**, et il est quasiment intuable (169 % des PV max du lanceur derriere l'armure heritee).

**Le correctif est celui que la note du 30/11 annoncait deja**, et il n'est PAS un nerf de degats au
sens de la regle : il rend au golem l'intention d'origine et supprime une mise a l'echelle que
personne n'a decidee.

1. poser `effect.damage.scaling_stat: "armor"` (environ 3 lignes ; `room_invocations.cpp` fait deja
   la meme substitution pour le Loup d'echo) et `scaling_percent: 100` : la frappe vaut l'armure du
   Forgemaster, pour tout build, comme voulu ;
2. poser `body.owner_armor_percent` (environ 5 lignes) a 500 et retirer les 169 % de PV max.

En attendant, tout point mis en ATK par un Forgemaster multiplie son golem par six.

**Deuxieme point, plus petit mais reel :** `body.inherit_owner_stats` copie le `StatsComponent`
du lanceur **fige a la pose**. Un joueur qui empile ses buffs puis pose son invocation garde un
corps buffe pendant toute sa duree, meme apres l'expiration des buffs. Concerne l'Egide, le Golem,
la Gelee, le Loup et le Gardien de l'Abysse.
