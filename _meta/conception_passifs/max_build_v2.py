"""Max obtenable par build avec 99 et 100 points, sur les vraies regles de l'arbre V2.
Usage : python -I _meta/conception_passifs/max_build_v2.py classes/passive_tree.json   (~3 min)

Glouton multi-depart (30 essais) : achete a chaque pas le rang, le notable ou le chemin complet qui
rapporte le plus par point, en respectant chemins, groupes de choix, un seul mega, mega et ponts
incompatibles. Personnage de reference niveau 80-100 (REF). Les mecaniques (bonus conditionnels)
ne sont pas chiffrees : seules les stats le sont. L'esquive est un % d'esquive direct en combat
(damage_calculator.cpp, plafond 95, la precision ne la contre pas)."""
import json, sys, heapq, random, collections
t = json.load(open(sys.argv[1], encoding="utf-8"))
BUDGETS = [99, 100]
N = {n["id"]: n for n in t["nodes"]}
ADJ = collections.defaultdict(list)
for a, b in t["edges"]:
    ADJ[a].append(b); ADJ[b].append(a)
C = t["rules"]["costs"]
CENTER = "pt_center"
def maxr(n): return n.get("max_rank", 1)
def rank_cost(n): return 1 if n["kind"] in ("small", "bridge_small") else C[n["kind"]]
def is_bridge(n): return n["kind"] in ("bridge_small", "hybrid")
def gains(n, r=1):
    g = collections.Counter()
    for e in n.get("effects", []):
        if not e.get("stat"): continue
        v = e.get("value_per_rank", e.get("value", 0)) * (r if "value_per_rank" in e else 1)
        g[(e["stat"], e["op"])] += v
    return g
# --- reference character (lvl ~80-100, stats points spent in the main stat) ---
REF = dict(atk=300, mag=300, hp=2000, armor=150, magic_resist=150, crit=10, crit_dmg=150, flee=10)
def totals(alloc):
    s = collections.Counter()
    for i, r in alloc.items():
        for k, v in gains(N[i], r).items(): s[k] += v
    return s
def stat(s, name):
    return (REF.get(name, 0) + s[(name, "add_flat")]) * (1 + s[(name, "add_percent")] / 100) if name in REF else s[(name, "add_flat")] + s[(name, "add_percent")]
def crit_factor(s):
    c = min(100, stat(s, "crit")); cd = stat(s, "crit_dmg")
    return 1 + c / 100 * (cd - 100) / 100
def dmg(s, main):
    pen = s[("armor_pen" if main == "atk" else "magic_pen", "add_flat")]
    return stat(s, main) / REF[main] * (1 + s[("damage_percent", "add_flat")] / 100) * crit_factor(s) / crit_factor(collections.Counter()) * (1 + pen / 200)
def ehp(s):
    dr = min(75, s[("damage_reduction", "add_flat")])
    return stat(s, "hp") / REF["hp"] * (1 + (stat(s, "armor") - REF["armor"]) / 300) / (1 - dr / 100)
SCORES = {
    "physique (degats ATQ)": lambda s: dmg(s, "atk"),
    "magie (degats MAG)": lambda s: dmg(s, "mag"),
    "mixte (ATQ x MAG)": lambda s: (dmg(s, "atk") * dmg(s, "mag")) ** 0.5,
    "tank (PV effectifs)": ehp,
    "esquive (PV effectifs par l'esquive)": lambda s: (0.9 / (1 - min(95, stat(s, "flee")) / 100)) * (1 + (stat(s, "magic_resist") - REF["magic_resist"]) / 600) * stat(s, "hp") / REF["hp"],
    "soin (puissance de soin)": lambda s: (1 + s[("heal_power", "add_flat")] / 100) * stat(s, "mag") / REF["mag"],
}
def can_buy(alloc, i):
    n = N[i]
    if i == CENTER or alloc.get(i, 0) >= maxr(n): return False
    if n["kind"] == "mega" and any(N[x]["kind"] == "mega" for x in alloc): return False
    if n["kind"] == "mega" and any(is_bridge(N[x]) for x in alloc): return False
    if is_bridge(n) and any(N[x]["kind"] == "mega" for x in alloc): return False
    ch = n.get("choice")
    if ch and any(N[x].get("choice", {}).get("group") == ch["group"] and x != i for x in alloc): return False
    if alloc.get(i, 0) > 0: return True
    for nb in ADJ[i]:
        if nb == CENTER: return True
        if nb in alloc and alloc[nb] >= maxr(N[nb]): return True
    return False
def spent(alloc): return sum(rank_cost(N[i]) * r for i, r in alloc.items())
def path_to(alloc, target):
    """cheapest full-rank path to target (Dijkstra), list of ids to fill, or None"""
    dist = {CENTER: 0}; prev = {}; pq = [(0, CENTER)]
    def passes(x): return x == CENTER or (x in alloc and alloc[x] >= maxr(N[x]))
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 1e9): continue
        if u == target: break
        if u != CENTER and not passes(u) and u != target and u not in prev: pass
        if u != CENTER and u != target and not passes(u) and u in prev and False: pass
        for v in ADJ[u]:
            if u != CENTER and not (passes(u) or u in prev): continue
            nv = N[v]; c = 0 if passes(v) else rank_cost(nv) * (maxr(nv) - alloc.get(v, 0))
            if d + c < dist.get(v, 1e9): dist[v] = d + c; prev[v] = u; heapq.heappush(pq, (d + c, v))
    if target not in dist: return None
    p = []; x = target
    while x != CENTER:
        if not passes(x): p.append(x)
        x = prev[x]
    return p[::-1]
def apply(alloc, ids, full=True):
    a = dict(alloc)
    for i in ids:
        if not can_buy(a, i): return None
        a[i] = maxr(N[i]) if full else a.get(i, 0) + 1
    return a
def run(score, budget, rng, noise):
    alloc = {}
    while True:
        base = score(totals(alloc)); left = budget - spent(alloc); best = None
        for i in N:
            if i == CENTER or alloc.get(i, 0) >= maxr(N[i]): continue
            cands = []
            if can_buy(alloc, i): cands.append(apply(alloc, [i], full=False))
            p = path_to(alloc, i)
            if p: cands.append(apply(alloc, p))
            for a in cands:
                if not a: continue
                c = spent(a) - spent(alloc)
                if c <= 0 or c > left: continue
                r = (score(totals(a)) - base) / c * (1 + rng.uniform(-noise, noise))
                if best is None or r > best[0]: best = (r, a)
        if not best or best[0] <= 0:
            # spend leftovers on anything reachable (no value) is pointless : stop
            return alloc
        alloc = best[1]
def best_of(score, budget, tries=30):
    rng = random.Random(7); out = None
    for k in range(tries):
        a = run(score, budget, rng, 0 if k == 0 else 0.35)
        v = score(totals(a))
        if out is None or v > out[0]: out = (v, a)
    return out
for name, fn in SCORES.items():
    for b in BUDGETS:
        v, a = best_of(fn, b)
        s = totals(a)
        arms = collections.Counter(N[i]["arm"] or "pont" for i in a)
        notable = [N[i]["name_fr"] for i in a if N[i]["kind"] not in ("small", "bridge_small")]
        key = {k[0] + ("%" if k[1] == "add_percent" else ""): round(v2, 1) for k, v2 in s.items() if v2}
        print(f"{name:26} {b:3} pts  x{v:.2f}  (depense {spent(a)})  bras {dict(arms)}")
        if b == BUDGETS[-1]:
            print("     ", key); print("      grands :", ", ".join(notable))
