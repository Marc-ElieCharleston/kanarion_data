#!/usr/bin/env python3
"""Ecrit les 40 contrats de recolte et de fabrication dans world/quests.json.

Chiffres valides par Charleston le 2026-12-31 : 5 tranches x 4 rangs de contrat x 2 familles.
L'or et l'XP de base sont ceux du contrat « Endurance » de la meme tranche et du meme rang
(lus dans quests.json, jamais recopies ici). Les textes viennent de
scripts/trade_contract_texts.json.

    python scripts/gen_trade_contracts.py            # reecrit les 40 contrats
    python scripts/gen_trade_contracts.py --check    # CI : echoue si la data differe
"""
import json
import re
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent
QUESTS = DB / "world" / "quests.json"
TEXTS = Path(__file__).resolve().parent / "trade_contract_texts.json"

PLACEHOLDER = "[À ÉCRIRE]"
LETTERS = {"C": "D", "B": "C", "A": "B", "S": "A"}  # rang interne -> lettre affichee
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}
BANDS = [(1, 20), (21, 40), (41, 60), (61, 80), (81, 100)]
FAMILIES = {
    "recolte": ("gather_resources", {"C": 10, "B": 20, "A": 30, "S": 45}),
    "fabrication": ("craft_finished_items", {"C": 1, "B": 2, "A": 3, "S": 5}),
}
ID_RE = re.compile(r'^      "id": "q_contract_(recolte|fabrication)_')
LAST_COMBAT_ID = '      "id": "q_contract_arene_s_81",'


def contracts(quests: list, texts: dict) -> list:
    model = {q["id"]: q for q in quests}
    out = []
    for family, (template, quantities) in FAMILIES.items():
        for tranche, (lo, hi) in enumerate(BANDS, start=1):
            for rank, count in quantities.items():
                ref = model[f"q_contract_endurance_{rank.lower()}_{lo}"]
                words = {"n": count, "rang": ROMAN[tranche], "tranche": f"{lo}-{hi}"}

                def txt(lang, key):
                    value = texts[family][lang][key]
                    for k, v in words.items():
                        value = value.replace("{" + k + "}", str(v))
                    return value

                goal = "objectif_un" if count == 1 else "objectif"
                out.append({
                    "id": f"q_contract_{family}_{rank.lower()}_{lo}",
                    "type": "repeatable",
                    "zone": ref["zone"],
                    "min_level": ref["min_level"],
                    "contract_rank": rank,
                    "contract_band": [lo, hi],
                    "quest_board": ref["quest_board"],
                    "title_fr": f"{txt('fr', 'titre')} (rang {LETTERS[rank]})",
                    "title_en": f"{txt('en', 'titre')} (rank {LETTERS[rank]})",
                    "summary_fr": txt("fr", "resume"),
                    "summary_en": txt("en", "resume"),
                    "repeatable": True,
                    "objectives": [{
                        "template": template,
                        "rank": tranche,
                        "count": count,
                        "description_fr": txt("fr", goal),
                        "description_en": txt("en", goal),
                    }],
                    "rewards": {"base_xp": ref["rewards"]["base_xp"], "gold": ref["rewards"]["gold"]},
                })
    return out


def render(quest: dict) -> list:
    body = json.dumps(quest, ensure_ascii=False, indent=2).split("\n")
    return ["    " + line for line in body[:-1]] + ["    },"]


def rebuild(text: str) -> str:
    lines = text.split("\n")
    kept, i = [], 0
    while i < len(lines):
        if lines[i] == "    {" and i + 1 < len(lines) and ID_RE.match(lines[i + 1]):
            while lines[i] != "    },":
                i += 1
            i += 1
            continue
        kept.append(lines[i])
        i += 1
    at = kept.index(LAST_COMBAT_ID)
    while kept[at] != "    },":
        at += 1
    texts = json.loads(TEXTS.read_text(encoding="utf-8"))
    block = [l for q in contracts(json.loads("\n".join(kept))["quests"], texts) for l in render(q)]
    return "\n".join(kept[:at + 1] + block + kept[at + 1:])


def missing_texts() -> int:
    texts = json.loads(TEXTS.read_text(encoding="utf-8"))
    return sum(v == PLACEHOLDER for f in FAMILIES for lang in ("fr", "en") for v in texts[f][lang].values())


def main() -> int:
    before = QUESTS.read_bytes().decode("utf-8")
    after = rebuild(before.replace("\r\n", "\n"))
    if "--check" in sys.argv[1:]:
        if after != before.replace("\r\n", "\n"):
            print("[trade_contracts] world/quests.json differe : lancer python scripts/gen_trade_contracts.py")
            return 1
        print(f"[trade_contracts] OK, 40 contrats, {missing_texts()} textes a ecrire")
        return 0
    QUESTS.write_bytes(after.encode("utf-8"))
    print(f"[trade_contracts] 40 contrats ecrits, {missing_texts()} textes a ecrire")
    return 0


if __name__ == "__main__":
    sys.exit(main())
