#!/usr/bin/env python3
"""
Validateur des passifs — cree le 2026-08-02.

AVANT ce script, AUCUN validateur ne regardait les passifs : 126 entrees reparties
dans 31 fichiers, zero controle automatique. Meme angle mort que les sorts tier3,
mais total. C'est ce genre de trou qui laisse vivre de la donnee morte pendant des
mois (voir le champ attack_speed, inerte depuis le retrait des auto-attaques).

Ce qu'il verifie :
  1. chaque `stat` existe dans stats/definitions.json
  2. chaque `effect_id` existe dans stats/status_effects.json
  3. aucune stat connue comme MORTE n'est utilisee
  4. `op` est add_flat ou add_percent
  5. les passifs levelables ont un max_level (les innes n'en ont pas, c'est voulu)
  6. aucun id de passif en double dans toute la base
  7. pas de `add_percent` sur une stat `bonus_type: flat` (crit, pen, DR...) :
     le moteur applique add_percent en MULTIPLIANT la valeur courante, donc
     "+0.5% crit" en add_percent = 5% de 5 crit = 0 apres arrondi. (2026-09-30)
  8. pas de `add_percent` sur une stat dont la base de la CLASSE vaut 0
     (stats/class_base_stats.json) : un pourcentage de zero vaut zero. Toucher
     Divin (heal_power) n'a rien donne pendant des mois pour cette raison.
     Les familiers (pas dans ce fichier) ont leur propre moteur. (2026-10-01)
  8. max_level d'un passif levelable == progression.passive_allocation.max_level_per_passive

Exit 0 = tout va bien, exit 1 = erreurs.
"""

import json
import glob
import os
import sys
import collections

DB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Stats mortes cote moteur. Les utiliser = un joueur investit pour rien.
#   attack_speed : n'alimente que `haste`, lui-meme consomme uniquement par
#                  l'ordonnanceur d'auto-attaques, desactive par defaut
#                  (auto_attack_enabled=false, room.hpp:279, 2026-07-30).
#                  Confirme par le back le 2026-08-02.
DEAD_STATS = {
    "attack_speed": "auto-attaques desactivees : haste n'est plus consomme",
    # Ajoutes le 2026-08-03 apres une regression que j'ai moi-meme introduite :
    # en migrant les passifs attack_speed j'ai choisi ces deux stats comme
    # "heritier de la cadence" sans revalider. Elles sont mortes pour la meme
    # raison : room.cpp:3304 ne roule le proc QUE si skill.id == "basic_attack"
    # ("Skills — including multi-hit ones — are unaffected"), et les auto-attaques
    # sont coupees. Le champ de SORT double_hit_chance n'est meme pas parse.
    "double_attack_chance": "ne procque que sur basic_attack, et les auto-attaques sont coupees",
    "double_hit_chance": "ne procque que sur basic_attack, et les auto-attaques sont coupees",
    "triple_attack_chance": "meme chemin que double_attack_chance, mort pour les memes raisons",
    # 2026-09-30 : combat_profile_builder ne track() pas 'def' (PASSIVE_GUARD).
    # La DEF allouee EST l'armure cote serveur (def_total -> stats.armor) : utiliser 'armor'.
    "def": "non consommee par combat_profile_builder pour les passifs ; utiliser 'armor'",
}

# Stats parsees mais pas encore APPLIQUEES en prod. Tolerees (la stat est legitime,
# le portage moteur est attendu) mais listees ici pour qu'on n'oublie pas.
# Vide depuis le 2026-08-03 : cooldown_reduction a ete portee par le back (2b7f65a),
# elle est desormais appliquee au cooldown pour les 6 classes, l'equipement, les
# panoplies et les affixes. Les 3 passifs qui l'utilisent fonctionnent enfin.
PENDING_STATS = {}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def collect_flat_only_stats(defs):
    """Stats dont definitions.json dit `bonus_type: flat` : bonus toujours en points."""
    out = set()
    for cat in defs.get("stats", {}).values():
        if isinstance(cat, dict):
            for key, value in cat.items():
                if isinstance(value, dict) and value.get("bonus_type") == "flat":
                    out.add(key)
    return out


def collect_stat_names(defs):
    """Les stats sont les CLES sous chaque categorie, pas des objets avec un `id`."""
    names = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, dict):
                    # une feuille de stat porte un name/description, pas des sous-stats
                    if "name" in value or "description" in value or "name_en" in value:
                        names.add(key)
                    walk(value)
    walk(defs.get("stats", defs))
    return names


def collect_effect_ids(status_effects):
    ids = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, dict):
                    if "impl" in value or "polarity" in value or "name_fr" in value:
                        ids.add(key)
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk({k: v for k, v in status_effects.items() if k != "_meta"})
    return ids


def extract_passives(data):
    """Tout dict portant un id commencant par p_ est un passif, a n'importe quelle profondeur."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            if str(node.get("id", "")).startswith("p_"):
                out.append(node)
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(data)
    return out


SP_REQUIRED = ("id", "subclass_id", "mechanic", "impl", "family", "display",
               "name_fr", "name_en", "description_fr", "description_en", "params", "variants")
SP_DISPLAYS = {"charges", "gauge", "mark", "target_counter", "card", "stance", "alternate", "aura", "none"}
SP_VARIANT_REQUIRED = ("id", "name_fr", "name_en", "description_fr", "description_en", "params")


def check_subclass_passives(valid_effects, errors):
    """Un passif actif par sous-classe, variantes = les 2 tier 3 de cette sous-classe."""
    registry = load("classes/class_registry.json")
    tier3_of = {}
    for base in registry.get("base_classes", []):
        for sub in base.get("subclasses", []):
            tier3_of[(base["id"], sub["id"])] = {t["id"] for t in sub.get("tier3_specs", [])}
    seen = {}
    count = 0
    for (cls, sub), tier3s in sorted(tier3_of.items()):
        path = f"classes/{cls}/{sub}_passives.json"
        if not os.path.exists(path):
            errors.append(f"{path}: fichier absent (un passif actif par sous-classe)")
            continue
        data = load(path)
        if "subclass_passives" in data:
            errors.append(f"{path}: cle subclass_passives (anciens passifs de stats) encore presente")
        sp = data.get("subclass_passive")
        if not isinstance(sp, dict):
            errors.append(f"{path}: cle subclass_passive absente")
            continue
        count += 1
        for key in SP_REQUIRED:
            if key not in sp:
                errors.append(f"{path}: subclass_passive sans '{key}'")
        if sp.get("subclass_id") != sub:
            errors.append(f"{path}: subclass_id '{sp.get('subclass_id')}' != '{sub}'")
        if sp.get("display") not in SP_DISPLAYS:
            errors.append(f"{path}: display inconnu '{sp.get('display')}'")
        if sp.get("impl") not in ("done", "pending"):
            errors.append(f"{path}: impl doit valoir done ou pending")
        ids = [sp.get("id")]
        for block in ("charges", "marks"):
            sid = (sp.get(block) or {}).get("status_id")
            if block in sp and sid not in valid_effects:
                errors.append(f"{path}: {block}.status_id inconnu '{sid}'")
        variants = sp.get("variants") or {}
        if set(variants) != tier3s:
            errors.append(f"{path}: variantes {sorted(variants)} != tier 3 {sorted(tier3s)}")
        for t3, v in variants.items():
            for key in SP_VARIANT_REQUIRED:
                if key not in v:
                    errors.append(f"{path}: variante '{t3}' sans '{key}'")
            ids.append(v.get("id"))
        params = [sp.get("params") or {}] + [v.get("params") or {} for v in variants.values()]
        for prm in params:
            for key, value in prm.items():
                if key.endswith("_status") and isinstance(value, str) and value not in valid_effects:
                    errors.append(f"{path}: param '{key}' = statut inconnu '{value}'")
        for pid in ids:
            if pid in seen:
                errors.append(f"{path}: id '{pid}' en DOUBLE (deja vu dans {seen[pid]})")
            seen[pid] = path
    return count


def main():
    os.chdir(DB)
    defs = load("stats/definitions.json")
    valid_stats = collect_stat_names(defs)
    flat_only = collect_flat_only_stats(defs)
    max_level_rule = (load("systems/progression.json").get("passive_allocation") or {}).get(
        "max_level_per_passive")
    valid_effects = collect_effect_ids(load("stats/status_effects.json"))
    class_bases = {k: v for k, v in load("stats/class_base_stats.json").items()
                   if not k.startswith("_") and isinstance(v, dict)}

    errors, warnings = [], []
    seen_ids = {}
    total = 0

    files = sorted(glob.glob("classes/**/*passives*.json", recursive=True))
    for path in files:
        data = load(path)
        parts = path.replace("\\", "/").split("/")
        class_base = class_bases.get(parts[1], {}) if len(parts) > 2 else {}
        for p in extract_passives(data):
            total += 1
            pid = p["id"]

            if pid in seen_ids:
                errors.append(f"{path}: id '{pid}' en DOUBLE (deja vu dans {seen_ids[pid]})")
            seen_ids[pid] = path

            is_innate = bool(p.get("trigger_rule") or p.get("conditions"))
            if not is_innate and not p.get("max_level"):
                errors.append(f"{path}: passif '{pid}' levelable SANS max_level")
            if not is_innate and max_level_rule and p.get("max_level") not in (None, max_level_rule):
                errors.append(
                    f"{path}: passif '{pid}' max_level={p.get('max_level')} "
                    f"!= max_level_per_passive={max_level_rule}"
                )

            for i, e in enumerate(p.get("effects") or []):
                if not isinstance(e, dict):
                    continue
                stat = e.get("stat")
                op = e.get("op")
                if stat is not None:
                    if stat in DEAD_STATS:
                        errors.append(
                            f"{path}: passif '{pid}' effects[{i}] utilise la stat MORTE "
                            f"'{stat}' — {DEAD_STATS[stat]}"
                        )
                    elif stat in PENDING_STATS:
                        warnings.append(
                            f"{path}: passif '{pid}' utilise '{stat}' — {PENDING_STATS[stat]}"
                        )
                    elif stat not in valid_stats and stat not in valid_effects:
                        errors.append(
                            f"{path}: passif '{pid}' effects[{i}] stat inconnue '{stat}'"
                        )
                if op == "add_percent" and stat in flat_only:
                    errors.append(
                        f"{path}: passif '{pid}' effects[{i}] add_percent sur '{stat}' "
                        f"(bonus_type flat) : le moteur multiplierait la valeur courante, "
                        f"utiliser add_flat"
                    )
                if op == "add_percent" and stat in class_base and class_base[stat] == 0:
                    errors.append(
                        f"{path}: passif '{pid}' effects[{i}] add_percent sur '{stat}' dont la "
                        f"base de la classe vaut 0 : le bonus vaut 0, utiliser add_flat"
                    )
                if op is not None and op not in ("add_flat", "add_percent"):
                    errors.append(f"{path}: passif '{pid}' effects[{i}] op invalide '{op}'")

            # declencheurs (innes, et bientot sous-classes)
            for name, cond in (p.get("conditions") or {}).items():
                if not isinstance(cond, dict):
                    continue
                eid = cond.get("effect_id")
                if eid and eid not in valid_effects:
                    errors.append(
                        f"{path}: passif '{pid}' condition '{name}' effect_id inconnu '{eid}'"
                    )

    # Passifs ACTIFS de sous-classe (0.25, 2026-12-11) : cle subclass_passive, format dans
    # systems/subclass_passives.json. Les anciens passifs de stats p_* de sous-classe sont retires.
    sp_total = check_subclass_passives(valid_effects, errors)

    print(f"{total} passifs verifies dans {len(files)} fichiers, {sp_total} passifs actifs de sous-classe")
    print(f"  stats connues : {len(valid_stats)} | effets connus : {len(valid_effects)}")

    if warnings:
        print(f"\n--- AVERTISSEMENTS ({len(warnings)}) ---")
        for w in warnings:
            print(f"  [WARN] {w}")
    if errors:
        print(f"\n--- ERREURS ({len(errors)}) ---")
        for e in errors:
            print(f"  [ERROR] {e}")
        print(f"\nVALIDATION FAILED — {len(errors)} erreurs")
        return 1
    print(f"\nVALIDATION PASSED — 0 erreur ({len(warnings)} avertissement(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
