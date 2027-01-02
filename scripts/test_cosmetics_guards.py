"""Catalogue des cosmetiques (2026-12-22) : la garde validate_cosmetics_catalog de
validate_cross_references.py doit ACCEPTER la data livree et REFUSER : un type inconnu, un id
en double (tous types confondus), un effet aura / trail / arrival sans visual ou avec un visual
vide, deux auras au meme visual, un effet du monde vendu en boutique, un visual sur un autre type,
un type aura / aura_large / trail / arrival retire de _meta.types,
un meme visuel a la fois petite et grande aura. Chaque cas modifie une copie en memoire.
Usage : python scripts/test_cosmetics_guards.py"""
import copy, json, shutil, sys, tempfile
from pathlib import Path

db = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(db / "scripts"))
import validate_cross_references as v  # noqa: E402

REAL = json.loads((db / "ui" / "cosmetics.json").read_text(encoding="utf-8"))


def errors_for(change):
    doc = copy.deepcopy(REAL)
    change(doc)
    tmp = Path(tempfile.mkdtemp())
    try:
        (tmp / "ui").mkdir()
        (tmp / "ui" / "cosmetics.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return v.validate_cosmetics_catalog(tmp)
    finally:
        shutil.rmtree(tmp)


def entry(doc, cid):
    return next(c for c in doc["cosmetics"] if c["id"] == cid)


CASES = [
    ("type inconnu", lambda d: entry(d, "trail_embers").update(type="halo"), "absent de _meta.types"),
    ("id en double entre types", lambda d: d["cosmetics"].append(
        {"id": "aura_legend_phoenix", "type": "title", "acquisition": "grant", "price_diamonds": 0}), "id en double"),
    ("visual absent", lambda d: entry(d, "arrival_thunder").pop("visual"), "visual obligatoire"),
    ("visual vide", lambda d: entry(d, "aura_basic_ember").update(visual=" "), "visual obligatoire"),
    ("visual en double", lambda d: entry(d, "aura_legend_fox").update(visual="legend_phoenix"), "deja utilise"),
    ("trace Fondateur en boutique", lambda d: entry(d, "trail_founder_seal").update(acquisition="shop", price_diamonds=300), "ne se vend pas"),
    ("acquisition absente = shop", lambda d: entry(d, "arrival_founder_seal").pop("acquisition"), "ne se vend pas"),
    ("visual sur un titre", lambda d: entry(d, "title_fondateur").update(visual="thunder"), "reserve aux types"),
    ("type retire de _meta", lambda d: d["_meta"]["types"].remove("arrival"), "type 'arrival' manquant"),
    ("grande aura retiree de _meta", lambda d: d["_meta"]["types"].remove("aura_large"), "type 'aura_large' manquant"),
    ("grande aura sans visual", lambda d: entry(d, "aura_founder_archangel").pop("visual"), "visual obligatoire"),
    ("aura Fondateur en boutique", lambda d: entry(d, "aura_founder_archangel").update(
        acquisition="shop", price_diamonds=1000), "ne se vend pas"),
    ("aura en vente sans prix", lambda d: entry(d, "aura_legend_fox").update(price_diamonds=0), "en vente sans prix"),
    ("prix sur un effet pas en vente", lambda d: entry(d, "trail_founder_seal").update(price_diamonds=300), "pas en vente"),
    ("meme visuel petite et grande", lambda d: entry(d, "aura_legend_fox").update(visual="basic_koi"),
     "a la fois petite aura"),
]


def main():
    failures = 0
    base = v.validate_cosmetics_catalog(db)
    if base:
        print("ECHEC data livree refusee :", base)
        failures += 1
    else:
        print("OK  data livree acceptee")
    for name, change, expected in CASES:
        errs = errors_for(change)
        if any(expected in e for e in errs):
            print(f"OK  {name} refuse")
        else:
            print(f"ECHEC {name} : attendu '{expected}', obtenu {errs}")
            failures += 1
    print(f"{len(CASES) + 1 - failures}/{len(CASES) + 1} cas conformes")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
