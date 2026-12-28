"""Read-only dependency audit using live Havreden spawn areas, not expedition placeholders."""
import json
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]
def load(p):
    return json.loads((ROOT / p).read_text(encoding='utf8'))

def catalog():
    recipes = load('items/profession_recipes.json')['recipes']
    outputs = defaultdict(list)
    for r in recipes:
        outputs[r['output_item']].append(r)
    sources = defaultdict(list)
    mobs = {m['id']: m for m in load('entities/monsters.json')['monsters']}
    tables = load('items/loot_tables.json')['monster_loot_tables']
    village = next(z for z in load('world/zones.json')['zones'] if z['id'] == 'village')
    for area in village['spawn_areas']:
        for spawn in area['mobs']:
            mid = spawn['id']
            key = mobs[mid].get('loot_table_id', mid.removeprefix('mob_').removeprefix('boss_'))
            table = tables.get(key, [])
            if isinstance(table, str):
                table = tables[table]
            for entry in table:
                low = max(area['level_range'][0], entry.get('min_level', 1))
                high = min(area['level_range'][1], entry.get('max_level', 100))
                if low <= high:
                    sources[entry['item_id']].append(dict(kind='monster', area=area['id'], mob=mid,
                        low=low, high=high, area_max=area['level_range'][1], chance=entry.get('chance', 1),
                        mean_quantity=(entry.get('min', 1)+entry.get('max', 1))/2))
    for name, node in load('world/gather_nodes.json')['node_types'].items():
        if not isinstance(node, dict):
            continue
        for rank, row in node.get('resources_by_rank', {}).items():
            for entry in [dict(id=row['main'], chance=1)] + row.get('secondary', []):
                sources[entry['id']].append(dict(kind='gather', node=name, rank=int(rank),
                    low=(int(rank)-1)*20, high=int(rank)*20, area_max=int(rank)*20,
                    chance=entry['chance']))
    for rank in range(1, 6):
        sources[f'mat_breath_ash_r{rank}'].append(dict(kind='universal', low=(rank-1)*20+1,
            high=rank*20, area_max=rank*20, chance=load('items/loot_tables.json')['base_drops']['universal_material']['by_rank'][rank-1]['chance']))
        sources[f'mat_rift_ember_r{rank}'].append(dict(kind='rift', low=(rank-1)*20+1,
            high=rank*20, area_max=rank*20, chance=1))
    return recipes, outputs, sources

def leaves(item, outputs, visiting=()):
    if item in visiting:
        raise ValueError(f'cycle: {visiting} -> {item}')
    if item not in outputs:
        return {item}
    # Canonical lowest-level path, also exposes old-tier ingredients hidden by an intermediate.
    recipe = min(outputs[item], key=lambda r:(r['profession_level'], r['id']))
    return set().union(*(leaves(m['id'], outputs, visiting+(item,)) for m in recipe['materials']))

def entry_missing():
    recipes, outputs, sources = catalog()
    failures = {}
    for r in recipes:
        if r['rank'] != 1:
            continue
        missing = [m for m in sorted(leaves(r['output_item'], outputs))
            if not any(s['area_max'] <= 20 for s in sources[m])]
        if missing:
            failures[r['id']] = missing
    return failures

if __name__ == '__main__':
    for recipe, missing in entry_missing().items():
        print(recipe, ', '.join(missing))
