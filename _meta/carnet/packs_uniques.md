# Packs à achat unique

Statut : **décidé dans les grandes lignes le 2026-11-28**, rien n'est écrit dans la data ni dans le
code. Les prix restent à valider.

Message aux joueurs, sur chaque pack : **ces packs permettent de bien débuter.**

## Prix proposés (2026-11-28, à valider)

| Pack | Prix | Repère de valeur |
|---|---|---|
| Débutant | 2,99 € | 7 jours de Premium+ valent à eux seuls ~375 diamants |
| Artisan | 400 diamants | les 50 places de banque valent 500 diamants |
| Artisan II | 300 diamants | à revoir quand les outils de fabrication existeront |
| Compagnon | 500 diamants | 3 empreintes dont 1 rare, 2 grimoires, 2 Brindilles |
| Équipement (nom à trouver) | 400 diamants | 6 pièces d'armure rang I rares + 1 arme |
| Compagnon II | 800 diamants | 5 empreintes au tirage normal, 1 rare garantie, dès le niveau 20 |
| Aventurier | 3,99 € | les 50 places de sac valent à elles seules 500 diamants |

## Décisions du 2026-12-03

- **Wipe du 15/01/2027** : tout pack acheté avant la release est **relivré en double** à la
  release. Le registre « pack acheté » doit donc survivre au wipe ; la relivraison se fait au
  premier passage du compte après le wipe.
- **Diamants offerts** : 0 à la création du compte. À la place, quelques diamants gagnés par un
  succès (exemple : atteindre le niveau 10), reçus par **courrier** (le courrier existe déjà).
- **Coffres à choix** : système générique. Un objet « coffre » liste X options dans la data, une
  fenêtre d'ouverture (composants du kit) les montre, le serveur valide le choix. Un pack devient
  une liste de coffres. Resservira pour quêtes, donjons, événements.
  - Potions au choix : le choix porte sur le TYPE (Vie, Souffle, familier) ; le RANG suit le
    niveau du personnage à l'ouverture (sinon 100 potions V à un niveau 5 = pay-to-win).
  - Pack d'équipement rang I rare : un coffre « poids d'armure » (léger, moyen, lourd) qui donne
    les 6 pièces de ce poids, plus l'arme de la classe.
- **Pack Aventurier : 3,99 € en argent réel** (2e produit Play), contenu plus bas.
- **Plafond du sac porté à 1000 places** (aujourd'hui `systems/economy.json storage.bag.max_slots`
  500). ⚠ Le prix en or explose au-delà de 40 paquets : formule `first x group_factor^d x j`,
  le paquet n°90 coûterait des milliards d'or. Proposé : l'or reste plafonné à 500 places, au-delà
  seulement les diamants et les objets (packs, extensions). À trancher avant d'écrire la data.
  Charleston préfère refaire la courbe en or jusqu'à 1000. Deux options chiffrées :
  - A (recommandée) : paquets 1 à 40 inchangés (~6,1 M d'or pour 500 places), puis paquets 41 à 90
    à prix FIXE 1 000 000 d'or (+50 M). Personne n'est lésé, la formule gagne un 2e segment (code).
  - B : refaire toute la courbe sur 90 paquets (facteur 2,37 par dizaine au lieu de 10), dernier
    paquet à 1 M, total ~9,5 M. Mais les paquets 31 à 40 passent de 100 000-1 M à 1 300-13 000 :
    ceux qui les ont payés se sentent volés.
  **Choix final du 2026-12-04 : courbe inchangée jusqu'à 500 places, puis le prix ne monte plus**
  (1 000 000 d'or le paquet, `gold_price.max_price`). 6,1 M d'or pour 500 places, 56,1 M pour
  1000. Branches locales non poussées `feat/sac-1000-places` : data dans `C:/r_sac1000_data`,
  serveur (economy `storage_rules.hpp` + test) dans `C:/r_sac1000_back`. À poser ensemble (code
  + pin data). L'essai « 3 paliers x30 » est abandonné (commit précédent de la branche data).
- **Premium+ +5 % de butin** : demandé par Charleston. ⚠ Contredit la règle de
  `systems/premium.json` (« aucune stat, aucun bonus en combat ») et le texte public des
  diamants (« jamais un avantage de jeu »). Si gardé : limiter au butin commun (matériaux,
  consommables), jamais au rare (équipement, panoplies, uniques), l'écrire comme une famille de
  `config/rewards.json`, et corriger les deux textes publics.
- **Lancement en deux poses** : 1) coffres à choix + onglet avec Débutant et Artisan ;
  2) Compagnon (Brindille codée), Artisan II (outils créés), Fondateur (écran des cosmétiques
  côté client : le serveur est prêt, migration 078, le client non).
- **Sur Google Play**, seul le Pack Débutant est un produit (achat unique) ; les autres se
  paient en diamants dans le jeu.

## Règles communes

- **Achat unique par compte.** Il faudra enregistrer « déjà acheté », donc créer une migration.
- **Tout objet livré est lié** et ne s'échange pas. On utilise l'indicateur `bound` qui existe
  déjà (`kanarion_back/services/economy/src/inventory/item_instance.hpp`), on ne crée pas de
  variante « liée » des objets. À vérifier : est-ce lié au compte ou au personnage ?
- **Aucune puissance au-delà du rang I.** Pas d'équipement au-delà du rang I, pas de bonus d'XP,
  pas de grimoire de rang B affiché ou plus, pas de pierre ni de keystone.
- **Paiement** : le Pack Débutant se paie **directement en argent réel** (produit Play, Steam et
  Stripe). Les autres se paient **en diamants** (100 diamants = 1 € en référence).
- **Devises** : ouverture prévue sur d'autres continents. Les boutiques (Play, Steam) fixent le
  prix local par pays, Stripe gère plusieurs devises. Le client affiche le prix localisé que lui
  renvoie la boutique, jamais un calcul maison. Aucun prix en argent réel dans la data publique.
  Seuls les paquets de diamants et le Pack Débutant ont un prix réel.
- **Serveur** : aujourd'hui un achat Play ne livre que du Premium ou des diamants
  (`play_billing/store_products.hpp`). Il faut un type de livraison « lot d'objets », idempotent et
  audité. L'achat en diamants suit le modèle du Premium et des cosmétiques (débit atomique).

## Pack Débutant : 2,99 € (prix local fixé par chaque boutique)

- 1 empreinte de Souffle aléatoire, **rare minimum** (plafond à confirmer : rare seule, ou épique et
  légendaire possibles ?).
- 200 potions : 100 Potions de Vie I et 100 Potions de Souffle I (environ 2000 or de valeur).
- 1 grimoire de familier aléatoire, du **même rôle que l'empreinte** (sinon 67 % de puissance).
- 1 arme **rare de rang I** (2 sous-stats), du type de la classe du personnage, liée à ce
  personnage. Dépassée vers le niveau 20.
- **7 jours de Premium+** (Premium+ donne aussi +10 places de sac et +20 de banque, qui restent
  pleines mais ne se remplissent plus à l'expiration, rien n'est perdu).

## Pack Artisan : 400 diamants

- Les 6 outils de récolte de rang I, **rares** (1 sous-stat), liés : pioche, hache, faucille,
  canne à pêche, besace, lanterne. Ils s'usent (150 utilisations).
- **+50 places de banque** (valent 500 diamants au prix actuel de 100 diamants les 10 ; elles
  comptent dans le plafond global de +400 places).

## Pack Artisan II : 300 diamants (à confirmer quand les outils existeront)

- Les **outils de fabrication** de rang I, rares, liés.
- ⚠ Aujourd'hui le seul outil de fabrication est le Nécessaire d'artisan (Sculpteur d'os, livré en
  0.22.1). Pour remplir ce pack, il faut d'abord créer les outils de fabrication des autres
  métiers.

## Pack Compagnon : 500 diamants

- 3 empreintes, rare au maximum, dont 1 rare garantie.
- 2 grimoires de rang **C affiché** (interne B, peu commun). Le joueur choisit le rôle, la
  compétence est tirée au hasard. Le rang D se vend déjà en or chez Colette.
- **2 Brindilles de Rappel** (`cons_pet_skill_reroll_one`).
- ⚠ **À créer en jeu par Charleston** : la Brindille existe dans la data (objet, recette, citée
  dans `config/familiar_balance.json rerollable_via`), mais **aucun code serveur n'applique son
  effet** `pet_reroll_skill` : elle relance aléatoirement UNE compétence du familier. Même chose
  pour sa grande sœur `cons_pet_skill_reroll_choose` (le joueur choisit la compétence relancée).

## Pack Aventurier : 3,99 € (prix local fixé par chaque boutique)

- **+50 places de sac** (par personnage : celui qui ouvre le pack).
- 1 empreinte (oeuf), **rare minimum**, chances à afficher ; ou rôle au choix.
- 2 Brindilles de Rappel (effet pas encore codé ; Charleston le prépare lui-même, 03/12).
- 20 Potions de Rappel.
- 100 potions de soin, coffre à choix (type au choix), rang = niveau du personnage.

## Décisions et idées du 2026-12-04

- **Packs par compte** (recommandé, à confirmer) : un achat par compte, livré par courrier, ouvert
  sur le personnage au choix. Par personnage = faille (5 personnages, 5 packs, empreintes sur le
  même compte) et produit « consommable » côté boutiques.
- **Pack Compagnon II** (idée, ~800 diamants) : 5 empreintes au tirage NORMAL (épique 4 %,
  légendaire 1 % possibles par chance, décision Charleston), 1 rare garantie, dès le niveau 20.
  Sur 5 tirages : ~23 % d'avoir au moins une épique ou mieux, ~5 % une légendaire. Chances à
  afficher dans la fiche (obligation des boutiques).
- **Idée : doublons de familier (+1 à +10)**, en réflexion (Charleston : « bonne idée, on continue
  d'y réfléchir »). Pistes retenues le 04/12 : même plafond +10 pour toutes les raretés (c'est la
  rareté qui rend les doublons difficiles) ; bonus ADDITIF (+0,02 au multiplicateur par « + » :
  commun 1,00 -> 1,20, légendaire 1,50 -> 1,70), jamais multiplicatif (×1,95 casserait l'arène) ;
  doublons en POINTS selon leur rareté (commun 1, peu commun 2, rare 4, épique 10, légendaire 25),
  toute rareté de la même famille sert, coût du « + » selon la rareté du familier amélioré ;
  possibilité d'ignorer les « + » en arène classée ; marque visuelle du « + ». Valeurs à régler sur
  le vrai taux de drop des empreintes.
- **Pack d'équipement rang I rare** (demandé le 03/12, nom et prix à fixer, ~300 diamants proposé) :
  coffre « poids d'armure » (6 pièces) + coffre d'arme, tout lié.

## Décisions du 2026-12-08 (Charleston)

- **Un achat par compte** : confirmé.
- **Prix** : Pack Équipement 400 diamants, Pack Compagnon II 800 diamants.
- **Premium+ : +5 % de butin PARTOUT** (tout le butin, rare compris). Décidé malgré la réserve
  notée le 03/12. Conséquences à traiter en même temps : corriger la règle de
  `systems/premium.json` (« aucune stat, aucun bonus en combat ») et le texte public des
  diamants (« jamais un avantage de jeu ») ; écrire le bonus dans `config/rewards.json`
  (propriétaire unique des multiplicateurs), jamais ailleurs.
- **Remboursement** : en principe aucun remboursement une fois le pack acheté. Si une boutique
  rembourse quand même, on reprend le pack SEULEMENT si rien n'a été utilisé (aucun objet
  consommé, équipé, vendu, aucune empreinte déposée). Il faut donc un **journal des objets de
  pack** : chaque objet livré garde la trace de l'achat d'origine et de son état.
- **Pack Fondateur retiré.**

## Décisions du 2026-12-08 (suite)

- **Pas de pack mensuel** : le Premium tient déjà ce rôle. Les packs de départ restent en achat
  unique.
- **Onglet « Consommables » dans la boutique** : uniquement des potions déjà vendues en or chez
  les marchands, pour ceux qui ne veulent pas attendre. Rachetable. Vérifié dans le code le
  08/12 : le sac n'est pas accessible en combat (economy_service.cpp, « pas d'acces au sac en
  combat ») et le soin d'une potion passe par le circuit hors combat (HealthCoordinator), donc
  une potion ne sert qu'ENTRE deux combats : gain de temps, pas de puissance. ⚠ Ne PAS y mettre
  la nourriture (ses bonus durent 10 min et agissent EN combat). Proposé : lots au rang du
  niveau, liés au compte, 200 à 300 diamants les 1000.
- **Auras cosmétiques** : un artiste les fera. Emplacement « aura » géré par le serveur, visible
  des autres joueurs, prix en diamants.
- **Serveur, bonne nouvelle** : la livraison d'un lot d'objets EXISTE déjà
  (`services/economy/src/grants/grant_bundle.hpp`, depuis l'audit butin du 02/12 : atomique, une
  clé d'idempotence par ligne, débordement vers le courrier si le sac est plein), ainsi qu'un
  coffre « pièce au niveau de celui qui ouvre » (`gear_chest`, cadeaux quotidiens). Les packs et
  les coffres à choix doivent s'appuyer dessus, pas refaire.

## Décision du 2026-12-08 sur le wipe (remplace celle du 03/12)

- Après le wipe du 15/01/2027, un pack acheté avant est rendu au **DOUBLE de sa valeur en
  diamants**. Plus de relivraison en double des objets. Le registre des achats garde le prix
  payé. Pack en argent réel : 100 diamants pour 1 € de référence (à confirmer).
- Noms joueur validés : Pack de départ, Pack de récolte, Pack d'équipement, Pack Aventurier,
  Pack Familier (I et II), « Pack de fabrication » proposé pour l'ancien Artisan II. Pas de phrase
  d'accroche. Brief de textes : `_handoff/BRIEF_boutique_FR_EN_2026-12-08.md` (racine du
  workspace), prompt d'intégration : `_handoff/PROMPT_boutique_packs_coffres_2026-12-08.md`.

## Écarté

- Pack Voyageur : jugé pas assez utile (remplacé par l'idée du Pack Aventurier).
- Packs de palier (niveaux 20, 40, 60) : retirés le 2026-11-28.
- Pack Fondateur (1 apparence sur 10, 1500 diamants) : retiré le 2026-12-08.

## Icônes

Une par pack, en 256×256, dans le style des médaillons `chap_shop_*`
(`kanarion_front/assets/icons/ui/hud_kit/`) : fond crème et cerclage doré.
