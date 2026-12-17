"""Evenements DATES (2026-12-17) : la garde CI (validate_cross_references.py, etape
12w, validate_event_calendar) doit REFUSER une date ou une heure invalide, une fin qui
n'est pas apres le debut, deux evenements dates du meme type qui se chevauchent, une
reference inexistante (reward_value, replaces, icone), et ACCEPTER les cas valides.
Chaque cas ajoute des entrees au VRAI calendrier, dans une copie temporaire.
Usage : python scripts/test_event_calendar_dated.py"""
import json, sys, shutil, tempfile, copy
from pathlib import Path
db = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(db / "scripts"))
import validate_cross_references as v  # noqa: E402
import validate_cross_references as v
cal0 = json.loads((db / "world/event_calendar.json").read_text(encoding="utf-8"))
def ent(i, val, d0, t0, d1, t1, **kw):
    e = {"id": i, "reward_value": val, "icon": "xp", "name_fr": "x", "name_en": "x", "description_fr": "x",
         "description_en": "x", "start": {"date": d0, "time": t0}, "end": {"date": d1, "time": t1}}
    e.update(kw); return e
cases = {
 "valide": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00")], 0),
 "valide_types_differents_chevauchants": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00"), ent("b","double_drop","2026-12-27","18:00","2026-12-29","23:00")], 0),
 "valide_bout_a_bout": ([ent("a","double_xp","2026-12-26","18:00","2026-12-27","18:00"), ent("b","weekend_xp","2026-12-27","18:00","2026-12-29","23:00")], 0),
 "date_invalide": ([ent("a","double_xp","2026-02-30","18:00","2026-03-02","23:00")], 1),
 "date_mal_formee": ([ent("a","double_xp","26/12/2026","18:00","2026-12-28","23:00")], 1),
 "heure_invalide": ([ent("a","double_xp","2026-12-26","25:00","2026-12-28","23:00")], 1),
 "heure_02": ([ent("a","double_xp","2027-03-28","02:30","2027-03-29","23:00")], 1),
 "fin_avant_debut": ([ent("a","double_xp","2026-12-28","18:00","2026-12-26","23:00")], 1),
 "fin_egale_debut": ([ent("a","double_xp","2026-12-28","18:00","2026-12-28","18:00")], 1),
 "chevauchement_meme_type": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00"), ent("b","weekend_xp","2026-12-28","12:00","2026-12-30","23:00")], 1),
 "reward_inconnue": ([ent("a","triple_xp","2026-12-26","18:00","2026-12-28","23:00")], 1),
 "replaces_inconnu": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00", replaces="nope")], 1),
 "icone_inconnue": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00", icon="star")], 1),
 "id_double": ([ent("weekend_xp","double_xp","2026-12-26","18:00","2026-12-28","23:00")], 1),
 "date_et_weeks": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00", weeks=[0])], 1),
 "nom_manquant": ([ent("a","double_xp","2026-12-26","18:00","2026-12-28","23:00", name_en="")], 1),
}
bad = 0
for name, (extra, want_err) in cases.items():
    tmp = Path(tempfile.mkdtemp())
    (tmp/"world").mkdir(); (tmp/"config").mkdir()
    shutil.copy(db/"config/rewards.json", tmp/"config/rewards.json")
    # Les evenements dates deja programmes sont retires de la copie : les cas ci-dessus
    # testent la garde avec leurs propres dates, sans dependre du calendrier du moment
    # (le vrai calendrier est valide par validate_cross_references.py).
    cal = copy.deepcopy(cal0)
    cal["events"] = [e for e in cal["events"] if "date" not in (e.get("start") or {})] + extra
    (tmp/"world/event_calendar.json").write_text(json.dumps(cal), encoding="utf-8")
    errs = v.validate_event_calendar(tmp)
    ok = bool(errs) == bool(want_err)
    bad += not ok
    print(("OK  " if ok else "FAIL"), name, "->", errs[:2])
    shutil.rmtree(tmp)
print("echecs:", bad, "/", len(cases)); sys.exit(1 if bad else 0)
