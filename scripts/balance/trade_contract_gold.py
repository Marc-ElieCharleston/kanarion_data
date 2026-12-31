"""Or des contrats de recolte et de fabrication (31/12/2026). Lecture seule, moins d'une seconde.

    python scripts/balance/trade_contract_gold.py            resume
    python scripts/balance/trade_contract_gold.py --all      toutes les recettes rentables

1. L'or qu'un personnage peut tirer de ces contrats en un jour.
2. La boucle fabriquer / revendre : ce que rapporte chaque recette a la revente PNJ, contre
   l'or de fabrication + la revente PNJ des ressources BRUTES de toute la chaine (ce que le
   joueur aurait touche sans fabriquer, donc aussi le prix plancher d'un achat a l'HDV).
   Deux cas : sans outil fabrique au niveau de la recette, et metier au plafond (Expert 100)
   avec le meilleur outil possible (deux sous-stats au maximum, celles qui rapportent le plus).

Regles copiees du serveur : professions/craft_planner.cpp (tirages), crafting/crafted_rarity.cpp
(poids de qualite), inventory/sell_value_rules.hpp (prix), item_template.cpp (variantes).
"""
import itertools
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


PROF, RESALE = load("systems/professions.json"), load("systems/npc_resale.json")["equipment"]
CURVE = load("config/rewards.json")["base_gold"]
RECIPES = load("items/profession_recipes.json")
QUALITY, TIERS = PROF["quality"], PROF["resource_rarity"]["tiers"]
BONUS = PROF["tools"]["substats"]["stats"]
BY_OUTPUT = {}
for _r in RECIPES["recipes"]:
    BY_OUTPUT.setdefault(_r["output_item"], []).append(_r)
ITEMS = {}


def collect(node):
    if isinstance(node, dict):
        if isinstance(node.get("id"), str) and ("sell_price" in node or "level_req" in node or "slot" in node):
            ITEMS.setdefault(node["id"], node)
        for v in node.values():
            collect(v)
    elif isinstance(node, list):
        for v in node:
            collect(v)


for rel in ("materials", "consumables", "pet_books", "keystone_items", "koro_cards", "equipment", "profession_recipes"):
    collect(load(f"items/{rel}.json"))
INTERMEDIATE = {i["id"] for i in ITEMS.values() if i.get("category") == "intermediate"}


def is_equipment(item):
    return "level_req" in item and "slot" in item and not item["id"].startswith(("tool_", "koro_"))


def weights(shift, cap):
    base = QUALITY["base_weights"]
    d, w = min(max(shift, 0.0), QUALITY["max_shift"]), list(base)
    for i in range(3, -1, -1):
        w[i] -= d * base[i]
        w[i + 1] += d * base[i]
    top = QUALITY["ranks"].index(cap) if cap else 0
    w[top] += sum(w[top + 1:])
    w[top + 1:] = [0] * (4 - top)
    return [x / sum(w) for x in w]


def resale(recipe, shift):
    """Revente PNJ moyenne d'UNE unite produite."""
    item = ITEMS.get(recipe["output_item"])
    if item is None:
        return None
    if is_equipment(item):
        g = CURVE["curve_base"] + CURVE["curve_coef"] * max(1, item["level_req"]) ** CURVE["curve_exponent"]
        values = [max(1, round(RESALE["factor"] * g * RESALE["rarity"][t["item_rarity"]])) for t in TIERS]
    elif item["id"] in INTERMEDIATE or item["id"].startswith("tool_"):
        return item.get("sell_price", 0)  # ressources communes : l'intermediaire sort commun
    else:
        values = [round(item.get("sell_price", 0) * QUALITY["consumable_multipliers"][t["id"]]) for t in TIERS]
    return sum(p * v for p, v in zip(weights(shift, recipe.get("quality_cap")), values))


def raw_cost(item_id, saving, double, seen=()):
    """Or + revente des ressources brutes pour UNE unite (fabriquee si une recette la donne)."""
    own = ITEMS.get(item_id, {}).get("sell_price", 0)
    if item_id not in INTERMEDIATE or item_id in seen:
        return own
    made = [run_cost(r, saving, double, seen + (item_id,)) / (r["output_qty"] * (1 + double))
            for r in BY_OUTPUT.get(item_id, [])]
    return min(made) if made else own


def run_cost(recipe, saving, double, seen=()):
    return recipe["gold_cost"] + (1 - saving) * sum(m["qty"] * raw_cost(m["id"], saving, double, seen)
                                                    for m in recipe["materials"])


def net(recipe, level, saving=0.0, double=0.0, quality=0.0):
    shift = QUALITY["per_10_levels_above_recipe_shift"] * (max(0, level - recipe["profession_level"]) // 10) + quality
    unit = resale(recipe, shift)
    if unit is None:
        return None
    stackable = not is_equipment(ITEMS[recipe["output_item"]]) and not recipe["output_item"].startswith("tool_")
    return unit * recipe["output_qty"] * (1 + (double if stackable else 0)) - run_cost(recipe, saving, double)


def best_net(recipe):
    top = {k: BONUS[s]["by_quality"]["SS"][1] for k, s in
           (("saving", "material_saving"), ("double", "double_output"), ("quality", "quality_bonus"))}
    return max(net(recipe, PROF["rules"]["level_max"], **{k: top[k] for k in pair})
               for pair in itertools.combinations(top, PROF["tools"]["substats"]["count_by_quality"]["SS"]))


def main():
    quests = load("world/quests.json")
    trades = [q for q in quests["quests"] if q["objectives"] and q["objectives"][0].get("template") in
              ("gather_resources", "craft_finished_items")]
    daily = quests["contract_limits"]["trades"]["families"]["crafting"]["daily_turn_ins"]
    assert daily >= 1, "fabrication sans limite par jour : or sans fin"
    duration = load("world/gather_nodes.json")["gather_duration"]
    fastest = min(v for v in duration["type_multiplier"].values() if isinstance(v, (int, float)))
    print("== Or des contrats, par rang (contrat interne S = A affiche)")
    print("   recolte : duree = gestes de recolte seuls, au plus rapide ; le trajet et les gardiens s'ajoutent")
    for rank in range(1, 6):
        gather = max((q for q in trades if q["objectives"][0]["template"] == "gather_resources"
                      and q["objectives"][0]["rank"] == rank), key=lambda q: q["rewards"]["gold"])
        craft = max((q for q in trades if q["objectives"][0]["template"] == "craft_finished_items"
                     and q["objectives"][0]["rank"] == rank), key=lambda q: q["rewards"]["gold"])
        n = gather["objectives"][0]["count"]
        ms = duration["base_ms_by_rank"][str(rank)] * fastest
        print(f"   rang {rank} : fabrication {daily} x {craft['rewards']['gold']} or/jour au plus ; recolte "
              f"{gather['rewards']['gold']} or pour {n} recoltes (au moins {n * ms / 60000:.1f} min de gestes)")

    rows, unknown = [], []
    for r in RECIPES["recipes"]:
        plain = net(r, r["profession_level"])
        if plain is None:
            unknown.append(r["output_item"])
            continue
        rows.append((best_net(r), plain, r))
    rows.sort(key=lambda x: -x[0])
    plain_ok = [x for x in rows if x[1] > 0]
    best_ok = [x for x in rows if x[0] > 0]
    finished = [x for x in best_ok if x[2].get("finished_item", True) and x[2]["output_item"] not in INTERMEDIATE]
    print(f"\n== Fabriquer puis revendre au PNJ : {len(rows)} recettes chiffrees, {len(unknown)} sans prix connu")
    print(f"   rentables sans bonus, au niveau de la recette : {len(plain_ok)}")
    print(f"   rentables au plafond du metier avec le meilleur outil : {len(best_ok)}, dont {len(finished)} objets finis")
    print("   gain par fabrication : meilleur cas | sans bonus | rang | recette")
    for best, plain, r in best_ok if "--all" in sys.argv else best_ok[:25]:
        print(f"   {best:9.1f} | {plain:9.1f} | {r['rank']} | {r['id']}")
    if unknown:
        print("   sans prix connu :", ", ".join(sorted(set(unknown))[:20]))


if __name__ == "__main__":
    main()
