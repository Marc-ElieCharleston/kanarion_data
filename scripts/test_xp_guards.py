"""XP des monstres et des contrats (2026-12-18) : les gardes CI de validate_cross_references.py
doivent REFUSER une fiche de monstre sans base_xp ou a 0 sans no_loot: true, un contrat de
tableau sans rewards.base_xp (ou avec une XP fixe a cote), un bloc contract_xp autre que la
regle lineaire, le retour de contract_xp_band ou des diviseurs de progression.json, et
ACCEPTER la data livree. Chaque cas modifie une copie temporaire de la vraie data.
Usage : python scripts/test_xp_guards.py"""
import copy, json, shutil, sys, tempfile
from pathlib import Path

db = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(db / "scripts"))
import validate_cross_references as v  # noqa: E402

FILES = ["entities/monsters.json", "config/rewards.json", "world/quests.json", "systems/progression.json",
         "entities/npcs.json", "ui/cosmetics.json", "items/profession_recipes.json"]
real = {f: json.loads((db / f).read_text(encoding="utf-8")) for f in FILES if (db / f).exists()}


def monster(doc, mid):
    return next(m for m in doc["entities/monsters.json"]["monsters"] if m["id"] == mid)


def quest(doc, qid):
    return next(q for q in doc["world/quests.json"]["quests"] if q["id"] == qid)


def run(change, check):
    doc = copy.deepcopy(real)
    change(doc)
    tmp = Path(tempfile.mkdtemp())
    try:
        # Les validateurs lisent d'autres fichiers (npcs, cosmetiques...) : copie complete.
        shutil.copytree(db, tmp / "db", ignore=shutil.ignore_patterns(".git", "__pycache__"))
        for f, d in doc.items():
            (tmp / "db" / f).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        return check(tmp / "db")
    finally:
        shutil.rmtree(tmp)


def rewards_errors(p):
    return [e for e in v.validate_rewards(p) if "base_xp" in e or "base_level" in e]


def quest_errors(p):
    return v.validate_quest_engine(p, set())


def encounter_errors(p):
    return [e for e in v.validate_rewards(p) if "disabled_tiers" in e]


def encounter_bonus(d):
    return d["config/rewards.json"]["combat_xp"]["encounter_bonus"]


def contract_errors(p):
    return [e for e in quest_errors(p) if "base_xp" in e or "contract_xp" in e or "contract_band" in e
            or "retired" in e or "divisor" in e]


def drop(d, k):
    d.pop(k, None)


cases = {
    "data_livree_monstres": (lambda d: None, rewards_errors, 0),
    "data_livree_contrats": (lambda d: None, contract_errors, 0),
    "monstre_sans_base_xp": (lambda d: drop(monster(d, "mob_rat"), "base_xp"), rewards_errors, 1),
    "monstre_base_xp_0": (lambda d: monster(d, "mob_rat").__setitem__("base_xp", 0), rewards_errors, 1),
    "monstre_base_xp_0_no_loot_false": (lambda d: monster(d, "mob_rat").update(base_xp=0, no_loot=False),
                                        rewards_errors, 1),
    "monstre_base_xp_0_no_loot_true": (lambda d: monster(d, "mob_rat").update(base_xp=0, no_loot=True),
                                       rewards_errors, 0),
    "contrat_sans_base_xp": (lambda d: drop(quest(d, "q_contract_chasse_s_81")["rewards"], "base_xp"),
                             contract_errors, 1),
    "contrat_base_xp_0": (lambda d: quest(d, "q_contract_chasse_s_81")["rewards"].__setitem__("base_xp", 0),
                          contract_errors, 1),
    "contrat_xp_fixe_en_plus": (lambda d: quest(d, "q_contract_chasse_s_81")["rewards"].__setitem__("xp", 999),
                                contract_errors, 1),
    "contrat_sans_tranche": (lambda d: drop(quest(d, "q_contract_chasse_s_81"), "contract_band"),
                             contract_errors, 1),
    "regle_ancienne_base": (lambda d: d["world/quests.json"]["contract_xp"].__setitem__("xp_level_basis", "player"),
                            contract_errors, 1),
    "regle_sans_marge": (lambda d: drop(d["world/quests.json"]["contract_xp"], "xp_no_penalty_range"),
                         contract_errors, 1),
    "regle_sans_penalite": (lambda d: d["world/quests.json"]["contract_xp"].__setitem__(
        "xp_apply_level_difference", False), contract_errors, 1),
    "retour_contract_xp_band": (lambda d: d["config/rewards.json"].__setitem__(
        "contract_xp_band", {"tiers": [{"min_band_floor": 41, "xp": 0.5}]}), contract_errors, 1),
    "retour_diviseur": (lambda d: d["systems/progression.json"]["leveling"].__setitem__("divisor_ramp", 17.5),
                        contract_errors, 1),
    "tutoriel_avec_base_xp": (lambda d: quest(d, "q_contract_tutorial_first_hunt")["rewards"].__setitem__(
        "base_xp", 3), contract_errors, 1),
    # Bonus de rencontre neutralise par palier (Charleston 20/12, mode Histoire).
    "bonus_rencontre_data_livree": (lambda d: None, encounter_errors, 0),
    "bonus_rencontre_sans_liste": (lambda d: drop(encounter_bonus(d), "disabled_tiers"), encounter_errors, 1),
    "bonus_rencontre_palier_inconnu": (lambda d: encounter_bonus(d).__setitem__("disabled_tiers", ["fissure_9"]),
                                       encounter_errors, 1),
    "bonus_rencontre_monde_ouvert": (lambda d: encounter_bonus(d).__setitem__("disabled_tiers", ["open_world"]),
                                     encounter_errors, 1),
    "bonus_rencontre_doublon": (lambda d: encounter_bonus(d).__setitem__("disabled_tiers",
                                                                         ["fissure_1", "fissure_1"]),
                                encounter_errors, 1),
    "bonus_rencontre_liste_vide": (lambda d: encounter_bonus(d).__setitem__("disabled_tiers", []),
                                   encounter_errors, 0),
}

bad = 0
for name, (change, check, want_err) in cases.items():
    errs = run(change, check)
    ok = bool(errs) == bool(want_err)
    bad += not ok
    print(("OK  " if ok else "FAIL"), name, "->", errs[:2])
print("echecs:", bad, "/", len(cases))
sys.exit(1 if bad else 0)
