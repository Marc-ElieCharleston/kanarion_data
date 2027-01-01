#!/usr/bin/env python3
"""Contrats de recolte et de fabrication : la table validee le 2026-12-31 et ses garde-fous."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

DB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DB / "scripts"))
import validate_cross_references as v  # noqa: E402

FILES = ["world/quests.json", "systems/professions.json", "items/profession_recipes.json"]
REAL = {f: json.loads((DB / f).read_text(encoding="utf-8")) for f in FILES}
MIN_LEVEL = {1: 1, 21: 17, 41: 37, 61: 57, 81: 77}
BOARD = {1: "havreden_contracts", 21: "havreden_contracts", 41: "rochebourg_contracts",
         61: "rochebourg_contracts", 81: "caer_isthrel_contracts"}
PAY = {  # tranche -> (or, XP de base) des rangs internes C, B, A, S
    1: [(60, 11), (120, 21), (180, 36), (300, 52)],
    21: [(120, 16), (240, 30), (360, 52), (600, 75)],
    41: [(240, 17), (480, 32), (720, 55), (1200, 79)],
    61: [(480, 27), (960, 52), (1440, 89), (2400, 129)],
    81: [(960, 54), (1920, 103), (2880, 177), (4800, 257)],
}
QTY = {"recolte": [10, 20, 30, 45], "fabrication": [1, 2, 3, 5]}


def errors_after(change) -> list:
    docs = copy.deepcopy(REAL)
    change(docs)
    with tempfile.TemporaryDirectory() as tmp:
        for f, d in docs.items():
            (Path(tmp) / f).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / f).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        return v.validate_trade_contracts(Path(tmp))


def trades(d):
    return d["world/quests.json"]["contract_limits"]["trades"]


def quest(d, qid):
    return next(q for q in d["world/quests.json"]["quests"] if q["id"] == qid)


def recipe(d, rid):
    return next(r for r in d["items/profession_recipes.json"]["recipes"] if r["id"] == rid)


class TradeContracts(unittest.TestCase):
    def test_the_forty_contracts_match_the_validated_table(self):
        by_id = {q["id"]: q for q in REAL["world/quests.json"]["quests"]}
        seen = 0
        for family, qty in QTY.items():
            for tranche, (lo, pay) in enumerate(PAY.items(), start=1):
                for i, rank in enumerate("cbas"):
                    q = by_id[f"q_contract_{family}_{rank}_{lo}"]
                    seen += 1
                    self.assertEqual((q["min_level"], q["quest_board"], q["contract_band"]),
                                     (MIN_LEVEL[lo], BOARD[lo], [lo, lo + 19]), q["id"])
                    self.assertEqual((q["rewards"]["gold"], q["rewards"]["base_xp"]), pay[i], q["id"])
                    self.assertEqual((q["objectives"][0]["rank"], q["objectives"][0]["count"]),
                                     (tranche, qty[i]), q["id"])
        self.assertEqual(seen, 40)
        self.assertEqual(seen, sum("_recolte_" in i or "_fabrication_" in i for i in by_id))

    def test_shipped_data_is_valid(self):
        self.assertEqual(errors_after(lambda d: None), [])

    def test_bad_data_is_refused(self):
        cases = {
            "bloc absent": lambda d: d["world/quests.json"]["contract_limits"].pop("trades"),
            "trop de cartes": lambda d: trades(d).__setitem__("board_cards_max", 4),
            "metier inconnu": lambda d: trades(d)["families"]["gathering"]["professions"].append("smelter"),
            "glaneur en fabrication": lambda d: trades(d)["families"]["crafting"]["professions"].append("gleaner"),
            "limite du jour absente": lambda d: trades(d)["families"]["crafting"].pop("daily_turn_ins"),
            "metier oublie": lambda d: trades(d)["families"]["crafting"]["professions"].remove("cook"),
            "rang et tranche": lambda d: quest(d, "q_contract_recolte_c_21")["objectives"][0].__setitem__("rank", 3),
            "hors tableau": lambda d: quest(d, "q_contract_recolte_c_21").pop("quest_board"),
            "matiere sans marqueur": lambda d: recipe(d, "recipe_healing_salve").pop("finished_item"),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.assertTrue(errors_after(change))


if __name__ == "__main__":
    unittest.main()
