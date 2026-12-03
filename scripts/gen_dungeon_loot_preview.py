#!/usr/bin/env python3
"""Genere world/dungeon_loot_preview.json : le « butin possible » de chaque palier de donjon.

Une seule source de verite, rien d'ecrit a la main (2026-12-03, butin propre aux donjons) :
pour chaque donjon ouvert de world/dungeons.json et chacun de ses paliers, la liste
  - des pieces de la panoplie de donjon de CE mode (items/panoplies.json sets.<cle>.dungeon) ;
  - des exclusifs du boss (items/uniques.json exclusive + source.exclusive_boss) ;
  - des uniques favorises du boss (source.signature_monsters contient boss.id),
dont le niveau requis est atteint par le niveau le plus haut des monstres du palier
(difficulties.<palier>.level_range[1], sinon level_range[1] du donjon), avec le RANG REEL
(1-5 = tranche de ce niveau, items/uniques.json _meta.rank_system ; une piece de panoplie
porte la bande de son set, comme le serveur la construit).

Format : {"_meta": {...}, "dungeons": {dungeon_id: {palier: [{"id", "rank", "kind"}]}}}
kind = "panoplie" | "exclusive" | "favored". Le client affiche cette liste telle quelle.

  python scripts/gen_dungeon_loot_preview.py          # ecrit le fichier
  python scripts/gen_dungeon_loot_preview.py --check  # echoue si le fichier est perime
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "world" / "dungeon_loot_preview.json"


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def build():
    dungeons = load("world/dungeons.json")["dungeons"]
    uniques = load("items/uniques.json")
    panoplies = load("items/panoplies.json")
    rank_system = uniques["_meta"]["rank_system"]
    bands = []  # (rank, lo, hi, label)
    for key, val in rank_system.items():
        if key.startswith("rang_"):
            lo, hi = val["level_range"]
            bands.append((int(key[5:]), lo, hi, val["rank_label"]))
    bands.sort()
    band_rank = {label: rank for rank, _, _, label in bands}

    def rank_for_level(level):
        for rank, lo, hi, _ in bands:
            if lo <= level <= hi:
                return rank
        return bands[-1][0] if level > bands[-1][2] else bands[0][0]

    out = {}
    for d in dungeons:
        if d.get("structure", {}).get("spawn_model") != "fixed_groups":
            continue
        boss = d.get("boss", {}).get("id", "")
        if not boss:
            continue
        tiers = {}
        for tier, td in d.get("difficulties", {}).items():
            if tier.startswith("_") or not isinstance(td, dict):
                continue
            lr = td.get("level_range") or d.get("level_range") or [1, 1]
            level = int(lr[1])
            rank = rank_for_level(level)
            entries = []
            for key, s in panoplies["sets"].items():
                if key.startswith("_") or not isinstance(s, dict):
                    continue
                dj = s.get("dungeon")
                if not dj or dj.get("boss_id") != boss or dj.get("mode") != tier:
                    continue
                for slot in sorted(s["pieces"]):
                    entries.append({"id": s["pieces"][slot]["id"], "rank": band_rank[s["band"]], "kind": "panoplie"})
            for u in uniques["uniques"]:
                src = u.get("source", {})
                if u.get("level_req", 999) > level:
                    continue
                if u.get("exclusive") and src.get("exclusive_boss") == boss:
                    entries.append({"id": u["id"], "rank": rank, "kind": "exclusive"})
            for u in uniques["uniques"]:
                sig = u.get("source", {}).get("signature_monsters", {})
                if u.get("legacy") or u.get("exclusive") or u.get("level_req", 999) > level:
                    continue
                if boss in sig.get("monster_ids", []):
                    entries.append({"id": u["id"], "rank": rank, "kind": "favored"})
            tiers[tier] = entries
        out[d["id"]] = tiers
    return {
        "_meta": {
            "generated_by": "scripts/gen_dungeon_loot_preview.py",
            "_comment": "GENERE, ne pas editer a la main (relancer le script ; --check en CI). Butin possible par donjon et par palier : panoplie de donjon du mode, exclusifs du boss, uniques favorises du boss, avec le rang reel (1-5 = C-SS en data, affiche D-S). Lu par le client (dungeon_entry_popup.gd), qui l'affiche tel quel.",
        },
        "dungeons": out,
    }


def render(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main():
    text = render(build())
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print("world/dungeon_loot_preview.json est perime : python scripts/gen_dungeon_loot_preview.py")
            return 1
        print("OK : butin possible des donjons a jour")
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"ecrit {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
