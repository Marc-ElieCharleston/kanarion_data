#!/usr/bin/env python3
"""
validate_cross_references.py — CI validator for kanarion_database/

SPEC FINALE $5.5 — Validates all cross-references in game data JSON files.
Run from kanarion_database/ root or pass DB_ROOT env var.

Checks:
  1. Equipment lines (2026-12-15): line_weights per rarity, roll_spread families
     and sub-ranks are complete and strict (mirror of the server readers)
  2. All stat names in equipment_stats.json exist in definitions.json
  3. All class_tags in equipment.json are valid class IDs
  4. All item_ids in loot_tables.json exist in item database files
  5. All set_ids referenced exist in panoplies.json
  6. All output_item in recipes.json exist in item database files
  7. The 5 item-rank bands (C->SS) agree across their 3 copies
  8. config/rewards.json is coherent and matches the blocks it replaces
  11. Item display contract: every rollable stat has declared bounds and a
      roll_spread family, no socket without gem data
  13. Single sources of gameplay values: each value the server reads from ONE
      file is present there, and every client-facing mirror equals it

Exit code 0 = pass, 1 = failures found.
"""

import json
import re
import sys
import os
from pathlib import Path


def load_json(path: Path) -> dict:
    """Load a JSON file with UTF-8 encoding."""
    return json.loads(path.read_text(encoding="utf-8"))


def collect_canonical_stats(defs: dict) -> set:
    """Extract all canonical stat IDs from definitions.json."""
    stats = set()
    # definitions.json has categories -> stats
    if "stats" in defs:
        stat_data = defs["stats"]
        if isinstance(stat_data, dict):
            for key, val in stat_data.items():
                if isinstance(val, dict):
                    # Category level: resources, offensive, etc.
                    if "id" in val:
                        stats.add(val["id"])
                    else:
                        # Nested category: iterate children
                        for sub_key, sub_val in val.items():
                            if isinstance(sub_val, dict) and "id" in sub_val:
                                stats.add(sub_val["id"])
                            elif isinstance(sub_val, dict):
                                # Une entree de stat SANS champ `id` : la cle EST
                                # l'identifiant (definitions.json n'utilise pas de
                                # champ `id`, aucune des 39 stats n'en porte).
                                # Bug historique : on descendait ici d'un niveau de
                                # trop et on ajoutait les noms de CHAMPS (`name`,
                                # `description`, `bonus_type`...) au lieu du nom de
                                # la stat. Consequence : seules les stats presentes
                                # dans la liste d'alias en dur passaient, et `luck`,
                                # `thorns`, `cast_speed`, `reflect` faisaient echouer
                                # la CI sans qu'aucune data soit fautive.
                                stats.add(sub_key)
                            else:
                                stats.add(sub_key)
                else:
                    stats.add(key)

    # Also add known aliases and common names from the stat system
    # These are used interchangeably in various files
    aliases = {
        "hp", "mp", "atk", "mag", "armor", "magic_resist",
        "crit", "crit_chance", "crit_dmg", "crit_damage",
        "attack_speed", "hp_regen", "mp_regen",
        "lifesteal", "spell_vamp", "armor_pen", "magic_pen",
        "damage_reduction", "heal_power", "cooldown_reduction",
        "block_chance", "parry_chance", "evasion", "hit", "flee",
        "buff_duration", "debuff_duration", "effect_chance", "effect_resist",
        "tenacity", "damage_percent", "shield_power",
        "atk_percent", "mag_percent", "def_percent",
        "aggro_generation", "double_hit_chance", "shield_pierce", "shield_break",
    }
    stats.update(aliases)
    return stats


def validate_equipment_lines(db: Path, valid_stats: set) -> list:
    """Etape 1 (refonte du 2026-12-15) : lignes d equipement, miroir des lecteurs stricts du serveur.

    Le serveur (server-combat StatRoller::load_scaling_config / load_stats_config) refuse
    de demarrer si une de ces regles casse ; la CI le dit avant.
      - equipment_scaling.json rarity_system.rarities.<r> : line_weights {"1".."6": poids >= 0,
        somme > 0} (6 = borne de structure de shared/gameplay/equipment_line_count.hpp) ;
        rarity_system.crafted_bonus_lines entier >= 0 (absent = 0), maximum de rarete + bonus <= 6, roll_max_percent entier 0..100, power_mult > 0 ; plus de substat_count,
        roll_range_percent ni extra_lines (anciens noms, refuses) ;
      - tier_system.sub_ranks_per_tier entier >= 1 qui divise chaque palier exactement ;
      - equipment_stats.json roll_spread : base.min_percent_of_max 1..100, chaque famille
        a exactement une regle (min_percent_of_max 1..100 OU points_below_max >= 0), une stat
        dans UNE seule famille, et chaque stat tirable (pool ou stat principale) dans une famille ;
      - une entree de pool avec `slots` ne cite que des emplacements de sa categorie ;
      - plus aucun fichier d affixes d equipement (items/affixes.json supprime le 2026-12-15).
    """
    errors = []
    if (db / "items" / "affixes.json").exists():
        errors.append("[items/affixes.json] les affixes d equipement sont supprimes depuis le 2026-12-15 : "
                      "le fichier ne doit pas revenir (les sous-stats les remplacent)")
    sc_path = db / "items" / "equipment_scaling.json"
    st_path = db / "items" / "equipment_stats.json"
    if not sc_path.exists() or not st_path.exists():
        return errors + ["[equipment lines] equipment_scaling.json ou equipment_stats.json introuvable"]
    sc = load_json(sc_path)
    st = load_json(st_path)

    rs = sc.get("rarity_system", {})
    line_bound = 6  # borne de structure du serveur (equipment_line_count.hpp), pas un choix de data
    bonus = rs.get("crafted_bonus_lines", 0)
    if not isinstance(bonus, int) or isinstance(bonus, bool) or bonus < 0:
        errors.append("[equipment_scaling.json] rarity_system.crafted_bonus_lines : entier >= 0 attendu")
        bonus = 0
    if "extra_lines" in rs:
        errors.append("[equipment_scaling.json] rarity_system.extra_lines est retire (2026-12-15)")
    for rarity, r in (rs.get("rarities") or {}).items():
        if rarity.startswith("_"):
            continue
        where = "[equipment_scaling.json] rarity_system.rarities.%s" % rarity
        for old in ("substat_count", "roll_range_percent"):
            if old in r:
                errors.append("%s.%s est retire (2026-12-15) : line_weights / roll_max_percent" % (where, old))
        lw = r.get("line_weights")
        if not isinstance(lw, dict) or not lw:
            errors.append("%s.line_weights manquant" % where)
        else:
            total = 0
            for k, w in lw.items():
                if k.startswith("_"):
                    continue
                if not (k.isdigit() and 1 <= int(k) <= line_bound):
                    errors.append("%s.line_weights : cle %r hors 1..%d" % (where, k, line_bound))
                if not isinstance(w, int) or isinstance(w, bool) or w < 0:
                    errors.append("%s.line_weights.%s : poids entier >= 0 attendu" % (where, k))
                else:
                    total += w
            if total <= 0:
                errors.append("%s.line_weights : somme des poids nulle" % where)
            top = max([int(k) for k, w in lw.items() if k.isdigit() and isinstance(w, int) and w > 0] or [0])
            if top + bonus > line_bound:
                errors.append("%s : %d lignes + crafted_bonus_lines %d depasse la borne de structure %d"
                              % (where, top, bonus, line_bound))
        mp = r.get("roll_max_percent")
        if not isinstance(mp, int) or isinstance(mp, bool) or not (0 <= mp <= 100):
            errors.append("%s.roll_max_percent : entier 0..100 attendu" % where)

    ts = sc.get("tier_system", {})
    sub = ts.get("sub_ranks_per_tier")
    if not isinstance(sub, int) or isinstance(sub, bool) or sub < 1:
        errors.append("[equipment_scaling.json] tier_system.sub_ranks_per_tier : entier >= 1 attendu")
    else:
        for name, t in (ts.get("tiers") or {}).items():
            if name.startswith("_"):
                continue
            lo, hi = t.get("level_range", [0, -1])
            if (hi - lo + 1) % sub != 0:
                errors.append("[equipment_scaling.json] tier_system.tiers.%s : %d niveaux ne se coupent pas en %d sous-rangs egaux"
                              % (name, hi - lo + 1, sub))

    # Les rangs des uniques et des panoplies (_meta.rank_system, obligatoires cote serveur
    # depuis le 2026-12-15, plus de bandes en dur) = les paliers de tier_system.tiers.
    tier_ranges = sorted(tuple(t.get("level_range", [])) for n, t in (ts.get("tiers") or {}).items()
                         if not n.startswith("_") and isinstance(t, dict))
    for rel in ("items/uniques.json", "items/panoplies.json"):
        p = db / rel
        if not p.exists():
            continue
        rsys = (load_json(p).get("_meta") or {}).get("rank_system") or {}
        ranks = [tuple(rsys.get("rang_%d" % i, {}).get("level_range", [])) for i in range(1, 6)]
        if ranks != tier_ranges:
            errors.append("[%s] _meta.rank_system rang_1..rang_5 %s != tier_system.tiers %s"
                          % (rel, ranks, tier_ranges))

    spread = st.get("roll_spread")
    if not isinstance(spread, dict):
        return errors + ["[equipment_stats.json] roll_spread manquant"]
    base = spread.get("base", {})
    bp = base.get("min_percent_of_max") if isinstance(base, dict) else None
    if not isinstance(bp, int) or isinstance(bp, bool) or not (1 <= bp <= 100):
        errors.append("[equipment_stats.json] roll_spread.base.min_percent_of_max : entier 1..100 attendu")
    family_of = {}
    for fam, f in (spread.get("families") or {}).items():
        if fam.startswith("_"):
            continue
        has_pct = "min_percent_of_max" in f
        has_pts = "points_below_max" in f
        if has_pct == has_pts:
            errors.append("[equipment_stats.json] roll_spread.families.%s : exactement une regle "
                          "(min_percent_of_max OU points_below_max)" % fam)
        if has_pct and not (isinstance(f["min_percent_of_max"], int) and 1 <= f["min_percent_of_max"] <= 100):
            errors.append("[equipment_stats.json] roll_spread.families.%s.min_percent_of_max : entier 1..100" % fam)
        if has_pts and not (isinstance(f["points_below_max"], int) and f["points_below_max"] >= 0):
            errors.append("[equipment_stats.json] roll_spread.families.%s.points_below_max : entier >= 0" % fam)
        for stat in f.get("stats", []) or []:
            if stat in family_of:
                errors.append("[equipment_stats.json] roll_spread : %s dans deux familles (%s, %s)"
                              % (stat, family_of[stat], fam))
            family_of[stat] = fam
            if stat not in valid_stats:
                errors.append("[equipment_stats.json] roll_spread.families.%s : stat inconnue %s" % (fam, stat))

    tirables = set()
    for cat_name, cat in (st.get("equipment_categories") or {}).items():
        slots = set(cat.get("slots", []) or [])
        slots |= {s.rsplit("_", 1)[0] for s in slots if s.rsplit("_", 1)[-1].isdigit()}
        for entry in cat.get("substat_pool", []) or []:
            tirables.add(entry.get("stat", ""))
            for slot in entry.get("slots", []) or []:
                if slot not in slots:
                    errors.append("[equipment_stats.json] %s.substat_pool %s : emplacement %s hors categorie %s"
                                  % (cat_name, entry.get("stat"), slot, sorted(slots)))
        for opts in (cat.get("main_stat_options") or {}).values():
            tirables.update(opts.get("options", []))
        for opts in (cat.get("main_stat_by_armor_type") or {}).values():
            tirables.update(opts.get("options", []))
        for essence in (cat.get("main_stat_types") or {}).values():
            if essence.get("main_stat"):
                tirables.add(essence["main_stat"])
            tirables.update((essence.get("stat_split") or {}).keys())
    tirables.discard("")
    tirables.discard("hybrid")
    for stat in sorted(tirables - set(family_of)):
        errors.append("[equipment_stats.json] stat tirable %s sans famille dans roll_spread.families : "
                      "le serveur refuse de demarrer" % stat)
    return errors


def validate_equipment_stats(db: Path, valid_stats: set) -> list:
    """Check all stat names in equipment_stats.json."""
    errors = []
    path = db / "items" / "equipment_stats.json"
    if not path.exists():
        return []

    data = load_json(path)

    def check_stat_in_obj(obj, context):
        if isinstance(obj, dict):
            for key, val in obj.items():
                if key == "stat_id" and isinstance(val, str) and val not in valid_stats:
                    errors.append(f"[equipment_stats.json] Unknown stat '{val}' in {context}")
                elif key == "stat" and isinstance(val, str) and val not in valid_stats:
                    errors.append(f"[equipment_stats.json] Unknown stat '{val}' in {context}")
                elif isinstance(val, (dict, list)):
                    check_stat_in_obj(val, f"{context}.{key}")
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                check_stat_in_obj(item, f"{context}[{i}]")

    check_stat_in_obj(data, "root")
    return errors


def validate_class_tags(db: Path) -> list:
    """Check all class_tags in equipment.json are valid."""
    errors = []
    valid_classes = {"warrior", "mage", "healer", "archer", "rogue", "artisan"}

    path = db / "items" / "equipment.json"
    if not path.exists():
        return []

    data = load_json(path)

    def check_items(items, context):
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    item_id = item.get("id", "?")
                    for tag in item.get("class_tags", []):
                        if tag not in valid_classes:
                            errors.append(
                                f"[equipment.json] Unknown class_tag '{tag}' in item '{item_id}' ({context})")
        elif isinstance(items, dict):
            for key, val in items.items():
                check_items(val, f"{context}.{key}")

    base_items = data.get("base_items", data)
    check_items(base_items, "base_items")
    return errors


def collect_all_item_ids(db: Path) -> set:
    """Collect all item IDs from all item files."""
    ids = set()
    item_files = [
        "items/consumables.json",
        "items/materials.json",
        "items/equipment.json",
        "items/panoplies.json",
        "items/uniques.json",
        "items/pet_books.json",
        "items/emote_scrolls.json",
    ]

    for rel_path in item_files:
        path = db / rel_path
        if not path.exists():
            continue
        data = load_json(path)

        def extract_ids(obj):
            if isinstance(obj, dict):
                if "id" in obj:
                    ids.add(obj["id"])
                for val in obj.values():
                    extract_ids(val)
            elif isinstance(obj, list):
                for item in obj:
                    extract_ids(item)

        extract_ids(data)

    return ids


def validate_loot_table_refs(db: Path, all_item_ids: set) -> list:
    """Check loot table item references exist."""
    errors = []
    path = db / "items" / "loot_tables.json"
    if not path.exists():
        return []

    data = load_json(path)
    # Les objets des metiers (Cendre de Souffle, 29/11) vivent dans profession_recipes.json new_items.
    pr = db / "items" / "profession_recipes.json"
    if pr.exists():
        all_item_ids = set(all_item_ids) | {i["id"] for i in load_json(pr).get("new_items", []) if "id" in i}

    def check_refs(obj, context):
        if isinstance(obj, dict):
            # Check item_id fields
            for key in ("item_id", "item_template_id", "template_id"):
                if key in obj:
                    ref = obj[key]
                    if isinstance(ref, str) and ref and ref not in all_item_ids:
                        # Allow pattern-based refs (e.g., "equip_*", "mat_*")
                        if not any(c in ref for c in ("*", "{", "random")):
                            errors.append(
                                f"[loot_tables.json] Unknown item_id '{ref}' in {context}")
            for key, val in obj.items():
                check_refs(val, f"{context}.{key}")
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                check_refs(item, f"{context}[{i}]")

    check_refs(data, "root")
    return errors


def validate_every_monster_has_loot_table(db: Path) -> list:
    """Every monster resolves to ITS OWN loot table (owner 2026-10-13: no 'default' fallback).

    Resolution mirrors server-combat LootRoller: `loot_table_id`, else the template id
    without its mob_ / boss_ prefix. An explicit empty list is allowed (training dummy).
    """
    errors = []
    lt_path = db / "items" / "loot_tables.json"
    mon_path = db / "entities" / "monsters.json"
    if not lt_path.exists() or not mon_path.exists():
        return errors
    tables = load_json(lt_path).get("monster_loot_tables", {})
    if "default" in tables:
        errors.append("[loot_tables.json] monster_loot_tables.default est revenue : plus de table "
                      "par defaut, chaque monstre a la sienne (decision 2026-10-13)")
    mons = load_json(mon_path)
    mons = mons.get("monsters", mons)
    entries = mons.items() if isinstance(mons, dict) else [(m.get("id"), m) for m in mons]
    for mid, m in entries:
        if not isinstance(m, dict) or not isinstance(mid, str) or mid.startswith("_"):
            continue
        tid = m.get("loot_table_id") or next(
            (mid[len(p):] for p in ("mob_", "boss_") if mid.startswith(p)), mid)
        if tid not in tables:
            errors.append(f"[loot_tables.json] le monstre '{mid}' n'a pas de table de loot "
                          f"(cherche '{tid}') : en ajouter une dans monster_loot_tables "
                          f"(liste vide explicite si le monstre ne donne rien)")
    return errors


def validate_set_ids(db: Path) -> list:
    """Check set_id references against panoplies.json."""
    errors = []
    pano_path = db / "items" / "panoplies.json"
    if not pano_path.exists():
        return []

    pano_data = load_json(pano_path)
    valid_set_ids = set()

    # Collect set IDs from panoplies
    if isinstance(pano_data, dict):
        for key, val in pano_data.items():
            if isinstance(val, dict) and ("pieces" in val or "bonuses" in val):
                valid_set_ids.add(key)
            elif key == "sets" and isinstance(val, (list, dict)):
                if isinstance(val, list):
                    for s in val:
                        if isinstance(s, dict) and "id" in s:
                            valid_set_ids.add(s["id"])
                elif isinstance(val, dict):
                    for s_key in val:
                        valid_set_ids.add(s_key)

    # Check equipment.json for set_id references
    equip_path = db / "items" / "equipment.json"
    if equip_path.exists():
        equip_data = load_json(equip_path)

        def check_set_refs(obj, context):
            if isinstance(obj, dict):
                if "set_id" in obj and obj["set_id"]:
                    sid = obj["set_id"]
                    if sid not in valid_set_ids:
                        errors.append(
                            f"[equipment.json] Unknown set_id '{sid}' in {context}")
                for key, val in obj.items():
                    check_set_refs(val, f"{context}.{key}")
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    check_set_refs(item, f"{context}[{i}]")

        check_set_refs(equip_data, "equipment")

    return errors


def validate_enhancement_rates(db: Path) -> list:
    """stone_ranks.*.success_rates : un taux par niveau de la tranche.

    Le serveur (enhancement_rules.cpp) REFUSE tout le fichier si une tranche n'a
    pas exactement un taux par niveau : la forge entiere serait coupee. On
    l'arrete donc ici, avant le push.
    """
    errors = []
    path = db / "systems" / "enhancement_system.json"
    if not path.exists():
        return ["[enhancement_system.json] fichier absent"]
    data = load_json(path)
    for rid, rank in data.get("stone_ranks", {}).items():
        band = rank.get("enhancement_range", [])
        rates = rank.get("success_rates")
        if "success_rate" in rank:
            errors.append(f"[enhancement_system.json] {rid} : 'success_rate' (un seul taux) n'est plus lu, "
                          f"utiliser 'success_rates' (un taux par niveau)")
        if not isinstance(band, list) or len(band) < 2:
            errors.append(f"[enhancement_system.json] {rid} : enhancement_range invalide")
            continue
        size = band[1] - band[0] + 1
        if not isinstance(rates, list) or len(rates) != size:
            errors.append(f"[enhancement_system.json] {rid} : success_rates doit avoir {size} valeurs "
                          f"(+{band[0]} a +{band[1]}), trouve {rates!r}")
            continue
        for i, v in enumerate(rates):
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not (0 < v <= 100):
                errors.append(f"[enhancement_system.json] {rid} +{band[0] + i} : taux {v!r} hors de ]0, 100]")
    return errors


def validate_recipe_outputs(db: Path, all_item_ids: set) -> list:
    """Check all recipe output_item references exist in the item database.

    Bug historique (2026-08-03) : la nomenclature des capes est passee de
    cloth/silk a light/medium/heavy sans que les recettes suivent. Deux recettes
    produisaient un item fantome (cape_cloth_b1, cape_silk_b3) -> pas de nom, pas
    d'icone, pas de stats cote client. loot_tables etait valide mais PAS les
    output_item des recettes. Cette passe ferme le trou.
    """
    errors = []
    path = db / "items" / "recipes.json"
    if not path.exists():
        return []

    data = load_json(path)

    # Une recette n'a PAS de nom a elle : elle s'affiche par son output_item, qui porte
    # deja name_fr/name_en. Ecrire un nom ici creerait une deuxieme source pour le meme
    # texte, a traduire et a maintenir deux fois — et a laisser deriver. Audit client du
    # 2026-08-14 : "110 recettes sans name_fr/name_en" remonte comme un defaut. Il y en a
    # 49, et l'absence est le comportement correct ; c'est cote client que le nom se
    # resout depuis output_item.
    for recipe in data.get("recipes", []):
        if not isinstance(recipe, dict):
            continue
        named = [k for k in ("name_fr", "name_en") if k in recipe]
        if named:
            errors.append(
                f"[recipes.json] la recette '{recipe.get('id', '?')}' porte {named} : une "
                f"recette s'affiche par le nom de son output_item, pas par un nom propre. "
                f"Deux sources pour le meme texte = derive garantie.")

    def check_recipes(obj, context):
        if isinstance(obj, dict):
            out = obj.get("output_item")
            if isinstance(out, str) and out and out not in all_item_ids:
                if not any(c in out for c in ("*", "{", "random")):
                    rid = obj.get("id", "?")
                    errors.append(
                        f"[recipes.json] Unknown output_item '{out}' in recipe '{rid}' ({context})")
            for key, val in obj.items():
                check_recipes(val, f"{context}.{key}")
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                check_recipes(item, f"{context}[{i}]")

    check_recipes(data, "root")

    # Meme regles que le serveur (services/economy/src/inventory/recipe_registry.cpp),
    # qui REJETTE une recette mal ecrite au demarrage. Les verifier ici arrete la
    # recette avant le push, au lieu de la voir disparaitre en jeu. Un champ absent
    # n'a PAS de valeur par defaut : un `qty` ecrit `quantity` rendait la recette
    # moins chere, un materiau sans `id` la rendait gratuite.
    def is_int(v, minimum):
        return isinstance(v, int) and not isinstance(v, bool) and v >= minimum

    seen = set()
    for i, recipe in enumerate(data.get("recipes", [])):
        if not isinstance(recipe, dict):
            errors.append(f"[recipes.json] entree {i} n'est pas un objet")
            continue
        rid = recipe.get("id")
        if not isinstance(rid, str) or not rid:
            errors.append(f"[recipes.json] entree {i} sans id")
            continue
        if rid in seen:
            errors.append(f"[recipes.json] id en double : '{rid}' (le serveur garde la premiere)")
        seen.add(rid)
        for key, minimum in (("output_qty", 1), ("level_req", 1), ("gold_cost", 0)):
            if not is_int(recipe.get(key), minimum):
                errors.append(f"[recipes.json] '{rid}' : '{key}' absent ou invalide "
                              f"(entier >= {minimum} attendu, trouve {recipe.get(key)!r})")
        mats = recipe.get("materials")
        if not isinstance(mats, list):
            errors.append(f"[recipes.json] '{rid}' : 'materials' absent (liste attendue)")
            continue
        for m in mats:
            mid = m.get("id") if isinstance(m, dict) else None
            if not isinstance(mid, str) or not mid:
                errors.append(f"[recipes.json] '{rid}' : materiau sans 'id' ({m!r})")
                continue
            if mid not in all_item_ids:
                errors.append(f"[recipes.json] '{rid}' : materiau inconnu '{mid}'")
            if not is_int(m.get("qty"), 1):
                errors.append(f"[recipes.json] '{rid}' : 'qty' de '{mid}' absent ou invalide ({m.get('qty')!r})")
            if mid == recipe.get("output_item"):
                errors.append(f"[recipes.json] '{rid}' consomme son propre produit '{mid}'")
        if not mats and recipe.get("gold_cost") == 0:
            errors.append(f"[recipes.json] '{rid}' ne coute rien (ni materiau ni or)")
    return errors


# Sequence canonique des labels de rang. Ce n'est PAS une 4e copie de la table :
# c'est le contrat que le CLIENT code en dur (`RANK_LETTERS` dans
# kanarion_front/scripts/data/loaders/item_database.gd) pour traduire un label en
# numero de rang. Si un label derive dans la data, le client ne resout plus le
# rang et l'item retombe silencieusement a 0 — d'ou le check ici.
CANONICAL_RANK_LABELS = ["C", "B", "A", "S", "SS"]


def validate_item_ranks(db: Path) -> list:
    """Verifie que les 5 paliers de rang d'item concordent entre leurs 3 copies.

    Les memes bandes de niveau (lv1-20 / 21-40 / 41-60 / 61-80 / 81-100 = C->SS)
    sont recopiees dans trois fichiers, chacun lu par des consommateurs distincts :

      - items/panoplies.json        `_meta.rank_system.rang_N`
        -> shared/domain/panoplie_registry.cpp, item_database.gd (bandes
           GENERALES de rang cote client), inventory_screen.gd
      - items/uniques.json          `_meta.rank_system.rang_N`
        -> unique_item_registry.cpp, unique_static_registry.cpp,
           unique_effect_text.gd
      - items/equipment_scaling.json `tier_system.tiers.TN`
        -> stat_roller.cpp

    Personne ne lit la table d'un autre : ce sont trois copies independantes.
    Aujourd'hui elles concordent. Le risque n'est pas le desordre, c'est la
    DERIVE SILENCIEUSE : le jour ou l'une bouge seule, rien ne le signale et le
    bug se manifeste comme un ecart de multiplicateur invisible en test. Cette
    passe est la garde. Elle ne remplace pas le rangement propre
    (_meta/item_ranks.json), elle rend son absence sans danger.

    Verifie : les bornes de niveau, les labels C->SS, les stat_multiplier, la
    contiguite des bandes sur 1..100, et l'absence de retour de l'homonyme
    `rank_system` dans recipes.json (rangs de CRAFT, semantique incompatible,
    renomme `craft_ranks` le 2026-08-13).
    """
    errors = []

    def band_key(i):
        return "rang_%d" % i

    # --- Chargement des 3 tables -------------------------------------------
    pano_path = db / "items" / "panoplies.json"
    uniq_path = db / "items" / "uniques.json"
    scal_path = db / "items" / "equipment_scaling.json"

    tables = {}  # nom affiche -> { rank_index -> {level_range, rank_label, stat_multiplier} }

    if pano_path.exists():
        rs = load_json(pano_path).get("_meta", {}).get("rank_system", {})
        tables["panoplies.json _meta.rank_system"] = {
            i: rs[band_key(i)] for i in range(1, 6)
            if isinstance(rs.get(band_key(i)), dict)
        }
    if uniq_path.exists():
        rs = load_json(uniq_path).get("_meta", {}).get("rank_system", {})
        tables["uniques.json _meta.rank_system"] = {
            i: rs[band_key(i)] for i in range(1, 6)
            if isinstance(rs.get(band_key(i)), dict)
        }
    if scal_path.exists():
        tiers = load_json(scal_path).get("tier_system", {}).get("tiers", {})
        tables["equipment_scaling.json tier_system.tiers"] = {
            i: tiers["T%d" % i] for i in range(1, 6)
            if isinstance(tiers.get("T%d" % i), dict)
        }

    if not tables:
        return ["[item_ranks] Aucune table de rang trouvee (les 3 fichiers sont absents ?)"]

    for name, bands in tables.items():
        missing = [i for i in range(1, 6) if i not in bands]
        if missing:
            errors.append(
                f"[item_ranks] {name} : rang(s) manquant(s) {missing} — la table doit "
                f"couvrir les 5 paliers C->SS")

    # --- Bornes de niveau identiques partout -------------------------------
    for i in range(1, 6):
        seen = {}
        for name, bands in tables.items():
            band = bands.get(i)
            if not band:
                continue
            span = band.get("level_range")
            if not (isinstance(span, list) and len(span) == 2):
                errors.append(f"[item_ranks] {name} rang {i} : level_range absent ou malforme")
                continue
            seen[name] = (int(span[0]), int(span[1]))
        if len(set(seen.values())) > 1:
            detail = ", ".join(f"{n}={v}" for n, v in sorted(seen.items()))
            errors.append(
                f"[item_ranks] DERIVE rang {i} : les bornes de niveau divergent — {detail}")

    # --- Labels C->SS ------------------------------------------------------
    # Le champ dont le client se sert pour resoudre le rang : une derive ici est
    # silencieuse cote joueur (rang non resolu, pas d'erreur).
    for i in range(1, 6):
        expected = CANONICAL_RANK_LABELS[i - 1]
        for name, bands in tables.items():
            band = bands.get(i)
            if not band:
                continue
            if "rank_label" not in band:
                # equipment_scaling n'a jamais porte de label (ses cles sont T1..T5).
                # On n'en exige un que sur les tables qui en declarent au moins un.
                if any("rank_label" in b for b in bands.values()):
                    errors.append(f"[item_ranks] {name} rang {i} : rank_label manquant")
                continue
            actual = str(band["rank_label"])
            if actual != expected:
                errors.append(
                    f"[item_ranks] DERIVE rang {i} : {name} porte rank_label "
                    f"'{actual}', attendu '{expected}' (contrat RANK_LETTERS du client)")

    # --- Multiplicateurs de stats ------------------------------------------
    for i in range(1, 6):
        seen = {}
        for name, bands in tables.items():
            band = bands.get(i)
            if band and "stat_multiplier" in band:
                seen[name] = float(band["stat_multiplier"])
        if len(set(seen.values())) > 1:
            detail = ", ".join(f"{n}={v}" for n, v in sorted(seen.items()))
            errors.append(
                f"[item_ranks] DERIVE rang {i} : les stat_multiplier divergent — {detail}")

    # --- Contiguite des bandes sur 1..100 ----------------------------------
    for name, bands in tables.items():
        spans = []
        for i in range(1, 6):
            band = bands.get(i)
            span = band.get("level_range") if band else None
            if isinstance(span, list) and len(span) == 2:
                spans.append((i, int(span[0]), int(span[1])))
        if len(spans) != 5:
            continue
        if spans[0][1] != 1:
            errors.append(f"[item_ranks] {name} : la premiere bande demarre a {spans[0][1]}, attendu 1")
        if spans[-1][2] != 100:
            errors.append(f"[item_ranks] {name} : la derniere bande finit a {spans[-1][2]}, attendu 100")
        for (i, lo, hi), (j, next_lo, _) in zip(spans, spans[1:]):
            if hi >= next_lo:
                errors.append(
                    f"[item_ranks] {name} : rang {i} ({lo}-{hi}) chevauche rang {j} (demarre a {next_lo})")
            elif next_lo != hi + 1:
                errors.append(
                    f"[item_ranks] {name} : trou de niveaux entre rang {i} (finit a {hi}) "
                    f"et rang {j} (demarre a {next_lo})")

    # --- L'homonyme ne doit pas revenir ------------------------------------
    rec_path = db / "items" / "recipes.json"
    if rec_path.exists():
        if "rank_system" in load_json(rec_path).get("_meta", {}):
            errors.append(
                "[item_ranks] recipes.json _meta.rank_system est de retour : ce sont les rangs "
                "de CRAFT (bandes de 10 niveaux), semantique incompatible avec les 5 rangs "
                "d'item C->SS. Utiliser la cle `craft_ranks`.")

    return errors


# Lettre AFFICHEE d'un rang interne (decision produit 2026-10-01). L'interne reste
# C..SS partout (ids, champs `rank`, DB) ; le joueur lit D..S. Recopie ici de
# systems/professions.json quality.display_letters pour que la garde ne valide pas
# une table contre elle-meme : les deux doivent concorder.
DISPLAY_RANK_LETTERS = {"C": "D", "B": "C", "A": "B", "S": "A", "SS": "S"}

# Cles de texte joueur scannees par la garde globale.
_PLAYER_TEXT_KEY = re.compile(
    r"^(name|title|description|summary|dialogue|content|text|tooltip|hint_text|label|lines)"
    r"(_[a-z]+)*$")
# Formes qui ne peuvent venir que d'une lettre INTERNE recopiee dans un texte.
_INTERNAL_LETTER_TEXT = re.compile(
    r"\(SS\)|\b(rang|rank) SS\b|\bSS-rank\b|\b(à|to|->|→) ?SS\b|\bS et SS\b|\bS and SS\b")


def validate_rank_display(db: Path) -> list:
    """Verifie que tout texte joueur porte la lettre AFFICHEE (D..S), jamais l'interne.

    1. `quality.display_letters` (systems/professions.json) == la table canonique.
    2. Koro, grimoires, stigmates : le suffixe ' (X)' des noms et 'au rang X' /
       'at rank X' des descriptions valent DISPLAY[rank interne].
    3. Contrats : '(rang X)' / '(rank X)' du titre vaut DISPLAY[contract_rank].
    4. Variantes de ressource : name_suffix_* vaut ' (DISPLAY[id])' (vide pour C).
    5. Garde globale : aucun texte joueur ne montre '(SS)', 'rang SS', 'C a SS'...
       (le changelog, historique, est exclu).
    """
    errors = []
    tag = "[rank_display]"
    prof = load_json(db / "systems" / "professions.json")
    q = prof.get("quality", {})
    if q.get("display_letters") != DISPLAY_RANK_LETTERS:
        errors.append(f"{tag} systems/professions.json quality.display_letters != {DISPLAY_RANK_LETTERS}")
    if list(DISPLAY_RANK_LETTERS) != CANONICAL_RANK_LABELS or q.get("ranks") != CANONICAL_RANK_LABELS:
        errors.append(f"{tag} rangs internes != {CANONICAL_RANK_LABELS}")

    def check_name(where, item, key, rank):
        val = item.get(key)
        if val is None:
            return
        want = f"({DISPLAY_RANK_LETTERS.get(rank, '?')})"
        if not val.endswith(want):
            errors.append(f"{tag} {where} {item.get('id')} {key}={val!r} : attendu suffixe {want} (rang interne {rank})")

    def check_phrase(where, item, key, word, rank):
        val = item.get(key)
        if not val:
            return
        for m in re.finditer(r"\b" + word + r" (SS|S|A|B|C|D)\b", val):
            if m.group(1) != DISPLAY_RANK_LETTERS.get(rank):
                errors.append(f"{tag} {where} {item.get('id')} {key} : '{m.group(0)}' pour le rang interne {rank}")

    sources = [("items/koro_cards.json", "koro_cards"), ("items/pet_books.json", "pet_books"),
               ("items/keystone_items.json", "keystone_items")]
    for rel, list_key in sources:
        path = db / rel
        if not path.exists():
            continue
        for item in load_json(path).get(list_key, []):
            rank = item.get("rank")
            if not rank:
                continue
            if rank not in DISPLAY_RANK_LETTERS:
                errors.append(f"{tag} {rel} {item.get('id')} rang interne inconnu {rank!r}")
                continue
            for k in ("name_fr", "name_en"):
                check_name(rel, item, k, rank)
            check_phrase(rel, item, "description_fr", "au rang", rank)
            check_phrase(rel, item, "description_en", "at rank", rank)

    # Recettes a regle (fusion / revelation Koro, copie de grimoire) : chaque 'au rang X' /
    # 'at rank X' de leur texte doit etre la lettre affichee de input_rank ou output_rank.
    recipes_path = db / "items" / "profession_recipes.json"
    if recipes_path.exists():
        for rule in load_json(recipes_path).get("rule_recipes", []):
            allowed = {DISPLAY_RANK_LETTERS.get(rule.get(k)) for k in ("input_rank", "output_rank")} - {None}
            for key, word in (("description_fr", "au rang"), ("description_en", "at rank")):
                for m in re.finditer(r"\b" + word + r" (SS|S|A|B|C|D)\b", rule.get(key, "")):
                    if m.group(1) not in allowed:
                        errors.append(f"{tag} profession_recipes {rule.get('id')} {key} : '{m.group(0)}' "
                                      f"hors des rangs affiches {sorted(allowed)}")

    quests_path = db / "world" / "quests.json"
    if quests_path.exists():
        for quest in load_json(quests_path).get("quests", []):
            rank = quest.get("contract_rank")
            if not rank:
                continue
            for key, word in (("title_fr", "rang"), ("title_en", "rank")):
                want = f"({word} {DISPLAY_RANK_LETTERS.get(rank, '?')})"
                if not str(quest.get(key, "")).endswith(want):
                    errors.append(f"{tag} quests {quest.get('id')} {key} : attendu {want} (contract_rank {rank})")

    for tier in prof.get("resource_rarity", {}).get("tiers", []):
        tid = tier.get("id")
        want = "" if tid == "C" else f" ({DISPLAY_RANK_LETTERS.get(tid, '?')})"
        for key in ("name_suffix_fr", "name_suffix_en"):
            if tier.get(key) != want:
                errors.append(f"{tag} professions resource_rarity {tid} {key}={tier.get(key)!r} : attendu {want!r}")

    def scan(node, rel, key=""):
        if isinstance(node, dict):
            for k, v in node.items():
                if not k.startswith("_"):
                    scan(v, rel, k)
        elif isinstance(node, list):
            for v in node:
                scan(v, rel, key)
        elif isinstance(node, str) and _PLAYER_TEXT_KEY.match(key):
            m = _INTERNAL_LETTER_TEXT.search(node)
            if m:
                errors.append(f"{tag} {rel} {key} : lettre interne affichee '{m.group(0)}' dans {node[:80]!r}")

    for path in sorted(db.rglob("*.json")):
        rel = path.relative_to(db).as_posix()
        if rel.startswith((".", "_meta/")) or "/." in rel or "node_modules" in rel:
            continue
        try:
            scan(load_json(path), rel)
        except (ValueError, UnicodeDecodeError):
            continue

    return errors


def validate_rewards(db: Path) -> list:
    """Verifie le contrat de config/rewards.json, proprietaire unique des recompenses.

    Trois familles de checks :

    1. COHERENCE INTERNE — toute famille nommee dans formula.families_order existe dans
       multiplier_families, et toute famille declaree est nommee dans l'ordre. Sans ca, une
       famille ajoutee mais oubliee de l'ordre serait silencieusement ignoree par le moteur :
       exactement le mode de panne qu'on vient de passer trois jours a extirper.

    2. EGALITE AVEC LES SOURCES D'ORIGINE — pendant l'etape 1/2 de la migration, rewards.json
       et les blocs qu'il remplace coexistent. Cette passe est la preuve MECANISEE que le
       refactor est un no-op : si un chiffre diverge, la CI le dit. Quand un bloc d'origine
       disparait (etape 2), son check se desactive tout seul.

    3. XP de niveau 1 obligatoire, sans multiplicateur du palier.
    """
    errors = []
    rw_path = db / "config" / "rewards.json"
    if not rw_path.exists():
        return ["[rewards] config/rewards.json est introuvable — c'est le proprietaire unique "
                "des recompenses, il ne peut pas manquer"]

    rw = load_json(rw_path)
    families = rw.get("multiplier_families", {})
    order = rw.get("formula", {}).get("families_order", [])

    # --- 1. Coherence interne ----------------------------------------------
    for name in order:
        if name not in families:
            errors.append(f"[rewards] formula.families_order nomme '{name}', absente de "
                          f"multiplier_families — le moteur composerait un facteur inexistant")
    for name in families:
        if name not in order:
            errors.append(f"[rewards] la famille '{name}' est declaree mais absente de "
                          f"formula.families_order — elle serait silencieusement ignoree")

    def fam_values(name):
        return families.get(name, {}).get("values", {})

    # --- 2. Egalite avec les sources d'origine ------------------------------
    def compare(label, live, new, keys):
        """Compare deux tables de multiplicateurs sur les clefs demandees."""
        for entry, src in live.items():
            if entry in ("description", "reference") or entry.startswith("_"):
                continue
            dst = new.get(entry)
            if dst is None:
                errors.append(f"[rewards] {label} : '{entry}' existe dans la source d'origine "
                              f"mais pas dans rewards.json")
                continue
            for k in keys:
                if k not in src:
                    continue
                if abs(float(src[k]) - float(dst.get(k, "nan" if False else 0))) > 1e-6:
                    errors.append(f"[rewards] DERIVE {label}.{entry}.{k} : origine={src[k]} "
                                  f"rewards.json={dst.get(k)} — le refactor devait etre un no-op")

    lt_path = db / "items" / "loot_tables.json"
    if lt_path.exists():
        lt = load_json(lt_path)
        mults = lt.get("multipliers", {})
        num = ("gold", "xp", "drop_chance", "rarity_boost")
        for legacy, fam in (("monster_state", "monster_state"),
                            ("encounter_stars", "encounter_stars"),
                            ("dungeon_difficulty", "dungeon_difficulty")):
            if legacy in mults:
                compare(legacy, mults[legacy], fam_values(fam), num)
        if "act_progression" in mults:
            compare("act_progression", mults["act_progression"],
                    fam_values("act_progression"), ("gold",))
        if "global_cap" in mults:
            a = float(mults["global_cap"].get("max_total_multiplier", 0))
            b = float(rw.get("global_cap", {}).get("max_total_multiplier", -1))
            if abs(a - b) > 1e-6:
                errors.append(f"[rewards] DERIVE global_cap : origine={a} rewards.json={b}")
        if "level_difference" in mults:
            ld_live, ld_new = mults["level_difference"], rw.get("level_difference", {})
            for k in ("no_penalty_range", "penalty_per_level", "max_penalty"):
                if k in ld_live and abs(float(ld_live[k]) - float(ld_new.get(k, -1))) > 1e-6:
                    errors.append(f"[rewards] DERIVE level_difference.{k} : "
                                  f"origine={ld_live[k]} rewards.json={ld_new.get(k)}")
        ev_live = lt.get("events", {}).get("event_types", {})
        ev_new = fam_values("events")
        for name, body in ev_live.items():
            if name.startswith("_") or not isinstance(body, dict):
                continue
            compare("events", {name: body.get("bonuses", {})}, ev_new, num)

    # Bonus de groupe : ancre sur les CONSTANTES DU MOTEUR, pas sur la table de loot_tables.
    #
    # La v1.0 de ce check comparait a 0.05, la valeur de items/loot_tables.json — une table
    # morte, que content_loader.cpp:1527 charge pourtant dans un champ
    # (group_size_bonus_per_player) qu'aucun code ne lit ensuite. Le moteur applique en
    # realite 1 + (N-1) * 0.055 plafonne a 1.5, depuis des defauts de struct
    # (loot_types.hpp:209-210) qu'aucun fichier ne charge. Le check etait donc aveugle a un
    # ecart reel : 1.165 contre 1.20 a quatre joueurs. Attrape par une contre-lecture du
    # backend le 2026-08-14, pas par cette garde — d'ou la reecriture.
    #
    # Etape 2 FAITE (2026-08-29) : le moteur lit bonus_per_extra_player + cap DEPUIS
    # config/rewards.json (server-combat content_loader.cpp:1571-1572 ; loot_types.hpp ne
    # garde que des valeurs de repli). L'ancre sur les constantes C++ empechait donc tout
    # reglage (2026-10-13 : courbe rapide jusqu'a 5 joueurs, 0.075 / 1.3). Le check verifie
    # desormais la presence et la coherence des deux valeurs, pas leur egalite au repli.
    gs = families.get("group_size", {})
    for field in ("bonus_per_extra_player", "cap"):
        if field not in gs:
            errors.append(f"[rewards] group_size.{field} est absent : le moteur retombe sur sa "
                          f"valeur de repli (loot_types.hpp), la donnee doit le dire")
    per = gs.get("bonus_per_extra_player")
    cap = gs.get("cap")
    if isinstance(per, (int, float)) and not (0 <= per <= 0.5):
        errors.append(f"[rewards] group_size.bonus_per_extra_player={per} hors de [0, 0.5]")
    if isinstance(cap, (int, float)) and not (1.0 <= cap <= 3.0):
        errors.append(f"[rewards] group_size.cap={cap} hors de [1, 3]")
    if "bonus_per_player" in gs or "max_players" in gs:
        errors.append("[rewards] group_size porte bonus_per_player/max_players : c'est la "
                      "forme de la table MORTE de loot_tables (1 + N * 0.05). Le moteur "
                      "applique 1 + (N-1) * 0.055 plafonne. Utiliser "
                      "bonus_per_extra_player + cap.")

    tiers = fam_values("monster_threat_tier")
    if not tiers or any(not isinstance(row, dict) or "xp" in row for row in tiers.values()):
        errors.append("[rewards] monster_threat_tier must list loot tiers without XP")
    cx = rw.get("combat_xp", {})
    if (cx.get("source") != "monster_base_xp_per_level" or
            any(k in cx for k in ("enabled", "pack_size", "monster_level_bonuses", "beyond_limit")) or
            cx.get("level_gap", {}).get("below_floor") != 0):
        errors.append("[rewards] expected linear monster XP without pack weights, starter bonuses or XP floor")
    # Paliers ou le bonus de rencontre vaut 1 (Charleston 20/12, mode Histoire). Miroir de
    # server-combat drop_config_parser (parse_reward_scaling), qui refuse de demarrer sinon.
    dd_values = fam_values("dungeon_difficulty")
    disabled = cx.get("encounter_bonus", {}).get("disabled_tiers")
    if not isinstance(disabled, list):
        errors.append("[rewards] combat_xp.encounter_bonus.disabled_tiers must be a list (empty = none)")
    else:
        for tier in disabled:
            if not isinstance(tier, str) or tier == "open_world" or tier not in dd_values:
                errors.append(f"[rewards] combat_xp.encounter_bonus.disabled_tiers: '{tier}' is not a "
                              "dungeon tier of multiplier_families.dungeon_difficulty.values")
        if len(set(map(str, disabled))) != len(disabled):
            errors.append("[rewards] combat_xp.encounter_bonus.disabled_tiers has duplicates")
    mon_path = db / "entities" / "monsters.json"
    if mon_path.exists():
        data = load_json(mon_path)
        monsters = data.get("monsters", data)
        if isinstance(monsters, dict):
            monsters = list(monsters.values())
        for mon in monsters if isinstance(monsters, list) else []:
            if isinstance(mon, dict):
                # base_xp 0 = kill worth no XP: only for a monster that declares no_loot true
                # (mirror of server-combat content_loader, which refuses to start otherwise).
                xp_min = 0 if mon.get("no_loot") is True else 1
                for key, minimum in (("base_level", 1), ("base_xp", xp_min)):
                    if type(mon.get(key)) is not int or not minimum <= mon[key] <= 2147483647:
                        errors.append(f"[rewards] invalid {key} for {mon.get('id', '?')}")
                if "xp_multiplier" in mon or mon.get("threat_tier") not in tiers:
                    errors.append(f"[rewards] obsolete XP multiplier or unknown threat tier for {mon.get('id')}")

    return errors


def validate_mercenary_balance_slots(db: Path) -> list:
    """Etape 9 - le profil de balance mercenaire doit correspondre a son CONTEXTE.

    Deux champs, deux contextes, deux lecteurs distincts cote backend :
      - balance_profile      -> PvE, lu par CombatHost::try_spawn_mercenary_for
      - pvp_balance_profile  -> PvP, lu par le chemin arena bot-fill

    Rien dans le format n'empechait d'ecrire un pvp_filler_* dans le slot PvE, et c'est ce
    qui est arrive aux 24 archetypes subclass : un joueur qui en engageait un en PvE recevait
    un bot a x2.2-2.5 degats et x2.8-3.8 PV sans malus de niveau, la ou un mercenaire de base
    est a x1.5 / x2.0 / niveau -2. Invisible en test : les deux profils existent, les deux se
    chargent, seul le contexte est faux.
    """
    errors = []
    mercs_path = db / "entities" / "mercenaries.json"
    bal_path = db / "config" / "mercenary_balance.json"
    if not mercs_path.exists() or not bal_path.exists():
        return errors

    known = set(load_json(bal_path).get("profiles", {}).keys())

    for m in load_json(mercs_path).get("mercenaries", []):
        mid = m.get("id", "<no id>")
        pve = m.get("balance_profile") or ""
        pvp = m.get("pvp_balance_profile") or ""

        if not pve:
            errors.append(f"mercenaries.json: '{mid}' n'a pas de balance_profile (PvE)")
        elif pve.startswith("pvp_filler_"):
            errors.append(
                f"mercenaries.json: '{mid}' porte le profil PvP '{pve}' dans balance_profile "
                f"(slot PvE) - le deplacer dans pvp_balance_profile")
        elif pve not in known:
            errors.append(
                f"mercenaries.json: '{mid}' balance_profile '{pve}' absent de "
                f"config/mercenary_balance.json")

        if pvp and pvp not in known:
            errors.append(
                f"mercenaries.json: '{mid}' pvp_balance_profile '{pvp}' absent de "
                f"config/mercenary_balance.json")

        # Recrues d'arene (Charleston 22/12) : le service pvp tire ses recrues parmi les
        # archetypes is_recruit_eligible et lit leur role pour eviter soigneur contre
        # soigneur. Il refuse de demarrer sans ces champs.
        eligible = m.get("is_recruit_eligible")
        if not isinstance(eligible, bool):
            errors.append(f"mercenaries.json: '{mid}' is_recruit_eligible absent ou non booleen")
        elif eligible:
            for key in ("subclass_id", "role_primary", "pvp_balance_profile"):
                if not m.get(key):
                    errors.append(f"mercenaries.json: '{mid}' is_recruit_eligible sans {key}")

    return errors


def validate_skill_patterns(db: Path) -> list:
    """Etape 10 : tout pattern reference par un sort doit exister dans targeting.json.

    Sans ce controle, un pattern renomme ou mal orthographie passe en silence, et les deux
    bouts du jeu divergent : le serveur ne resout pas l'id, retombe en CIBLE UNIQUE, pendant
    que le client resout son alias et dessine la zone entiere. L'apercu promet une rangee,
    le sort touche une case. Constate le 2026-09-04 sur 3 sorts, apres le renommage
    front_row -> row (d3ceb20) : `row` n'existe pas dans targeting.json.
    """
    errors = []
    targeting = load_json(db / 'combat' / 'targeting.json')
    canonical = {k for k, v in (targeting.get('patterns') or {}).items() if isinstance(v, dict)}
    if not canonical:
        return ["combat/targeting.json: aucun pattern canonique lu, le controle ne peut pas tourner"]

    def walk(node, path):
        if isinstance(node, dict):
            sid = node.get('id')
            if isinstance(sid, str) and sid.startswith('skill_'):
                refs = [('pattern', node.get('pattern'))]
                tgt = node.get('targeting')
                if isinstance(tgt, dict):
                    refs.append(('targeting.aoe_pattern_id', tgt.get('aoe_pattern_id')))
                for field, val in refs:
                    if val and val not in canonical:
                        errors.append(
                            f"{path}: skill '{sid}' {field}='{val}' n'existe pas dans "
                            f"combat/targeting.json patterns")
            for v in node.values():
                walk(v, path)
        elif isinstance(node, list):
            for v in node:
                walk(v, path)

    files = sorted((db / 'classes').glob('*/skills.json')) + sorted((db / 'skills').glob('*.json'))
    for f in files:
        walk(load_json(f), f.relative_to(db).as_posix())
    return errors



def validate_item_display_contract(db: Path, valid_stats: set) -> list:
    """Etape 11 : la data doit pouvoir REMPLIR la fiche d objet unifiee.

    Le client affiche desormais une seule carte d objet (nom, rarete, stats de
    base, tirage principal, substats AVEC leurs bornes, sockets, comparaison, description). Il ne recalcule rien : chaque
    ligne doit exister quelque part, ici ou dans le payload serveur.

    Ce controle attrape les trous qui rendent une SECTION MUETTE sans jamais
    lever d erreur :
      - une stat tirable sans bornes declarees -> le serveur refuse le fichier
        au demarrage (avant le 2026-12-15 il retombait sur un repli `default`) ;
      - des bornes inversees (min > max) ou une echelle de rarete qui recule.
    """
    errors = []

    # --- 11b. equipment_stats.json : toute stat tirable a ses bornes -------
    eq_path = db / "items" / "equipment_stats.json"
    if eq_path.exists():
        data = load_json(eq_path)
        ranges = data.get("stat_ranges_by_rarity", {}).get("main_stats", {})
        declarees = set(k for k in ranges if not k.startswith("_"))
        raretes = [r for r in data.get("rarity_tiers", {}) if not r.startswith("_")]

        # `hybrid` n est pas une stat : c est le marqueur d essence d equilibre,
        # que le roller eclate en atk/mag. Il n a donc pas de bornes propres.
        tirables = set()
        for cat_name, cat in (data.get("equipment_categories") or {}).items():
            for entry in cat.get("substat_pool", []) or []:
                tirables.add(entry.get("stat", ""))
            for opts in (cat.get("main_stat_options") or {}).values():
                tirables.update(opts.get("options", []))
            for opts in (cat.get("main_stat_by_armor_type") or {}).values():
                tirables.update(opts.get("options", []))
            for essence in (cat.get("main_stat_types") or {}).values():
                if essence.get("main_stat"):
                    tirables.add(essence["main_stat"])
        tirables.discard("")
        tirables.discard("hybrid")

        for stat in sorted(tirables - declarees):
            errors.append("[equipment_stats.json] stat tirable %s sans bornes dans "
                          "stat_ranges_by_rarity.main_stats : le serveur refuse de demarrer "
                          "(plus de repli default depuis le 2026-12-15)" % stat)

        for stat in sorted(declarees):
            if stat not in valid_stats:
                errors.append("[equipment_stats.json] bornes declarees pour une stat inconnue %s"
                              % stat)
            precedent = None
            for rarete in raretes:
                bornes = ranges[stat].get(rarete)
                if bornes is None:
                    errors.append("[equipment_stats.json] %s: rarete %s sans bornes"
                                  % (stat, rarete))
                    continue
                if not (isinstance(bornes, list) and len(bornes) == 2):
                    errors.append("[equipment_stats.json] %s / %s: bornes malformees %s"
                                  % (stat, rarete, bornes))
                    continue
                if bornes[0] > bornes[1]:
                    errors.append("[equipment_stats.json] %s / %s: roll_min %s > roll_max %s"
                                  % (stat, rarete, bornes[0], bornes[1]))
                if precedent is not None and bornes[0] < precedent[0]:
                    errors.append("[equipment_stats.json] %s: l echelle de rarete recule a %s "
                                  "(%s apres %s)" % (stat, rarete, bornes, precedent))
                precedent = bornes

    # --- 11c. equipment.json : identite et stats de base lisibles ----------
    equip_path = db / "items" / "equipment.json"
    if equip_path.exists():
        data = load_json(equip_path)
        ids_vus = set()
        for famille, groupes in (data.get("base_items") or {}).items():
            for groupe, items in (groupes or {}).items():
                for item in items or []:
                    iid = item.get("id", "")
                    ou = "base_items.%s.%s" % (famille, groupe)
                    if not iid:
                        errors.append("[equipment.json] %s: objet sans id" % ou)
                        continue
                    if iid in ids_vus:
                        errors.append("[equipment.json] id duplique %s" % iid)
                    ids_vus.add(iid)
                    for champ in ("name_fr", "name_en"):
                        if not str(item.get(champ, "")).strip():
                            errors.append("[equipment.json] %s: %s manquant" % (iid, champ))
                    if int(item.get("level_req", 0)) < 0:
                        errors.append("[equipment.json] %s: level_req negatif" % iid)
                    base = item.get("base_stats") or {}
                    if not base:
                        errors.append("[equipment.json] %s: base_stats vide — la fiche n aurait "
                                      "aucune stat de base a montrer" % iid)
                    for stat in base:
                        if stat not in valid_stats:
                            errors.append("[equipment.json] %s: base_stats reference une stat "
                                          "inconnue %s" % (iid, stat))

    # --- 11d. sockets : rien ne doit referencer une gemme inexistante -----
    # Le systeme de sertissage n existe pas encore (aucune gemme, aucune regle
    # de deblocage, aucun effet serveur). Le controle est donc vide par
    # construction — mais il se declenchera au premier objet qui declare des
    # sockets sans que la data de gemmes suive.
    for fichier in ("equipment.json", "panoplies.json", "uniques.json"):
        chemin = db / "items" / fichier
        if not chemin.exists():
            continue
        brut = chemin.read_text(encoding="utf-8")
        if chr(34) + "sockets" + chr(34) in brut or chr(34) + "socket_slots" + chr(34) in brut:
            if not (db / "items" / "gems.json").exists():
                errors.append("[%s] declare des sockets alors qu aucune data de gemme n existe "
                              "(items/gems.json absent) : la fiche afficherait des emplacements "
                              "que rien ne peut remplir" % fichier)

    return errors


# Sources que le moteur de succes (kanarion_back services/quest, AchievementEngine) sait
# RELIRE en base. Un succes dont la source n'est pas ici n'a aucun ecrivain : il ne se
# debloquerait jamais, et personne ne le signalerait. A tenir en phase avec le moteur.
KNOWN_ACHIEVEMENT_SOURCES = {
    "char_level", "char_stat_points_spent", "char_skill_points_spent", "char_subclass_chosen",
    "quests_completed", "quests_set_completed",
    "arena_matches", "arena_wins", "arena_losses", "arena_matches_2v2", "arena_matches_4v4",
    "arena_best_win_streak",
    "familiar_hatched", "familiar_rare_plus", "familiar_epic_plus", "familiar_legendary",
    "familiar_distinct_roles", "familiar_collection",
    # Vague 2 (2026-09-30, back migr 103 + read_achievement_snapshot)
    "pve_wins", "monsters_killed", "damage_dealt_total", "healing_done_total",
    "dungeon_floors_cleared", "dungeon_runs_completed", "fissures_closed",
    "friends_count", "guild_joined", "auction_items_sold", "max_enhancement_level",
    "koro_cards_owned", "keystones_equipped", "gold_held",
    # Metiers V1 (2026-10-01, back migr 111). Sources parametrees : voir
    # PARAMETERIZED_ACHIEVEMENT_SOURCES.
    "crafts_total", "gathers_total", "recipes_distinct", "crafts_quality_top",
    "crafts_quality_second", "gathers_rarity_top", "gathers_rarity_second",
    "profession_specialties_at_100", "intermediates_crafted", "max_tool_rank_used",
    # Interieur de faille (2026-10-17) : Braises recueillies (economy) et purifications (quest).
    "rift_embers_gathered", "rifts_purified",
}
# Prefixe -> le parametre doit etre un id de metier (profession_level) ou un niveau 1..rules.level_max.
PARAMETERIZED_ACHIEVEMENT_SOURCES = ("profession_level:", "professions_at_or_above:")


def _known_achievement_source(db: Path, source) -> bool:
    if source in KNOWN_ACHIEVEMENT_SOURCES:
        return True
    if not isinstance(source, str):
        return False
    if source.startswith("profession_level:"):
        ids = {p["id"] for p in load_json(db / "systems" / "professions.json").get("professions", [])}
        return source.split(":", 1)[1] in ids
    if source.startswith("professions_at_or_above:"):
        n = source.split(":", 1)[1]
        level_max = load_json(db / "systems" / "professions.json").get("rules", {}).get("level_max", 0)
        return n.isdigit() and 1 <= int(n) <= level_max
    return False


def validate_achievements(db: Path) -> list:
    """systems/achievements.json : source connue du moteur, titre octroyable, quetes existantes."""
    errors = []
    path = db / "systems" / "achievements.json"
    if not path.exists():
        return errors
    data = load_json(path)
    cosmetics = load_json(db / "ui" / "cosmetics.json").get("cosmetics", [])
    grant_titles = {c["id"] for c in cosmetics
                    if c.get("type") == "title" and c.get("acquisition") == "grant"}
    quests = {q["id"] for q in load_json(db / "world" / "quests.json").get("quests", [])}
    categories = {c["id"] for c in data.get("categories", [])}
    account_sources = {k: (v or {}).get("scope", "character")
                       for k, v in data.get("sources", {}).items() if isinstance(v, dict)}
    prog_path = db / "systems" / "progression.json"
    xp_table = (load_json(prog_path).get("leveling", {}).get("xp_table", {})
                if prog_path.exists() else {})
    seen = set()
    for a in data.get("achievements", []):
        aid = a.get("id", "?")
        if aid in seen:
            errors.append(f"[achievements.json] id en double '{aid}'")
        seen.add(aid)
        if not _known_achievement_source(db, a.get("source")):
            errors.append(f"[achievements.json] '{aid}' : source '{a.get('source')}' inconnue du moteur")
        if a.get("category") not in categories:
            errors.append(f"[achievements.json] '{aid}' : categorie '{a.get('category')}' absente")
        if not isinstance(a.get("threshold"), int) or a["threshold"] < 1:
            errors.append(f"[achievements.json] '{aid}' : threshold doit etre un entier >= 1")
        reward = a.get("reward", {})
        if "xp_percent" in reward:
            errors.append(f"[achievements.json] '{aid}' : xp_percent n'existe plus, "
                          f"la recompense est une XP fixe (reward.xp)")
        if not isinstance(reward.get("xp", 0), int) or reward.get("xp", 0) < 0:
            errors.append(f"[achievements.json] '{aid}' : reward.xp doit etre un entier >= 0")
        if not isinstance(reward.get("arena_tokens", 0), int) or reward.get("arena_tokens", 0) < 0:
            errors.append(f"[achievements.json] '{aid}' : reward.arena_tokens doit etre un entier >= 0")
        # xp_once_per_account (2026-12-20, metiers au compte) : XP versee une fois par compte,
        # booleen, seulement avec une XP et sur un succes de personnage.
        if "xp_once_per_account" in reward and (not isinstance(reward["xp_once_per_account"], bool)
                                                or reward.get("xp", 0) <= 0):
            errors.append(f"[achievements.json] '{aid}' : reward.xp_once_per_account = booleen, avec reward.xp > 0")
        unknown_keys = set(reward) - {"xp", "title_id", "arena_tokens", "xp_once_per_account"}
        if unknown_keys:
            errors.append(f"[achievements.json] '{aid}' : recompense inconnue du moteur {sorted(unknown_keys)}")
        # 2026-10-29 : un succes de COMPTE ne donne jamais d'XP (l'XP est par personnage ;
        # un perso neuf encaissait les succes de familier deja remplis par le compte).
        if account_sources.get(a.get("source")) == "account" and reward.get("xp", 0):
            errors.append(f"[achievements.json] '{aid}' : succes de compte avec reward.xp, interdit "
                          f"(recompense au compte : arena_tokens ou title_id)")
        # 2026-10-29 : un palier de niveau donne au plus 25 % du cout du palier, sinon toute
        # salve d'XP s'auto-entretient de palier en palier.
        if a.get("source") == "char_level" and isinstance(reward.get("xp", 0), int):
            cost = xp_table.get(str(a.get("threshold")))
            if isinstance(cost, int) and reward.get("xp", 0) > cost // 4:
                errors.append(f"[achievements.json] '{aid}' : reward.xp {reward.get('xp')} depasse 25 % "
                              f"du cout du palier ({cost} -> max {cost // 4})")
        # 2026-11-01 : XP FIXE, mais jamais plus d'un demi-niveau au niveau ou le succes
        # tombe normalement (typical_level, obligatoire des que reward.xp > 0). Cout du
        # niveau L = XP pour passer de L a L+1 (xp_table[L+1]) ; au niveau max, le dernier.
        xp_val = reward.get("xp", 0)
        if isinstance(xp_val, int) and xp_val > 0 and xp_table:
            typ = a.get("typical_level")
            if not isinstance(typ, int) or not 1 <= typ <= 100:
                errors.append(f"[achievements.json] '{aid}' : typical_level (entier 1-100) obligatoire "
                              f"quand reward.xp > 0")
            else:
                last = max(int(k) for k in xp_table)
                cost = xp_table.get(str(typ + 1), xp_table.get(str(last)))
                if isinstance(cost, int) and xp_val * 2 > cost:
                    errors.append(f"[achievements.json] '{aid}' : reward.xp {xp_val} depasse un demi-niveau "
                                  f"au niveau {typ} ({cost} -> max {cost // 2})")
        title = reward.get("title_id")
        if title and title not in grant_titles:
            errors.append(f"[achievements.json] '{aid}' : titre '{title}' absent de ui/cosmetics.json "
                          f"ou non octroyable (acquisition 'grant')")
        for qid in a.get("params", {}).get("quests", []):
            if qid not in quests:
                errors.append(f"[achievements.json] '{aid}' : quete '{qid}' inexistante")
        if a.get("source") == "quests_set_completed" and                 a.get("threshold") != len(a.get("params", {}).get("quests", [])):
            errors.append(f"[achievements.json] '{aid}' : threshold doit valoir le nombre de quetes")
    return errors


# --- Quest engine contract (lot 0, 2026-10-17) --------------------------------
# Mirrors the load rules of services/quest (it refuses to start on any of these),
# so a data commit fails here first. world/quests.json _meta.engine_contract is the doc.
QUEST_GRANTED_REWARD_KEYS = {"xp", "base_xp", "gold", "items", "item_choices", "title"}
QUEST_EVENT_KINDS = {"fissure_invasion"}
_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _npc_entries(db: Path) -> list:
    data = load_json(db / "entities" / "npcs.json")
    out = []
    for key, val in data.items():
        if key.startswith("_") or not isinstance(val, list):
            continue
        out.extend(n for n in val if isinstance(n, dict) and n.get("id"))
    return out


def _flag_list(owner: str, obj: dict, key: str, errors: list) -> list:
    if key not in obj:
        return []
    val = obj[key]
    if not isinstance(val, list) or not all(isinstance(f, str) and f for f in val):
        errors.append(f"{owner} : {key} doit etre une liste de chaines non vides")
        return []
    return val


def validate_quest_engine(db: Path, all_item_ids: set) -> list:
    """world/quests.json + entities/npcs.json : regles de chargement du service de quetes."""
    errors = []
    # Les objets de metier (items/profession_recipes.json new_items : herbes, minerais...)
    # sont des modeles connus de l'economie (load_profession_items), donc livrables par
    # deliver_item, comme validate_arena_token_shop les accepte deja.
    pr = db / "items" / "profession_recipes.json"
    if pr.exists():
        all_item_ids = set(all_item_ids) | {i["id"] for i in load_json(pr).get("new_items", []) if "id" in i}
    root = load_json(db / "world" / "quests.json")
    quests = root.get("quests", [])
    rule = root.get("contract_xp", {})
    if (rule.get("source") != "contract_base_xp_per_level"
            or rule.get("xp_level_basis") != "min_player_band_top"
            or rule.get("xp_apply_level_difference") is not True
            or type(rule.get("xp_no_penalty_range")) is not int
            or not 0 <= rule["xp_no_penalty_range"] <= 2147483647):
        errors.append("[quests.json] invalid linear contract_xp rule")
    if "contract_xp_band" in load_json(db / "config" / "rewards.json"):
        errors.append("[rewards] contract_xp_band is retired")
    leveling = load_json(db / "systems" / "progression.json").get("leveling", {})
    if {"divisor_base", "divisor_ramp", "divisor_cap_level"} & leveling.keys():
        errors.append("[progression] obsolete XP divisor")
    npcs = _npc_entries(db)
    npc_ids = {n["id"] for n in npcs}
    monsters = load_json(db / "entities" / "monsters.json").get("monsters", [])
    monster_ids = {m["id"] for m in monsters} if isinstance(monsters, list) else set(monsters)
    cosmetics = load_json(db / "ui" / "cosmetics.json").get("cosmetics", [])
    grant_titles = {c["id"] for c in cosmetics
                    if c.get("type") == "title" and c.get("acquisition") == "grant"}

    produced = set()
    wanted = []  # (owner, flag)
    # 2026-11-07 : un contrat sur un tableau absent de contract_limits.boards n'est ni
    # plafonne ni affiche (le serveur repond unknown_board). Un tableau = une ligne ici.
    boards = set(load_json(db / "world" / "quests.json").get("contract_limits", {}).get("boards", []))
    for q in quests:
        qb = q.get("quest_board")
        band = q.get("contract_band")
        reward = q.get("rewards", {})
        if qb and not q.get("tutorial_contract"):
            base = reward.get("base_xp")
            if (not isinstance(band, list) or len(band) != 2 or any(type(x) is not int for x in band)
                    or not 0 < band[0] <= band[1] <= 2147483647 or type(base) is not int
                    or not 0 < base <= 1073741823 // band[1] or "xp" in reward):
                errors.append(f"[quests.json] {q.get('id')} invalid contract_band or rewards.base_xp")
        elif "contract_band" in q or "base_xp" in reward:
            errors.append(f"[quests.json] {q.get('id')} only board contracts use base_xp")
        if qb and qb not in boards:
            errors.append(f"[quests.json] '{q.get('id', '?')}' : quest_board '{qb}' absent de contract_limits.boards")
    for q in quests:
        qid = q.get("id", "?")
        owner = f"[quests.json] '{qid}'"
        if "auto_accept_on_level" in q:
            errors.append(f"{owner} : auto_accept_on_level n'existe pas, utiliser auto_accept_at_min_level")
        if "parked" in q and not isinstance(q["parked"], bool):
            errors.append(f"{owner} : parked doit etre un booleen")
        rewards = q.get("rewards", {})
        for k in rewards:
            if not k.startswith("_") and k not in QUEST_GRANTED_REWARD_KEYS:
                errors.append(f"{owner} : recompense '{k}' jamais versee par le serveur "
                              f"(versees : {sorted(QUEST_GRANTED_REWARD_KEYS)} ; sinon '_not_granted')")
        if "title" in rewards and rewards["title"] not in grant_titles:
            errors.append(f"{owner} : titre '{rewards['title']}' absent de ui/cosmetics.json "
                          f"ou non octroyable (acquisition 'grant')")
        window = []
        for k in ("available_from", "available_until"):
            if k in q:
                if not isinstance(q[k], str) or not _UTC_RE.match(q[k]):
                    errors.append(f"{owner} : {k} doit etre une date UTC 'AAAA-MM-JJTHH:MM:SSZ'")
                else:
                    window.append(q[k])
        if len(window) == 2 and window[0] >= window[1]:
            errors.append(f"{owner} : available_from doit preceder available_until")
        for obj in q.get("objectives", []):
            t = obj.get("template")
            if t == "deliver_item":
                if obj.get("npc_id") not in npc_ids:
                    errors.append(f"{owner} : deliver_item vers un PNJ inconnu '{obj.get('npc_id')}'")
                if obj.get("item_id") not in all_item_ids:
                    errors.append(f"{owner} : deliver_item d'un objet inconnu '{obj.get('item_id')}'")
                if not isinstance(obj.get("count"), int) or obj["count"] < 1:
                    errors.append(f"{owner} : deliver_item exige un count entier >= 1")
            elif t == "take_part_in_event":
                if obj.get("event") not in QUEST_EVENT_KINDS:
                    errors.append(f"{owner} : take_part_in_event, event '{obj.get('event')}' inconnu "
                                  f"(connus : {sorted(QUEST_EVENT_KINDS)})")
            elif t == "defeat_boss":
                boss = obj.get("boss", obj.get("boss_mob_id"))
                if boss not in monster_ids:
                    errors.append(f"{owner} : defeat_boss vers un monstre inconnu '{boss}'")
        entries = []
        if isinstance(q.get("moral_choice"), dict):
            entries.append(("", q["moral_choice"]))
        for c in q.get("moral_choices", []) or []:
            if isinstance(c, dict):
                entries.append((c.get("id", ""), c))
        for cid, c in entries:
            for key in ("a", "b"):
                opt = c.get(f"choice_{key}", {})
                produced.add(f"moral:{qid}:" + (f"{cid}:" if cid else "") + key)
                produced.update(_flag_list(f"{owner} choice_{key}", opt, "sets_flags", errors))
                if ("outcome_fr" in opt) != ("outcome_en" in opt):
                    errors.append(f"{owner} choice_{key} : outcome_fr et outcome_en vont ensemble")
        for key in ("requires_flags", "forbids_flags"):
            wanted += [(owner, f) for f in _flag_list(owner, q, key, errors)]
        # Acte I (2026-10-24) : drapeaux poses au rendu de la quete (sets_flags au
        # niveau quete, ecrits par le serveur dans la transaction du rendu).
        produced.update(_flag_list(owner, q, "sets_flags", errors))
        # 2026-10-26 (retour d'Ezra) : drapeaux poses a l'ACCEPTATION de la quete.
        produced.update(_flag_list(owner, q, "sets_flags_on_accept", errors))
    for n in npcs:
        owner = f"[npcs.json] '{n['id']}'"
        for key in ("requires_flags", "forbids_flags"):
            wanted += [(owner, f) for f in _flag_list(owner, n, key, errors)]
        # Entrees conditionnees : apparences (appearance_frames) et repliques
        # (dialogues.<cle>[].requires_flags / forbids_flags, lues par le client).
        for k, e in enumerate(n.get("appearance_frames", []) or []):
            if isinstance(e, dict):
                for key in ("requires_flags", "forbids_flags"):
                    wanted += [(f"{owner} appearance_frames[{k}]", f)
                               for f in _flag_list(owner, e, key, errors)]
        dialogues = n.get("dialogues", {})
        if isinstance(dialogues, dict):
            for dkey, entries in dialogues.items():
                if not isinstance(entries, list):
                    continue
                for k, e in enumerate(entries):
                    if isinstance(e, dict):
                        for key in ("requires_flags", "forbids_flags"):
                            wanted += [(f"{owner} dialogues.{dkey}[{k}]", f)
                                       for f in _flag_list(owner, e, key, errors)]
    for owner, flag in wanted:
        if flag not in produced:
            errors.append(f"{owner} : drapeau '{flag}' pose par aucun choix, aucun rendu (sets_flags) "
                          f"ni aucune acceptation (sets_flags_on_accept) de world/quests.json")
    errors += _talk_targets_reachable(quests, npcs)
    return errors


TRADE_KINDS = {"gathering": "gathering", "crafting": "crafting"}  # famille -> kind de systems/professions.json


def _is_count(value, low: int) -> bool:
    return type(value) is int and value >= low


def validate_trade_contracts(db: Path) -> list:
    """Contrats de recolte et de fabrication (2026-12-31) : reglages, objectifs, objets finis.

    Miroir des regles de chargement de services/quest (parse_contract_limit, quest_load_errors)
    et d'economy (finished_item), pour qu'un commit data fautif echoue ici d'abord."""
    errors = []
    root = load_json(db / "world" / "quests.json")
    prof = load_json(db / "systems" / "professions.json")
    catalog = load_json(db / "items" / "profession_recipes.json")
    limits = root.get("contract_limits", {})
    trades = limits.get("trades")
    if not isinstance(trades, dict) or not isinstance(trades.get("families"), dict):
        return ["[quests.json] contract_limits.trades absent ou mal forme"]
    if not _is_count(trades.get("board_cards_max"), 0) or trades["board_cards_max"] > limits.get("board_cards", 0):
        errors.append("[quests.json] trades.board_cards_max : entier entre 0 et board_cards")
    if set(trades["families"]) != set(TRADE_KINDS):
        errors.append(f"[quests.json] trades.families : attendu {sorted(TRADE_KINDS)}")
    kinds = {p["id"]: p.get("kind") for p in prof.get("professions", [])}
    templates, crafting = {}, set()
    for name, fam in trades["families"].items():
        template = fam.get("template")
        if template in templates or template not in ("gather_resources", "craft_finished_items"):
            errors.append(f"[quests.json] trades.{name} : template '{template}' inconnu ou en double")
        templates[template] = name
        ids = fam.get("professions")
        if not isinstance(ids, list) or not ids or len(set(ids)) != len(ids):
            errors.append(f"[quests.json] trades.{name} : professions vide ou en double")
            continue
        for pid in ids:
            if kinds.get(pid) != TRADE_KINDS.get(name):
                errors.append(f"[quests.json] trades.{name} : metier '{pid}' inconnu ou pas de type {name}")
        if name == "crafting":
            crafting = set(ids)
        if not _is_count(fam.get("max_held"), 1) or not _is_count(fam.get("daily_turn_ins"), 0):
            errors.append(f"[quests.json] trades.{name} : max_held >= 1 et daily_turn_ins >= 0 exiges")

    rules = prof.get("rules", {})
    step = rules.get("levels_per_rank", 0)
    ranks = rules.get("level_max", 0) // step if step else 0
    for q in root.get("quests", []):
        goals = [o for o in q.get("objectives", []) if o.get("template") in templates]
        if not goals:
            continue
        owner = f"[quests.json] '{q.get('id')}'"
        if len(q["objectives"]) != 1 or not q.get("quest_board") or q.get("tutorial_contract"):
            errors.append(f"{owner} : objectif de metier reserve a un contrat de tableau a un seul objectif")
        goal, band = goals[0], q.get("contract_band", [0, 0])
        rank = goal.get("rank")
        if not _is_count(rank, 1) or rank > ranks or not _is_count(goal.get("count"), 1):
            errors.append(f"{owner} : rank 1..{ranks} et count >= 1 exiges")
        elif band != [(rank - 1) * step + 1, rank * step]:
            errors.append(f"{owner} : contract_band {band} ne correspond pas au rang {rank}")

    new_items = {i["id"]: i for i in catalog.get("new_items", []) if "id" in i}
    makers = set()
    for r in catalog.get("recipes", []) + catalog.get("rule_recipes", []):
        if "finished_item" in r and type(r["finished_item"]) is not bool:
            errors.append(f"[profession_recipes] {r['id']} : finished_item doit etre un booleen")
        out = r.get("output_item", "")
        item = new_items.get(out, {})
        intermediate = item.get("category") == "intermediate"
        if not intermediate and (out.startswith("mat_") or item.get("kind") == "material") \
                and "finished_item" not in r:
            errors.append(f"[profession_recipes] {r['id']} : la sortie '{out}' est une matiere, "
                          f"dire finished_item true ou false (contrats de fabrication)")
        if not intermediate and r.get("finished_item", True):
            makers.add((r.get("rank"), r.get("profession")))
    for _, pid in sorted(makers, key=str):
        if crafting and pid not in crafting:
            errors.append(f"[quests.json] trades.crafting : le metier '{pid}' fabrique des objets finis, absent de la liste")
    for rank in range(1, ranks + 1):
        if not any(r == rank for r, _ in makers):
            errors.append(f"[profession_recipes] aucun objet fini de rang {rank} : contrat impossible")
    return sorted(set(errors))


def _talk_targets_reachable(quests: list, npcs: list) -> list:
    """Une etape « parler a X » ou X est cache par requires_flags doit pouvoir etre faite :
    chaque drapeau exige est pose a l'acceptation de la quete elle-meme
    (sets_flags_on_accept) ou au rendu d'un de ses prerequis (transitifs). Sinon la
    quete est acceptee et jamais finissable (le serveur refuse le dialogue avec un PNJ
    cache). Les quetes parquees ne comptent pas."""
    errors = []
    by_id = {q.get("id"): q for q in quests if isinstance(q, dict) and not q.get("parked")}
    gate = {n["id"]: n.get("requires_flags", []) for n in npcs if n.get("requires_flags")}

    def upstream_flags(qid, seen):
        out = set()
        for pre in by_id.get(qid, {}).get("prerequisites", []) or []:
            if pre in seen or pre not in by_id:
                continue
            seen.add(pre)
            out.update(by_id[pre].get("sets_flags", []) or [])
            out.update(by_id[pre].get("sets_flags_on_accept", []) or [])
            out.update(upstream_flags(pre, seen))
        return out

    for qid, q in by_id.items():
        for obj in q.get("objectives", []) or []:
            npc = obj.get("npc_id") if obj.get("template") == "talk_to_npc" else None
            if npc not in gate:
                continue
            have = set(q.get("sets_flags_on_accept", []) or []) | upstream_flags(qid, {qid})
            for flag in gate[npc]:
                if flag not in have:
                    errors.append(f"[quests.json] '{qid}' : parler a '{npc}' exige le drapeau '{flag}', "
                                  f"pose ni a l'acceptation de la quete ni au rendu d'un prerequis")
    return errors


def validate_zone_chests(db: Path, all_item_ids: set) -> list:
    """world/zone_chests.json : objets existants, zones connues, rangs 1..5 complets."""
    errors = []
    path = db / "world" / "zone_chests.json"
    if not path.exists():
        return errors
    data = load_json(path)
    zones_path = db / "world" / "zones.json"
    zone_ids = set()
    if zones_path.exists():
        zones = load_json(zones_path).get("zones", [])
        zone_ids = {z.get("id") for z in zones if isinstance(z, dict)}
    for zid in data.get("spawn", {}).get("zones", []):
        if zone_ids and zid not in zone_ids:
            errors.append(f"[zone_chests.json] zone '{zid}' absente de world/zones.json")
    tiers = {k: v for k, v in data.get("tiers", {}).items() if not k.startswith("_")}
    for rank in ("1", "2", "3", "4", "5"):
        if rank not in tiers:
            errors.append(f"[zone_chests.json] rang '{rank}' manquant (rangs 1 a 5)")
    for rank, tier in tiers.items():
        gold = tier.get("gold", [])
        if not (isinstance(gold, list) and len(gold) == 2 and 0 <= gold[0] <= gold[1]):
            errors.append(f"[zone_chests.json] rang {rank} : gold doit etre [min, max]")
        for it in tier.get("items", []):
            iid = it.get("item_id")
            if iid not in all_item_ids:
                errors.append(f"[zone_chests.json] rang {rank} : objet '{iid}' inexistant")
            if it.get("weight", 0) <= 0 or it.get("min", 1) > it.get("max", 1):
                errors.append(f"[zone_chests.json] rang {rank} : '{iid}' poids ou quantites invalides")
            if not isinstance(it.get("top_item", False), bool):
                errors.append(f"[zone_chests.json] rang {rank} : '{iid}' top_item doit etre un booleen")
    # Raretes (2026-11-28) : facultatives ; presentes, presence refuse le fichier si une
    # entree est mal formee (memes regles que ChestConfig::load_from_json).
    rarities = data.get("rarities")
    if rarities is not None:
        if not isinstance(rarities, dict):
            errors.append("[zone_chests.json] rarities doit etre un objet")
        else:
            entries = {k: v for k, v in rarities.items() if not k.startswith("_")}
            total = 0
            for rid, r in entries.items():
                p = f"[zone_chests.json] rarities.{rid}"
                if not isinstance(r, dict):
                    errors.append(f"{p} doit etre un objet")
                    continue
                w = r.get("weight")
                if not isinstance(w, int) or isinstance(w, bool) or w < 0:
                    errors.append(f"{p}.weight doit etre un entier >= 0")
                else:
                    total += w
                gm = r.get("gold_mult", 1.0)
                if not isinstance(gm, (int, float)) or isinstance(gm, bool) or gm < 0:
                    errors.append(f"{p}.gold_mult doit etre un nombre >= 0")
                er = r.get("extra_rolls", 0)
                if not isinstance(er, int) or isinstance(er, bool) or not 0 <= er <= 10:
                    errors.append(f"{p}.extra_rolls doit etre un entier entre 0 et 10")
                tm = r.get("top_item_weight_mult", 1.0)
                if not isinstance(tm, (int, float)) or isinstance(tm, bool) or tm <= 0:
                    errors.append(f"{p}.top_item_weight_mult doit etre un nombre > 0")
            if "normal" not in entries:
                errors.append("[zone_chests.json] rarities.normal manquant (rarete par defaut)")
            if total <= 0:
                errors.append("[zone_chests.json] rarities : somme des poids nulle")
    return errors


def validate_teleport_steles(db: Path) -> list:
    """world/teleport_steles.json : zones connues, ids uniques, position et noms FR/EN,
    regles de portee et d'arrivee lisibles par presence."""
    errors = []
    path = db / "world" / "teleport_steles.json"
    if not path.exists():
        return errors
    data = load_json(path)
    zones_path = db / "world" / "zones.json"
    zone_ids = set()
    if zones_path.exists():
        zone_ids = {z.get("id") for z in load_json(zones_path).get("zones", []) if isinstance(z, dict)}
    rules = data.get("rules", {})
    if not isinstance(rules.get("use_range_px"), (int, float)) or rules.get("use_range_px", 0) <= 0:
        errors.append("[teleport_steles.json] rules.use_range_px doit etre un nombre > 0")
    off = rules.get("arrival_offset")
    if not (isinstance(off, list) and len(off) == 2 and all(isinstance(v, (int, float)) for v in off)):
        errors.append("[teleport_steles.json] rules.arrival_offset doit etre [dx, dy]")
    seen = set()
    for s in data.get("steles", []):
        sid = s.get("id", "")
        if not sid or sid in seen:
            errors.append(f"[teleport_steles.json] id vide ou en double : '{sid}'")
        seen.add(sid)
        if s.get("zone_id") not in zone_ids:
            errors.append(f"[teleport_steles.json] {sid} : zone '{s.get('zone_id')}' absente de world/zones.json")
        if not all(isinstance(s.get(k), (int, float)) for k in ("x", "y")):
            errors.append(f"[teleport_steles.json] {sid} : x et y doivent etre des nombres")
        if not s.get("name_fr") or not s.get("name_en"):
            errors.append(f"[teleport_steles.json] {sid} : name_fr et name_en obligatoires")
        if ("arrival_x" in s) != ("arrival_y" in s):
            errors.append(f"[teleport_steles.json] {sid} : arrival_x et arrival_y vont ensemble")
    # Decouverte (2026-11-09) : geree par presence ; une regle mal formee refuse son demarrage.
    if not isinstance(rules.get("require_discovery", False), bool):
        errors.append("[teleport_steles.json] rules.require_discovery doit etre un booleen")
    kd = rules.get("known_by_default", [])
    if not isinstance(kd, list) or not all(isinstance(v, str) and v for v in kd):
        errors.append("[teleport_steles.json] rules.known_by_default doit etre une liste d'ids de pierres")
    else:
        for sid in kd:
            if sid not in seen:
                errors.append(f"[teleport_steles.json] rules.known_by_default : pierre inconnue '{sid}'")
    if not isinstance(rules.get("paid", False), bool):
        errors.append("[teleport_steles.json] rules.paid doit etre un booleen")
    # zones.json arrival_stele : une pierre connue de la meme zone.
    if zones_path.exists():
        by_id = {s.get("id"): s for s in data.get("steles", [])}
        for z in load_json(zones_path).get("zones", []):
            aid = z.get("arrival_stele") if isinstance(z, dict) else None
            if aid is None:
                continue
            if aid not in by_id or by_id[aid].get("zone_id") != z.get("id"):
                errors.append(f"[zones.json] {z.get('id')} : arrival_stele '{aid}' absente de teleport_steles.json pour cette zone")
    return errors


def validate_npc_interior_zones(db: Path) -> list:
    """entities/npcs.json `interior_zone` (2026-10-31) : le PNJ est pose DANS l'interieur
    de cette zone (atelier, forge, cabinet). Le client s'en sert pour guider le joueur
    vers la PORTE de cet interieur (fleche de quete, quest_guide_targets.gd). La zone doit
    exister dans world/zones.json, avoir une scene (map_path) et un point devant la porte
    (return_position). Le client verifie de son cote que chaque PNJ d'une scene
    d'interieur porte bien ce champ (tests/test_npc_interior_zones.gd)."""
    errors = []
    zones = {z.get("id"): z for z in load_json(db / "world" / "zones.json").get("zones", [])
             if isinstance(z, dict)}
    for npc in _npc_entries(db):
        if "interior_zone" not in npc:
            continue
        zid = npc.get("interior_zone")
        z = zones.get(zid) if isinstance(zid, str) else None
        if z is None:
            errors.append(f"[npcs.json] '{npc['id']}' interior_zone '{zid}' : zone inconnue de world/zones.json")
        elif not z.get("map_path") or not isinstance(z.get("return_position"), list):
            errors.append(f"[npcs.json] '{npc['id']}' interior_zone '{zid}' : zone sans map_path ni "
                          f"return_position (pas un interieur a porte)")
    return errors


def validate_craft_stations(db: Path) -> list:
    """world/craft_stations.json (2026-10-27) : postes de fabrication lus par economy.
    Zones connues, ids uniques, x/y numeriques, station utilisee par au moins une recette
    (metiers ou Forge), npc_id connu, portee > 0. Une station de recette sans aucun poste
    est signalee (recette infabricable), sans faire echouer."""
    errors = []
    path = db / "world" / "craft_stations.json"
    if not path.exists():
        return ["[craft_stations.json] fichier absent : economy refuse de demarrer sans lui"]
    data = load_json(path)
    zones_path = db / "world" / "zones.json"
    zone_ids = set()
    if zones_path.exists():
        zone_ids = {z.get("id") for z in load_json(zones_path).get("zones", []) if isinstance(z, dict)}
    rules = data.get("rules", {})
    rng = rules.get("use_range_px")
    if not isinstance(rng, (int, float)) or isinstance(rng, bool) or rng <= 0:
        errors.append("[craft_stations.json] rules.use_range_px doit etre un nombre > 0")
    used = set()
    for r in load_json(db / "items" / "profession_recipes.json").get("recipes", []):
        if isinstance(r.get("station"), str) and r["station"]:
            used.add(r["station"])
    for r in load_json(db / "items" / "recipes.json").get("recipes", []):
        if isinstance(r.get("station"), str) and r["station"]:
            used.add(r["station"])
    for p in load_json(db / "systems" / "professions.json").get("professions", []):
        if isinstance(p.get("station"), str) and p["station"]:
            used.add(p["station"])
    enh = load_json(db / "systems" / "enhancement_system.json").get("enhancement_overview", {}).get("station")
    if not isinstance(enh, str) or not enh:
        errors.append("[enhancement_system.json] enhancement_overview.station manquant (economy refuse de demarrer)")
    else:
        used.add(enh)
    npc_ids = {n.get("id") for n in _npc_entries(db)}
    seen, placed = set(), set()
    for s in data.get("stations", []):
        sid = s.get("id", "")
        if not sid or sid in seen:
            errors.append(f"[craft_stations.json] id vide ou en double : '{sid}'")
        seen.add(sid)
        st = s.get("station", "")
        if st not in used:
            errors.append(f"[craft_stations.json] {sid} : station '{st}' utilisee par aucune recette ni metier")
        placed.add(st)
        if s.get("zone_id") not in zone_ids:
            errors.append(f"[craft_stations.json] {sid} : zone '{s.get('zone_id')}' absente de world/zones.json")
        if not all(isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool) for k in ("x", "y")):
            errors.append(f"[craft_stations.json] {sid} : x et y doivent etre des nombres")
        if "npc_id" in s and s["npc_id"] not in npc_ids:
            errors.append(f"[craft_stations.json] {sid} : npc_id '{s['npc_id']}' absent de entities/npcs.json")
    for st in sorted(used - placed):
        print(f"  NOTE craft_stations : la station '{st}' n'a aucun poste pose (ses recettes sont infabricables)")
    return errors


def validate_per_mob_override(db: Path) -> list:
    """config/monster_scaling_model.json per_mob_override : chaque cle est un monstre connu,
    seules les stats de croissance que le serveur sait appliquer (le serveur refuse le modele
    entier sur une stat inconnue : mieux vaut l'attraper ici)."""
    errors = []
    path = db / "config" / "monster_scaling_model.json"
    if not path.exists():
        return errors
    overrides = load_json(path).get("per_mob_override", {})
    monster_ids = {m.get("id") for m in load_json(db / "entities" / "monsters.json").get("monsters", [])}
    # "mp" refuse depuis le 2026-10-31 : les monstres n'ont plus de Souffle (decision Charleston).
    stats = {"hp", "atk", "mag", "def", "magic_resist"}
    for mob_id, entry in overrides.items():
        if mob_id.startswith("_"):
            continue
        if mob_id not in monster_ids:
            errors.append(f"[monster_scaling_model.json] per_mob_override.{mob_id} : monstre inconnu")
            continue
        for key in ("stat_scalar", "stat_override"):
            val = entry.get(key)
            if val is None or (key == "stat_scalar" and isinstance(val, (int, float))):
                if isinstance(val, (int, float)) and val <= 0:
                    errors.append(f"[monster_scaling_model.json] per_mob_override.{mob_id}.{key} doit etre > 0")
                continue
            if not isinstance(val, dict):
                errors.append(f"[monster_scaling_model.json] per_mob_override.{mob_id}.{key} : objet attendu")
                continue
            for stat, v in val.items():
                if stat.startswith("_"):
                    continue
                if stat not in stats or not isinstance(v, (int, float)) or v <= 0:
                    errors.append(f"[monster_scaling_model.json] per_mob_override.{mob_id}.{key}.{stat} : "
                                  f"stat inconnue ou valeur <= 0 (stats : {sorted(stats)})")
    return errors


def validate_low_level_relief(db: Path) -> list:
    """config/monster_scaling_model.json level_curve.low_level_relief (Charleston 2026-10-22) :
    miroir des regles du serveur (shared/gameplay/monster_scaling_model.cpp, le combat refuse de
    demarrer sinon) : cle obligatoire, tables hp et atk non vides, facteurs dans ]0, 1], derniere
    ancre exactement 1.0. En plus : jamais de baisse quand le niveau monte et jamais plus de
    0,06 par niveau entre deux ancres (pas de palier brusque)."""
    errors = []
    path = db / "config" / "monster_scaling_model.json"
    if not path.exists():
        return errors
    tag = "[monster_scaling_model.json] level_curve.low_level_relief"
    rel = load_json(path).get("level_curve", {}).get("low_level_relief")
    if not isinstance(rel, dict):
        return [f"{tag} : cle obligatoire absente (le combat refuse de demarrer)"]
    for key in ("hp", "atk"):
        table = rel.get(key)
        if not isinstance(table, dict) or not table:
            errors.append(f"{tag}.{key} : table d'ancres obligatoire et non vide")
            continue
        try:
            anchors = sorted((int(k), v) for k, v in table.items() if not k.startswith("_"))
        except ValueError:
            errors.append(f"{tag}.{key} : chaque cle est un niveau entier")
            continue
        for lvl, v in anchors:
            if not isinstance(v, (int, float)) or not (0 < v <= 1):
                errors.append(f"{tag}.{key}.{lvl} : facteur hors de ]0, 1]")
        if anchors and anchors[-1][1] != 1.0:
            errors.append(f"{tag}.{key} : la derniere ancre doit valoir 1.0")
        for (l0, v0), (l1, v1) in zip(anchors, anchors[1:]):
            if not isinstance(v0, (int, float)) or not isinstance(v1, (int, float)):
                continue
            if v1 < v0:
                errors.append(f"{tag}.{key} : baisse entre les niveaux {l0} et {l1}")
            elif (v1 - v0) / (l1 - l0) > 0.06:
                errors.append(f"{tag}.{key} : plus de 0,06 par niveau entre {l0} et {l1} (palier brusque)")
    return errors


def validate_fissure_invasions(db: Path) -> list:
    """world/fissure_invasions.json : zones connues, bornes coherentes."""
    errors = []
    path = db / "world" / "fissure_invasions.json"
    if not path.exists():
        return errors
    data = load_json(path)
    zones_path = db / "world" / "zones.json"
    zone_ids = set()
    if zones_path.exists():
        zone_ids = {z.get("id") for z in load_json(zones_path).get("zones", []) if isinstance(z, dict)}
    spawn = data.get("spawn", {})
    for zid in spawn.get("zones", []):
        if zone_ids and zid not in zone_ids:
            errors.append(f"[fissure_invasions.json] zone '{zid}' absente de world/zones.json")
    for key in ("first_start_seconds", "cooldown_seconds"):
        v = spawn.get(key, [])
        if not (isinstance(v, list) and len(v) == 2 and 0 <= v[0] <= v[1]):
            errors.append(f"[fissure_invasions.json] spawn.{key} doit etre [min, max]")
    if spawn.get("duration_seconds", 0) <= 0 or spawn.get("max_active_per_zone", 0) <= 0:
        errors.append("[fissure_invasions.json] duration_seconds et max_active_per_zone doivent etre > 0")
    obj = data.get("objective", {})
    if not (0 < obj.get("kill_target_min", 0) <= obj.get("kill_target_max", 0)):
        errors.append("[fissure_invasions.json] objective : 0 < kill_target_min <= kill_target_max")
    for rank, level in data.get("visual", {}).get("level_by_rank", {}).items():
        if not (isinstance(level, int) and 1 <= level <= 3):
            errors.append(f"[fissure_invasions.json] visual.level_by_rank[{rank}] doit valoir 1, 2 ou 3")
    eff = data.get("effects", {})
    if not (0 < eff.get("respawn_time_multiplier", 0) <= 1):
        errors.append("[fissure_invasions.json] effects.respawn_time_multiplier doit etre dans ]0, 1]")
    return errors


def _point_in_polygon(x, y, poly) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def validate_rift_events(db: Path) -> list:
    """world/rift_events.json (interieur de faille, 2026-10-17) : zones, tailles, seuils de palier,
    emplacements des groupes dans le contour de la carte interieure, Braises par rang, et les blocs
    de recompense lus ailleurs (config/rewards.json rift_closing / rift_level_gap,
    systems/profession_xp.json rift_xp). Le serveur refuse de charger une faille incoherente : la CI
    le dit avant."""
    errors = []
    path = db / "world" / "rift_events.json"
    if not path.exists():
        return errors
    tag = "[rift_events.json]"
    data = load_json(path)
    zones = {z.get("id"): z for z in load_json(db / "world" / "zones.json").get("zones", [])
             if isinstance(z, dict)}
    ranks = ("1", "2", "3", "4", "5")
    sizes = ("small", "medium", "large")
    sch = data.get("schedule", {})
    for zid in sch.get("zones", []):
        if zid not in zones:
            errors.append(f"{tag} schedule.zones : '{zid}' absente de world/zones.json")
        elif not zones[zid].get("spawn_areas"):
            errors.append(f"{tag} schedule.zones : '{zid}' n'a pas de spawn_areas (aucune aire ou ouvrir)")
    for r in ranks:
        v = sch.get("interval_minutes_by_rank", {}).get(r)
        if not (isinstance(v, (int, float)) and v > 0):
            errors.append(f"{tag} schedule.interval_minutes_by_rank.{r} doit etre > 0")
    fo = sch.get("first_open_minutes", [])
    if not (isinstance(fo, list) and len(fo) == 2 and 0 <= fo[0] <= fo[1]):
        errors.append(f"{tag} schedule.first_open_minutes doit etre [min, max]")
    if not (0 <= sch.get("interval_jitter", -1) < 1):
        errors.append(f"{tag} schedule.interval_jitter doit etre dans [0, 1[")
    sz = data.get("sizes", {})
    max_groups = 0
    for name in sizes:
        b = sz.get(name, {})
        if not (isinstance(b.get("target_groups"), int) and b["target_groups"] > 0
                and isinstance(b.get("duration_minutes"), (int, float)) and b["duration_minutes"] > 0):
            errors.append(f"{tag} sizes.{name} : target_groups (entier > 0) et duration_minutes (> 0) requis")
        else:
            max_groups = max(max_groups, b["target_groups"])
    for r in ranks:
        w = sz.get("weights_by_rank", {}).get(r)
        if not (isinstance(w, list) and len(w) == 3 and all(isinstance(x, (int, float)) and x >= 0 for x in w)
                and sum(w) > 0):
            errors.append(f"{tag} sizes.weights_by_rank.{r} doit etre [petite, moyenne, grande] (somme > 0)")
        sc = sz.get("duration_scale_by_rank", {}).get(r)
        if not (isinstance(sc, (int, float)) and sc > 0):
            errors.append(f"{tag} sizes.duration_scale_by_rank.{r} doit etre > 0")
    lvl = data.get("visual", {}).get("level_by_size", {})
    for name in sizes:
        if lvl.get(name) not in (1, 2, 3):
            errors.append(f"{tag} visual.level_by_size.{name} doit valoir 1, 2 ou 3")
    g = data.get("groups", {})
    gs = g.get("size", [])
    if not (isinstance(gs, list) and len(gs) == 2 and 1 <= gs[0] <= gs[1] <= 10):
        errors.append(f"{tag} groups.size doit etre [min, max] dans [1, 10] (regle 10 allies + 10 monstres)")
    off = g.get("level_offset_from_area_max", [])
    if not (isinstance(off, list) and len(off) == 2 and off[0] <= off[1] <= 0):
        errors.append(f"{tag} groups.level_offset_from_area_max doit etre [min, max] <= 0")
    sw = g.get("star_weights", [])
    if not (isinstance(sw, list) and len(sw) == 6 and all(isinstance(x, (int, float)) and x >= 0 for x in sw)
            and sum(sw) > 0):
        errors.append(f"{tag} groups.star_weights doit avoir 6 poids (0 a 5 etoiles), somme > 0")
    spare = g.get("spare_groups", -1)
    if not (isinstance(spare, int) and spare >= 0):
        errors.append(f"{tag} groups.spare_groups doit etre un entier >= 0")
        spare = 0
    it = data.get("interior", {})
    zid_by_rank = it.get("zone_id_by_rank", {})
    polys = []
    for r in ranks:
        zid = zid_by_rank.get(r)
        z = zones.get(zid)
        if not z:
            errors.append(f"{tag} interior.zone_id_by_rank.{r} : zone '{zid}' absente de world/zones.json")
            continue
        if z.get("type") != "rift_interior" or z.get("rift_rank") != int(r):
            errors.append(f"{tag} zone '{zid}' doit avoir type rift_interior et rift_rank {r}")
        if z.get("spawn_areas"):
            errors.append(f"{tag} zone '{zid}' ne doit pas avoir de spawn_areas (groupes poses par l'evenement)")
        poly = z.get("area_limit", [])
        if len(poly) < 3:
            errors.append(f"{tag} zone '{zid}' : area_limit (contour de la carte) requis")
        else:
            polys.append((zid, poly))
    slots = it.get("group_slots", [])
    if len(slots) < max_groups + spare:
        errors.append(f"{tag} interior.group_slots : {len(slots)} emplacements, il en faut au moins "
                      f"{max_groups + spare} (plus grande taille + reserve)")
    points = [("group_slots", p) for p in slots] + [("entry_point", it.get("entry_point", []))]
    points += [("exit_points", p) for p in it.get("exit_points", [])]
    if not it.get("exit_points"):
        errors.append(f"{tag} interior.exit_points : au moins une fissure de sortie")
    for label, pt in points:
        if not (isinstance(pt, list) and len(pt) == 2):
            errors.append(f"{tag} interior.{label} : point [x, y] attendu, trouve {pt!r}")
            continue
        for zid, poly in polys:
            if not _point_in_polygon(pt[0], pt[1], poly):
                errors.append(f"{tag} interior.{label} {pt} hors du contour de '{zid}'")
                break
    for key in ("entry_range_px", "exit_range_px", "admission_seconds", "close_grace_seconds",
                "exit_grace_seconds"):
        if not (isinstance(it.get(key), (int, float)) and it[key] > 0):
            errors.append(f"{tag} interior.{key} doit etre > 0")
    ent = data.get("entry", {})
    if not (isinstance(ent.get("min_level_offset"), int) and ent["min_level_offset"] <= 0
            and isinstance(ent.get("min_level_floor"), int) and ent["min_level_floor"] >= 1):
        errors.append(f"{tag} entry : min_level_offset (<= 0) et min_level_floor (>= 1) requis")
    if not isinstance(ent.get("min_level_enabled"), bool):
        errors.append(f"{tag} entry.min_level_enabled (booleen) requis : le serveur refuse de charger sans")
    con = data.get("contribution", {})
    for r in ranks:
        for name in sizes:
            th = con.get("tier_thresholds", {}).get(r, {}).get(name)
            if not (isinstance(th, list) and len(th) == 3 and all(isinstance(x, (int, float)) for x in th)
                    and 0 < th[0] <= th[1] <= th[2]):
                errors.append(f"{tag} contribution.tier_thresholds.{r}.{name} doit etre "
                              f"[bronze, argent, or] croissants et > 0")
            elif th[0] > 1:
                errors.append(f"{tag} contribution.tier_thresholds.{r}.{name} : le bronze s'obtient des "
                              f"1 groupe (decision Charleston 2026-10-17)")
    acf = con.get("assisted_contribution_factor")
    if not (isinstance(acf, (int, float)) and 0 <= acf <= 1):
        errors.append(f"{tag} contribution.assisted_contribution_factor doit etre dans [0, 1]")
    if data.get("failure", {}).get("mode") not in ("close", "corruption", "corruption_then_overflow"):
        errors.append(f"{tag} failure.mode inconnu")
    st = data.get("hunter", {}).get("stabilize", {})
    if "min_profession_level_by_rank" in st:
        errors.append(f"{tag} hunter.stabilize.min_profession_level_by_rank est de retour : le niveau requis "
                      f"vient des bandes (items/panoplies.json _meta.rank_system), min_profession_level "
                      f"rank_band_start")
    if st.get("min_profession_level") != "rank_band_start":
        errors.append(f"{tag} hunter.stabilize.min_profession_level doit valoir rank_band_start (seule "
                      f"valeur que presence sait resoudre)")
    # Bandes de rang (proprietaire unique : items/panoplies.json _meta.rank_system.rang_N.level_range),
    # lues par presence pour la stabilisation et la prevision du Chasseur.
    rank_sys = load_json(db / "items" / "panoplies.json").get("_meta", {}).get("rank_system", {})
    band_start = {}
    for r in ranks:
        lr = rank_sys.get(f"rang_{r}", {}).get("level_range")
        if not (isinstance(lr, list) and len(lr) == 2 and all(isinstance(x, int) for x in lr) and lr[0] <= lr[1]):
            errors.append(f"{tag} items/panoplies.json _meta.rank_system.rang_{r}.level_range [debut, fin] requis")
        else:
            band_start[int(r)] = lr[0]
    if len(band_start) == len(ranks) and [band_start[i] for i in sorted(band_start)] != sorted(band_start.values()):
        errors.append(f"{tag} items/panoplies.json _meta.rank_system : debuts de bande non croissants")
    # Prevision du Chasseur (systems/professions.json fissure_hunter.forecast.tiers) : une entree par
    # bande 1..5 dans l'ordre, preavis strictement croissant, fenetre strictement decroissante.
    prof = load_json(db / "systems" / "professions.json")
    hunter = next((p for p in prof.get("professions", []) if isinstance(p, dict)
                   and p.get("id") == "fissure_hunter"), {})
    ftag = "[professions.json fissure_hunter.forecast]"
    tiers = hunter.get("forecast", {}).get("tiers", [])
    if not isinstance(tiers, list) or not tiers:
        errors.append(f"{ftag} tiers absent")
        tiers = []
    for t in tiers:
        if "from_level" in t:
            errors.append(f"{ftag} from_level est de retour : un palier declare sa bande (band 1..5)")
        if t.get("reveals") not in ("zone", "area", "exact_position"):
            errors.append(f"{ftag} reveals inconnu : {t.get('reveals')}")
        for k in ("lead_time_min", "time_window_min"):
            if not (isinstance(t.get(k), (int, float)) and t[k] > 0):
                errors.append(f"{ftag} band {t.get('band')} : {k} > 0 requis")
    bands = [t.get("band") for t in tiers]
    if bands != [int(r) for r in ranks]:
        errors.append(f"{ftag} les paliers doivent declarer band 1, 2, 3, 4, 5 dans cet ordre (lu : {bands})")
    else:
        lead = [t.get("lead_time_min") for t in tiers]
        win = [t.get("time_window_min") for t in tiers]
        if all(isinstance(x, (int, float)) for x in lead + win):
            if any(b <= a for a, b in zip(lead, lead[1:])):
                errors.append(f"{ftag} lead_time_min doit croitre strictement d'une bande a l'autre : {lead}")
            if any(b >= a for a, b in zip(win, win[1:])):
                errors.append(f"{ftag} time_window_min doit decroitre strictement d'une bande a l'autre : {win}")
    if not (isinstance(st.get("extra_minutes"), (int, float)) and st["extra_minutes"] > 0
            and isinstance(st.get("max_per_rift"), int) and st["max_per_rift"] >= 0):
        errors.append(f"{tag} hunter.stabilize : extra_minutes (> 0) et max_per_rift (>= 0) requis")
    # Braises par rang : un objet par rang, plus l'ancien id sans rang nulle part.
    rec = load_json(db / "items" / "profession_recipes.json")
    items = {i.get("id") for i in rec.get("new_items", []) if isinstance(i, dict)}
    for r in ranks:
        if f"mat_rift_ember_r{r}" not in items:
            errors.append(f"{tag} mat_rift_ember_r{r} absent de items/profession_recipes.json new_items")
    if "mat_rift_ember" in items or '"mat_rift_ember"' in json.dumps(rec):
        errors.append(f"{tag} l'id sans rang mat_rift_ember est encore utilise : Braises par rang seulement")
    # Blocs de recompense lus par le serveur.
    rw = load_json(db / "config" / "rewards.json")
    gap = rw.get("multiplier_families", {}).get("rift_level_gap", {})
    if not (isinstance(gap.get("full_up_to"), int) and isinstance(gap.get("purification_from"), int)
            and 0 <= gap["full_up_to"] < gap["purification_from"]):
        errors.append(f"{tag} rewards.json rift_level_gap : 0 <= full_up_to < purification_from requis")
    for v in ("in_range", "over", "purification"):
        if v not in gap.get("values", {}):
            errors.append(f"{tag} rewards.json rift_level_gap.values.{v} requis")
    rc = rw.get("rift_closing", {})
    if rc.get("xp_level_basis") != "min_player_rift":
        errors.append(f"{tag} rewards.json rift_closing.xp_level_basis doit valoir min_player_rift (anti-farm)")
    for t in ("bronze", "silver", "gold"):
        b = rc.get("tiers", {}).get(t, {})
        for k in ("xp_level_fraction", "chests", "chest_gold_multiplier", "embers"):
            if not (isinstance(b.get(k), (int, float)) and b[k] >= 0):
                errors.append(f"{tag} rewards.json rift_closing.tiers.{t}.{k} requis (>= 0)")
    for name in sizes:
        if not isinstance(rc.get("size_resource_multiplier", {}).get(name), (int, float)):
            errors.append(f"{tag} rewards.json rift_closing.size_resource_multiplier.{name} requis")
    if not isinstance(rc.get("level_gap", {}).get("half_factor"), (int, float)):
        errors.append(f"{tag} rewards.json rift_closing.level_gap.half_factor requis")
    rx = load_json(db / "systems" / "profession_xp.json").get("rift_xp", {})
    for k in ("actions_per_minute", "failure_share", "daily_first_multiplier"):
        if not (isinstance(rx.get(k), (int, float)) and rx[k] >= 0):
            errors.append(f"{tag} profession_xp.json rift_xp.{k} requis (>= 0)")
    for t in ("bronze", "silver", "gold"):
        if not isinstance(rx.get("tier_share", {}).get(t), (int, float)):
            errors.append(f"{tag} profession_xp.json rift_xp.tier_share.{t} requis")
    return errors


RANK_BANDS = ((1, 19), (20, 39), (40, 59), (60, 79), (80, 100))


def _rank_of_level(level: int) -> int:
    for i, (lo, hi) in enumerate(RANK_BANDS):
        if lo <= level <= hi:
            return i + 1
    if level == 0:
        return 1  # metiers V1 : le rang I s'ouvre au niveau 0
    return 0


def _profession_data(db: Path) -> dict:
    """Charge metiers + recettes et derive producteurs, liens et rarete. Partage par les etapes 12f/12g/12i/12j."""
    prof = load_json(db / "systems" / "professions.json")
    rec_path = db / "items" / "profession_recipes.json"
    rec = load_json(rec_path) if rec_path.exists() else {}
    new_items = {i["id"]: i for i in rec.get("new_items", [])}
    producer = {}
    for iid, it in new_items.items():
        if it.get("gathered_by"):
            producer[iid] = it["gathered_by"]
        elif it.get("crafted_by"):
            producer[iid] = it["crafted_by"]
    mats = load_json(db / "items" / "materials.json")
    monster = {i["id"] for k in ("common", "uncommon", "rare") for i in mats.get(k, [])}
    rarity = prof.get("resource_rarity", {})
    suffixes = [t.get("suffix", "") for t in rarity.get("tiers", []) if t.get("suffix")]
    return {"prof": prof, "rec": rec, "new_items": new_items, "producer": producer, "monster": monster,
            "prof_ids": {p["id"] for p in prof.get("professions", [])},
            "gathering": {p["id"] for p in prof.get("professions", []) if p.get("kind") == "gathering"},
            "suffixes": suffixes}


def _derived_links(pd: dict):
    """consumes[p] / feeds[p] derives des recettes et des outils (le Glaneur produit les materiaux de monstre)."""
    consumes, uses = {}, {}
    for x in pd["rec"].get("recipes", []) + pd["rec"].get("rule_recipes", []):
        for m in x.get("materials", []):
            uses.setdefault(m.get("id"), set()).add(x.get("profession"))
            src = pd["producer"].get(m.get("id")) or ("gleaner" if m.get("id") in pd["monster"] else None)
            if src and src != x.get("profession"):
                consumes.setdefault(x.get("profession"), set()).add(src)
    for it in pd["new_items"].values():
        if it.get("kind") == "tool" and it.get("profession") and it.get("crafted_by"):
            if it["crafted_by"] != it["profession"]:
                consumes.setdefault(it["profession"], set()).add(it["crafted_by"])
    feeds = {}
    for p, srcs in consumes.items():
        for s in srcs:
            feeds.setdefault(s, set()).add(p)
    return consumes, feeds, uses


def _active_monster_drops(db: Path) -> set:
    """Objets laches par au moins un monstre actif (roster_status active), avec la resolution de
    table du serveur : loot_table_id, sinon l'id sans mob_ / boss_."""
    tables = load_json(db / "items" / "loot_tables.json").get("monster_loot_tables", {})
    out = set()
    for m in load_json(db / "entities" / "monsters.json").get("monsters", []):
        if m.get("roster_status") != "active":
            continue
        key = m.get("loot_table_id") if m.get("loot_table_id") in tables else \
            m["id"].removeprefix("mob_").removeprefix("boss_")
        table = tables.get(key)
        for e in table if isinstance(table, list) else []:
            if isinstance(e, dict) and e.get("item_id") and e.get("chance", 0) > 0:
                out.add(e["item_id"])
    return out


def validate_professions(db: Path) -> list:
    """systems/professions.json : usages des materiaux, liens declares = liens derives, aucun metier isole."""
    errors = []
    path = db / "systems" / "professions.json"
    if not path.exists():
        return errors
    pd = _profession_data(db)
    d = pd["prof"]
    prof_ids = pd["prof_ids"]
    uses = d.get("materials", {}).get("material_uses", {})
    ids = pd["monster"]
    tracked = {iid for iid, it in pd["new_items"].items()
               if it.get("category") == "intermediate"
               or it.get("gathered_by") in ("miner", "lumberjack", "fisher", "herbalist", "fissure_hunter")}
    # Poissons d'un rang sans eau (profession_xp.json time_model.fishing_max_rank_available) : ils ne se
    # pechent pas, aucune recette ne doit les demander (recette impossible), donc ni usage ni entree
    # material_uses tant que l'eau de ce rang n'existe pas (nettoyage des metiers 0.22.1).
    fish_max = load_json(db / "systems" / "profession_xp.json").get("time_model", {}) \
        .get("fishing_max_rank_available", 5)
    unfishable = {iid for iid, it in pd["new_items"].items()
                  if it.get("gathered_by") == "fisher" and it.get("rank", 1) > fish_max}
    tracked -= unfishable
    consumes, feeds, recipe_uses = _derived_links(pd)
    for mid in sorted(unfishable):
        if recipe_uses.get(mid):
            errors.append(f"[professions.json] '{mid}' : aucune eau de son rang (fishing_max_rank_available "
                          f"{fish_max}), aucune recette ne doit le demander (recette impossible)")
        if mid in uses:
            errors.append(f"[professions.json] material_uses['{mid}'] : poisson sans eau, entree morte")
    # Nettoyage des metiers (2026-11-24, 0.22.1) : un materiau de monstre n'a une entree que si une
    # recette le consomme, et sa liste = les metiers de ces recettes. Un butin LACHE par un monstre
    # actif sans recette doit etre un trophee a revendre declare (materials.resale_only). Les
    # materiaux que plus rien ne lache (anciennes empreintes, araignees retirees) restent dans
    # items/materials.json pour les inventaires existants, sans entree.
    resale_only = set(d.get("materials", {}).get("resale_only", []))
    dropped = _active_monster_drops(db)
    for mid in sorted(ids - set(uses)):
        if recipe_uses.get(mid):
            errors.append(f"[professions.json] materiau '{mid}' consomme par une recette mais absent de material_uses")
        elif mid in dropped and mid not in resale_only:
            errors.append(f"[professions.json] butin '{mid}' lache par un monstre actif, consomme par aucune "
                          f"recette et absent de materials.resale_only (butin mort)")
    for mid in sorted(resale_only):
        if mid not in ids:
            errors.append(f"[professions.json] resale_only : materiau inconnu '{mid}'")
        elif mid in uses or recipe_uses.get(mid):
            errors.append(f"[professions.json] resale_only : '{mid}' est consomme par une recette (le retirer de la liste)")
        elif mid not in dropped:
            errors.append(f"[professions.json] resale_only : '{mid}' n'est lache par aucun monstre actif (entree morte)")
    for mid, profs in uses.items():
        if mid not in ids and mid not in tracked:
            errors.append(f"[professions.json] material_uses : materiau inconnu '{mid}'")
        if not profs:
            errors.append(f"[professions.json] material_uses['{mid}'] vide")
        for p in profs:
            if p not in prof_ids:
                errors.append(f"[professions.json] material_uses['{mid}'] : metier inconnu '{p}'")
        if mid in ids and sorted(set(profs)) != sorted(recipe_uses.get(mid, set())):
            errors.append(f"[professions.json] material_uses['{mid}'] {profs} != metiers des recettes "
                          f"{sorted(recipe_uses.get(mid, set()))} (entree morte ou liste a corriger)")
        if mid in tracked and sorted(profs) != sorted(recipe_uses.get(mid, set())):
            errors.append(f"[professions.json] material_uses['{mid}'] {sorted(profs)} != recettes "
                          f"{sorted(recipe_uses.get(mid, set()))} (relancer le generateur)")
    for mid in sorted(tracked - set(uses)):
        errors.append(f"[professions.json] ressource/intermediaire '{mid}' absent de material_uses")
    for mid in sorted(tracked):
        if not recipe_uses.get(mid):
            errors.append(f"[professions.json] '{mid}' n'est consomme par aucune recette (ressource morte)")
    for p in d.get("professions", []):
        pid = p["id"]
        for key, derived in (("consumes_from", consumes), ("feeds", feeds)):
            want = sorted(derived.get(pid, set()))
            if sorted(p.get(key, [])) != want:
                errors.append(f"[professions.json] {pid}.{key} {sorted(p.get(key, []))} != derive {want}")
            if not want:
                errors.append(f"[professions.json] metier ISOLE '{pid}' : {key} vide (doit consommer d'un "
                              f"autre metier ET en nourrir un)")
    if pd["gathering"]:
        tools = {it.get("profession") for it in pd["new_items"].values() if it.get("kind") == "tool"}
        for g in sorted(pd["gathering"]):
            if g not in tools:
                errors.append(f"[professions.json] metier de recolte '{g}' sans outil (kind tool)")
    # Un fait = un proprietaire (2026-10-16) : le type d'outil vit dans tools.by_profession,
    # le nombre maximum d'Experts dans rules.expert.max_experts.
    by_prof = d.get("tools", {}).get("by_profession", {})
    tool_types = {(it.get("tool_type"), it.get("profession")) for it in pd["new_items"].values()
                  if it.get("kind") == "tool"}
    for pid, ttype in by_prof.items():
        if pid not in prof_ids:
            errors.append(f"[professions.json] tools.by_profession : metier inconnu '{pid}'")
        elif (ttype, pid) not in tool_types:
            errors.append(f"[professions.json] tools.by_profession['{pid}'] = '{ttype}' : aucun outil "
                          f"tool_{ttype}_r<rang> de ce metier")
    for p in d.get("professions", []):
        if "tool" in p:
            errors.append(f"[professions.json] {p['id']}.tool : copie interdite, le seul proprietaire est "
                          f"tools.by_profession")
    rules = d.get("rules", {})
    if "specialties" in rules:
        errors.append("[professions.json] rules.specialties : copie interdite de rules.expert.max_experts")
    if not isinstance(rules.get("expert", {}).get("max_experts"), int):
        errors.append("[professions.json] rules.expert.max_experts manquant")
    tier_rows = d.get("resource_rarity", {}).get("tiers", [])
    lmax, lpr = rules.get("level_max"), rules.get("levels_per_rank")
    if not (isinstance(lmax, int) and isinstance(lpr, int) and lpr > 0 and lmax % lpr == 0
            and lmax // lpr == len(tier_rows)):
        errors.append(f"[professions.json] rules.levels_per_rank ({lpr}) doit diviser level_max ({lmax}) en "
                      f"{len(tier_rows)} rangs (un par tier)")
    q = d.get("quality", {})
    tiers = [t.get("id") for t in tier_rows]
    if set(q.get("material_rarity_shift", {})) != set(tiers):
        errors.append(f"[professions.json] quality.material_rarity_shift {sorted(q.get('material_rarity_shift', {}))}"
                      f" != tiers de rarete {sorted(tiers)}")
    # Rarete de fabrication : UN bloc (quality) pour tout lieu de fabrication (2026-10-16).
    ms = q.get("max_shift")
    if not isinstance(ms, (int, float)) or not 0 < ms <= 1:
        errors.append("[professions.json] quality.max_shift doit etre un nombre dans ]0, 1]")
    if len(q.get("base_weights", [])) != len(tiers) or any(w < 0 for w in q.get("base_weights", [])):
        errors.append("[professions.json] quality.base_weights : un poids >= 0 par tier")
    # Aucun plancher de rarete par rang de metier (proprietaire, 2026-10-16) : la qualite fabriquee
    # est le seul tirage du metier, le plafond quality_cap reste. Les anciennes valeurs vivent sous
    # quality._superseded, lues par personne.
    if "min_rarity_by_profession_rank" in q:
        errors.append("[professions.json] quality.min_rarity_by_profession_rank : plancher supprime le "
                      "2026-10-16, la qualite fabriquee n'a pas de minimum (le serveur refuse aussi la cle)")
    scal = db / "items" / "equipment_scaling.json"
    if scal.exists() and "crafting" in load_json(scal):
        errors.append("[equipment_scaling.json] bloc crafting : second modele de rarete de fabrication, le seul "
                      "est systems/professions.json quality")
    return errors


def validate_profession_recipes(db: Path, all_item_ids: set) -> list:
    """items/profession_recipes.json : objets, niveaux et rangs, liens entre metiers (regle V2), cycles."""
    errors = []
    path = db / "items" / "profession_recipes.json"
    if not path.exists():
        return errors
    pd = _profession_data(db)
    d = pd["rec"]
    profs = pd["prof_ids"]
    new_items = pd["new_items"]
    producer = pd["producer"]
    known = all_item_ids | set(new_items)
    # Les stigmates de keystone vivent dans leur propre fichier, hors collect_all_item_ids.
    ks_path = db / "items" / "keystone_items.json"
    if ks_path.exists():
        known |= {k["id"] for k in load_json(ks_path).get("keystone_items", [])}
    for iid in new_items:
        if iid in all_item_ids:
            errors.append(f"[profession_recipes.json] new_items '{iid}' existe deja dans la base")
    seen = set()
    made_by = {}
    families = {"koro_cards", "pet_books", "keystone_items"}
    all_rows = [("recipe", r) for r in d.get("recipes", [])] + [("rule", r) for r in d.get("rule_recipes", [])]
    for kind, r in all_rows:
        rid = r.get("id", "?")
        if rid in seen:
            errors.append(f"[profession_recipes.json] recette en double '{rid}'")
        seen.add(rid)
        p = r.get("profession")
        if p not in profs:
            errors.append(f"[profession_recipes.json] '{rid}' : metier inconnu '{p}'")
        lvl = int(r.get("profession_level", 0))
        # Metiers V1 (2026-10-01) : les metiers commencent au niveau 0, rang I = 0..19.
        if not 0 <= lvl <= 100:
            errors.append(f"[profession_recipes.json] '{rid}' : profession_level hors 0..100")
        rank = r.get("rank")
        if rank != _rank_of_level(lvl):
            errors.append(f"[profession_recipes.json] '{rid}' : rank {rank} != rang du niveau {lvl} "
                          f"({_rank_of_level(lvl)})")
        if kind == "recipe":
            out = r.get("output_item")
            if out not in known:
                errors.append(f"[profession_recipes.json] '{rid}' : objet produit inconnu '{out}'")
            if r.get("quality_cap") not in ("C", "B", "A", "S", "SS"):
                errors.append(f"[profession_recipes.json] '{rid}' : quality_cap invalide")
            made_by.setdefault(out, set()).add(p)
        else:
            out = None
            if r.get("kind") not in ("fusion", "reveal", "copy") or r.get("item_family") not in families:
                errors.append(f"[profession_recipes.json] '{rid}' : kind ou item_family invalide")
        mids = [m.get("id") for m in r.get("materials", [])]
        if len(mids) != len(set(mids)):
            errors.append(f"[profession_recipes.json] '{rid}' : materiau cite deux fois")
        for mid in mids:
            if mid not in known:
                base = next((mid[: -len(s)] for s in pd["suffixes"] if mid.endswith(s)), None)
                if base and base in new_items:
                    errors.append(f"[profession_recipes.json] '{rid}' : variante de rarete '{mid}' citee, "
                                  f"ecrire l'id de base '{base}'")
                else:
                    errors.append(f"[profession_recipes.json] '{rid}' : materiau inconnu '{mid}'")
        # Regle V2 : liens entre metiers. Les materiaux de monstre ne comptent pas.
        foreign = {producer[m] for m in mids if m in producer and producer[m] != p}
        foreign_int = {producer[m] for m in mids if m in producer and producer[m] != p
                       and new_items[m].get("category") == "intermediate"}
        is_intermediate = out in new_items and new_items[out].get("category") == "intermediate"
        # A gatherer now refines its own harvest. Do not invent extra ingredients
        # merely to recreate the retired processing profession as a foreign source.
        own_refining = p in pd["gathering"] and (is_intermediate or out in pd["monster"] or
                       (out in new_items and new_items[out].get("gathered_by") == p))
        if isinstance(rank, int) and rank >= 2 and not foreign and not own_refining:
            errors.append(f"[profession_recipes.json] '{rid}' (rang {rank}) : aucun apport d'un autre metier")
        if isinstance(rank, int) and rank >= 4:
            # 27/12: tools are progression access, with combat hides replacing
            # lower-rank leather. Keep one foreign producer/intermediate, rather
            # than reintroducing a tanner chain just to satisfy the old quota.
            required_foreign = 1
            if len(foreign) < required_foreign:
                errors.append(f"[profession_recipes.json] '{rid}' (rang {rank}) : {len(foreign)} metier(s) "
                              f"etranger(s) {sorted(foreign)}, il en faut {required_foreign}")
            if not is_intermediate and not foreign_int:
                errors.append(f"[profession_recipes.json] '{rid}' (rang {rank}) : recette finale sans "
                              f"intermediaire d'un autre metier")
    # Producteur declare = metier qui fabrique ; chaque intermediaire/outil a une recette.
    for iid, it in new_items.items():
        cb = it.get("crafted_by")
        if cb and made_by.get(iid) != {cb}:
            errors.append(f"[profession_recipes.json] '{iid}' : crafted_by '{cb}' != recette(s) "
                          f"{sorted(made_by.get(iid, set()))}")
        if it.get("category") == "intermediate" and not cb:
            errors.append(f"[profession_recipes.json] intermediaire '{iid}' sans crafted_by")
        if it.get("gathered_by") and it["gathered_by"] not in pd["gathering"]:
            errors.append(f"[profession_recipes.json] '{iid}' : gathered_by '{it['gathered_by']}' n'est pas un "
                          f"metier de recolte")
        if it.get("kind") == "tool":
            # Chaque metier a UN type d'outil (tools.by_profession). Depuis le 2026-11-25 les neuf
            # metiers de fabrication y figurent aussi : les neuf outils distincts remplacent le
            # Necessaire d'artisan generique, qui n'appartenait a aucun metier.
            by_prof_outil = pd["prof"].get("tools", {}).get("by_profession", {})
            p_outil = it.get("profession")
            if p_outil not in by_prof_outil:
                errors.append(f"[profession_recipes.json] outil '{iid}' : profession '{p_outil}' n'a pas "
                              f"d'outil (systems/professions.json tools.by_profession)")
            elif by_prof_outil[p_outil] != it.get("tool_type"):
                errors.append(f"[profession_recipes.json] outil '{iid}' : tool_type "
                              f"'{it.get('tool_type')}' n'est pas '{by_prof_outil[p_outil]}', "
                              f"l'outil de '{p_outil}'")
            if not isinstance(it.get("uses"), int) or it["uses"] <= 0:
                errors.append(f"[profession_recipes.json] outil '{iid}' : uses doit etre > 0")
    # Cycles : un objet NOUVEAU sans autre source (pas starter) ne doit pas dependre de lui-meme.
    # Une ressource recoltee de rang N depend de l'outil de son metier au rang N.
    deps = {}
    for r in d.get("recipes", []):
        if r.get("output_item") in new_items:
            deps.setdefault(r["output_item"], set()).update(m.get("id") for m in r.get("materials", []))
    tool_by = {(it.get("profession"), it.get("rank")): iid for iid, it in new_items.items()
               if it.get("kind") == "tool"}
    for iid, it in new_items.items():
        if it.get("gathered_by") in pd["gathering"] and isinstance(it.get("rank"), int):
            t = tool_by.get((it["gathered_by"], it["rank"])) or tool_by.get((it["gathered_by"], 1))
            if t:
                deps.setdefault(iid, set()).add(t)
    roots = {iid for iid, it in new_items.items() if it.get("starter")}
    state = {}

    def visit(node, stack):
        if node in roots or node not in deps:
            return
        if state.get(node) == 1:
            errors.append(f"[profession_recipes.json] CYCLE impossible a amorcer : {' -> '.join(stack + [node])}")
            return
        if state.get(node) == 2:
            return
        state[node] = 1
        for nxt in sorted(deps[node]):
            visit(nxt, stack + [node])
        state[node] = 2

    for node in sorted(deps):
        visit(node, [])
    return errors


def validate_resource_rarity(db: Path) -> list:
    """systems/professions.json resource_rarity : tiers coherents, suffixes uniques, aucune variante ecrite a la main."""
    errors = []
    path = db / "systems" / "professions.json"
    if not path.exists():
        return errors
    pd = _profession_data(db)
    rr = pd["prof"].get("resource_rarity")
    if not rr:
        return errors
    tiers = rr.get("tiers", [])
    if [t.get("id") for t in tiers] != ["C", "B", "A", "S", "SS"] or tiers[0].get("suffix") != "":
        errors.append("[professions.json] resource_rarity.tiers doit etre C, B, A, S, SS (echelle unique du jeu), "
                      "C sans suffixe")
    sfx = [t.get("suffix") for t in tiers]
    if len(set(sfx)) != len(sfx):
        errors.append("[professions.json] resource_rarity : suffixes en double")
    prev = 0
    for t in tiers:
        for k in ("id", "suffix", "item_rarity", "name_suffix_fr", "name_suffix_en", "xp_multiplier",
                  "sell_multiplier"):
            if k not in t:
                errors.append(f"[professions.json] resource_rarity tier '{t.get('id')}' : champ '{k}' manquant")
        xm = t.get("xp_multiplier", 0)
        if not isinstance(xm, (int, float)) or xm < prev:
            errors.append(f"[professions.json] resource_rarity tier '{t.get('id')}' : xp_multiplier doit croitre")
        prev = xm if isinstance(xm, (int, float)) else prev
        if t.get("suffix") and not t["suffix"].startswith("_"):
            errors.append(f"[professions.json] resource_rarity tier '{t.get('id')}' : le suffixe commence par '_'")
    for g in rr.get("applies_to", {}).get("gathered_by", []):
        if g not in pd["gathering"]:
            errors.append(f"[professions.json] resource_rarity.applies_to : '{g}' n'est pas un metier de recolte")
    # Ids de base explicites (29/11, Cendre de Souffle) : chacun existe dans new_items et n'a pas de
    # producteur (sinon il aurait deja ses variantes par gathered_by / category).
    for iid in rr.get("applies_to", {}).get("item_ids", []):
        if iid not in pd["new_items"]:
            errors.append(f"[professions.json] resource_rarity.applies_to.item_ids : '{iid}' absent de "
                          f"items/profession_recipes.json new_items")
        elif iid in pd["producer"]:
            errors.append(f"[professions.json] resource_rarity.applies_to.item_ids : '{iid}' a deja un "
                          f"producteur ({pd['producer'][iid]}), il n'a rien a faire dans cette liste")
    # Aucune variante ecrite a la main : un id qui finit par un suffixe de rarete est refuse.
    # Les ids de base ne doivent pas finir par un suffixe (sinon collision avec une variante generee).
    for iid in pd["new_items"]:
        for s in pd["suffixes"]:
            if iid.endswith(s):
                errors.append(f"[professions.json] '{iid}' finit par le suffixe de rarete '{s}' : les variantes "
                              f"sont generees par regle, jamais ecrites")
    shift = pd["prof"].get("quality", {}).get("material_rarity_shift", {})
    vals = [shift.get(t.get("id")) for t in tiers]
    if any(v is None for v in vals) or vals != sorted(vals) or (vals and vals[0] != 0):
        errors.append("[professions.json] quality.material_rarity_shift doit couvrir chaque tier, partir de 0 et "
                      "croitre")
    return errors


def validate_gather_nodes(db: Path) -> list:
    """world/gather_nodes.json : metiers, outils, ressources, rangs, rarete, aires et rives."""
    errors = []
    path = db / "world" / "gather_nodes.json"
    if not path.exists():
        return errors
    g = load_json(path)
    pd = _profession_data(db)
    items = pd["new_items"]
    tiers = [t.get("id") for t in pd["prof"].get("resource_rarity", {}).get("tiers", [])]
    tool_types = {(it.get("tool_type"), it.get("profession")) for it in items.values() if it.get("kind") == "tool"}
    ranks = ("1", "2", "3", "4", "5")
    types = {k: v for k, v in g.get("node_types", {}).items() if not k.startswith("_")}
    reachable = set()
    for tname, t in types.items():
        p = t.get("profession")
        if p not in pd["gathering"]:
            errors.append(f"[gather_nodes.json] type '{tname}' : metier '{p}' inconnu ou pas de recolte")
        if "tool" in t:
            errors.append(f"[gather_nodes.json] type '{tname}' : champ tool interdit (copie de "
                          f"systems/professions.json tools.by_profession)")
        ttype = pd["prof"].get("tools", {}).get("by_profession", {}).get(p)
        if (ttype, p) not in tool_types:
            errors.append(f"[gather_nodes.json] type '{tname}' : outil '{ttype}' du metier '{p}' absent")
        if t.get("placement") not in ("ground", "water_edge"):
            errors.append(f"[gather_nodes.json] type '{tname}' : placement invalide")
        if tname == "fishing_spot" and t.get("placement") != "water_edge":
            errors.append("[gather_nodes.json] fishing_spot doit etre place au bord de l'eau (water_edge)")
        rb = t.get("resources_by_rank", {})
        for r in ranks:
            if r not in rb:
                errors.append(f"[gather_nodes.json] type '{tname}' : rang {r} manquant")
                continue
            main = rb[r].get("main")
            it = items.get(main)
            if not it:
                errors.append(f"[gather_nodes.json] type '{tname}' rang {r} : ressource '{main}' inconnue")
            else:
                reachable.add(main)
                if it.get("gathered_by") != p:
                    errors.append(f"[gather_nodes.json] '{main}' recolte par '{it.get('gathered_by')}', pas '{p}'")
                if str(it.get("rank")) != r:
                    errors.append(f"[gather_nodes.json] type '{tname}' rang {r} : '{main}' est de rang "
                                  f"{it.get('rank')}")
                if it.get("node_type") != tname:
                    errors.append(f"[gather_nodes.json] '{main}' : node_type '{it.get('node_type')}' != '{tname}'")
            for s in rb[r].get("secondary", []):
                if s.get("keep_id") is True:
                    # Emotes lot 2 (2026-10-30) : trouvaille rare de recolte, l'objet tombe
                    # sans suffixe de rarete. Seuls les parchemins d'emote y ont droit.
                    if not str(s.get("id", "")).startswith("scroll_emote_") or                             s.get("id") not in collect_all_item_ids(db):
                        errors.append(f"[gather_nodes.json] type '{tname}' rang {r} : keep_id reserve a un "
                                      f"parchemin d'emote existant ('{s.get('id')}')")
                    if not 0 < s.get("chance", 0) <= 1:
                        errors.append(f"[gather_nodes.json] secondaire '{s.get('id')}' : chance hors ]0, 1]")
                    continue
                sit = items.get(s.get("id"))
                if not sit:
                    errors.append(f"[gather_nodes.json] type '{tname}' rang {r} : secondaire '{s.get('id')}' inconnu")
                    continue
                reachable.add(s["id"])
                if sit.get("gathered_by") != p:
                    errors.append(f"[gather_nodes.json] secondaire '{s['id']}' recolte par "
                                  f"'{sit.get('gathered_by')}', pas '{p}'")
                if not 0 < s.get("chance", 0) <= 1:
                    errors.append(f"[gather_nodes.json] secondaire '{s['id']}' : chance hors ]0, 1]")
    node_profs = {t.get("profession") for t in types.values()}
    for iid, it in items.items():
        if it.get("gathered_by") in node_profs and iid not in reachable:
            errors.append(f"[gather_nodes.json] ressource '{iid}' ({it['gathered_by']}) ne tombe d'aucun point")
    w = g.get("rarity", {}).get("weights_by_rank", {})
    for r in ranks:
        row = w.get(r, {})
        if sorted(row) != sorted(tiers):
            errors.append(f"[gather_nodes.json] rarity.weights_by_rank[{r}] {sorted(row)} != tiers {sorted(tiers)}")
        if any(v < 0 for v in row.values()) or sum(row.values()) <= 0:
            errors.append(f"[gather_nodes.json] rarity.weights_by_rank[{r}] : poids invalides")
    gd = g.get("gather_duration", {})
    for r in ranks:
        if gd.get("base_ms_by_rank", {}).get(r, 0) <= 0:
            errors.append(f"[gather_nodes.json] gather_duration.base_ms_by_rank[{r}] doit etre > 0")
    for tname in types:
        if gd.get("type_multiplier", {}).get(tname, 0) <= 0:
            errors.append(f"[gather_nodes.json] gather_duration.type_multiplier : '{tname}' manquant")
    if "profession_xp" in g:
        errors.append("[gather_nodes.json] profession_xp : copie interdite, le seul proprietaire est "
                      "systems/profession_xp.json gather_xp")
    for r in ranks:
        rs = g.get("rules", {}).get("respawn_seconds", {}).get(r, [])
        if not (isinstance(rs, list) and len(rs) == 2 and 0 < rs[0] <= rs[1]):
            errors.append(f"[gather_nodes.json] rules.respawn_seconds[{r}] doit etre [min, max]")
        if g.get("rules", {}).get("charges", {}).get(r, 0) <= 0:
            errors.append(f"[gather_nodes.json] rules.charges[{r}] doit etre > 0")
    zone_ids = set()
    zp = db / "world" / "zones.json"
    if zp.exists():
        zone_ids = {z.get("id") for z in load_json(zp).get("zones", []) if isinstance(z, dict)}
    areas_by_zone = [(zid, z) for zid, z in g.get("zones", {}).items() if not zid.startswith("_")]
    ex = g.get("_example_area")
    if ex:
        areas_by_zone.append((ex.get("zone"), ex))
    seen_areas = set()
    for zid, z in areas_by_zone:
        if zone_ids and zid not in zone_ids:
            errors.append(f"[gather_nodes.json] zone '{zid}' absente de world/zones.json")
        for a in z.get("areas", []):
            aid = a.get("id", "?")
            if aid in seen_areas:
                errors.append(f"[gather_nodes.json] aire en double '{aid}'")
            seen_areas.add(aid)
            nts = [n.get("type") for n in a.get("node_types", [])]
            if not nts:
                errors.append(f"[gather_nodes.json] aire '{aid}' : node_types vide")
            for nt in nts:
                if nt not in types:
                    errors.append(f"[gather_nodes.json] aire '{aid}' : type '{nt}' inconnu")
            water = any(types.get(nt, {}).get("placement") == "water_edge" for nt in nts)
            ground = any(types.get(nt, {}).get("placement") == "ground" for nt in nts)
            if water and ground:
                errors.append(f"[gather_nodes.json] aire '{aid}' : ne pas melanger rive et terre ferme")
            if water:
                pts = a.get("points") or []
                if not pts or a.get("bounds"):
                    errors.append(f"[gather_nodes.json] aire '{aid}' : une rive se pose par points (x, y, facing), "
                                  f"jamais par bounds")
                for pt in pts:
                    if pt.get("facing") not in ("north", "south", "east", "west"):
                        errors.append(f"[gather_nodes.json] aire '{aid}' : point sans facing valide")
            if ground and not a.get("bounds"):
                errors.append(f"[gather_nodes.json] aire '{aid}' : bounds manquant")
            lr = a.get("level_range", [])
            if not (isinstance(lr, list) and len(lr) == 2 and 1 <= lr[0] <= lr[1] <= 100):
                errors.append(f"[gather_nodes.json] aire '{aid}' : level_range invalide")
    return errors


def validate_profession_xp(db: Path) -> list:
    """systems/profession_xp.json : table 2..100 complete et croissante, regle grise, modele de temps dans les cibles."""
    errors = []
    path = db / "systems" / "profession_xp.json"
    if not path.exists():
        return errors
    d = load_json(path)
    t = d.get("xp_table", {})
    prev = 0
    for lvl in range(1, 101):  # xp_table['1'] = pas 0 -> 1 (metiers au niveau 0, 2026-10-01)
        v = t.get(str(lvl))
        if not isinstance(v, int) or v <= 0:
            errors.append(f"[profession_xp.json] xp_table[{lvl}] manquant ou <= 0")
            continue
        if v < prev:
            errors.append(f"[profession_xp.json] xp_table[{lvl}] decroit ({v} < {prev})")
        prev = v
    gr = d.get("gray", {})
    if not (0 <= gr.get("full_until_levels_above", -1) < gr.get("half_at_levels_above", -1)
            < gr.get("zero_from_levels_above", -1)):
        errors.append("[profession_xp.json] gray : full_until < half_at < zero_from")
    # Cibles du 2026-12-22 (lot A, Charleston) : niveau 20 en une heure de recolte concentree et 100 en
    # environ 45 h d'XP effective ; sur la courbe de BASE (time_model), 50 en ~16 h et 100 en ~55 h.
    # Avant (v2, 2026-11-04) : 50 en ~22 h (15-30), 100 en ~90 h (60-130). La v1 visait la fabrication.
    hrs = d.get("time_model", {}).get("hours_to_level_gathering", {})
    if hrs and not (10 <= hrs.get("50", 0) <= 30 and 40 <= hrs.get("100", 0) <= 75):
        errors.append(f"[profession_xp.json] modele de temps hors cible : recolte 50 en {hrs.get('50')} h (10-30), "
                      f"100 en {hrs.get('100')} h (40-75)")
    return errors


def validate_contract_chests(db: Path, all_item_ids: set) -> list:
    """world/quests.json contract_chests : seuils, 5 bandes, objets existants."""
    errors = []
    cc = load_json(db / "world" / "quests.json").get("contract_chests")
    if not cc:
        return errors
    for kind in ("daily", "weekly"):
        c = cc.get(kind, {})
        if int(c.get("contracts_required", 0)) < 1:
            errors.append(f"[quests.json contract_chests.{kind}] contracts_required < 1")
        if len(c.get("gold_by_band", [])) != len(cc.get("bands", [])):
            errors.append(f"[quests.json contract_chests.{kind}] gold_by_band != nombre de bandes")
        ids = [i for pool in c.get("material", {}).get("pool_by_band", []) for i in pool]
        ids += [it["id"] for band in c.get("items_by_band", []) for it in band]
        for i in ids:
            if i not in all_item_ids:
                errors.append(f"[quests.json contract_chests.{kind}] objet inconnu '{i}'")
    return errors


# Coffres a choix (03/12, _meta/carnet/packs_uniques.md) : un objet du sac, X options,
# le joueur en prend UNE, le serveur economy livre (CHOICE_CHEST_OPEN 0x04B2). Miroir des
# refus de chargement du serveur (services/economy/src/choice_chests) : une data refusee
# ici ne demarrerait pas les coffres en production.
CHOICE_CHEST_RARITIES = {"common", "uncommon", "rare", "epic", "legendary"}


def _equipment_ids(db: Path) -> set:
    ids = set()

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("id"), str) and "level_req" in o:
                ids.add(o["id"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(load_json(db / "items" / "equipment.json").get("base_items", {}))
    return ids


def validate_choice_chests(db: Path, all_item_ids: set) -> list:
    """items/consumables.json choice_chests : options, objets existants, rang par niveau, tout lie."""
    errors = []
    # Outils de recolte et objets de metier (profession_recipes.json new_items) : le Pack de
    # recolte donne les outils de rang I (08/12).
    pr = db / "items" / "profession_recipes.json"
    if pr.exists():
        all_item_ids = set(all_item_ids) | {i["id"] for i in load_json(pr).get("new_items", []) if "id" in i}
    data = load_json(db / "items" / "consumables.json")
    chests = data.get("choice_chests", [])
    if not isinstance(chests, list):
        return ["[consumables.json choice_chests] tableau attendu"]
    tiers = load_json(db / "items" / "equipment_scaling.json").get("tier_system", {}).get("tiers", {})
    n_ranks = len(tiers)
    equipment = _equipment_ids(db)
    chest_ids = {c.get("id") for c in chests if isinstance(c, dict)}
    # Un coffre a choix ne vit que dans sa section (le serveur ne charge que celle-la).
    for section, items in data.items():
        if section in ("_meta", "choice_chests") or not isinstance(items, list):
            continue
        for it in items:
            if isinstance(it, dict) and (it.get("item_type") == "choice_chest"
                                         or (isinstance(it.get("effect"), dict) and it["effect"].get("type") == "choice_chest")):
                errors.append(f"[consumables.json {section}] {it.get('id')} : coffre a choix hors de choice_chests")
    for c in chests:
        where = f"[consumables.json choice_chests] {c.get('id', '?')}"
        if c.get("item_type") != "choice_chest":
            errors.append(f"{where} : item_type doit valoir choice_chest")
        if not isinstance(c.get("effect"), dict) or c["effect"].get("type") != "choice_chest":
            errors.append(f"{where} : effect.type doit valoir choice_chest")
        if c.get("tradeable", True) or c.get("hdv_listable", True):
            errors.append(f"{where} : tradeable et hdv_listable doivent valoir false")
        for k in ("name_fr", "name_en", "description_fr", "description_en"):
            if not str(c.get(k, "")).strip():
                errors.append(f"{where} : {k} vide")
        choices = c.get("choices")
        # Une seule option = coffre a contenu fixe (Pack de recolte, 08/12), meme fenetre.
        if not isinstance(choices, list) or len(choices) < 1:
            errors.append(f"{where} : au moins 1 option (choices)")
            continue
        seen = set()
        for ch in choices:
            cid = ch.get("choice_id", "") if isinstance(ch, dict) else ""
            w = f"{where} option '{cid}'"
            if not cid or "id" in ch:
                errors.append(f"{w} : choice_id obligatoire (jamais 'id', reserve aux objets)")
            if cid in seen:
                errors.append(f"{w} : choice_id en double")
            seen.add(cid)
            for k in ("name_fr", "name_en", "description_fr", "description_en"):
                if not str(ch.get(k, "")).strip():
                    errors.append(f"{w} : {k} vide")
            if ch.get("icon_item_id") not in all_item_ids:
                errors.append(f"{w} : icon_item_id inconnu '{ch.get('icon_item_id')}'")
            grants = ch.get("grants")
            if not isinstance(grants, list) or not grants:
                errors.append(f"{w} : grants vide")
                continue
            for g in grants:
                q = g.get("quantity")
                if not isinstance(q, int) or isinstance(q, bool) or q < 1:
                    errors.append(f"{w} : quantity entier >= 1 attendu")
                if g.get("bound") is not True:
                    errors.append(f"{w} : tout objet livre est LIE (bound: true)")
                if "rank" in g:
                    ids = g.get("item_ids_by_rank")
                    if g["rank"] != "by_character_level" or "item_id" in g:
                        errors.append(f"{w} : rank vaut by_character_level, sans item_id")
                    if not isinstance(ids, list) or len(ids) != n_ranks:
                        errors.append(f"{w} : item_ids_by_rank doit lister {n_ranks} objets (rangs de tier_system)")
                        ids = ids if isinstance(ids, list) else []
                else:
                    ids = [g.get("item_id")]
                for i in ids:
                    if i not in all_item_ids:
                        errors.append(f"{w} : objet inconnu '{i}'")
                    if i in chest_ids:
                        errors.append(f"{w} : un coffre a choix ne donne pas un coffre a choix ('{i}')")
                    # Outil de recolte (08/12) : rarete = qualite tiree comme une fabrication.
                    if "rarity" in g and i not in equipment and not str(i).startswith("tool_"):
                        errors.append(f"{w} : rarity seulement pour un equipement ou un outil ('{i}')")
                if "rarity" in g and g["rarity"] not in CHOICE_CHEST_RARITIES:
                    errors.append(f"{w} : rarete inconnue '{g['rarity']}'")
                if g.get("rank") == "by_character_level" and "rarity" in g:
                    errors.append(f"{w} : pas de rarity avec un rang par niveau")
    return errors


def validate_shop_packs(db: Path, all_item_ids: set) -> list:
    """systems/shop_packs.json : packs (contenu existant, prix, produit Play) et consommables (08/12)."""
    errors = []
    path = db / "systems" / "shop_packs.json"
    if not path.exists():
        return errors
    data = load_json(path)
    pr = db / "items" / "profession_recipes.json"
    if pr.exists():
        all_item_ids = set(all_item_ids) | {i["id"] for i in load_json(pr).get("new_items", []) if "id" in i}
    tiers = load_json(db / "systems" / "premium.json").get("tiers", {})
    products = load_json(db / "systems" / "store_products.json").get("google_play", {}).get("products", {})
    books = load_json(db / "items" / "pet_books.json").get("pet_books", [])
    book_ranks = {b.get("rank") for b in books}
    rarities = {"common", "uncommon", "rare", "epic", "legendary"}
    known = {"item", "familiar_imprint", "pet_book", "premium", "bank_slots", "bag_slots"}
    implemented = known - {"bag_slots"}
    seen = set()
    for p in data.get("packs", []):
        pid = p.get("id", "?")
        w = f"[shop_packs.json packs] {pid}"
        if pid in seen:
            errors.append(f"{w} : id en double")
        seen.add(pid)
        for k in ("name_fr", "name_en", "icon"):
            if not str(p.get(k, "")).strip():
                errors.append(f"{w} : {k} vide")
        if not isinstance(p.get("enabled"), bool):
            errors.append(f"{w} : enabled booleen obligatoire")
        price = p.get("price", {})
        if price.get("currency") == "diamonds":
            if not isinstance(price.get("amount"), int) or price["amount"] <= 0:
                errors.append(f"{w} : prix en diamants entier > 0")
        elif price.get("currency") == "store":
            prod = products.get(price.get("store_product_id", ""))
            if not prod:
                errors.append(f"{w} : produit Play inconnu '{price.get('store_product_id')}' (systems/store_products.json)")
            elif prod.get("grant", {}).get("type") != "pack" or prod["grant"].get("pack_id") != pid:
                errors.append(f"{w} : le produit Play doit livrer ce pack (grant.type pack, pack_id {pid})")
            if "amount" in price:
                errors.append(f"{w} : aucun prix en argent reel dans la data")
        else:
            errors.append(f"{w} : price.currency diamonds | store")
        if not isinstance(p.get("refund_value_diamonds"), int) or p["refund_value_diamonds"] <= 0:
            errors.append(f"{w} : refund_value_diamonds entier > 0 (remboursement du wipe)")
        contents = p.get("contents", [])
        if not contents:
            errors.append(f"{w} : contents vide")
        has_imprint = any(c.get("type") == "familiar_imprint" for c in contents)
        for c in contents:
            t = c.get("type")
            if t not in known:
                errors.append(f"{w} : type de contenu inconnu '{t}'")
                continue
            if p.get("enabled") and t not in implemented:
                errors.append(f"{w} : '{t}' pas encore code, le pack doit rester ferme")
            if t == "item":
                if c.get("item_id") not in all_item_ids:
                    errors.append(f"{w} : objet inconnu '{c.get('item_id')}'")
                if not isinstance(c.get("quantity"), int) or c["quantity"] < 1:
                    errors.append(f"{w} : quantity entier >= 1")
            elif t == "familiar_imprint":
                wts = c.get("rarity_weights", {})
                if not wts or any(r not in rarities or not isinstance(v, int) or v < 0 for r, v in wts.items()) \
                        or sum(wts.values()) <= 0:
                    errors.append(f"{w} : rarity_weights {{rarete: poids entier}} invalide")
                if c.get("family_scope", "") not in ("", "world"):
                    errors.append(f"{w} : family_scope vide ou world")
            elif t == "pet_book":
                if c.get("rank") not in book_ranks:
                    errors.append(f"{w} : rang de grimoire inconnu '{c.get('rank')}'")
                if c.get("role") != "same_as_imprint" or not has_imprint:
                    errors.append(f"{w} : pet_book role same_as_imprint exige une empreinte dans le pack")
            elif t == "premium":
                if c.get("tier") not in tiers or not isinstance(c.get("days"), int) or c["days"] <= 0:
                    errors.append(f"{w} : premium {{tier connu, days > 0}}")
            elif t in ("bank_slots", "bag_slots"):
                if not isinstance(c.get("amount"), int) or c["amount"] <= 0:
                    errors.append(f"{w} : {t} amount entier > 0")
    for pid, prod in products.items():
        g = prod.get("grant", {})
        if g.get("type") == "pack" and g.get("pack_id") not in seen:
            errors.append(f"[store_products.json] {pid} : pack inconnu '{g.get('pack_id')}'")
    # Boutique du site (Stripe, 14/12) : meme pack que Play, prix TTC en centimes ici seulement.
    web = load_json(db / "systems" / "store_products.json").get("web_stripe", {})
    if web:
        cur = web.get("currency")
        if not isinstance(cur, str) or len(cur) != 3 or cur != cur.lower():
            errors.append("[store_products.json web_stripe] currency : code ISO en minuscules (eur)")
        for pid, prod in web.get("products", {}).items():
            w = f"[store_products.json web_stripe] {pid}"
            if not isinstance(prod.get("enabled"), bool):
                errors.append(f"{w} : enabled booleen obligatoire")
            if not isinstance(prod.get("price_cents"), int) or isinstance(prod.get("price_cents"), bool) \
                    or prod["price_cents"] <= 0:
                errors.append(f"{w} : price_cents entier > 0")
            g = prod.get("grant", {})
            if g.get("type") != "pack" or g.get("pack_id") not in seen:
                errors.append(f"{w} : grant type pack vers un pack connu de shop_packs.json")
    oseen = set()
    for o in data.get("consumables", {}).get("offers", []):
        oid = o.get("id", "?")
        w = f"[shop_packs.json consumables] {oid}"
        if oid in oseen:
            errors.append(f"{w} : id en double")
        oseen.add(oid)
        if o.get("item_id") not in all_item_ids:
            errors.append(f"{w} : objet inconnu '{o.get('item_id')}'")
        if not isinstance(o.get("price_diamonds"), int) or o["price_diamonds"] <= 0:
            errors.append(f"{w} : price_diamonds entier > 0")
        if not isinstance(o.get("quantity"), int) or o["quantity"] < 1:
            errors.append(f"{w} : quantity entier >= 1")
        if str(o.get("item_id", "")).startswith("food_"):
            errors.append(f"{w} : jamais de nourriture (bonus en combat)")
    return errors


def validate_recipe_chain(db: Path) -> list:
    """Chainage des rangs (Albion sur les intermediaires, 2/2/1/1 sur l'equipement) et lots de fabrication."""
    import re as _re
    errors = []
    path = db / "items" / "profession_recipes.json"
    if not path.exists():
        return errors
    d = load_json(path)
    inter = {i["id"] for i in d.get("new_items", []) if i.get("category") == "intermediate"}
    k_equip = {5: 2, 4: 2, 3: 1, 2: 1}
    batches = [(r"^cons_(hp|mp)_potion_(pet_)?t[1-5]$", 50), (r"^food_", 10), (r"^elix_", 10),
               (r"^scroll_(?!emote_)", 10), (r"^pet_treat_", 10), (r"^cons_recall_potion$", 10)]
    eq = _re.compile(r"^((?:wpn|head|chest|legs|feet|belt|cape|acc)_[a-z_]+_b)([1-5])$")
    for r in d.get("recipes", []):
        rid, out = r.get("id", "?"), r.get("output_item", "")
        mats = {m["id"]: m["qty"] for m in r.get("materials", [])}
        m = _re.match(r"^mat_([a-z]+)_r([1-5])$", out)
        # Le recyclage (recipe_reclaim_*, 2026-12-18) est une SECONDE source d'un intermediaire existant,
        # tiree d'un butin de monstre, placee au-dessus du niveau de la recette principale : il n'est pas
        # un maillon de la chaine et ne demande pas le rang precedent.
        if out in inter and m and m.group(1) == "leather" and int(m.group(2)) >= 2:
            # New tanning contract: independent tiers, same yield, current combat hide.
            rank = int(m.group(2))
            hide = {2: "mat_otter_fur", 3: "mat_reinforced_leather",
                    4: "mat_cursed_pelt", 5: "mat_void_hide"}[rank]
            if any(mid.startswith("mat_leather_r") for mid in mats) or mats.get(hide) != 3 or r.get("output_qty") != 2:
                errors.append(f"[profession_recipes.json] '{rid}' : cuir autonome attendu (3 {hide}, 2 cuirs, aucun cuir inferieur)")
        elif out in inter and m and m.group(1) == "needle" and int(m.group(2)) >= 2:
            rank = int(m.group(2))
            bone = {2: "mat_beast_fang", 3: "mat_bone_charm", 4: "mat_cursed_bone", 5: "mat_demon_horn"}[rank]
            if any(mid.startswith("mat_needle_r") for mid in mats) or mats.get(bone) != 3 or r.get("output_qty") != 3:
                errors.append(f"[profession_recipes.json] '{rid}' : aiguilles autonomes attendues (3 {bone}, 3 aiguilles)")
        elif out in inter and m and int(m.group(2)) >= 2 and not rid.startswith("recipe_reclaim_"):
            prev = f"mat_{m.group(1)}_r{int(m.group(2)) - 1}"
            if mats.get(prev, 0) < 1:
                errors.append(f"[profession_recipes.json] '{rid}' : intermediaire de rang {m.group(2)} sans '{prev}' (regle Albion)")
        m = eq.match(out)
        if m and int(m.group(2)) >= 2:
            n = int(m.group(2))
            prev = m.group(1) + str(n - 1)
            if mats.get(prev, 0) < k_equip[n]:
                errors.append(f"[profession_recipes.json] '{rid}' : piece de rang {n} sans {k_equip[n]} x '{prev}'")
        for pat, size in batches:
            if _re.match(pat, out) and r.get("output_qty") != size:
                errors.append(f"[profession_recipes.json] '{rid}' : lot de {r.get('output_qty')} au lieu de {size}")
    return errors


def validate_rest_npcs(db: Path) -> list:
    """stats/world_buffs.json granted_by_npcs : chaque PNJ de repos existe."""
    errors = []
    npc_ids = set()

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("id"), str) and node["id"].startswith("npc_"):
                npc_ids.add(node["id"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(load_json(db / "entities" / "npcs.json"))
    buffs = load_json(db / "stats" / "world_buffs.json").get("world_buffs", {})
    seen = {}
    for bid, d in buffs.items():
        for npc in d.get("granted_by_npcs", []):
            # npc_tavern : identifiant generique encore envoye par un vieux client.
            if npc not in npc_ids and npc != "npc_tavern":
                errors.append(f"[world_buffs.json] {bid}.granted_by_npcs : PNJ inconnu '{npc}'")
            if npc in seen:
                errors.append(f"[world_buffs.json] '{npc}' donne deux buffs de repos ({seen[npc]}, {bid})")
            seen[npc] = bid
    return errors


def _monster_skill_ids(db: Path) -> set:
    """Every skill id of skills/monster_skills.json (combat loads the whole file)."""
    ids = set()

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("id"), str) and ("tier" in o or "target" in o):
                ids.add(o["id"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    path = db / "skills" / "monster_skills.json"
    if path.exists():
        walk(load_json(path))
    return ids


# Decors de combat qu'aucune zone n'utilise parce qu'ils sont propres a la Tour (le client
# les connait : kanarion_front scripts/combat/visuals/combat_backdrop.gd PATHS).
TOWER_ONLY_BACKDROPS = {"tower_corrupted"}
# Fonds par bloc de 10 etages de la Tour infinie (livraison du 2026-12-01) :
# presentation.combat_backdrops_by_floor, tower_floor_10 ... tower_floor_100.
TOWER_ONLY_BACKDROPS |= {f"tower_floor_{n:02d}" for n in range(10, 101, 10)}


# Decors de combat propres au PvP (aucune zone ne les porte), connus du client
# (kanarion_front scripts/combat/visuals/combat_backdrop.gd PATHS).
PVP_ONLY_BACKDROPS = {"zone_arene", "zone_havreden_duels"}
PVP_BACKDROP_KEYS = ("combat_backdrop_arena", "combat_backdrop_duel", "combat_backdrop_arena_lesson")


def validate_pvp_presentation(db: Path) -> list:
    """Decors de combat PvP (systems/pvp.json presentation, 19/11). server-combat les lit
    au demarrage (shared/gameplay/pvp_backdrop.hpp) ; une cle absente = aucun decor."""
    errors = []
    path = db / "systems" / "pvp.json"
    if not path.exists():
        return errors
    pres = load_json(path).get("presentation")
    if pres is None:
        return errors
    if not isinstance(pres, dict):
        return ["[pvp.json] presentation : objet attendu"]
    zones_text = (db / "world" / "zones.json").read_text(encoding="utf-8")
    for k in PVP_BACKDROP_KEYS:
        v = pres.get(k, "")
        known = v in PVP_ONLY_BACKDROPS or f'"combat_backdrop": "{v}"' in zones_text
        if not isinstance(v, str) or (v and not known):
            errors.append(f"[pvp.json] presentation.{k} '{v}' : decor inconnu (ni zone de "
                          "world/zones.json, ni decor PvP de PVP_ONLY_BACKDROPS)")
    return errors


def validate_tower_zone_rooms(db: Path, zr) -> list:
    """Salles de Tour (« la Tour comme un donjon », 19/11) : systems/tower.json
    room.zone_rooms + zones tower_room de world/zones.json. Le service dungeon
    (tower_rules.cpp) refuse les memes erreurs au demarrage."""
    errors = []
    if zr is None:
        return errors
    if not isinstance(zr, dict):
        return ["[tower.json] room.zone_rooms : objet attendu"]
    if zr.get("mode") not in ("overlay", "zone"):
        errors.append(f"[tower.json] room.zone_rooms.mode={zr.get('mode')!r} : overlay ou zone")
    ps = zr.get("pool_size")
    if not isinstance(ps, int) or isinstance(ps, bool) or ps < 1:
        errors.append(f"[tower.json] room.zone_rooms.pool_size={ps!r} : entier >= 1 attendu")
    for k in ("arrival", "group"):
        p = zr.get(k)
        if not isinstance(p, dict) or not all(isinstance(p.get(c), (int, float)) for c in ("x", "y")):
            errors.append(f"[tower.json] room.zone_rooms.{k} : x et y numeriques attendus")
    g = zr.get("group")
    if isinstance(g, dict) and "contact_radius_px" in g:
        c = g["contact_radius_px"]
        if not isinstance(c, (int, float)) or isinstance(c, bool) or c < 0:
            errors.append(f"[tower.json] room.zone_rooms.group.contact_radius_px={c!r} : nombre >= 0 attendu "
                          "(0 = pas de contact, presence)")
    v = zr.get("min_client_version", "")
    if not isinstance(v, str) or len(v.split(".")) != 3 or not all(p.isdigit() for p in v.split(".")):
        errors.append(f"[tower.json] room.zone_rooms.min_client_version={v!r} : version x.y.z attendue")
    rooms = [z for z in load_json(db / "world" / "zones.json").get("zones", [])
             if isinstance(z, dict) and z.get("type") == "tower_room"]
    if not rooms:
        errors.append("[tower.json] room.zone_rooms : aucune zone type tower_room dans world/zones.json")
    for z in rooms:
        zid = z.get("id", "")
        if not zid.startswith("tower_room_"):
            errors.append(f"[zones.json] {zid} : une zone type tower_room s'appelle tower_room_NN")
        if not z.get("map_path") or z.get("map_path") != rooms[0].get("map_path"):
            errors.append(f"[zones.json] {zid} : toutes les salles de Tour partagent la meme map_path")
        if z.get("mobs") or (z.get("spawn_config") or {}).get("max_active_monsters", 0):
            errors.append(f"[zones.json] {zid} : une salle de Tour n'a aucun spawn (le service tour pose le groupe)")
        if z.get("respawn_zone") != "village" or z.get("transfer_from") or z.get("dungeon_id"):
            errors.append(f"[zones.json] {zid} : respawn_zone village, ni transfer_from ni dungeon_id "
                          "(on n'y entre que sur ordre du serveur)")
    return errors


def validate_tower_infinite(db: Path, rules: dict, all_item_ids: set) -> list:
    """Tour infinie (2026-10-18) : presentation, segments de croissance, points de
    reprise, cycle hebdomadaire (affixes + coffre) et classement. Le serveur
    (services/dungeon/src/tower/tower_rules.cpp) refuse les memes erreurs au demarrage."""
    errors = []
    diff = rules["difficulty"]
    pres = rules.get("presentation")
    if pres is not None:
        backdrop = pres.get("combat_backdrop", "")
        zones_text = (db / "world" / "zones.json").read_text(encoding="utf-8")
        known = backdrop in TOWER_ONLY_BACKDROPS or f'"combat_backdrop": "{backdrop}"' in zones_text
        if not isinstance(backdrop, str) or (backdrop and not known):
            errors.append(f"[tower.json] presentation.combat_backdrop '{backdrop}' : decor inconnu "
                          "(aucune zone de world/zones.json ne l'utilise, et ce n'est pas un decor "
                          "propre a la Tour de TOWER_ONLY_BACKDROPS)")
        # Fonds par etage (2026-12-01). Memes refus que tower_rules.cpp parse_infinite.
        by_floor = pres.get("combat_backdrops_by_floor")
        if by_floor is not None:
            if not isinstance(by_floor, list):
                errors.append("[tower.json] presentation.combat_backdrops_by_floor : liste attendue")
                by_floor = []
            prev = 0
            for i, row in enumerate(by_floor):
                tf = row.get("to_floor") if isinstance(row, dict) else None
                bd = row.get("backdrop") if isinstance(row, dict) else None
                if not isinstance(tf, int) or isinstance(tf, bool) or tf <= prev:
                    errors.append(f"[tower.json] presentation.combat_backdrops_by_floor[{i}].to_floor={tf!r} : "
                                  "entier >= 1, strictement croissant")
                else:
                    prev = tf
                known = bd in TOWER_ONLY_BACKDROPS or f'"combat_backdrop": "{bd}"' in zones_text
                if not isinstance(bd, str) or not bd or not known:
                    errors.append(f"[tower.json] presentation.combat_backdrops_by_floor[{i}].backdrop={bd!r} : "
                                  "decor inconnu (ni zone de world/zones.json, ni TOWER_ONLY_BACKDROPS)")
    steps = diff.get("stat_steps")
    if not isinstance(steps, dict):
        errors.append("[tower.json] difficulty.stat_steps : objet attendu (Tour v1, remplace stat_growth_segments)")
    else:
        ipf, pp, ff = steps.get("in_palier_per_floor"), steps.get("per_palier"), steps.get("from_floor")
        if not isinstance(ipf, (int, float)) or not 0 <= ipf <= 1 or not isinstance(pp, (int, float)) \
                or not 1 <= pp <= 5 or not isinstance(ff, int) or ff < 0:
            errors.append(f"[tower.json] difficulty.stat_steps invalide {steps} : in_palier_per_floor dans "
                          "[0, 1], per_palier dans [1, 5], from_floor entier >= 0")
    for gone in ("stat_growth_segments", "growth_start_floor", "stat_growth_per_floor", "guardians_by_decade"):
        if gone in diff:
            errors.append(f"[tower.json] difficulty.{gone} : cle retiree en Tour v1, le serveur la refuse")
    if "checkpoints" in rules:
        errors.append("[tower.json] checkpoints : points de reprise supprimes en Tour v1 (16/11), le serveur refuse la cle")
    if not isinstance(diff.get("level_per_palier"), int) or diff["level_per_palier"] < 0:
        errors.append("[tower.json] difficulty.level_per_palier : entier >= 0 attendu")
    gam = diff.get("guardian_atk_multiplier", 1.0)
    if not isinstance(gam, (int, float)) or not 0.1 <= gam <= 5:
        errors.append(f"[tower.json] difficulty.guardian_atk_multiplier={gam!r} hors [0.1, 5]")
    room = rules.get("room")
    if not isinstance(room, dict):
        errors.append("[tower.json] room : objet attendu (Tour v1)")
    else:
        if room.get("engage") not in ("click", "auto"):
            errors.append(f"[tower.json] room.engage={room.get('engage')!r} : click ou auto")
        for k in ("idle_timeout_seconds", "landing_timeout_seconds", "reconnect_grace_seconds"):
            if k in room:
                errors.append(f"[tower.json] room.{k} : aucune limite de temps dans la salle, et la fenetre de "
                              "reconnexion vit dans server-combat combat.json (une seule source) : cle refusee")
        errors += validate_tower_zone_rooms(db, room.get("zone_rooms"))
    entry = rules["access"].get("entry")
    if not isinstance(entry, dict):
        errors.append("[tower.json] access.entry : objet attendu (PNJ d'entree, Tour v1)")
    else:
        npcs = load_json(db / "entities" / "npcs.json")
        npc_ids = set()
        for block in (npcs.values() if isinstance(npcs, dict) else [npcs]):
            if isinstance(block, list):
                npc_ids |= {n.get("id") for n in block if isinstance(n, dict)}
        if entry.get("npc_id") not in npc_ids:
            errors.append(f"[tower.json] access.entry.npc_id '{entry.get('npc_id')}' : PNJ inconnu (entities/npcs.json)")
        zones_text = (db / "world" / "zones.json").read_text(encoding="utf-8")
        if f'"{entry.get("zone_id")}"' not in zones_text:
            errors.append(f"[tower.json] access.entry.zone_id '{entry.get('zone_id')}' : zone inconnue")
        if not all(isinstance(entry.get(k), (int, float)) for k in ("x", "y")) \
                or not isinstance(entry.get("range_px"), int) or entry["range_px"] < 1:
            errors.append("[tower.json] access.entry : x, y numeriques et range_px entier >= 1 attendus")
    # Autres points d'entree (porte de la Tour d'Asher, 2026-11-30), facultatifs : le
    # service dungeon refuse de demarrer sur les memes defauts.
    others = rules["access"].get("other_entries", [])
    if not isinstance(others, list):
        errors.append("[tower.json] access.other_entries : liste attendue")
        others = []
    zones_text_o = (db / "world" / "zones.json").read_text(encoding="utf-8") if others else ""
    for i, o in enumerate(others):
        if not isinstance(o, dict) or not o.get("zone_id") \
                or not all(isinstance(o.get(k), (int, float)) for k in ("x", "y")) \
                or not isinstance(o.get("range_px"), int) or o["range_px"] < 1:
            errors.append(f"[tower.json] access.other_entries[{i}] : zone_id, x, y numeriques et range_px entier >= 1 attendus")
        elif f'"{o["zone_id"]}"' not in zones_text_o:
            errors.append(f"[tower.json] access.other_entries[{i}].zone_id '{o['zone_id']}' : zone inconnue")
    rk = rules.get("ranking")
    if rk is not None:
        mh = rk.get("min_humans")
        if not isinstance(mh, int) or not 1 <= mh <= rules["access"]["max_players"]:
            errors.append(f"[tower.json] ranking.min_humans={mh!r} : entier entre 1 et access.max_players attendu")
        for k in ("distinct_accounts", "distinct_ips", "roster_frozen"):
            if not isinstance(rk.get(k), bool):
                errors.append(f"[tower.json] ranking.{k} : booleen attendu")
    wk = rules.get("weekly")
    if wk is None:
        return errors
    reset = wk.get("reset", {})
    if reset.get("timezone") != "Europe/Paris" or reset.get("weekday") not in (
            "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday") \
            or not isinstance(reset.get("hour"), int) or not 0 <= reset["hour"] <= 23 or reset["hour"] == 2:
        errors.append("[tower.json] weekly.reset : timezone Europe/Paris, weekday valide, hour 0-23 hors 2 h attendus")
    aff = wk.get("affixes", {})
    pool = aff.get("pool", [])
    skill_ids = _monster_skill_ids(db)
    seen = set()
    for a in pool:
        aid = a.get("id")
        if not aid or aid in seen:
            errors.append(f"[tower.json] weekly.affixes : id vide ou en double '{aid}'")
        seen.add(aid)
        for k in ("name_fr", "name_en", "description_fr", "description_en"):
            if not isinstance(a.get(k), str) or not a[k].strip():
                errors.append(f"[tower.json] affixe '{aid}' : {k} manquant")
            elif "—" in a[k]:
                errors.append(f"[tower.json] affixe '{aid}' : tiret cadratin interdit dans {k}")
        if a.get("applies_to") not in ("monsters", "guardian"):
            errors.append(f"[tower.json] affixe '{aid}' : applies_to doit valoir monsters ou guardian")
        for k in ("hp_mult", "atk_mult", "def_mult"):
            v = a.get(k, 1.0)
            if not isinstance(v, (int, float)) or not 0.1 <= v <= 5.0:
                errors.append(f"[tower.json] affixe '{aid}' : {k}={v!r} hors [0.1, 5]")
        for sid in a.get("extra_skills", []):
            if sid not in skill_ids:
                errors.append(f"[tower.json] affixe '{aid}' : skill inconnu '{sid}' (skills/monster_skills.json)")
        if all(a.get(k, 1.0) == 1.0 for k in ("hp_mult", "atk_mult", "def_mult")) and not a.get("extra_skills"):
            errors.append(f"[tower.json] affixe '{aid}' : ne fait rien (multiplicateurs a 1 et aucun skill)")
    per_week = aff.get("per_week")
    froms = aff.get("from_floors", [])
    if not isinstance(per_week, int) or not 1 <= per_week <= len(pool):
        errors.append(f"[tower.json] weekly.affixes.per_week={per_week!r} : entre 1 et la taille du pool ({len(pool)})")
    if not isinstance(froms, list) or len(froms) != per_week:
        errors.append("[tower.json] weekly.affixes.from_floors : une entree par affixe tire (per_week) attendue")
    elif any(not isinstance(x, int) or x < 1 for x in froms) or any(b <= a for a, b in zip(froms, froms[1:])):
        errors.append("[tower.json] weekly.affixes.from_floors : etages >= 1 strictement croissants attendus")
    if not isinstance(aff.get("seed"), int):
        errors.append("[tower.json] weekly.affixes.seed : entier attendu")
    prev = 0
    for t in wk.get("chest", {}).get("thresholds", []):
        fl = t.get("floor")
        if not isinstance(fl, int) or fl <= prev:
            errors.append(f"[tower.json] weekly.chest : seuils strictement croissants attendus ({fl!r})")
        prev = fl if isinstance(fl, int) else prev
        if "arena_tokens" in t:
            errors.append(f"[tower.json] weekly.chest seuil {fl} : arena_tokens interdit, la Tour paie en tower_tokens")
        if not isinstance(t.get("gold", 0), int) or t.get("gold", 0) < 0 \
                or not isinstance(t.get("tower_tokens", 0), int) or t.get("tower_tokens", 0) < 0:
            errors.append(f"[tower.json] weekly.chest seuil {fl} : or / jetons entiers >= 0 attendus")
        for it in t.get("items", []):
            if it.get("id") not in all_item_ids or not isinstance(it.get("qty"), int) or it["qty"] < 1:
                errors.append(f"[tower.json] weekly.chest seuil {fl} : objet inconnu ou quantite invalide {it}")
    # Bonus du classement de la semaine (Charleston 01/12), lu par le service dungeon
    # (TowerRules::parse_infinite, memes refus).
    rr = wk.get("ranking_rewards")
    if rr is not None:
        tag = "[tower.json] weekly.ranking_rewards"
        if not isinstance(rr.get("enabled"), bool):
            errors.append(f"{tag}.enabled : booleen attendu")
        ph = rr.get("payout_hour")
        if not isinstance(ph, int) or not reset.get("hour", 0) < ph <= 23 or ph == 2:
            errors.append(f"{tag}.payout_hour={ph!r} : entier apres weekly.reset.hour, <= 23, hors 2 h")
        if not re.fullmatch(r"\d{4}-W(0[1-9]|[1-4]\d|5[0-3])", str(rr.get("from_week", ""))):
            errors.append(f"{tag}.from_week : 'YYYY-Www' attendu")
        if "min_floors_climbed" in rr:
            errors.append(f"{tag}.min_floors_climbed : retire le 01/12 (Charleston), le classement est qui monte le plus haut")
        prev_rank = 0
        for b in rr.get("bands", []):
            rm = b.get("rank_max")
            if not isinstance(rm, int) or rm <= prev_rank:
                errors.append(f"{tag}.bands : rank_max strictement croissants attendus ({rm!r})")
            prev_rank = rm if isinstance(rm, int) else prev_rank
            for k in ("tower_tokens", "gold"):
                if not isinstance(b.get(k, 0), int) or b.get(k, 0) < 0:
                    errors.append(f"{tag}.bands rang {rm} : {k} entier >= 0 attendu")
        if not rr.get("bands"):
            errors.append(f"{tag}.bands : au moins une tranche attendue")
        prev_floor = 0
        for line in rr.get("items_by_floor", []):
            mfl = line.get("min_floor")
            if not isinstance(mfl, int) or mfl <= prev_floor:
                errors.append(f"{tag}.items_by_floor : min_floor strictement croissants attendus ({mfl!r})")
            prev_floor = mfl if isinstance(mfl, int) else prev_floor
            for it in line.get("items", []):
                if it.get("id") not in all_item_ids or not isinstance(it.get("qty"), int) or it["qty"] < 1:
                    errors.append(f"{tag}.items_by_floor {mfl} : objet inconnu ou quantite invalide {it}")
        mail = rr.get("mail", {})
        for k in ("subject_fr", "subject_en", "body_fr", "body_en"):
            if not isinstance(mail.get(k), str) or not mail.get(k).strip():
                errors.append(f"{tag}.mail.{k} : texte attendu")
        if any(len(str(mail.get(k, ""))) > 128 for k in ("subject_fr", "subject_en")):
            errors.append(f"{tag}.mail : sujet de 128 caracteres au plus (mail_campaigns.subject_fr)")
    return errors


def validate_dungeon_key_refs(db: Path, all_item_ids: set) -> list:
    """Cles de donjon (2026-10-28) : toute cle NOMMEE existe dans les objets.

    - chaque `key_required` de chaque palier de chaque donjon (world/dungeons.json),
      ouvert ou non : une porte qui demande une cle introuvable ne s'ouvre jamais ;
    - chaque `key_id` de items/loot_tables.json `dungeon_key_drops` (level_band_drops,
      boss_drops, et leurs variantes _pending_*) : une cle qui tombe doit exister ;
    - chaque recette (items/profession_recipes.json, items/recipes.json) qui produit
      une cle `key_*` : la cle doit exister et etre une cle de donjon (dungeon_keys).
    Les regles de fond (une cle par donjon, tranche jamais sous le donjon, pas de regle
    active sans palier qui la demande) vivent dans scripts/dungeon_content.py.
    """
    errors = []
    tag = "[dungeon_keys]"
    cons = load_json(db / "items" / "consumables.json")
    dungeon_key_ids = {k.get("id") for k in cons.get("dungeon_keys", []) if isinstance(k, dict)}
    dungeons = load_json(db / "world" / "dungeons.json").get("dungeons", [])
    for d in dungeons:
        for tier, s in (d.get("difficulties") or {}).items():
            key = s.get("key_required") if isinstance(s, dict) else None
            if key is None:
                continue
            if key not in all_item_ids:
                errors.append(f"{tag} {d.get('id')} {tier} : key_required '{key}' n'existe dans aucun fichier d'objets")
            elif key not in dungeon_key_ids:
                errors.append(f"{tag} {d.get('id')} {tier} : key_required '{key}' n'est pas dans consumables.json dungeon_keys")
    block = load_json(db / "items" / "loot_tables.json").get("dungeon_key_drops", {})
    for section in ("level_band_drops", "_pending_level_band_drops", "boss_drops", "_pending_boss_drops"):
        rules = block.get(section, [])
        if not isinstance(rules, list):
            errors.append(f"{tag} loot_tables.json dungeon_key_drops.{section} n'est pas une liste")
            continue
        for r in rules:
            key = r.get("key_id") if isinstance(r, dict) else None
            if key not in dungeon_key_ids:
                errors.append(f"{tag} loot_tables.json dungeon_key_drops.{section} : cle '{key}' absente de consumables.json dungeon_keys")
    for rel in ("items/profession_recipes.json", "items/recipes.json"):
        path = db / rel
        if not path.exists():
            continue
        for r in load_json(path).get("recipes", []):
            out = r.get("output_item") if isinstance(r, dict) else None
            if isinstance(out, str) and out.startswith("key_") and out not in dungeon_key_ids:
                errors.append(f"{tag} {rel} {r.get('id')} : produit la cle '{out}' absente de consumables.json dungeon_keys")
    return errors


TOWER_CHEST_RARITIES = ("uncommon", "rare", "epic", "legendary")
# Categories que server-combat loot_roller.cpp roll_tower_chest_gear sait tirer (30/11).
TOWER_CHEST_GEAR_CATEGORIES = {"equipment", "panoplie", "unique", "keystone", "stones", "pet_book", "koro"}


def validate_tower_chest(db: Path, table_id, all_item_ids: set, keys: dict) -> list:
    """items/loot_tables.json <table_id> (tower_chest, Tour v1) : memes refus que
    services/dungeon/src/tower/tower_chest.cpp au demarrage."""
    errors = []
    tag = f"[loot_tables.json {table_id}]"
    t = load_json(db / "items" / "loot_tables.json").get(table_id) if isinstance(table_id, str) else None
    if not isinstance(t, dict):
        return [f"[tower.json] rewards.palier_chest.loot_table '{table_id}' : table absente de items/loot_tables.json"]
    prev = 0
    rows = t.get("rarity_weights_by_palier", [])
    if not rows:
        errors.append(f"{tag} rarity_weights_by_palier : liste non vide attendue")
    for row in rows:
        ff = row.get("from_floor")
        if not isinstance(ff, int) or ff <= prev:
            errors.append(f"{tag} rarity_weights_by_palier : from_floor strictement croissants attendus ({ff!r})")
        prev = ff if isinstance(ff, int) else prev
        ws = [row.get(r) for r in TOWER_CHEST_RARITIES]
        if any(not isinstance(w, int) or w < 0 for w in ws) or sum(w for w in ws if isinstance(w, int)) <= 0:
            errors.append(f"{tag} rarity_weights_by_palier from_floor {ff} : poids entiers >= 0, total > 0")
    if rows and rows[0].get("from_floor") != keys.get("tier_size"):
        errors.append(f"{tag} rarity_weights_by_palier : la premiere ligne doit partir du premier palier "
                      f"(etage {keys.get('tier_size')})")
    rar = t.get("rarities", {})
    pools = t.get("pools", {})
    for r in TOWER_CHEST_RARITIES:
        cfg = rar.get(r, {})
        lo, hi = cfg.get("items_min"), cfg.get("items_max")
        if not isinstance(lo, int) or not isinstance(hi, int) or not 1 <= lo <= hi <= 20:
            errors.append(f"{tag} rarities.{r} : 1 <= items_min <= items_max <= 20 attendu")
        if not pools.get(r):
            errors.append(f"{tag} pools.{r} : liste non vide attendue")

    def check_entries(where, entries):
        for e in entries:
            if e.get("item_id") not in all_item_ids:
                errors.append(f"{tag} {where} : objet inconnu '{e.get('item_id')}'")
            w, lo, hi = e.get("weight"), e.get("min"), e.get("max")
            if not isinstance(w, int) or w < 1 or not isinstance(lo, int) or not isinstance(hi, int) \
                    or not 1 <= lo <= hi <= 99:
                errors.append(f"{tag} {where} '{e.get('item_id')}' : weight >= 1 et 1 <= min <= max <= 99")
            if isinstance(e.get("item_id"), str) and e["item_id"].startswith(keys.get("item_prefix", "?")):
                errors.append(f"{tag} {where} : la cle de la Tour sort par key_chance, pas par un pool")
    for r in TOWER_CHEST_RARITIES:
        check_entries(f"pools.{r}", pools.get(r, []))
    for k in pools:
        if k not in TOWER_CHEST_RARITIES:
            errors.append(f"{tag} pools.{k} : rarete inconnue")
    bonus = t.get("items_bonus", {})
    if any(not isinstance(bonus.get(k), int) or bonus[k] < 0 for k in ("every_floors", "per_step", "max")) \
            or bonus.get("every_floors", 0) < 1:
        errors.append(f"{tag} items_bonus : every_floors >= 1, per_step et max entiers >= 0")
    kc = t.get("key_chance")
    if not isinstance(kc, (int, float)) or not 0 <= kc <= 1:
        errors.append(f"{tag} key_chance hors [0, 1]")
    kp = t.get("key_previous_share", 0)
    if not isinstance(kp, (int, float)) or not 0 <= kp <= 1:
        errors.append(f"{tag} key_previous_share hors [0, 1]")
    ur = t.get("ultra_rare", {})
    vals = [ur.get(k) for k in ("chance_at_floor_5", "chance_at_floor_100", "cap")]
    if any(not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in vals):
        errors.append(f"{tag} ultra_rare : chances dans [0, 1]")
    check_entries("ultra_rare.items", ur.get("items", []))
    if not ur.get("items"):
        errors.append(f"{tag} ultra_rare.items : liste non vide attendue")
    # gear (30/11, optionnel) : memes refus que tower_chest.cpp parse_gear.
    gear = t.get("gear")
    if gear is not None:
        if not isinstance(gear, dict):
            errors.append(f"{tag} gear : objet attendu")
        else:
            for blk in ("guaranteed_equipment", "passes"):
                b = gear.get(blk, {})
                for r in TOWER_CHEST_RARITIES:
                    v = b.get(r) if isinstance(b, dict) else None
                    if not isinstance(v, int) or not 0 <= v <= 20:
                        errors.append(f"{tag} gear.{blk}.{r} : entier entre 0 et 20 attendu")
            if "by_floor" in gear:
                rows = gear["by_floor"]
                prev = 0
                if not isinstance(rows, list) or not rows:
                    errors.append(f"{tag} gear.by_floor: empty or invalid")
                    rows = []
                for row in rows:
                    if not isinstance(row, dict):
                        errors.append(f"{tag} gear.by_floor: expected object")
                        continue
                    floor, extra, grid = row.get("from"), row.get("extra"), row.get("rarity")
                    if (type(floor) is not int or not prev < floor <= 100 or (prev == 0 and floor != 1)
                            or type(extra) is not int or not 0 <= extra <= 20 or not isinstance(grid, dict)
                            or set(grid) != {"common", "uncommon", "rare", "epic", "legendary"}
                            or any(type(v) is not int or v < 0 for v in grid.values()) or sum(grid.values()) != 1000):
                        errors.append(f"{tag} gear.by_floor: invalid floor, extra or rarity weights")
                        break
                    prev = floor
            pb = gear.get("passes_bonus", {})
            if any(not isinstance(pb.get(k), int) or pb[k] < 0 for k in ("every_floors", "per_step", "max")) \
                    or pb.get("every_floors", 0) < 1 or pb.get("max", 0) > 20:
                errors.append(f"{tag} gear.passes_bonus : every_floors >= 1, per_step >= 0, 0 <= max <= 20")
            cats = gear.get("categories")
            if not isinstance(cats, list) or not cats or len(set(cats)) != len(cats) \
                    or any(c not in TOWER_CHEST_GEAR_CATEGORIES for c in cats):
                errors.append(f"{tag} gear.categories : liste non vide, sans doublon, parmi "
                              f"{sorted(TOWER_CHEST_GEAR_CATEGORIES)}")
            tc = load_json(db / "config" / "rewards.json").get("fight_loot", {}).get("tower_chest")
            if not isinstance(tc, dict) or any(not isinstance(tc.get(k), (int, float)) or not 0 < tc[k] <= 100
                                               for k in ("drop_chance", "unique_chance")):
                errors.append(f"{tag} gear : config/rewards.json fight_loot.tower_chest.drop_chance et "
                              "unique_chance requis, dans ]0, 100]")
    return errors


# Regles d'octroi de la cle de palier que services/dungeon sait appliquer (tower_rules.cpp).
TOWER_KEY_GRANT_RULES = {"key_holder_on_exit", "key_holder_on_palier_clear"}


def validate_tower(db: Path, all_item_ids: set) -> list:
    """systems/tower.json + world/tower_floors.json : monstres actifs, cles, bornes."""
    errors = []
    _rules = load_json(db / "systems" / "tower.json") if (db / "systems" / "tower.json").exists() else {}
    for band in _rules.get("season", {}).get("rewards", []):
        if "arena_tokens" in band:
            errors.append(f"[tower.json] season.rewards rang {band.get('rank_max')} : arena_tokens interdit, "
                          "la Tour paie en tower_tokens")
        if not isinstance(band.get("tower_tokens", 0), int) or band.get("tower_tokens", 0) < 0:
            errors.append(f"[tower.json] season.rewards rang {band.get('rank_max')} : tower_tokens entier >= 0")
    rules_path, floors_path = db / "systems" / "tower.json", db / "world" / "tower_floors.json"
    if not rules_path.exists():
        return errors
    rules = load_json(rules_path)
    mons = load_json(db / "entities" / "monsters.json")
    roster = {m["id"]: m for m in (mons["monsters"] if isinstance(mons, dict) else mons)}
    diff, access = rules["difficulty"], rules["access"]
    for name, ids in diff["pools"].items():
        for mid in ids:
            if mid not in roster:
                errors.append(f"[tower.json] pool '{name}' : monstre inconnu '{mid}'")
            elif roster[mid].get("roster_status") != "active":
                errors.append(f"[tower.json] pool '{name}' : '{mid}' n'est pas actif (pas d'art client)")
    for row in diff["floor_pools"]:
        for name in row["pools"]:
            if name not in diff["pools"]:
                errors.append(f"[tower.json] floor_pools : pool inconnu '{name}'")
    for palier in diff.get("guardians_by_palier", []):
        for mid in palier:
            if mid not in roster or roster[mid].get("roster_status") != "active":
                errors.append(f"[tower.json] gardien '{mid}' inconnu ou inactif")
    keys = rules["keys"]
    if not diff.get("guardians_by_palier"):
        errors.append("[tower.json] difficulty.guardians_by_palier : liste non vide attendue")
    if keys.get("tier_size") != rules["structure"]["guardian_every"]:
        errors.append("[tower.json] keys.tier_size doit valoir structure.guardian_every (une cle par palier)")
    if keys.get("granted_to") not in TOWER_KEY_GRANT_RULES:
        errors.append(f"[tower.json] keys.granted_to={keys.get('granted_to')!r} : regles gerees par le serveur "
                      f"{sorted(TOWER_KEY_GRANT_RULES)}")
    if "floor_key_drop" in keys:
        errors.append("[tower.json] keys.floor_key_drop : retire en Tour v1 (la chance de cle est dans le coffre)")
    for tier in range(2, keys["max_tier"] + 1):
        key_id = f"{keys['item_prefix']}{(tier - 1) * keys['tier_size']}"
        if key_id not in all_item_ids:
            errors.append(f"[tower.json] cle '{key_id}' absente des objets")
    chest = rules.get("rewards", {}).get("palier_chest")
    if not isinstance(chest, dict):
        errors.append("[tower.json] rewards.palier_chest : objet attendu (Tour v1)")
    else:
        for k in ("gold_per_floor", "tower_tokens_per_floor"):
            if not isinstance(chest.get(k), int) or chest[k] < 0:
                errors.append(f"[tower.json] rewards.palier_chest.{k} : entier >= 0 attendu")
        lk = chest.get("lower_key")
        if lk is not None:
            if not isinstance(lk, dict) or not isinstance(lk.get("chance"), (int, float)) \
                    or not 0 <= lk["chance"] <= 1:
                errors.append("[tower.json] rewards.palier_chest.lower_key.chance : nombre dans [0, 1] attendu")
            elif lk.get("pick") != "uniform_lower_paliers":
                errors.append("[tower.json] rewards.palier_chest.lower_key.pick : seule valeur geree "
                              "uniform_lower_paliers")
        if "arena_tokens_per_floor" in chest:
            errors.append("[tower.json] rewards.palier_chest.arena_tokens_per_floor : la Tour paie en "
                          "tower_tokens depuis le 21/11 (une activite, une monnaie)")
        errors += validate_tower_chest(db, chest.get("loot_table"), all_item_ids, keys)
    if "guardian_chest" in rules.get("rewards", {}):
        errors.append("[tower.json] rewards.guardian_chest : remplace par rewards.palier_chest en Tour v1")
    errors += validate_tower_infinite(db, rules, all_item_ids)
    if not floors_path.exists():
        return errors + ["[tower_floors.json] absent : lancer scripts/generate_tower.py"]
    cap = diff["stat_multiplier_cap"]
    for fl in load_json(floors_path)["floors"]:
        ms = fl["monsters"]
        if not 0 < len(ms) <= access["max_monsters"]:
            errors.append(f"[tower_floors.json] etage {fl['floor']} : {len(ms)} monstres (1..{access['max_monsters']})")
        for m in ms:
            if m["template_id"] not in roster:
                errors.append(f"[tower_floors.json] etage {fl['floor']} : monstre inconnu '{m['template_id']}'")
            if not 1 <= m["level"] <= 255 or not 0 <= m["star_level"] <= 5:
                errors.append(f"[tower_floors.json] etage {fl['floor']} : niveau ou etoiles hors bornes")
            if any(not 0.1 <= m[k] <= cap for k in ("hp_multiplier", "atk_multiplier", "def_multiplier")):
                errors.append(f"[tower_floors.json] etage {fl['floor']} : multiplicateur hors [0.1, {cap}]")
    return errors


# ---------------------------------------------------------------------------
# 12w. Evenements hebdomadaires + boutique de jetons (lot 1 endgame, 2026-10-18).
# Le calendrier dit QUAND (world/event_calendar.json), rewards.json dit COMBIEN
# (multiplier_families.events). Le serveur (presence) refuse de demarrer le calendrier
# sur une valeur inconnue : la garde le dit avant.
# ---------------------------------------------------------------------------

EVENT_KEYS = ("xp", "character_combat_xp", "gold", "drop_chance", "rarity_boost", "profession_xp", "rift_frequency",
              "capture_chance", "arena_tokens", "emote_scroll_chance")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _event_families(values: dict, value: str) -> set:
    """Types d'evenement qu'une valeur de rewards.json events change vraiment (meme regle que
    shared/gameplay/world_events.hpp Multipliers::families) : multiplicateur different de 1,
    rarity_boost exclu, character_combat_xp (rattrapage) = meme type que xp."""
    out = set()
    for k, v in (values.get(value) or {}).items():
        if k.startswith("_") or k == "rarity_boost" or not isinstance(v, (int, float)) or abs(v - 1.0) < 1e-9:
            continue
        out.add("xp" if k == "character_combat_xp" else k)
    return out


def _check_hhmm(errors: list, where: str, t) -> bool:
    t = str(t or "")
    ok = len(t) == 5 and t[2] == ":" and t[:2].isdigit() and t[3:].isdigit() \
        and int(t[:2]) < 24 and int(t[3:]) < 60
    if not ok:
        errors.append(f"[event_calendar] {where}.time '{t}' n'est pas HH:MM")
    elif t[:2] == "02":
        errors.append(f"[event_calendar] {where}.time {t} : 02:xx tombe dans l'heure "
                      f"ambigue du changement d'heure")
        return False
    return ok


def _validate_dated_events(cal: dict, values: dict, errors: list) -> None:
    """Evenements DATES (2026-12-17) : une entree de `events` dont start/end portent une `date`
    (AAAA-MM-JJ) et une heure de Paris. Meme refus que presence (Calendar::load + bind_rewards) :
    date ou heure invalide, fin pas apres le debut, replaces inconnu, et deux evenements dates du
    MEME type (meme famille de bonus) qui se chevauchent."""
    import datetime
    events = cal.get("events", [])
    weekly = [e for e in events if not isinstance(e.get("start"), dict) or "date" not in e["start"]]
    weekly_ids = {e.get("id") for e in weekly}
    icons = {e.get("icon") for e in weekly if e.get("icon")}
    dated = []
    for ev in events:
        if not isinstance(ev.get("start"), dict) or "date" not in ev["start"]:
            continue
        eid = ev.get("id", "")
        if "weeks" in ev:
            errors.append(f"[event_calendar] {eid} : evenement date avec weeks (l'un ou l'autre)")
        bounds = {}
        for bound in ("start", "end"):
            b = ev.get(bound)
            if not isinstance(b, dict) or "date" not in b:
                errors.append(f"[event_calendar] {eid}.{bound} : date manquante (AAAA-MM-JJ)")
                continue
            try:
                day = datetime.date.fromisoformat(str(b.get("date")))
                if len(str(b.get("date"))) != 10:
                    raise ValueError
            except ValueError:
                errors.append(f"[event_calendar] {eid}.{bound}.date '{b.get('date')}' n'est pas une date AAAA-MM-JJ valide")
                continue
            if _check_hhmm(errors, f"{eid}.{bound}", b.get("time")):
                t = str(b["time"])
                bounds[bound] = datetime.datetime(day.year, day.month, day.day, int(t[:2]), int(t[3:]))
        if len(bounds) == 2 and bounds["end"] <= bounds["start"]:
            errors.append(f"[event_calendar] {eid} : la fin ({bounds['end']}) n'est pas apres le debut ({bounds['start']})")
        rep_ = ev.get("replaces", [])
        rep_ = [rep_] if isinstance(rep_, str) else rep_
        if not isinstance(rep_, list):
            errors.append(f"[event_calendar] {eid}.replaces doit etre un id ou une liste d'ids")
            rep_ = []
        for r in rep_:
            if r not in weekly_ids:
                errors.append(f"[event_calendar] {eid}.replaces '{r}' n'est pas un evenement hebdomadaire")
        if ev.get("icon") not in icons:
            errors.append(f"[event_calendar] {eid}.icon '{ev.get('icon')}' inconnue (le client connait : "
                          f"{', '.join(sorted(icons))})")
        if len(bounds) == 2 and bounds["end"] > bounds["start"]:
            dated.append((eid, bounds["start"], bounds["end"], _event_families(values, ev.get("reward_value"))))
    for i, (a, a0, a1, af) in enumerate(dated):
        for b, b0, b1, bf in dated[i + 1:]:
            same = af & bf
            if a0 < b1 and b0 < a1 and same:
                errors.append(f"[event_calendar] {a} et {b} : meme type d'evenement ({', '.join(sorted(same))}) "
                              f"sur des dates qui se chevauchent")


def validate_event_calendar(db: Path) -> list:
    errors = []
    cal_path = db / "world" / "event_calendar.json"
    if not cal_path.exists():
        return errors
    cal = load_json(cal_path)
    values = load_json(db / "config" / "rewards.json").get("multiplier_families", {})         .get("events", {}).get("values", {})
    for name, body in values.items():
        if name.startswith("_") or not isinstance(body, dict):
            continue
        for k, v in body.items():
            if k.startswith("_"):
                continue
            if k not in EVENT_KEYS:
                errors.append(f"[rewards.events] {name}.{k} : clef inconnue (connues : {', '.join(EVENT_KEYS)})")
            elif k != "rarity_boost" and not (isinstance(v, (int, float)) and 0 < v <= 10):
                errors.append(f"[rewards.events] {name}.{k}={v} hors de ]0, 10]")
    if "xp_catchup" in cal:
        catchup = cal["xp_catchup"]
        if not isinstance(catchup, dict):
            errors.append("[event_calendar] xp_catchup doit etre un objet")
        else:
            hours = catchup.get("duration_hours")
            if type(hours) is not int or not 1 <= hours <= 365 * 24:
                errors.append("[event_calendar] xp_catchup.duration_hours invalide")
            if catchup.get("replaces") not in [e.get("id") for e in cal.get("events", [])
                                               if "date" not in (e.get("start") or {})]:
                errors.append("[event_calendar] xp_catchup.replaces inconnu")
            key = catchup.get("id")
            if not isinstance(key, str) or "character_combat_xp" not in values.get(key, {}):
                errors.append("[event_calendar] xp_catchup sans multiplicateur de combat")
    weeks = cal.get("cycle", {}).get("weeks", 0)
    anchor = cal.get("cycle", {}).get("anchor_monday", "")
    try:
        import datetime
        if datetime.date.fromisoformat(anchor).weekday() != 0:
            errors.append(f"[event_calendar] cycle.anchor_monday {anchor} n'est pas un lundi")
    except ValueError:
        errors.append(f"[event_calendar] cycle.anchor_monday '{anchor}' n'est pas une date AAAA-MM-JJ")
    if not isinstance(weeks, int) or weeks < 1:
        errors.append("[event_calendar] cycle.weeks doit etre un entier >= 1")
    seen = set()
    for ev in cal.get("events", []):
        eid = ev.get("id", "")
        if eid in seen:
            errors.append(f"[event_calendar] id en double '{eid}'")
        seen.add(eid)
        if ev.get("reward_value") not in values:
            errors.append(f"[event_calendar] {eid} : reward_value '{ev.get('reward_value')}' absente de "
                          f"rewards.json multiplier_families.events.values")
        for f in ("name_fr", "name_en", "description_fr", "description_en"):
            if not ev.get(f):
                errors.append(f"[event_calendar] {eid} : {f} manquant")
            elif "—" in ev[f]:
                errors.append(f"[event_calendar] {eid} : tiret cadratin dans {f}")
        if isinstance(ev.get("start"), dict) and "date" in ev["start"]:
            continue  # evenement date : _validate_dated_events
        for w in ev.get("weeks", []):
            if not isinstance(w, int) or not 0 <= w < max(weeks, 1):
                errors.append(f"[event_calendar] {eid} : semaine {w} hors du cycle de {weeks}")
        if not ev.get("weeks"):
            errors.append(f"[event_calendar] {eid} : weeks vide")
        for bound in ("start", "end"):
            b = ev.get(bound, {})
            if b.get("weekday") not in WEEKDAYS:
                errors.append(f"[event_calendar] {eid}.{bound}.weekday '{b.get('weekday')}' inconnu")
            _check_hhmm(errors, f"{eid}.{bound}", b.get("time"))
    _validate_dated_events(cal, values, errors)
    return errors


def validate_world_elites(db: Path) -> list:
    """Elites et boss des aires du monde (2026-10-18) : monstres actifs (art client), chances
    dans [0, 1]. presence lit elite_pool, elite_pack_chance et boss.{id, pack_chance}."""
    errors = []
    mons = load_json(db / "entities" / "monsters.json")
    roster = {m["id"]: m for m in (mons["monsters"] if isinstance(mons, dict) else mons)}
    for zone in load_json(db / "world" / "zones.json").get("zones", []):
        for sa in zone.get("spawn_areas", []) or []:
            where = f"[zones.json] {zone.get('id')}/{sa.get('id')}"
            ids = list(sa.get("elite_pool", []) or [])
            if isinstance(sa.get("boss"), dict) and sa["boss"].get("id"):
                ids.append(sa["boss"]["id"])
                pc = sa["boss"].get("pack_chance", 1.0)
                if not (isinstance(pc, (int, float)) and 0 <= pc <= 1):
                    errors.append(f"{where} : boss.pack_chance={pc} hors de [0, 1]")
            ec = sa.get("elite_pack_chance", 1.0)
            if not (isinstance(ec, (int, float)) and 0 <= ec <= 1):
                errors.append(f"{where} : elite_pack_chance={ec} hors de [0, 1]")
            for mid in ids:
                if mid not in roster:
                    errors.append(f"{where} : elite/boss inconnu '{mid}'")
                elif roster[mid].get("roster_status", "active") != "active":
                    errors.append(f"{where} : elite/boss '{mid}' n'est pas actif (pas d'art client)")
    return errors


def validate_tool_sellers(db: Path) -> list:
    """Vente des outils de recolte (decision Charleston 2026-10-26, systems/professions.json tools.sellers) :
    rang I chez les maitres de recolte a Havreden, rang II SEULEMENT chez le vendeur de Rochebourg (les six),
    aucun outil de rang > max_sold_rank vendu par un PNJ. Chaque ligne d'outil vendue a un buy_price."""
    errors = []
    pd = _profession_data(db)
    tools_cfg = pd["prof"].get("tools", {})
    sellers = tools_cfg.get("sellers")
    if not isinstance(sellers, dict):
        return ["[professions.json] tools.sellers absent (qui vend quel rang d'outil)"]
    by_prof = tools_cfg.get("by_profession", {})
    masters = pd["prof"].get("masters", {}).get("by_profession", {})
    tools = {iid: it for iid, it in pd["new_items"].items() if it.get("kind") == "tool"}
    max_rank = sellers.get("max_sold_rank")
    r2_seller = sellers.get("rank_2")
    npcs = {n["id"]: n for n in _npc_entries(db)}
    if r2_seller not in npcs:
        errors.append(f"[professions.json] tools.sellers.rank_2 : PNJ inconnu '{r2_seller}'")
    elif npcs[r2_seller].get("location") != sellers.get("rank_2_location"):
        errors.append(f"[npcs.json] '{r2_seller}' (vendeur des outils de rang II) doit etre a "
                      f"'{sellers.get('rank_2_location')}', pas '{npcs[r2_seller].get('location')}'")
    sold = {}  # npc_id -> ids des outils vendus
    for nid, npc in npcs.items():
        inv = npc.get("shop_inventory")
        if not isinstance(inv, dict):
            continue
        for lines in inv.values():
            if not isinstance(lines, list):
                continue
            for line in lines:
                iid = line.get("item_id", "") if isinstance(line, dict) else ""
                if iid in tools:
                    sold.setdefault(nid, set()).add(iid)
    for nid, ids in sold.items():
        for iid in sorted(ids):
            rank = tools[iid].get("rank")
            if not _is_pos_int(tools[iid].get("buy_price")):
                errors.append(f"[npcs.json] '{nid}' vend '{iid}' qui n'a pas de buy_price")
            if not isinstance(rank, int) or not isinstance(max_rank, int) or rank > max_rank:
                errors.append(f"[npcs.json] '{nid}' vend '{iid}' : rang {rank} > max_sold_rank {max_rank} "
                              f"(fabrication seulement)")
            elif rank == 1:
                # 2026-11-25 : le rang I se vend chez le maitre de SON metier, ou qu'il soit. Les huit
                # maitres de fabrication sont a Havreden comme ceux de recolte, mais celui du
                # Collectionneur (Yuki) tient son cabinet a Rochebourg. Le lieu des maitres de recolte
                # reste verifie plus bas (decision du 2026-10-26).
                prof = tools[iid].get("profession")
                if masters.get(prof) != nid:
                    errors.append(f"[npcs.json] '{nid}' vend '{iid}' : le rang I se vend chez le maitre "
                                  f"de son metier, '{masters.get(prof)}', seulement")
            elif rank == 2 and nid != r2_seller:
                errors.append(f"[npcs.json] '{nid}' vend '{iid}' : le rang II se vend seulement chez "
                              f"'{r2_seller}' ({sellers.get('rank_2_location')})")
    for prof, ttype in by_prof.items():
        r1, r2 = f"tool_{ttype}_r1", f"tool_{ttype}_r2"
        if r1 in tools and r1 not in sold.get(masters.get(prof), set()):
            errors.append(f"[npcs.json] le maitre '{masters.get(prof)}' ne vend pas '{r1}'")
        if r2 in tools and r2 not in sold.get(r2_seller, set()):
            errors.append(f"[npcs.json] '{r2_seller}' ne vend pas '{r2}' (tous les rangs II)")
    # Les maitres de RECOLTE restent a Havreden (decision Charleston 2026-10-26).
    for prof in sorted(pd["gathering"]):
        nid = masters.get(prof)
        if nid in npcs and npcs[nid].get("location") != sellers.get("rank_1_location"):
            errors.append(f"[npcs.json] le maitre de recolte '{nid}' doit etre a "
                          f"'{sellers.get('rank_1_location')}', pas '{npcs[nid].get('location')}'")
    return errors


def validate_tool_slots(db: Path) -> list:
    """Emplacements d'outil equipe (0.20.33, systems/professions.json tools.slots) : la liste contient
    exactement les types de by_profession, sans doublon, et chaque type a ses outils tool_<type>_r<n>.
    L'ordre = item_instances.slot_index (migration back 131_tool_slots.sql, verifie aussi par economy au
    demarrage). wear_enabled et auto_equip_on_acquire sont des booleens (lus par economy)."""
    errors = []
    pd = _profession_data(db)
    tools_cfg = pd["prof"].get("tools", {})
    slots = tools_cfg.get("slots")
    by_prof = tools_cfg.get("by_profession", {})
    if not isinstance(slots, list) or not all(isinstance(t, str) and t for t in slots):
        return ["[professions.json] tools.slots absent ou mal forme (liste des types d'outil, ordre des emplacements)"]
    if len(set(slots)) != len(slots):
        errors.append(f"[professions.json] tools.slots contient un doublon : {slots}")
    # 2026-11-25 : un emplacement = un metier, les quinze. Plus aucun type hors metier (le
    # Necessaire d'artisan generique et son bloc tools.crafting_kit ont ete supprimes).
    want = set(by_prof.values())
    if set(slots) != want:
        errors.append(f"[professions.json] tools.slots {sorted(set(slots))} doit contenir exactement les "
                      f"types de tools.by_profession {sorted(want)}")
    # 2026-12-18 (chantier peche-artisans) : l'outil d'un metier de TRANSFORMATION (kind processing)
    # est facultatif, il se fabrique dans un lot distinct (25 outils sur cinq rangs) ; tant que ce lot
    # n'existe pas, le metier n'a pas de ligne by_profession et economy le fait travailler sans outil
    # (outil absent = metier sans outil, ProfessionRules::load_strict). Les autres metiers en ont un.
    processing = {p["id"] for p in pd["prof"].get("professions", []) if p.get("kind") == "processing"}
    missing = sorted(set(pd["prof_ids"]) - set(by_prof) - processing)
    if missing:
        errors.append(f"[professions.json] tools.by_profession ne couvre pas {missing} : chaque metier de "
                      f"recolte et d'artisanat a son outil")
    # Un type d'outil existant garde son index (item_instances.slot_index, migrations 131, 153
    # puis 168_outils_fabrication.sql, 154 sur sa branche d'origine) : les six premiers emplacements ne bougent jamais, l'index 6
    # est passe de artisan_kit a chisel (meme emplacement, outil du Sculpteur d'os), et un nouveau
    # type s'ajoute EN FIN de liste.
    # 15 a 19 : outils des metiers de transformation, reserves par la migration back 206 (dans l'ordre
    # carpenter, smelter, distiller, fishmonger, butcher) ; la data les ajoute avec leur lot d'outils.
    frozen = ['pickaxe', 'axe', 'sickle', 'fishing_rod', 'satchel', 'lantern', 'chisel', 'paring_knife', 'mortar', 'cleaver', 'mash_paddle', 'quill', 'grooming_brush', 'rune_stylus', 'loupe',
              'saw', 'crucible', 'alembic', 'fillet_knife', 'butcher_knife']
    if slots[:len(frozen)] != frozen[:len(slots)]:
        errors.append(f"[professions.json] tools.slots {slots} : l'ordre fige par les migrations back est "
                      f"{frozen} (un type nouveau s'ajoute EN FIN de liste)")
    # Sous-stats (tools.substats.pools) : un type de pool doit etre un emplacement d'outil.
    pools = tools_cfg.get("substats", {}).get("pools", {})
    stats = tools_cfg.get("substats", {}).get("stats", {})
    for ptype, ids in pools.items():
        if ptype.startswith("_"):
            continue
        if ptype not in slots:
            errors.append(f"[professions.json] tools.substats.pools.{ptype} : pas un emplacement d'outil")
        for sid in ids if isinstance(ids, list) else []:
            if sid not in stats:
                errors.append(f"[professions.json] tools.substats.pools.{ptype} : sous-stat inconnue '{sid}'")
    tool_types = {it.get("tool_type") for it in pd["new_items"].values() if it.get("kind") == "tool"}
    for t in slots:
        if t not in tool_types:
            errors.append(f"[professions.json] tools.slots : aucun outil (kind tool) de type '{t}'")
    for key in ("wear_enabled", "auto_equip_on_acquire"):
        if not isinstance(tools_cfg.get(key), bool):
            errors.append(f"[professions.json] tools.{key} doit etre un booleen")
    return errors


def validate_arena_token_shop(db: Path, all_item_ids: set) -> list:
    """Les boutiques de jetons de l'arène, de la Tour et de la guilde partagent le même moteur."""
    errors = _validate_token_shop(db, all_item_ids, "arena_token_shop", "arena_tokens")
    errors += _validate_token_shop(db, all_item_ids, "tower_token_shop", "tower_tokens")
    errors += _validate_token_shop(db, all_item_ids, "guild_token_shop", "guild_tokens")
    guild = db / "systems" / "guild_token_shop.json"
    if guild.exists():
        catalog = load_json(guild)
        for offer in catalog.get("offers", []):
            if offer.get("kind") == "item" and not _is_pos_int(offer.get("weekly_cap", 0)):
                errors.append(f"[guild_token_shop] {offer.get('id')} : plafond hebdomadaire requis")
        for c in load_json(db / "ui" / "cosmetics.json").get("cosmetics", []):
            if c.get("acquisition") == "guild_token_shop" and not any(
                    o.get("kind") == "cosmetic" and o.get("grant_id") == c["id"] for o in catalog["offers"]):
                errors.append(f"[guild_token_shop] {c['id']} : apparence absente du catalogue")
    arena = db / "systems" / "arena_token_shop.json"
    if arena.exists():
        for o in load_json(arena).get("offers", []):
            if str(o.get("grant_id", "")).startswith("key_tower_"):
                errors.append(f"[arena_token_shop] {o.get('id')} : une cle de la Tour ne se vend jamais en jetons "
                              "d'arene (systems/tower_token_shop.json seulement)")
    errors += _validate_tower_key_prices(db)
    return errors


def _validate_tower_key_prices(db: Path) -> list:
    """Prix d'une cle de palier = jetons de la montee de 20 etages qui y mene (tower_token_shop.json
    _meta.key_price_rule) : tower_tokens_per_floor x somme des paliers P, P-5, P-10, P-15 (>= tier)."""
    shop_p, tower_p = db / "systems" / "tower_token_shop.json", db / "systems" / "tower.json"
    if not shop_p.exists() or not tower_p.exists():
        return []
    tower = load_json(tower_p)
    keys = tower.get("keys", {})
    tier, prefix = keys.get("tier_size", 5), keys.get("item_prefix", "key_tower_floor_")
    per = tower.get("rewards", {}).get("palier_chest", {}).get("tower_tokens_per_floor", 0)
    errors = []
    for o in load_json(shop_p).get("offers", []):
        gid = str(o.get("grant_id", ""))
        if not gid.startswith(prefix):
            continue
        try:
            floor = int(gid[len(prefix):])
        except ValueError:
            continue
        expected = per * sum(f for f in range(floor, floor - 4 * tier, -tier) if f >= tier)
        if o.get("price") != expected:
            errors.append(f"[tower_token_shop] {o.get('id')} : prix {o.get('price')!r}, la regle donne {expected} "
                          f"(jetons de la montee de 20 etages jusqu'a l'etage {floor})")
    return errors


def _validate_token_shop(db: Path, all_item_ids: set, name: str, currency: str) -> list:
    errors = []
    path = db / "systems" / f"{name}.json"
    tag = f"[{name}]"
    if not path.exists():
        return errors
    shop = load_json(path)
    if shop.get("currency") != currency:
        errors.append(f"{tag} currency={shop.get('currency')!r} : {currency} attendu")
    emotes = {e["id"] for e in load_json(db / "ui" / "emotes.json").get("emotes", [])}
    cosmetics = {c["id"] for c in load_json(db / "ui" / "cosmetics.json").get("cosmetics", [])}
    # Les objets des metiers (Braises, parchemins...) vivent dans profession_recipes.json new_items.
    pr = db / "items" / "profession_recipes.json"
    if pr.exists():
        all_item_ids = set(all_item_ids) | {i["id"] for i in load_json(pr).get("new_items", []) if "id" in i}
    cats = set(shop.get("categories", {}))
    seen = set()
    for o in shop.get("offers", []):
        oid = o.get("id", "")
        if oid in seen:
            errors.append(f"{tag} offre en double '{oid}'")
        seen.add(oid)
        kind, gid = o.get("kind"), o.get("grant_id", "")
        known = {"item": all_item_ids, "emote": emotes, "cosmetic": cosmetics}.get(kind)
        if known is None:
            errors.append(f"{tag} {oid} : kind '{kind}' inconnu (item|emote|cosmetic)")
        elif gid not in known:
            errors.append(f"{tag} {oid} : {kind} '{gid}' introuvable")
        if not _is_pos_int(o.get("price")):
            errors.append(f"{tag} {oid} : price doit etre un entier > 0")
        if kind == "item" and not _is_pos_int(o.get("quantity")):
            errors.append(f"{tag} {oid} : quantity doit etre un entier > 0")
        if not _is_nonneg_int(o.get("weekly_cap", 0)) or not _is_nonneg_int(o.get("min_level", 0)):
            errors.append(f"{tag} {oid} : weekly_cap / min_level doivent etre des entiers >= 0")
        if o.get("category") not in cats:
            errors.append(f"{tag} {oid} : categorie '{o.get('category')}' inconnue")
        if kind == "item" and o.get("category") == "progress" and not o.get("weekly_cap"):
            errors.append(f"{tag} {oid} : un objet de progression doit avoir un weekly_cap")
        if kind == "item" and any(gid.endswith(sfx) for sfx in ("_rank_3", "_rank_4", "_rank_5", "_r3", "_r4", "_r5")):
            errors.append(f"{tag} {oid} : '{gid}' est de rang 3+, regle volume-jamais-puissance")
    if not _is_pos_int(shop.get("max_lots_per_purchase")):
        errors.append(f"{tag} max_lots_per_purchase doit etre un entier > 0")
    return errors


# ---------------------------------------------------------------------------
# 12x. Parchemins d'emote (decision Charleston 2026-10-23). Une emote premium = un
# parchemin genere (scripts/gen_emote_scrolls.py), une seule source des chances
# (items/loot_tables.json emote_scroll_drops). Le serveur (shared/gameplay/
# emote_scrolls.hpp) refuse de charger un bloc dont une source manque : la garde le
# dit avant.
# ---------------------------------------------------------------------------

EMOTE_SCROLL_SOURCES = ("fight", "zone_chest", "fissure_invasion", "rift_chest",
                        "contract_chest_daily", "contract_chest_weekly")


EMOTE_SOURCE_KINDS = ("free", "global", "drop", "harvest", "recipe", "token_shop", "event",
                      "achievement", "pending")


def validate_emote_album(db: Path, emotes_doc: dict, scrolls: list) -> list:
    """Album des emotes (lot 2, 2026-10-30) : serie et source de chaque emote, et la source
    annoncee existe vraiment. Une emote a source precise sort du tirage global
    (global_pool:false) : elle doit donc avoir une source VIVANTE, sinon elle est
    introuvable ; une emote marquee obtainable:false n'en a aucune."""
    errors = []
    series = {s.get("id") for s in emotes_doc.get("series", [])}
    if not series:
        return ["[ui/emotes.json] liste series absente (Album)"]
    for s in emotes_doc.get("series", []):
        if not s.get("name_fr") or not s.get("name_en"):
            errors.append(f"[ui/emotes.json] serie '{s.get('id')}' sans name_fr / name_en")
    scroll_by_emote = {sc.get("emote_id"): sc for sc in scrolls}
    # Ou chaque parchemin peut tomber aujourd'hui.
    live = {}
    lt = load_json(db / "items" / "loot_tables.json")
    for key, drops in lt.get("monster_loot_tables", {}).items():
        if isinstance(drops, list):
            for d in drops:
                live.setdefault(d.get("item_id"), set()).add("drop")
    gn = load_json(db / "world" / "gather_nodes.json")
    for t in gn.get("node_types", {}).values():
        if isinstance(t, dict):
            for rv in t.get("resources_by_rank", {}).values():
                for sec in rv.get("secondary", []):
                    live.setdefault(sec.get("id"), set()).add("harvest")
    for r in load_json(db / "items" / "profession_recipes.json").get("recipes", []):
        live.setdefault(r.get("output_item"), set()).add("recipe")
    shop = {o.get("grant_id") for o in load_json(db / "systems" / "arena_token_shop.json").get("offers", [])
            if o.get("kind") == "emote"}
    for e in emotes_doc.get("emotes", []):
        eid = e.get("id", "?")
        if e.get("series") not in series:
            errors.append(f"[ui/emotes.json] emote '{eid}' : serie '{e.get('series')}' inconnue")
        src = e.get("source")
        if not isinstance(src, dict) or src.get("kind") not in EMOTE_SOURCE_KINDS:
            errors.append(f"[ui/emotes.json] emote '{eid}' : source.kind absent ou inconnu")
            continue
        for lang in ("text_fr", "text_en"):
            txt = src.get(lang, "")
            if not txt:
                errors.append(f"[ui/emotes.json] emote '{eid}' : source.{lang} vide")
            if "—" in txt or "–" in txt:
                errors.append(f"[ui/emotes.json] emote '{eid}' : tiret long dans source.{lang}")
        kind = src["kind"]
        if (kind == "free") != (e.get("tier") == "free"):
            errors.append(f"[ui/emotes.json] emote '{eid}' : source free <=> tier free")
        sc = scroll_by_emote.get(eid)
        sid = "scroll_emote_" + eid
        if sc is not None and (sc.get("global_pool") is False) != (kind != "global"):
            errors.append(f"[emote_scrolls] {sid} : global_pool doit valoir false si et seulement si la "
                          f"source est precise (source.kind '{kind}')")
        where = set(live.get(sid, set()))
        if eid in shop:
            where.add("token_shop")
        obtainable = e.get("obtainable", True) is not False
        if kind in ("drop", "harvest", "recipe", "token_shop"):
            if not obtainable:
                errors.append(f"[ui/emotes.json] emote '{eid}' : source '{kind}' mais obtainable:false")
            elif kind not in where:
                errors.append(f"[ui/emotes.json] emote '{eid}' : annoncee '{kind}' mais aucune source de ce "
                              f"type ne la donne (tables, recolte, recettes, Dargo)")
            elif where - {kind}:
                errors.append(f"[ui/emotes.json] emote '{eid}' : annoncee '{kind}' mais tombe aussi via "
                              f"{sorted(where - {kind})}")
        elif kind in ("event", "achievement", "pending"):
            if obtainable:
                errors.append(f"[ui/emotes.json] emote '{eid}' : source '{kind}' sans moteur en jeu, "
                              f"obtainable:false attendu")
            if where:
                errors.append(f"[ui/emotes.json] emote '{eid}' : obtainable:false mais tombe via {sorted(where)}")
        elif kind == "global" and "drop" in where:
            errors.append(f"[ui/emotes.json] emote '{eid}' : tirage global ET table de butin precise")
    return errors


def validate_emote_scrolls(db: Path) -> list:
    errors = []
    emotes_doc = load_json(db / "ui" / "emotes.json")
    emotes = {e["id"]: e for e in emotes_doc.get("emotes", []) if "id" in e}
    if not isinstance(emotes_doc.get("_meta", {}).get("diamond_sale_enabled"), bool):
        errors.append("[ui/emotes.json] _meta.diamond_sale_enabled doit etre un booleen (vente en diamants)")
    # Vente en diamants : seules ces sources sont vendues (lu par economy et par le client).
    # Jamais une emote liee au compte (scroll:false) ni une emote sans source active.
    kinds = emotes_doc.get("_meta", {}).get("diamond_sale_source_kinds", [])
    if not (isinstance(kinds, list) and all(isinstance(k, str) for k in kinds)):
        errors.append("[ui/emotes.json] _meta.diamond_sale_source_kinds doit etre une liste de chaines")
        kinds = []
    if emotes_doc.get("_meta", {}).get("diamond_sale_enabled") is True and not kinds:
        errors.append("[ui/emotes.json] vente en diamants ouverte sans diamond_sale_source_kinds : rien a vendre")
    for k in kinds:
        if k in ("free", "achievement", "event", "pending"):
            errors.append(f"[ui/emotes.json] diamond_sale_source_kinds : '{k}' ne peut pas etre vendu en diamants")
    for eid, e in emotes.items():
        if e.get("tier") == "premium" and (e.get("source") or {}).get("kind") in kinds \
                and (e.get("scroll", True) is False or e.get("obtainable", True) is False):
            errors.append(f"[ui/emotes.json] emote '{eid}' : vendue en diamants mais liee au compte ou non obtenable")
    path = db / "items" / "emote_scrolls.json"
    if not path.exists():
        return errors + ["[emote_scrolls] items/emote_scrolls.json absent (python scripts/gen_emote_scrolls.py)"]
    scrolls = load_json(path).get("emote_scrolls", [])
    block = load_json(db / "items" / "loot_tables.json").get("emote_scroll_drops")
    if not isinstance(block, dict):
        return errors + ["[loot_tables] emote_scroll_drops absent"]
    chances = block.get("chance_by_source", {})
    for src in EMOTE_SCROLL_SOURCES:
        v = chances.get(src)
        if not (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1):
            errors.append(f"[loot_tables.emote_scroll_drops] chance_by_source.{src}={v} hors de [0, 1] ou absente")
    for src in chances:
        if not src.startswith("_") and src not in EMOTE_SCROLL_SOURCES:
            errors.append(f"[loot_tables.emote_scroll_drops] source inconnue '{src}' (connues : {', '.join(EMOTE_SCROLL_SOURCES)})")
    weights = block.get("weight_by_rarity", {})
    seen_emotes = set()
    for sc in scrolls:
        sid, eid = sc.get("id", ""), sc.get("emote_id", "")
        eff = sc.get("effect", {})
        if eff.get("type") != "unlock_emote" or eff.get("emote_id") != eid:
            errors.append(f"[emote_scrolls] {sid} : effect doit etre unlock_emote sur '{eid}'")
        if sid != "scroll_emote_" + eid:
            errors.append(f"[emote_scrolls] {sid} : l'id doit etre scroll_emote_{eid}")
        e = emotes.get(eid)
        if e is None:
            errors.append(f"[emote_scrolls] {sid} : emote '{eid}' absente de ui/emotes.json")
        elif e.get("tier") != "premium":
            errors.append(f"[emote_scrolls] {sid} : emote '{eid}' offerte, elle n'a pas de parchemin")
        if eid in seen_emotes:
            errors.append(f"[emote_scrolls] deux parchemins pour l'emote '{eid}'")
        seen_emotes.add(eid)
        w = weights.get(sc.get("rarity"))
        if not (isinstance(w, int) and not isinstance(w, bool) and w > 0):
            errors.append(f"[emote_scrolls] {sid} : rarete '{sc.get('rarity')}' sans poids entier > 0 dans weight_by_rarity")
        if sc.get("tradeable") is not True or sc.get("hdv_listable") is not True:
            errors.append(f"[emote_scrolls] {sid} : un parchemin s'echange et se vend (tradeable, hdv_listable)")
    for eid, e in emotes.items():
        if e.get("tier") == "premium" and e.get("scroll") is not False and eid not in seen_emotes:
            errors.append(f"[emote_scrolls] emote premium '{eid}' sans parchemin (python scripts/gen_emote_scrolls.py)")
        if e.get("scroll") is False and eid in seen_emotes:
            errors.append(f"[emote_scrolls] emote '{eid}' liee au compte (scroll:false) avec un parchemin")
    errors += validate_emote_album(db, emotes_doc, scrolls)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        sys.dont_write_bytecode = True  # pas de __pycache__ laisse dans scripts/
        import gen_emote_scrolls
        gen_emote_scrolls.ROOT = db
        gen_emote_scrolls.EMOTES = db / "ui" / "emotes.json"
        gen_emote_scrolls.LOOT = db / "items" / "loot_tables.json"
        if gen_emote_scrolls.build() != load_json(path):
            errors.append("[emote_scrolls] items/emote_scrolls.json n'est pas a jour (python scripts/gen_emote_scrolls.py)")
    except SystemExit as e:
        errors.append(f"[emote_scrolls] generateur : {e}")
    return errors


# ---------------------------------------------------------------------------
# 13. Single sources of gameplay values (refacto vac_refactor-lot1, 2026-10-14).
# The server reads each of these values from ONE file and refuses to start when
# it is absent (no C++ default). These checks never pin a number: they check
# that the owner carries a usable value and that every mirror kept for the
# client says the same thing.
# ---------------------------------------------------------------------------

ALLOCATABLE_STATS = ("hp", "mp", "atk", "mag", "def")


def _is_pos_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def validate_stat_point_values(db: Path) -> list:
    """config/game.json stats_definition owns the value of one allocated point."""
    errors = []
    game = load_json(db / "config" / "game.json")
    prog = load_json(db / "systems" / "progression.json")
    sd = game.get("stats_definition")
    if not isinstance(sd, dict):
        return ["[game.json] stats_definition absent : le combat et l'economie refusent de demarrer"]
    owner = {}
    for stat in ALLOCATABLE_STATS:
        v = (sd.get(stat) or {}).get("point_value") if isinstance(sd.get(stat), dict) else None
        if not _is_pos_int(v):
            errors.append(f"[game.json] stats_definition.{stat}.point_value absent ou non entier > 0 ({v!r})")
        owner[stat] = v
    alloc = prog.get("stat_allocation", {})
    listed = alloc.get("allocatable_stats")
    if listed is not None and sorted(listed) != sorted(ALLOCATABLE_STATS):
        errors.append(f"[progression.json] stat_allocation.allocatable_stats={listed} : le serveur "
                      f"lit exactement {list(ALLOCATABLE_STATS)}")
    mirror = alloc.get("point_values")
    if isinstance(mirror, dict):
        for stat in ALLOCATABLE_STATS:
            if mirror.get(stat) != owner.get(stat):
                errors.append(f"[progression.json] DERIVE stat_allocation.point_values.{stat}="
                              f"{mirror.get(stat)!r}, source game.json={owner.get(stat)!r}")
    return errors


def _is_nonneg_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def validate_level_grants(db: Path) -> list:
    """systems/progression.json stat_allocation owns the level-up grants."""
    errors = []
    prog = load_json(db / "systems" / "progression.json")
    sa = prog.get("stat_allocation", {})
    keys = ("points_per_level", "skill_points_per_level", "passive_points_per_level", "starting_skill_points")
    for k in keys:
        if not _is_nonneg_int(sa.get(k)):
            errors.append(f"[progression.json] stat_allocation.{k} absent ou non entier >= 0 "
                          f"({sa.get(k)!r}) : economie, quete et personnage refusent de demarrer")
    if errors:
        return errors
    max_level = prog.get("leveling", {}).get("max_level")
    total = sa.get("total_stat_points_at_max_level")
    if isinstance(max_level, int) and total is not None and total != sa["points_per_level"] * (max_level - 1):
        errors.append(f"[progression.json] stat_allocation.total_stat_points_at_max_level={total}, "
                      f"attendu points_per_level x (max_level - 1) = {sa['points_per_level'] * (max_level - 1)}")
    gc = load_json(db / "config" / "game.json").get("game_constants", {})
    for mirror, owner in (("stat_points_per_level", "points_per_level"),
                          ("skill_points_per_level", "skill_points_per_level")):
        if mirror in gc and gc[mirror] != sa[owner]:
            errors.append(f"[game.json] DERIVE game_constants.{mirror}={gc[mirror]!r}, "
                          f"source progression.json stat_allocation.{owner}={sa[owner]!r}")
    sp = load_json(db / "config" / "skill_system.json").get("skill_points", {})
    for mirror, owner in (("points_per_level", "skill_points_per_level"),
                          ("starting_points", "starting_skill_points")):
        if mirror in sp and sp[mirror] != sa[owner]:
            errors.append(f"[skill_system.json] DERIVE skill_points.{mirror}={sp[mirror]!r}, "
                          f"source progression.json stat_allocation.{owner}={sa[owner]!r}")
    top = sp.get("max_player_level")
    if "total_points_available" in sp and isinstance(top, int):
        expected = sa["starting_skill_points"] + sa["skill_points_per_level"] * (top - 1)
        if sp["total_points_available"] != expected:
            errors.append(f"[skill_system.json] skill_points.total_points_available="
                          f"{sp['total_points_available']}, attendu {expected} (depart + par niveau x {top - 1})")
    return errors


ITEM_RARITIES = ("common", "uncommon", "rare", "epic", "legendary")


def validate_rarity_power(db: Path) -> list:
    """items/equipment_scaling.json rarity_system.rarities.<r>.power_mult owns the item power."""
    errors = []
    rarities = load_json(db / "items" / "equipment_scaling.json").get("rarity_system", {}).get("rarities")
    if not isinstance(rarities, dict):
        return ["[equipment_scaling.json] rarity_system.rarities absent : l'economie refuse de demarrer"]
    for r in ITEM_RARITIES:
        if r not in rarities:
            errors.append(f"[equipment_scaling.json] rarete '{r}' absente de rarity_system.rarities "
                          f"(le serveur exige les cinq)")
    power = {}
    for r, entry in rarities.items():
        if r.startswith("_"):
            continue
        v = entry.get("power_mult") if isinstance(entry, dict) else None
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            errors.append(f"[equipment_scaling.json] rarity_system.rarities.{r}.power_mult absent "
                          f"ou <= 0 ({v!r}) : le fichier est refuse")
            continue
        power[r] = v
    ordered = [(r, power[r]) for r in ITEM_RARITIES if r in power]
    for (lo, a), (hi, b) in zip(ordered, ordered[1:]):
        if b < a:
            errors.append(f"[equipment_scaling.json] power_mult de '{hi}' ({b}) inferieur a celui de "
                          f"'{lo}' ({a}) : une rarete superieure ne peut pas valoir moins")
    return errors


def validate_star_roll_weights(db: Path) -> list:
    """entities/monster_variants.json star_system.roll_weights owns the pack star draw."""
    errors = []
    w = load_json(db / "entities" / "monster_variants.json").get("star_system", {}).get("roll_weights")
    ok = (isinstance(w, list) and len(w) == 6
          and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in w)
          and sum(w) > 0)
    if not ok:
        return [f"[monster_variants.json] star_system.roll_weights={w!r} : 6 poids >= 0 de somme > 0 "
                f"attendus (etoiles 0..5), sinon presence refuse de demarrer"]
    mirror = load_json(db / "config" / "game.json").get("spawner", {}).get("star_roll_weights")
    if mirror is not None and [float(x) for x in mirror] != [float(x) for x in w]:
        errors.append(f"[game.json] DERIVE spawner.star_roll_weights={mirror}, "
                      f"source monster_variants.json star_system.roll_weights={w}")
    tiers = load_json(db / "systems" / "encounter_stars.json").get("star_tiers", {})
    for s in range(6):
        if str(s) not in tiers:
            errors.append(f"[encounter_stars.json] star_tiers.{s} absent : presence refuse de demarrer "
                          f"(plus de table de repli C++)")
    return errors


def validate_respawn_seconds(db: Path) -> list:
    """config/game.json spawner.respawn_seconds owns the world monster respawn delay (2026-11-08).

    Same rule as presence (services/presence/src/world/respawn_window.hpp): two windows
    world / dungeon_and_scripted, whole seconds, 0 <= min <= max <= 86400, else presence
    refuses to start. The removed duplicates must not come back.
    """
    errors = []
    spawner = load_json(db / "config" / "game.json").get("spawner", {})
    block = spawner.get("respawn_seconds")
    if not isinstance(block, dict):
        return ["[game.json] spawner.respawn_seconds absent : presence refuse de demarrer"]
    for key in ("world", "dungeon_and_scripted"):
        w = block.get(key)
        mn = w.get("min") if isinstance(w, dict) else None
        mx = w.get("max") if isinstance(w, dict) else None
        if not (_is_nonneg_int(mn) and _is_nonneg_int(mx) and mn <= mx <= 86400):
            errors.append(f"[game.json] spawner.respawn_seconds.{key}={w!r} : {{min, max}} entiers, "
                          f"0 <= min <= max <= 86400 attendus, sinon presence refuse de demarrer")
    for dead in ("respawn_time_min", "respawn_time_max"):
        if dead in spawner:
            errors.append(f"[game.json] spawner.{dead} : doublon retire le 2026-11-08, "
                          f"la source unique est spawner.respawn_seconds")
    for z in load_json(db / "world" / "zones.json").get("zones", []):
        if isinstance(z.get("spawn_config"), dict) and "respawn_delay_ms" in z["spawn_config"]:
            errors.append(f"[zones.json] {z.get('id')}.spawn_config.respawn_delay_ms : aucun lecteur, "
                          f"la source unique est game.json spawner.respawn_seconds")
    return errors


def validate_respec_cost(db: Path) -> list:
    """systems/economy.json gold_sinks.respec owns the stat / skill / passive reset price."""
    r = load_json(db / "systems" / "economy.json").get("gold_sinks", {}).get("respec")
    if not isinstance(r, dict):
        return ["[economy.json] gold_sinks.respec absent : les trois resets sont fermes"]
    errors = []
    for k in ("free_until_level", "gold_per_level_above"):
        if not _is_nonneg_int(r.get(k)):
            errors.append(f"[economy.json] gold_sinks.respec.{k} absent ou non entier >= 0 ({r.get(k)!r}) : "
                          f"les trois resets sont fermes")
    for dead in ("base_cost",):
        if dead in r:
            errors.append(f"[economy.json] gold_sinks.respec.{dead} est revenu : la regle est par niveau "
                          f"(free_until_level / gold_per_level_above), pas par nombre de resets")
    return errors


def validate_build_pages(db: Path) -> list:
    """systems/build_pages.json owns the build page prices and the switch cooldown (economy)."""
    path = db / "systems" / "build_pages.json"
    if not path.exists():
        return ["[build_pages.json] absent : les pages de build sont fermees"]
    d = load_json(path)
    errors = []
    max_pages, free_pages = d.get("max_pages"), d.get("free_pages")
    if not (isinstance(max_pages, int) and 1 <= max_pages <= 5):
        errors.append(f"[build_pages.json] max_pages doit etre un entier de 1 a 5 ({max_pages!r}) : "
                      f"la base refuse page_index hors de 0..4")
        return errors
    if not (isinstance(free_pages, int) and 1 <= free_pages <= max_pages):
        errors.append(f"[build_pages.json] free_pages doit etre un entier de 1 a max_pages ({free_pages!r})")
        return errors
    for k in ("switch_cooldown_seconds", "name_max_length"):
        if not _is_nonneg_int(d.get(k)):
            errors.append(f"[build_pages.json] {k} absent ou non entier >= 0 ({d.get(k)!r})")
    if not isinstance(d.get("gold_option_enabled"), bool):
        errors.append("[build_pages.json] gold_option_enabled doit etre un booleen")
    gold_option = d.get("gold_option_enabled") is True
    by_page = {}
    for e in d.get("pages", []):
        p = e.get("page")
        if not isinstance(p, int) or p <= free_pages or p > max_pages:
            errors.append(f"[build_pages.json] page {p!r} hors de {free_pages + 1}..{max_pages}")
            continue
        if p in by_page:
            errors.append(f"[build_pages.json] page {p} en double")
        by_page[p] = e
        for k in ("gold", "diamonds", "gold_option"):
            if k in e and not (isinstance(e[k], int) and e[k] > 0):
                errors.append(f"[build_pages.json] page {p}.{k} doit etre un entier > 0 ({e[k]!r})")
        if not ("gold" in e or "diamonds" in e or (gold_option and "gold_option" in e)):
            errors.append(f"[build_pages.json] page {p} sans prix actif : elle ne s'achete pas")
    for p in range(free_pages + 1, max_pages + 1):
        if p not in by_page:
            errors.append(f"[build_pages.json] page {p} sans entree de prix")
    return errors


def validate_daily_rewards(db: Path, all_item_ids: set) -> list:
    """systems/daily_rewards.json (cadeaux quotidiens, economy) : cases 1..28, paliers croissants,
    objets connus, raretes d'empreinte existantes, grants de types connus."""
    path = db / "systems" / "daily_rewards.json"
    if not path.exists():
        return []  # absent = cadeaux fermes (economy repond SERVICE_UNAVAILABLE)
    d = load_json(path)
    errors = []
    traces = load_json(db / "items" / "consumables.json").get("familiar_traces", [])
    rarities = {t.get("trace_rarity") for t in traces if not t.get("quest_step_only")}
    known = {"gold", "item", "item_choice", "diamonds", "familiar_imprint"}

    def check_grants(where, grants):
        if not isinstance(grants, list) or not grants:
            errors.append(f"[daily_rewards.json] {where} : grants vide ou absent")
            return
        for g in grants:
            t = g.get("type")
            if t not in known:
                errors.append(f"[daily_rewards.json] {where} : type inconnu {t!r}")
            elif t in ("gold", "diamonds"):
                if not (isinstance(g.get("amount"), int) and g["amount"] > 0):
                    errors.append(f"[daily_rewards.json] {where} : {t}.amount doit etre un entier > 0")
            elif t == "item":
                if g.get("item_id") not in all_item_ids:
                    errors.append(f"[daily_rewards.json] {where} : objet inconnu {g.get('item_id')!r}")
                if not (isinstance(g.get("quantity"), int) and g["quantity"] > 0):
                    errors.append(f"[daily_rewards.json] {where} : quantity doit etre un entier > 0")
            elif t == "item_choice":
                ids = g.get("item_ids")
                if not isinstance(ids, list) or not ids:
                    errors.append(f"[daily_rewards.json] {where} : item_ids vide")
                else:
                    for i in ids:
                        if i not in all_item_ids:
                            errors.append(f"[daily_rewards.json] {where} : objet inconnu {i!r}")
                if not (isinstance(g.get("quantity"), int) and g["quantity"] > 0):
                    errors.append(f"[daily_rewards.json] {where} : quantity doit etre un entier > 0")
            elif t == "familiar_imprint":
                if g.get("rarity") not in rarities:
                    errors.append(f"[daily_rewards.json] {where} : aucune empreinte de rarete {g.get('rarity')!r}")

    cal = d.get("calendar", {})
    n = cal.get("days")
    if n != 28:
        errors.append(f"[daily_rewards.json] calendar.days doit valoir 28 ({n!r})")
    tables = [("default", cal.get("default", []))] + [(k, v) for k, v in (cal.get("overrides") or {}).items()]
    for name, table in tables:
        days = [e.get("day") for e in table]
        if days != list(range(1, 29)):
            errors.append(f"[daily_rewards.json] calendar.{name} : les cases doivent etre 1..28 dans l'ordre")
        for e in table:
            check_grants(f"calendar.{name} case {e.get('day')}", e.get("grants"))
    prev = 0
    for i, t in enumerate(d.get("playtime", {}).get("tiers", []), start=1):
        if t.get("tier") != i or not (isinstance(t.get("minutes"), int) and t["minutes"] > prev):
            errors.append(f"[daily_rewards.json] playtime.tiers[{i}] : tier {i} et minutes croissantes attendus")
        prev = t.get("minutes") if isinstance(t.get("minutes"), int) else prev
        check_grants(f"playtime palier {t.get('tier')}", t.get("grants"))
    r = d.get("reset", {})
    if not (isinstance(r.get("hour"), int) and 0 <= r["hour"] <= 23) or not r.get("timezone"):
        errors.append("[daily_rewards.json] reset.hour (0..23) et reset.timezone requis")
    return errors


def validate_koro_equipment(db: Path) -> list:
    """systems/koro.json equipment owns the number of Koro cards and their unlock levels."""
    eq = load_json(db / "systems" / "koro.json").get("equipment")
    if not isinstance(eq, dict):
        return ["[koro.json] equipment absent : le combat refuse de demarrer, l'economie ferme les cartes"]
    errors = []
    n = eq.get("max_equipped")
    if not _is_pos_int(n):
        return [f"[koro.json] equipment.max_equipped={n!r} : entier >= 1 attendu"]
    levels = eq.get("slot_unlock_levels")
    if (not isinstance(levels, list) or len(levels) != n
            or not all(_is_pos_int(v) for v in levels)
            or any(b <= a for a, b in zip(levels, levels[1:]))):
        errors.append(f"[koro.json] equipment.slot_unlock_levels={levels!r} : {n} niveaux >= 1 strictement "
                      f"croissants attendus (un par emplacement)")
    cards_meta = load_json(db / "items" / "koro_cards.json").get("_meta", {})
    if "max_equipped" in cards_meta and cards_meta["max_equipped"] != n:
        errors.append(f"[koro_cards.json] DERIVE _meta.max_equipped={cards_meta['max_equipped']}, "
                      f"source koro.json equipment.max_equipped={n} (relancer generate_koro_catalog.py)")
    return errors


def validate_guild_rules(db: Path) -> list:
    """guild/levels.json owns the capacity by level, systems/guilds.json the creation cost."""
    errors = []
    gcfg = load_json(db / "guild" / "config.json")
    levels = load_json(db / "guild" / "levels.json").get("levels", [])
    max_level = gcfg.get("max_level")
    capacity = {}
    for row in levels:
        lvl, cap = row.get("level"), row.get("max_members")
        if not _is_pos_int(cap):
            errors.append(f"[guild/levels.json] niveau {lvl} : max_members={cap!r}, entier >= 1 attendu "
                          f"(capacite de la guilde a ce niveau)")
            continue
        capacity[lvl] = cap
    for lvl in sorted(capacity):
        if lvl - 1 in capacity and capacity[lvl] < capacity[lvl - 1]:
            errors.append(f"[guild/levels.json] la capacite baisse au niveau {lvl} "
                          f"({capacity[lvl - 1]} -> {capacity[lvl]}) : une guilde qui monte perdrait des places")
    guilds = load_json(db / "systems" / "guilds.json")
    cfg = guilds.get("config", {})
    cost = cfg.get("creation_cost")
    if not _is_nonneg_int(cost):
        errors.append(f"[guilds.json] config.creation_cost={cost!r} : entier >= 0 attendu, sinon le service "
                      f"de guilde refuse de demarrer")
    for dead in ("base_max_members",):
        if dead in cfg:
            errors.append(f"[guilds.json] config.{dead} est revenu : la capacite suit le niveau (guild/levels.json)")
    if "max_guild_level" in cfg and cfg["max_guild_level"] != max_level:
        errors.append(f"[guilds.json] DERIVE config.max_guild_level={cfg['max_guild_level']}, "
                      f"source guild/config.json max_level={max_level}")
    for key, row in guilds.get("level_data", {}).items():
        if key.startswith("_") or not isinstance(row, dict) or "max_members" not in row:
            continue
        lvl = int(key)
        if capacity.get(lvl) != row["max_members"]:
            errors.append(f"[guilds.json] DERIVE level_data.{key}.max_members={row['max_members']}, "
                          f"source guild/levels.json={capacity.get(lvl)!r}")
    eco = load_json(db / "systems" / "economy.json").get("gold_sinks", {}).get("guild", {})
    if "creation_cost" in eco and eco["creation_cost"] != cost:
        errors.append(f"[economy.json] DERIVE gold_sinks.guild.creation_cost={eco['creation_cost']}, "
                      f"source guilds.json config.creation_cost={cost!r}")
    return errors


def validate_party_size(db: Path) -> list:
    """config/game.json game_constants.max_party_size owns the party / team size."""
    n = load_json(db / "config" / "game.json").get("game_constants", {}).get("max_party_size")
    if not _is_pos_int(n):
        return [f"[game.json] game_constants.max_party_size={n!r} : entier >= 1 attendu, sinon groupe, "
                f"combat, presence, pvp et donjon refusent de demarrer"]
    errors = []
    access = load_json(db / "systems" / "tower.json").get("access", {})
    for k in ("max_allies", "max_players"):
        v = access.get(k)
        if v is not None and (not _is_pos_int(v) or v > n):
            errors.append(f"[tower.json] access.{k}={v!r} : entier entre 1 et max_party_size={n} attendu "
                          f"(le service de donjon refuse la tour sinon)")
    return errors


STAT_CAPS = [  # (category, stat, max allowed) — read by shared/gameplay/stat_caps.hpp
    ("offensive", "crit", 100), ("offensive", "crit_dmg", 1000), ("offensive", "damage_percent", 1000),
    ("offensive", "double_hit_chance", 100), ("offensive", "triple_hit_chance", 100),
    ("offensive", "armor_pen", 100), ("offensive", "magic_pen", 100), ("offensive", "debuff_duration", 1000),
    ("offensive", "shield_pierce", 100), ("defensive", "damage_reduction", 100),
    ("defensive", "block_chance", 100), ("defensive", "parry_chance", 100), ("defensive", "effect_resist", 100),
    ("defensive", "tenacity", 100), ("precision", "flee", 100), ("support", "healing_received", 1000),
    ("special", "lifesteal", 100), ("special", "spell_vamp", 100), ("special", "reflect", 100),
    ("special", "thorns", 100),
    ("special", "cast_speed", 100), ("special", "cooldown_reduction", 100),
]
BUFF_DURATION_TYPES = ("buff", "hot", "immunity", "shield")


def validate_stat_caps(db: Path) -> list:
    """stats/definitions.json owns every stat cap; combat and economy refuse to start without them."""
    errors = []
    defs = load_json(db / "stats" / "definitions.json")
    stats = defs.get("stats", {})
    for cat, stat, hi in STAT_CAPS:
        v = (stats.get(cat, {}).get(stat) or {}).get("cap")
        if not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= hi):
            errors.append(f"[definitions.json] stats.{cat}.{stat}.cap absent ou hors [0, {hi}] ({v!r})")
    refl = stats.get("special", {}).get("reflect") or {}
    if not (isinstance(refl.get("cap_permanent"), int) and isinstance(refl.get("cap"), int)
            and 0 <= refl["cap_permanent"] <= refl["cap"]):
        errors.append(f"[definitions.json] stats.special.reflect.cap_permanent absent ou > cap "
                      f"({refl.get('cap_permanent')!r} / {refl.get('cap')!r})")
    asp = (stats.get("offensive", {}).get("attack_speed") or {}).get("cap")
    if not (isinstance(asp, (int, float)) and 1 <= asp <= 10):
        errors.append(f"[definitions.json] stats.offensive.attack_speed.cap absent ou hors [1, 10] ({asp!r})")
    by = (stats.get("support", {}).get("buff_duration") or {}).get("cap_by_effect_type")
    if not isinstance(by, dict):
        errors.append("[definitions.json] stats.support.buff_duration.cap_by_effect_type absent")
        by = {}
    for t in BUFF_DURATION_TYPES:
        if not (isinstance(by.get(t), int) and 0 <= by[t] <= 1000):
            errors.append(f"[definitions.json] buff_duration.cap_by_effect_type.{t} absent ou invalide ({by.get(t)!r})")
    af = defs.get("effect_system", {}).get("apply_formula", {})
    lo, hi = af.get("apply_chance_min"), af.get("apply_chance_max")
    if not (isinstance(lo, int) and isinstance(hi, int) and 0 <= lo <= hi <= 100):
        errors.append(f"[definitions.json] effect_system.apply_formula.apply_chance_min/max invalides ({lo!r}, {hi!r})")
    md = defs.get("effect_system", {}).get("duration_formula", {}).get("minimum_duration")
    if not (isinstance(md, (int, float)) and 0 <= md <= 10):
        errors.append(f"[definitions.json] effect_system.duration_formula.minimum_duration invalide ({md!r})")
    # Display unit of every stat (client: ItemStats.is_percent_stat). "percent" = the value IS a
    # percentage (+5 crit_dmg reads "+5 %"), "flat" = raw value. One owner, no client list.
    for cat, entries in stats.items():
        for sid, e in (entries or {}).items():
            if isinstance(e, dict) and e.get("unit") not in ("percent", "flat"):
                errors.append(f"[definitions.json] stats.{cat}.{sid}.unit absent ou invalide ({e.get('unit')!r}), attendu percent|flat")
    # Block reduction (0.23.38): `default` = the reduction of every combatant, `cap` bounds it with
    # its bonuses. Both are read by combat (stat_caps.hpp), which refuses to start without them.
    br = stats.get("defensive", {}).get("block_reduction") or {}
    if not (isinstance(br.get("default"), int) and isinstance(br.get("cap"), int)
            and 0 <= br["default"] <= br["cap"] <= 100):
        errors.append(f"[definitions.json] stats.defensive.block_reduction.default/cap invalides "
                      f"({br.get('default')!r} / {br.get('cap')!r}), attendu 0 <= default <= cap <= 100")
    clamp = (stats.get("precision", {}).get("hit") or {}).get("clamp", {})
    if not (isinstance(clamp.get("min"), int) and isinstance(clamp.get("max"), int)
            and 0 <= clamp["min"] <= clamp["max"] <= 100):
        errors.append(f"[definitions.json] stats.precision.hit.clamp invalide ({clamp!r})")

    # No permanent immunity: an immunity extended by the buff duration cap must end before
    # the skill comes back (owner, 2026-10-14).
    imm_cap = by.get("immunity") if isinstance(by.get("immunity"), int) else 0
    effects = load_json(db / "stats" / "status_effects.json").get("effects", {})
    immunity_ids = {k for k in effects.get("immunity", {}) if not k.startswith("_")}
    def skill_dicts(node):
        if isinstance(node, dict):
            if "id" in node and isinstance(node.get("effects"), list):
                yield node
            for v in node.values():
                yield from skill_dicts(v)
        elif isinstance(node, list):
            for v in node:
                yield from skill_dicts(v)

    for path in sorted((db / "classes").glob("*/*skills*.json")) + sorted((db / "skills").glob("*.json")):
        for sk in skill_dicts(load_json(path)):
            if not isinstance(sk.get("cooldown"), (int, float)):
                continue
            cd = float(sk["cooldown"])
            max_lv = sk.get("max_level", 1) if isinstance(sk.get("max_level"), int) else 1
            for eff in sk.get("effects", []) or []:
                if not isinstance(eff, dict):
                    continue
                eid = eff.get("stat") or eff.get("status") or eff.get("effect_id") or eff.get("id")
                if eid not in immunity_ids or not isinstance(eff.get("duration"), (int, float)):
                    continue
                dur = float(eff["duration"]) + float(eff.get("duration_per_level", 0) or 0) * (max_lv - 1)
                longest = dur * (1 + imm_cap / 100)
                if cd > 0 and longest >= cd:
                    errors.append(f"[{path.relative_to(db).as_posix()}] {sk.get('id')} : {eid} {dur:g} s "
                                  f"x {1 + imm_cap / 100:g} (duree des buffs max) = {longest:g} s >= recharge "
                                  f"{cd:g} s : immunite permanente")
    return errors


GCD_KEYS = (("gcd_duration", 0.1), ("familiar_gcd_duration", 0.1), ("monster_gcd_duration", 0.1),
            ("monster_gcd_jitter", 0.0), ("monster_first_gcd_jitter", 0.0), ("monster_first_gcd_bonus", 0.0))


def validate_gcd(db: Path) -> list:
    """config/combat.json settings owns every GCD; the combat service refuses to start without them."""
    s = load_json(db / "config" / "combat.json").get("settings", {})
    errors = []
    for key, lo in GCD_KEYS:
        v = s.get(key)
        if not (isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= 30):
            errors.append(f"[combat.json] settings.{key} absent ou hors [{lo}, 30] secondes ({v!r})")
    return errors


def validate_combat_mirrors(db: Path) -> list:
    """config/combat.json keeps a few values the client reads; each must equal its owner."""
    combat = load_json(db / "config" / "combat.json")
    defs = load_json(db / "stats" / "definitions.json")
    mirror = combat.get("settings", {}).get("damage", {}).get("damage_reduction_cap")
    owner = defs.get("stats", {}).get("defensive", {}).get("damage_reduction", {}).get("cap")
    if mirror != owner:
        return [f"[combat.json] DERIVE settings.damage.damage_reduction_cap={mirror!r}, "
                f"source definitions.json defensive.damage_reduction.cap={owner!r}"]
    return []


def validate_social_limits(db: Path) -> list:
    """systems/social.json owns the friend / block limits; the social service refuses to start without them."""
    social = load_json(db / "systems" / "social.json")
    errors = []
    for section, key in (("friends", "max_friends"), ("block_ignore", "max_blocked")):
        v = social.get(section, {}).get(key)
        if not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 10000):
            errors.append(f"[social.json] {section}.{key} absent ou hors [1, 10000] ({v!r})")
    return errors


SINGLE_SOURCE_CHECKS = [
    validate_stat_point_values,
    validate_level_grants,
    validate_rarity_power,
    validate_star_roll_weights,
    validate_respawn_seconds,
    validate_respec_cost,
    validate_koro_equipment,
    validate_guild_rules,
    validate_party_size,
    validate_stat_caps,
    validate_gcd,
    validate_combat_mirrors,
    validate_social_limits,
]


def validate_single_sources(db: Path) -> list:
    errors = []
    for check in SINGLE_SOURCE_CHECKS:
        try:
            errors.extend(check(db))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            errors.append(f"[{check.__name__}] lecture impossible : {e!r}")
    return errors


def validate_status_duration_rule(db: Path) -> list:
    """Durations of the status effects player skills apply (Charleston 2026-10-21).

    Bounds, scope and hard-control classification all come from the data:
    stats/status_effects.json `_meta.duration_rule` (soft_seconds, hard_cc_seconds,
    excluded_categories) and each effect's `runtime.is_hard_cc`. Checked at every rank
    (duration + duration_per_level x (rank - 1), rank 1..config/skill_system.json
    skill_levels.max_level; a familiar casts at rank 1), plus the top-level dot_duration
    and random_*_duration fields the server also reads. The skill's cooldown must be
    strictly longer than the longest duration it applies (no permanent uptime from one
    skill). Monster skills are out of scope."""
    errors = []
    se = load_json(db / "stats" / "status_effects.json")
    rule = se.get("_meta", {}).get("duration_rule")
    if not rule:
        return ["[status_effects.json] _meta.duration_rule absent (bornes des durees des sorts de joueur)"]
    soft, hard = tuple(rule["soft_seconds"]), tuple(rule["hard_cc_seconds"])
    excluded = set(rule.get("excluded_categories", []))
    # Skills the owner exempts from the cooldown rule (fillers keeping their 0.20.3 cooldown).
    cd_exempt = set(rule.get("cooldown_rule_exempt_skills", []))
    # Skills the owner exempts from the soft bounds only (lot 2 maneuvers, 2026-11-10).
    soft_exempt = set(rule.get("soft_seconds_exempt_skills", []))
    # Skills the owner exempts from the hard-control bounds only (lot 4 maneuvers, 2026-11-10).
    hard_exempt = set(rule.get("hard_cc_seconds_exempt_skills", []))
    category, hard_cc = {}, set()
    for cat, group in se.get("effects", {}).items():
        if not isinstance(group, dict):
            continue
        for eid, e in group.items():
            if eid.startswith("_") or not isinstance(e, dict):
                continue
            category[eid] = cat
            if (e.get("runtime") or {}).get("is_hard_cc"):
                hard_cc.add(eid)
    max_rank = load_json(db / "config" / "skill_system.json")["skill_levels"]["max_level"]

    def walk(node):
        if isinstance(node, dict):
            if str(node.get("id", "")).startswith("skill_") and "target" in node:
                yield node
                return
            for k, v in node.items():
                if not k.startswith("_"):
                    yield from walk(v)
        elif isinstance(node, list):
            for v in node:
                yield from walk(v)

    eps = 1e-6
    for path in sorted((db / "classes").glob("*/skills.json")):
        familiar = path.parent.name == "familiar"
        ranks = 1 if familiar else max_rank
        for s in walk(load_json(path)):
            sid = s["id"]
            longest = 0.0
            spans = []   # (label, kind, shortest over the ranks, longest over the ranks)
            # Rank milestones (config/skill_system.json skill_levels.milestone_ranks): an
            # extra_duration adds seconds from its rank on, a cooldown_percent shortens the
            # cooldown from its rank on. Durations are checked rank by rank with both.
            ms = s.get("rank_milestones") or []

            def extra(stat, rank):
                return sum(float(m["value"]) for m in ms if m.get("bonus") == "extra_duration"
                           and m.get("stat") == stat and m.get("rank", 0) <= rank)

            def cd_at(rank):
                pct = sum(float(m["value"]) for m in ms if m.get("bonus") == "cooldown_percent"
                          and m.get("rank", 0) <= rank)
                return float(s.get("cooldown") or 0) * (1 + pct / 100) + \
                    float(s.get("cooldown_per_level") or 0) * (rank - 1)

            longest_at = {r: 0.0 for r in range(1, ranks + 1)}
            for e in s.get("effects") or []:
                stat = e.get("stat") or e.get("status_id")
                if e.get("type") == "utility" or not e.get("duration"):
                    continue
                d, dpl = float(e["duration"]), float(e.get("duration_per_level") or 0)
                per_rank = [d + dpl * (r - 1) + extra(stat, r) for r in range(1, ranks + 1)]
                for r, v in zip(range(1, ranks + 1), per_rank):
                    longest_at[r] = max(longest_at[r], v)
                longest = max(longest, *per_rank)
                if category.get(stat) in excluded:
                    continue
                spans.append((stat, "hard" if stat in hard_cc else "soft", min(per_rank), max(per_rank)))
            if s.get("dot_duration"):
                d, dpl = float(s["dot_duration"]), float(s.get("dot_duration_per_level") or 0)
                per_rank = [d + dpl * (r - 1) + extra(s.get("dot_type"), r) for r in range(1, ranks + 1)]
                for r, v in zip(range(1, ranks + 1), per_rank):
                    longest_at[r] = max(longest_at[r], v)
                longest = max(longest, *per_rank)
                spans.append(("dot_duration", "soft", min(per_rank), max(per_rank)))
            for k in ("random_buffs_duration", "random_debuffs_duration"):
                if s.get(k):
                    longest = max(longest, float(s[k]))
                    for r in longest_at:
                        longest_at[r] = max(longest_at[r], float(s[k]))
                    spans.append((k, "soft", float(s[k]), float(s[k])))
            for stat, kind, lo_v, hi_v in spans:
                if kind == "soft" and sid in soft_exempt:
                    continue
                if kind == "hard" and sid in hard_exempt:
                    continue
                lo, hi = soft if kind == "soft" else hard
                if lo_v < lo - eps or hi_v > hi + eps:
                    errors.append(
                        f"[{path.parent.name}/skills.json] {sid} : '{stat}' dure {lo_v:g}-{hi_v:g} s "
                        f"(rangs 1-{ranks}), hors des bornes {'du controle fort' if kind == 'hard' else 'des effets doux'} "
                        f"[{lo:g}, {hi:g}] s (stats/status_effects.json _meta.duration_rule)")
            if sid not in cd_exempt:
                for r in range(1, ranks + 1):
                    if longest_at[r] > 0 and cd_at(r) <= longest_at[r] + eps:
                        errors.append(
                            f"[{path.parent.name}/skills.json] {sid} : cooldown {cd_at(r):g} s <= duree appliquee "
                            f"{longest_at[r]:g} s au rang {r} (le cooldown doit etre strictement plus long, "
                            f"_meta.duration_rule.cooldown_rule ; paliers de rang compris)")
                        break
    return errors


RANK_MILESTONE_BONUSES = ("extra_stacks", "extra_duration", "extra_effect", "cooldown_percent", "movement_distance")


def validate_rank_milestones(db: Path) -> list:
    """Shape of the `rank_milestones` lists of the class skills (Charleston 2026-11-08), the
    same contract server-combat content_loader enforces at load (parse_rank_milestones):
    rank declared in config/skill_system.json skill_levels.milestone_ranks, known bonus, an
    effect the skill applies, stacks never above the canonical max_stacks, a complement of the
    same polarity (buff -> buff), a duration bonus only on an effect with a duration, a
    cooldown cut in [-50, 0). Skills cast at rank 1 (familiars, max_level 1) carry none. The
    per-skill lists themselves are expanded from the rules by scripts/balance/rank_milestones.py
    (--check)."""
    errors = []
    levels = load_json(db / "config" / "skill_system.json").get("skill_levels", {})
    ranks = levels.get("milestone_ranks")
    if not (isinstance(ranks, list) and ranks and all(isinstance(r, int) for r in ranks)
            and ranks == sorted(set(ranks)) and 2 <= ranks[0] and ranks[-1] <= levels.get("max_level", 0)):
        return [f"[config/skill_system.json] skill_levels.milestone_ranks invalide ({ranks!r}) : rangs croissants dans [2, max_level]"]
    se = load_json(db / "stats" / "status_effects.json")
    grid = {}
    for group, block in se["_meta"]["canonical_grid"].items():
        if group.startswith("_") or not isinstance(block, dict):
            continue
        for eid, d in block.items():
            if not eid.startswith("_") and isinstance(d, dict) and d.get("max_stacks", 0) > 0:
                grid[eid] = d["max_stacks"]
    polarity = {}
    for cat, block in se.get("effects", {}).items():
        for eid, d in (block or {}).items():
            if not eid.startswith("_") and isinstance(d, dict):
                polarity[eid] = d.get("polarity")

    def walk(node):
        if isinstance(node, dict):
            if str(node.get("id", "")).startswith("skill_") and "target" in node:
                yield node
                return
            for k, v in node.items():
                if not k.startswith("_"):
                    yield from walk(v)
        elif isinstance(node, list):
            for v in node:
                yield from walk(v)

    for path in sorted((db / "classes").glob("*/skills.json")):
        where = f"[{path.parent.name}/skills.json]"
        for s in walk(load_json(path)):
            ms = s.get("rank_milestones")
            if ms is None:
                continue
            sid = s["id"]
            if path.parent.name == "familiar" or s.get("max_level") == 1:
                errors.append(f"{where} {sid} : rank_milestones sur un sort lance au rang 1")
                continue
            effects = {}
            for e in s.get("effects") or []:
                st = e.get("stat") or e.get("status_id")
                if st and e.get("type") != "utility":
                    effects.setdefault(st, e)
            after = {st: (e.get("stacks_to_apply") or 0) for st, e in effects.items()}
            cd_total = 0.0
            for m in ms:
                b, st, v = m.get("bonus"), m.get("stat"), m.get("value")
                if m.get("rank") not in ranks:
                    errors.append(f"{where} {sid} : palier au rang {m.get('rank')!r} absent de skill_levels.milestone_ranks {ranks}")
                if b not in RANK_MILESTONE_BONUSES or not isinstance(v, (int, float)):
                    errors.append(f"{where} {sid} : palier {m!r} invalide (bonus {RANK_MILESTONE_BONUSES})")
                    continue
                if b == "extra_stacks":
                    if st not in grid or not after.get(st):
                        errors.append(f"{where} {sid} : extra_stacks sur '{st}', pas un effet a charges du sort")
                        continue
                    after[st] += v
                    if after[st] > grid[st]:
                        errors.append(f"{where} {sid} : '{st}' atteint {after[st]} charges, au-dessus de max_stacks {grid[st]}")
                elif b == "extra_duration":
                    ok = (st in effects and effects[st].get("duration")) or (st == s.get("dot_type") and s.get("dot_duration"))
                    if not ok or not 0 < v <= 4:
                        errors.append(f"{where} {sid} : extra_duration {v!r} s sur '{st}' (effet du sort avec une duree, 0 < s <= 4)")
                elif b == "extra_effect":
                    w = m.get("with")
                    if st not in grid or st in effects or w not in effects or not after.get(w):
                        errors.append(f"{where} {sid} : extra_effect '{st}' avec '{w}' invalide (effet canonique absent du sort, avec un effet a charges du sort)")
                        continue
                    if polarity.get(st) != polarity.get(w) or effects[w].get("type") not in ("buff", "debuff"):
                        errors.append(f"{where} {sid} : extra_effect '{st}' n'a pas le sens de '{w}'")
                    after[st] = after.get(st, 0) + v
                    if after[st] > grid[st]:
                        errors.append(f"{where} {sid} : extra_effect '{st}' au-dessus de max_stacks {grid[st]}")
                elif b == "movement_distance":
                    # Trickster's Scramble (2026-11-12): +v cells on movement.scramble_distance.
                    if (s.get("movement") or {}).get("type") != "scramble" or st or v < 1 or v != int(v):
                        errors.append(f"{where} {sid} : movement_distance {v!r} invalide (entier >= 1, sans stat, "
                                      f"sur un sort au movement scramble)")
                elif b == "cooldown_percent":
                    cd_total += v
                    if not (s.get("cooldown") or 0) > 0 or not -50 <= v < 0:
                        errors.append(f"{where} {sid} : cooldown_percent {v!r} hors de [-50, 0) ou sort sans recharge")
            if cd_total < -50:
                errors.append(f"{where} {sid} : cooldown_percent cumule {cd_total:g} sous -50")
    return errors


def validate_world_bosses(db: Path) -> list:
    """world/world_bosses.json (boss de monde a barre commune, 2026-11-30).

    Meme contrat que le lecteur serveur shared/gameplay/world_boss_rules.hpp (presence et
    combat refusent la meme chose) + les renvois : zone dans world/zones.json, monstre
    d'instance dans entities/monsters.json. Fichier absent = aucun boss de monde.
    """
    path = db / "world" / "world_bosses.json"
    if not path.exists():
        return []
    errors = []
    data = load_json(path)
    bosses = data.get("bosses")
    if not isinstance(bosses, list):
        return ["world_bosses.json: 'bosses' must be a list"]
    zones = {z.get("id") for z in load_json(db / "world" / "zones.json").get("zones", [])}
    monsters_doc = load_json(db / "entities" / "monsters.json")
    monsters = monsters_doc.get("monsters", monsters_doc) if isinstance(monsters_doc, dict) else monsters_doc
    monster_ids = {m.get("id") for m in monsters if isinstance(m, dict)}
    seen = set()

    def num(o, k, lo, hi, integer, where):
        v = o.get(k) if isinstance(o, dict) else None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (integer and not isinstance(v, int)):
            errors.append(f"{where}.{k}: {'integer' if integer else 'number'} expected")
        elif not (lo <= v <= hi):
            errors.append(f"{where}.{k}: {v} outside [{lo}, {hi}]")

    for b in bosses:
        bid = b.get("id", "") if isinstance(b, dict) else ""
        w = f"world_bosses[{bid or '?'}]"
        if not isinstance(b, dict) or not bid.startswith("wb_"):
            errors.append(f"{w}: id must start with wb_")
            continue
        if bid in seen:
            errors.append(f"{w}: duplicate id")
        seen.add(bid)
        for k in ("name_fr", "name_en"):
            if not isinstance(b.get(k), str) or not b.get(k):
                errors.append(f"{w}.{k}: non-empty text expected")
        world = b.get("world", {})
        if world.get("zone_id") not in zones:
            errors.append(f"{w}.world.zone_id: '{world.get('zone_id')}' not in world/zones.json")
        pos = world.get("position")
        if not (isinstance(pos, list) and len(pos) == 2 and all(isinstance(p, (int, float)) for p in pos)):
            errors.append(f"{w}.world.position: [x, y] expected")
        num(world, "display_scale", 1, 8, True, f"{w}.world")
        inst = b.get("instance", {})
        if inst.get("monster_id") not in monster_ids:
            errors.append(f"{w}.instance.monster_id: '{inst.get('monster_id')}' not in entities/monsters.json")
        num(inst, "level", 1, 100, True, f"{w}.instance")
        num(inst, "star_level", 0, 5, True, f"{w}.instance")
        num(inst, "hp_multiplier", 0.1, 50, False, f"{w}.instance")
        num(inst, "atk_multiplier", 0.1, 50, False, f"{w}.instance")
        # Fond du combat (0.23.36.1) : facultatif, un fond que le monde utilise deja
        # (zones.json combat_backdrop d'une zone ou d'une aire), donc connu du client.
        if "combat_backdrop" in inst:
            bd = inst.get("combat_backdrop")
            known = set()
            for z in load_json(db / "world" / "zones.json").get("zones", []):
                known.add(z.get("combat_backdrop"))
                for a in z.get("spawn_areas", []) or []:
                    known.add(a.get("combat_backdrop"))
            if not isinstance(bd, str) or not bd:
                errors.append(f"{w}.instance.combat_backdrop: non-empty text expected")
            elif bd not in known:
                errors.append(f"{w}.instance.combat_backdrop: '{bd}' is no zone or area backdrop of world/zones.json")
        num(b, "shared_hp", 1, 10 ** 12, True, w)
        num(b, "max_duration_hours", 1, 24 * 30, True, w)
        rw = b.get("rewards")
        if not isinstance(rw, dict):
            errors.append(f"{w}.rewards: object expected (world boss chests)")
        else:
            num(rw, "base_chests", 1, 20, True, f"{w}.rewards")
            num(rw, "top_teams", 0, 20, True, f"{w}.rewards")
            num(rw, "top_team_bonus_chests", 0, 20, True, f"{w}.rewards")
            num(rw, "item_level", 1, 100, True, f"{w}.rewards")
            ranked = "team_chests" in rw or "equipment_rarity" in rw
            if ranked:
                weights = rw.get("equipment_rarity")
                if (not isinstance(weights, dict) or set(weights) != {"common", "uncommon", "rare", "epic", "legendary"}
                        or any(type(v) is not int or v < 0 for v in weights.values()) or sum(weights.values()) != 1000):
                    errors.append(f"{w}: invalid equipment_rarity (expected 1000 total)")
                mats = load_json(db / "items" / "materials.json")
                known = {m["id"] for k in ("common", "uncommon", "rare") for m in mats[k]}
                rows = rw.get("team_chests")
                count = rw.get("top_teams")
                if (rw.get("base_chests") != 1 or rw.get("top_team_bonus_chests") != 0
                        or not isinstance(rows, list) or type(count) is not int or len(rows) != count + 2):
                    errors.append(f"{w}: expected podium, participation and expired rows, one chest per player")
                else:
                    previous = 40
                    ranks = [str(i + 1) for i in range(count)] + ["participation", "expired"]
                    for rank, row in zip(ranks, rows):
                        if not isinstance(row, dict) or row.get("rank") != rank:
                            errors.append(f"{w}: expected rank {rank}")
                            continue
                        num(row, "equipment", 1, previous, True, f"{w}.team_chests[{rank}]")
                        if type(row.get("equipment")) is int:
                            previous = row["equipment"]
                        resources = row.get("resources")
                        if not isinstance(resources, dict) or not resources or set(resources) - known:
                            errors.append(f"{w}: missing or unknown materials for rank {rank}")
                        else:
                            for key in resources:
                                num(resources, key, 1, 999, True, f"{w}.team_chests[{rank}]")
            tiers = rw.get("tiers")
            if not isinstance(tiers, list) or not tiers or tiers[0].get("min_share") != 0:
                errors.append(f"{w}.rewards.tiers: non-empty list starting at min_share 0 expected")
            else:
                prev = -1
                for t in tiers:
                    if ranked and (t.get("guaranteed_equipment") != 0 or "equipment" in t.get("categories", [])):
                        errors.append(f"{w}: equipment already provided by team_chests")
                    num(t, "min_share", 0, 1, False, f"{w}.rewards.tiers[]")
                    if isinstance(t.get("min_share"), (int, float)) and t["min_share"] <= prev:
                        errors.append(f"{w}.rewards.tiers: min_share must strictly increase")
                    prev = t.get("min_share", prev)
                    for c in t.get("categories", []):
                        if c not in ("equipment", "panoplie", "unique", "keystone", "stones", "pet_book", "koro"):
                            errors.append(f"{w}.rewards.tiers[].categories: unknown '{c}'")
            fam = rw.get("familiar") or {}
            consumables = load_json(db / "items" / "consumables.json")
            trace_ids = set()

            def walk(o):
                if isinstance(o, dict):
                    if o.get("item_type") == "familiar_trace":
                        trace_ids.add(o.get("id"))
                    for v in o.values():
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)
            walk(consumables)
            archetypes = {a.get("id") for a in load_json(db / "entities" / "familiars.json").get("familiars", [])}
            for role in fam.get("roles") or []:
                if f"familiar_{fam.get('family')}_{role}" not in archetypes:
                    errors.append(f"{w}.rewards.familiar: archetype familiar_{fam.get('family')}_{role} missing")
                for rr in ("legendary", fam.get("rarity_otherwise")):
                    tid = f"empreinte_souffle_{fam.get('family')}_{role}_{rr}"
                    if tid not in trace_ids:
                        errors.append(f"{w}.rewards.familiar: imprint {tid} missing from items/consumables.json")
            num(fam, "imprint_chance", 0, 1, False, f"{w}.rewards.familiar")
            num(fam, "legendary_chance", 0, 1, False, f"{w}.rewards.familiar")
        if b.get("conditions") != {}:
            errors.append(f"{w}.conditions: must be {{}} (admin launch only) until spawn conditions are coded")
    return errors


def validate_familiar_breeders(db: Path) -> list:
    """Eleveurs de familiers (03/12) : tout PNJ dont `services` porte "familiar" stabilise
    les empreintes, et l'economie ne l'accepte que dans SA zone (npcs.json zone_id, sinon
    interior_zone). Un eleveur sans zone, ou dans une zone inconnue de world/zones.json,
    refuserait toutes les stabilisations : on le signale ici plutot qu'en jeu."""
    errors = []
    npcs = load_json(db / "entities" / "npcs.json")
    zones_doc = load_json(db / "world" / "zones.json")
    zones = zones_doc.get("zones", zones_doc) if isinstance(zones_doc, dict) else zones_doc
    zone_ids = {z.get("id") for z in (zones if isinstance(zones, list) else zones.values()) if isinstance(z, dict)}
    breeders = 0
    for group in npcs.values():
        if not isinstance(group, list):
            continue
        for npc in group:
            if not isinstance(npc, dict) or "familiar" not in (npc.get("services") or []):
                continue
            breeders += 1
            zone = npc.get("zone_id") or npc.get("interior_zone") or ""
            if not zone:
                errors.append(f"[npcs.json] eleveur '{npc.get('id')}' sans zone_id ni interior_zone : "
                              "aucune empreinte ne pourrait y etre stabilisee")
            elif zone not in zone_ids:
                errors.append(f"[npcs.json] eleveur '{npc.get('id')}' : zone '{zone}' absente de world/zones.json")
    if breeders == 0:
        errors.append("[npcs.json] aucun PNJ ne porte le service 'familiar' : les empreintes ne se stabilisent nulle part")
    return errors


WORLD_EFFECT_TYPES = ("aura", "aura_large", "trail", "arrival")
# Effets du monde qui peuvent etre en vente (ui/cosmetics.json acquisition shop).
SOLD_EFFECT_TYPES = ("aura", "aura_large", "trail", "arrival")
# Petite aura (aura) et grande aura (aura_large) : deux emplacements, un seul lecteur cote client,
# donc un visuel d'aura n'appartient qu'a une seule des deux familles (draft/cosmetiques-69).
AURA_FAMILIES = ("aura", "aura_large")


def validate_cosmetics_catalog(db: Path) -> list:
    """ui/cosmetics.json (2026-12-22) : type connu (_meta.types), id unique tous types confondus,
    et pour les effets du monde aura / aura_large / trail / arrival : champ visual obligatoire, non vide,
    unique dans son type (et entre petites et grandes auras), vendu seulement hors
    Fondateur et avec un prix > 0 (traces et apparitions depuis le 2027-01-02) ; visual absent des autres types.
    Le client et le serveur lisent visual comme seule correspondance id commercial -> rendu."""
    path = db / "ui" / "cosmetics.json"
    if not path.exists():
        return []
    doc = load_json(path)
    tag = "[cosmetics.json]"
    errors = []
    types = set(doc.get("_meta", {}).get("types", []))
    for t in WORLD_EFFECT_TYPES:
        if t not in types:
            errors.append(f"{tag} _meta.types : type '{t}' manquant")
    seen_ids, seen_visuals = set(), {t: set() for t in WORLD_EFFECT_TYPES}
    for c in doc.get("cosmetics", []):
        cid, ctype = c.get("id", ""), c.get("type", "")
        if not cid:
            errors.append(f"{tag} entree sans id ({ctype!r})")
            continue
        if cid in seen_ids:
            errors.append(f"{tag} id en double '{cid}' (unique tous types confondus)")
        seen_ids.add(cid)
        if ctype not in types:
            errors.append(f"{tag} {cid} : type '{ctype}' absent de _meta.types")
        if ctype in WORLD_EFFECT_TYPES:
            vis = c.get("visual")
            if not isinstance(vis, str) or not vis.strip():
                errors.append(f"{tag} {cid} : visual obligatoire et non vide pour le type {ctype}")
            elif vis in seen_visuals[ctype]:
                errors.append(f"{tag} {cid} : visual '{vis}' deja utilise par un autre {ctype}")
            else:
                seen_visuals[ctype].add(vis)
            price = c.get("price_diamonds", 0)
            if c.get("acquisition", "shop") == "shop":
                if ctype not in SOLD_EFFECT_TYPES or str(vis).startswith("founder_"):
                    errors.append(f"{tag} {cid} : un effet {ctype} ne se vend pas en boutique (acquisition shop interdite)")
                elif not isinstance(price, int) or isinstance(price, bool) or price <= 0:
                    errors.append(f"{tag} {cid} : en vente sans prix (price_diamonds entier > 0)")
            elif price != 0:
                errors.append(f"{tag} {cid} : prix {price} sur un effet qui n'est pas en vente")
        elif "visual" in c:
            errors.append(f"{tag} {cid} : visual reserve aux types {', '.join(WORLD_EFFECT_TYPES)}")
    for vis in seen_visuals["aura"] & seen_visuals["aura_large"]:
        errors.append(f"{tag} visual '{vis}' a la fois petite aura (aura) et grande aura (aura_large)")
    return errors


def main():
    # Find database root
    db_root = os.environ.get("DB_ROOT", "")
    if db_root:
        db = Path(db_root)
    elif Path("stats/definitions.json").exists():
        db = Path(".")
    elif Path("kanarion_database/stats/definitions.json").exists():
        db = Path("kanarion_database")
    else:
        print("ERROR: Cannot find kanarion_database. Set DB_ROOT or run from db directory.")
        sys.exit(1)

    print(f"Validating cross-references in: {db.resolve()}")
    print("=" * 60)

    # Load canonical stats
    defs_path = db / "stats" / "definitions.json"
    if not defs_path.exists():
        print(f"ERROR: {defs_path} not found")
        sys.exit(1)

    defs = load_json(defs_path)
    valid_stats = collect_canonical_stats(defs)
    print(f"Loaded {len(valid_stats)} canonical stat IDs")

    # Run all validations
    all_errors = []

    print("\n[1/10] Validating equipment lines (line weights, roll spread, sub-ranks)...")
    errs = validate_equipment_lines(db, valid_stats)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[2/10] Validating equipment_stats stat names...")
    errs = validate_equipment_stats(db, valid_stats)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[3/10] Validating class_tags...")
    errs = validate_class_tags(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[4/10] Validating loot table item references...")
    all_item_ids = collect_all_item_ids(db)
    print(f"  Collected {len(all_item_ids)} item IDs from database")
    errs = validate_loot_table_refs(db, all_item_ids)
    all_errors.extend(errs)
    errs = validate_every_monster_has_loot_table(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[5/10] Validating set_id references...")
    errs = validate_set_ids(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[6/10] Validating recipe output_item references...")
    errs = validate_recipe_outputs(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[6b/10] Validating enhancement success rates (one per level)...")
    errs = validate_enhancement_rates(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[7/10] Validating item rank bands (C->SS) across their 3 copies...")
    errs = validate_item_ranks(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[7b/10] Validating displayed rank letters (internal C..SS shown as D..S)...")
    errs = validate_rank_display(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[8/10] Validating rewards contract (config/rewards.json)...")
    errs = validate_rewards(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[9/10] Validating mercenary balance profile slots (PvE vs PvP)...")
    errs = validate_mercenary_balance_slots(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[10/11] Validating skill AoE patterns exist in targeting.json...")
    errs = validate_skill_patterns(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12m/12] Validating skill rank milestones (rank_milestones)...")
    errs = validate_rank_milestones(db)
    if errs:
        all_errors.extend(errs)
        for e in errs[:30]:
            print(f"  {e}")
        if len(errs) > 30:
            print(f"  ... and {len(errs) - 30} more")
    else:
        print("  OK")

    print("[12s/12] Validating player skill status durations and cooldowns (duration_rule)...")
    errs = validate_status_duration_rule(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[11/11] Validating the item display contract (rolls, sockets)...")
    errs = validate_item_display_contract(db, valid_stats)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12b/12] Validating zone chests (items, zones, tiers)...")
    errs = validate_zone_chests(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12b2/12] Validating teleport steles (zones, ids, rules)...")
    errs = validate_teleport_steles(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12b2b/12] Validating craft stations (zones, stations, range)...")
    errs = validate_craft_stations(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12b2c/12] Validating NPC interior zones (interior_zone)...")
    errs = validate_npc_interior_zones(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12b3/12] Validating per-mob overrides of the scaling model...")
    errs = validate_per_mob_override(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12b4/12] Validating the low-level relief of the scaling model...")
    errs = validate_low_level_relief(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12c/12] Validating fissure invasions (zones, bounds)...")
    errs = validate_fissure_invasions(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12c2/12] Validating rift interiors (schedule, sizes, tiers, map slots, embers, reward blocks)...")
    errs = validate_rift_events(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12f/12] Validating professions (material uses, declared links, no isolated profession)...")
    errs = validate_professions(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12g/12] Validating profession recipes (items, ranks, cross-profession links, cycles)...")
    errs = validate_profession_recipes(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12i/12] Validating resource rarity rule (tiers, suffixes, no hand-written variant)...")
    errs = validate_resource_rarity(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12j/12] Validating gather nodes (professions, tools, resources, ranks, rarity, areas)...")
    errs = validate_gather_nodes(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12k/12] Validating profession XP curve (table, gray rule, time model)...")
    errs = validate_profession_xp(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12l/12] Validating rank chaining and craft batches...")
    errs = validate_recipe_chain(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12p/12] Validating PvP combat backdrops (systems/pvp.json presentation)...")
    errs = validate_pvp_presentation(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12h2/12] Validating choice chests (items/consumables.json choice_chests)...")
    errs = validate_choice_chests(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12h3/12] Validating shop packs and consumables (systems/shop_packs.json)...")
    errs = validate_shop_packs(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12h/12] Validating contract chests (daily/weekly)...")
    errs = validate_contract_chests(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12e/12] Validating rest NPCs of world buffs (tavern, healer)...")
    errs = validate_rest_npcs(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12d/12] Validating the Rift Tower (pools, guardians, keys, floors)...")
    errs = validate_tower(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12wb/12] Validating world bosses (world/world_bosses.json)...")
    errs = validate_world_bosses(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12/12] Validating achievements (engine sources, grant titles, quests)...")
    errs = validate_achievements(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12q/12] Validating the quest engine contract (writers, rewards, flags, windows)...")
    errs = validate_quest_engine(db, all_item_ids) + validate_trade_contracts(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12w/12] Validating weekly events (calendar -> rewards.json events) and the token shop...")
    errs = validate_event_calendar(db) + validate_arena_token_shop(db, all_item_ids) + validate_world_elites(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12t/12] Validating gathering tool sellers (rank I Havreden masters, rank II Rochebourg only)...")
    errs = validate_tool_sellers(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12u/12] Validating tool slots (tools.slots = types of tools.by_profession, slot order)...")
    errs = validate_tool_slots(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12x/12] Validating emote scrolls (one per premium emote, drop chances, generator)...")
    errs = validate_emote_scrolls(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12y/12] Validating dungeon keys (key_required, key drop rules, key recipes)...")
    errs = validate_dungeon_key_refs(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12z/12] Validating build pages (prices, cooldown, page bounds)...")
    errs = validate_build_pages(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12zz/12] Validating daily rewards (calendar 1..28, playtime tiers, item ids, imprint rarities)...")
    errs = validate_daily_rewards(db, all_item_ids)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12zzz/12] Validating familiar breeders (service familiar, zone known)...")
    errs = validate_familiar_breeders(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[12zzzz/12] Validating cosmetics catalog (types, unique ids, world effect visuals)...")
    errs = validate_cosmetics_catalog(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")

    print("[13/13] Validating single sources of gameplay values (owner present, mirrors equal)...")
    errs = validate_single_sources(db)
    all_errors.extend(errs)
    print(f"  {'PASS' if not errs else f'FAIL ({len(errs)} errors)'}")
    # Report
    print("\n" + "=" * 60)
    if all_errors:
        print(f"VALIDATION FAILED — {len(all_errors)} error(s):\n")
        for e in all_errors:
            print(f"  {e}")
        sys.exit(1)
    else:
        print("VALIDATION PASSED — all cross-references OK")
        sys.exit(0)


if __name__ == "__main__":
    main()
