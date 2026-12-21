"""Validate open dungeons and derive their SQL templates from the JSON.

Source of truth for an open dungeon ("type": "open_instance",
"structure.spawn_model": "fixed_groups") is world/dungeons.json:
floors, monster groups (composition + position), boss, entry position.
world/zones.json only carries the per-floor zone (gate, outline, backdrop)
and must NOT redeclare monsters. This script refuses any drift between the
two, and is the only producer of the dungeon_templates rows the dungeon
service reads at entry.

Usage:
  python scripts/dungeon_content.py                      # validate every open dungeon
  python scripts/dungeon_content.py --dungeon dungeon_rat_den
  python scripts/dungeon_content.py --front ../kanarion_front   # also check scenes exist
  python scripts/dungeon_content.py --sql out.sql        # write the template upserts
  python scripts/dungeon_content.py --check-sql <migration.sql>  # migration matches data

Exit code 1 on any error. Never writes to a database.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_GROUPS_PER_FLOOR = 6
MAX_MEMBERS_PER_GROUP = 10  # 10 entities per side (Charleston, 2026-09-24): the monster side is capped at 10


def load(root, rel):
    return json.loads((root / rel).read_text(encoding='utf-8'))


def point_in_polygon(x, y, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def edge_distance(x, y, poly):
    """Distance from (x, y) to the nearest edge of the polygon (presence area_polygon_clearance)."""
    best = None
    for i in range(len(poly)):
        (ax, ay), (bx, by) = poly[i - 1], poly[i]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2))
        d = ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** 0.5
        best = d if best is None else min(best, d)
    return best


def open_dungeons(content):
    return [d for d in content['dungeons']
            if d.get('type') == 'open_instance'
            and d.get('structure', {}).get('spawn_model') == 'fixed_groups']


def zone_id_for(dungeon, floor, difficulty):
    return dungeon['zone_id_pattern'].format(
        zone_prefix=dungeon['zone_prefix'], floor=floor, difficulty=difficulty)


def dungeon_keys(root):
    """items/consumables.json dungeon_keys: key id -> the dungeon its effect opens."""
    return {k['id']: k.get('effect', {}).get('dungeon_id')
            for k in load(root, 'items/consumables.json').get('dungeon_keys', [])}


def validate_tiers(root, dungeon):
    """Keys and tier order (owner, 2026-10-15): ONE key per dungeon for every keyed tier,
    and a tier opens once the player has cleared the one named by requires_cleared."""
    errors = []
    did = dungeon['id']
    keys = dungeon_keys(root)
    tiers = dungeon.get('difficulties', {})
    required = {s.get('key_required') for s in tiers.values()} - {None}
    if len(required) > 1:
        errors.append(f'{did}: one key per dungeon, its tiers ask for {sorted(required)}')
    for tier, settings in tiers.items():
        key = settings.get('key_required')
        if key is not None and keys.get(key) != did:
            errors.append(f'{did} {tier}: key_required {key!r} is not a dungeon_keys item '
                          f'whose effect.dungeon_id is {did}')
        prev = settings.get('requires_cleared')
        if prev is not None and (prev == tier or prev not in tiers):
            errors.append(f'{did} {tier}: requires_cleared {prev!r} must be another tier of {did}')
    for tier in tiers:  # requires_cleared chains must end on a free tier, never loop
        seen, cur = set(), tier
        while cur is not None and cur not in seen:
            seen.add(cur)
            cur = tiers.get(cur, {}).get('requires_cleared')
        if cur is not None:
            errors.append(f'{did} {tier}: requires_cleared loops')
            break
    return errors


def _walk_ids(node, out):
    """Every dict carrying an "id" in a nested JSON tree, by id."""
    if isinstance(node, dict):
        if isinstance(node.get('id'), str):
            out.setdefault(node['id'], node)
        for v in node.values():
            _walk_ids(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_ids(v, out)
    return out


def validate_tier_content(root, dungeon):
    """Per-tier settings (2026-10-29): same floors for every tier, a tier moves the
    monster level (mob_level_offset), scales HP / attack of every monster of every floor
    (hp_multiplier / atk_multiplier, 25/11), may retune the star roll (star_weights) and adds
    skills to chosen monsters (extra_skills, sent by presence to combat). A tier skill
    that declares `replaces` must replace a skill the monster really has. Every tier has
    its value in config/rewards.json multiplier_families.dungeon_difficulty."""
    errors = []
    did = dungeon['id']
    skills = _walk_ids(load(root, 'skills/monster_skills.json'), {})
    monsters = _walk_ids(load(root, 'entities/monsters.json'), {})
    reward_tiers = (load(root, 'config/rewards.json').get('multiplier_families', {})
                    .get('dungeon_difficulty', {}).get('values', {}))
    present = {m for fl in dungeon.get('floors', []) for g in fl.get('monster_groups', [])
               for m in g.get('members', [])}
    top = max((fl.get('mob_level_range', [0, 0])[1] for fl in dungeon.get('floors', [])), default=0)
    for tier, settings in dungeon.get('difficulties', {}).items():
        where = f'{did} {tier}'
        if tier not in reward_tiers:
            errors.append(f'{where}: no config/rewards.json dungeon_difficulty value for this tier')
        offset = settings.get('mob_level_offset', 0)
        if not isinstance(offset, int) or offset < 0 or top + offset > 100:
            errors.append(f'{where}: mob_level_offset {offset!r} must be an int >= 0 '
                          f'keeping the top floor ({top}) at most 100')
        weights = settings.get('star_weights')
        if weights is not None:
            ok = isinstance(weights, dict) and weights and all(
                k in {'0', '1', '2', '3', '4', '5'} and isinstance(v, (int, float)) and v >= 0
                for k, v in weights.items()) and sum(weights.values()) > 0
            if not ok:
                errors.append(f'{where}: star_weights must map stars "0".."5" to weights >= 0, sum > 0')
        lr = settings.get('level_range')
        if lr is not None and not (isinstance(lr, list) and len(lr) == 2
                                   and all(isinstance(x, int) for x in lr) and lr[0] <= lr[1]):
            errors.append(f'{where}: level_range must be [min, max]')
        # Regle unique du palier (25/11, decision Charleston) : PV et attaque de tous les monstres
        # de tous les etages, lus par presence (world/dungeon_fixed_groups.cpp), bornes du combat.
        # boss_stat_multipliers (Caldeira, decision Charleston 2026-12-09): the BOSS of the boss floor only,
        # read by server-combat (content/boss_mechanic_catalog.cpp). Absent = x1.
        bsm = settings.get('boss_stat_multipliers')
        if bsm is not None:
            keys = {k for k in bsm if not k.startswith('_')} if isinstance(bsm, dict) else set()
            if not isinstance(bsm, dict) or keys != {'hp', 'atk', 'mag', 'def', 'magic_resist'}:
                errors.append(f'{where}: boss_stat_multipliers needs exactly hp, atk, mag, def, magic_resist')
            else:
                for k in keys:
                    v = bsm[k]
                    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.1 <= v <= 50:
                        errors.append(f'{where}: boss_stat_multipliers.{k} = {v!r} must be in [0.1, 50]')
        for field in ('hp_multiplier', 'atk_multiplier'):
            mult = settings.get(field)
            if mult is not None and (isinstance(mult, bool) or not isinstance(mult, (int, float))
                                     or not 0.1 <= mult <= 50):
                errors.append(f'{where}: {field} = {mult!r} must be a number in [0.1, 50] '
                              f'(the combat server clamps there)')
        for mob, extra in (settings.get('extra_skills') or {}).items():
            if mob not in present:
                errors.append(f'{where}: extra_skills names {mob}, absent from the floors')
                continue
            kit = (monsters.get(mob) or {}).get('skills', [])
            for sk in extra if isinstance(extra, list) else [extra]:
                skill = skills.get(sk)
                if skill is None:
                    errors.append(f'{where}: extra skill {sk!r} of {mob} is not in monster_skills.json')
                    continue
                rep = skill.get('replaces')
                if rep is not None and rep not in kit:
                    errors.append(f'{where}: {sk} replaces {rep!r}, which {mob} does not have')
    return errors


def rank_bands(root):
    """items/equipment_scaling.json tier_system.tiers -> [(rank, level_min, level_max)], rank 1-based
    in level order: the rank of a monster is the rank of its level (same table as the loot)."""
    tiers = load(root, 'items/equipment_scaling.json')['tier_system']['tiers']
    bands = sorted((t['level_range'][0], t['level_range'][1]) for k, t in tiers.items() if not k.startswith('_'))
    return [(i + 1, lo, hi) for i, (lo, hi) in enumerate(bands)]


def rank_of(bands, level):
    for rank, lo, hi in bands:
        if level <= hi:
            return rank
    return bands[-1][0]


def validate_key_drops(root, dungeons):
    """items/loot_tables.json dungeon_key_drops (owner, 2026-10-30): a key drops on every
    monster whose RANK is at least its dungeon's rank, the chance decaying with the rank gap
    (rank_decay). The rule's rank is never below the dungeon's rank (rank of its level_range
    floor) nor above the rank of its highest monster level, and a LIVE rule only drops a key
    that a declared tier asks for (else the key falls and opens nothing). _pending_rank_drops
    waits for its tier. level_band_drops (0.20.26) is gone: the server no longer reads it."""
    errors = []
    keys = dungeon_keys(root)
    by_id = {d['id']: d for d in dungeons}
    asked = {s.get('key_required') for d in dungeons for s in d.get('difficulties', {}).values()}
    block = load(root, 'items/loot_tables.json').get('dungeon_key_drops', {})
    bands = rank_bands(root)
    if 'level_band_drops' in block or '_pending_level_band_drops' in block:
        errors.append('dungeon_key_drops: level_band_drops is replaced by rank_drops (2026-10-30), '
                      'the server no longer reads it')
    decay = block.get('rank_decay')
    if not (isinstance(decay, list) and decay and decay[0] == 1
            and all(isinstance(x, (int, float)) and 0 < x <= 1 for x in decay)
            and all(a >= b for a, b in zip(decay, decay[1:]))):
        errors.append(f'dungeon_key_drops.rank_decay {decay!r}: non-empty list in ]0, 1], '
                      f'non-increasing, first value 1')
    seen = set()
    for live, rules in ((True, block.get('rank_drops', [])),
                        (False, block.get('_pending_rank_drops', []))):
        for r in rules:
            key = r.get('key_id')
            where = f'dungeon_key_drops {key}'
            dungeon = by_id.get(keys.get(key))
            if dungeon is None:
                errors.append(f'{where}: not a dungeon_keys item of an open dungeon')
                continue
            if live and key not in asked:
                errors.append(f'{where}: no declared tier asks for this key; '
                              f'keep the rule in _pending_rank_drops')
            if live and key in seen:
                errors.append(f'{where}: a second live rank rule for the same key (one per key)')
            seen.add(key)
            rank = r.get('rank')
            floor_rank = rank_of(bands, dungeon['level_range'][0])
            top = max((fl['mob_level_range'][1] for fl in dungeon.get('floors', [])), default=1)
            top += max((t.get('mob_level_offset', 0) for t in dungeon.get('difficulties', {}).values()), default=0)
            top_rank = rank_of(bands, min(top, 100))
            if not (isinstance(rank, int) and floor_rank <= rank <= top_rank):
                errors.append(f'{where}: rank {rank!r} must lie within {floor_rank}..{top_rank} '
                              f'(rank of {dungeon["id"]} level {dungeon["level_range"][0]} up to the '
                              f'rank of its highest monster, level {top}); never below the dungeon')
            if not isinstance(r.get('chance'), (int, float)) or not 0 < r['chance'] <= 1:
                errors.append(f'{where}: chance must be in (0, 1]')
    # Boss rules (owner, 2026-10-28): the key also drops on the dungeon's boss, one roll
    # per player per kill. The monster must be the boss of the key's dungeon, one rule
    # per boss (the server would skip a second one), and a LIVE rule needs a tier.
    for live, rules in ((True, block.get('boss_drops', [])),
                        (False, block.get('_pending_boss_drops', []))):
        bosses_seen = set()
        for r in rules:
            key = r.get('key_id')
            where = f'dungeon_key_drops boss {key}'
            dungeon = by_id.get(keys.get(key))
            if dungeon is None:
                errors.append(f'{where}: not a dungeon_keys item of an open dungeon')
                continue
            if live and key not in asked:
                errors.append(f'{where}: no declared tier asks for this key; '
                              f'keep the rule in _pending_boss_drops')
            boss = (dungeon.get('boss') or {}).get('id')
            if r.get('monster_id') != boss:
                errors.append(f'{where}: monster_id {r.get("monster_id")!r} is not the boss of '
                              f'{dungeon["id"]} ({boss!r})')
            if r.get('monster_id') in bosses_seen:
                errors.append(f'{where}: a second rule for {r.get("monster_id")} (one roll per boss kill)')
            bosses_seen.add(r.get('monster_id'))
            if not isinstance(r.get('chance'), (int, float)) or not 0 < r['chance'] <= 1:
                errors.append(f'{where}: chance must be in (0, 1]')
    return errors


def validate_floor_overrides(root, dungeon):
    """Per-tier floor settings (2026-10-30, Story mode of the Sewers): difficulties.<tier>.
    floor_overrides."<floor>" may replace that floor's mob_level_range for THIS tier only,
    pin the star of all its groups (stars) and scale the HP / attack of chosen monsters of
    that floor (hp_multipliers / atk_multipliers, sent by presence as MonsterMapping.
    post_hp_multiplier / post_atk_multiplier and applied by
    combat after the scaling model and the stars). Read by presence
    (world/dungeon_fixed_groups.cpp). The other tiers keep the floor as authored."""
    errors = []
    did = dungeon['id']
    floors = {fl.get('floor'): fl for fl in dungeon.get('floors', [])}
    allowed = {'mob_level_range', 'stars', 'hp_multipliers', 'atk_multipliers', 'tier_multipliers',
               'group_members'}
    for tier, settings in dungeon.get('difficulties', {}).items():
        fos = settings.get('floor_overrides')
        if fos is None:
            continue
        if not isinstance(fos, dict):
            errors.append(f'{did} {tier}: floor_overrides must be an object keyed by floor number')
            continue
        for key, fo in fos.items():
            if key.startswith('_'):
                continue
            where = f'{did} {tier} floor_overrides.{key}'
            fl = floors.get(int(key)) if key.isdigit() else None
            if fl is None or not isinstance(fo, dict):
                errors.append(f'{where}: not a floor of {did}, or not an object')
                continue
            unknown = {k for k in fo if not k.startswith('_')} - allowed
            if unknown:
                errors.append(f'{where}: unknown key(s) {sorted(unknown)} (allowed: {sorted(allowed)})')
            lr = fo.get('mob_level_range')
            offset = settings.get('mob_level_offset', 0)
            if lr is not None and not (isinstance(lr, list) and len(lr) == 2
                                       and all(isinstance(x, int) for x in lr)
                                       and 1 <= lr[0] <= lr[1] and lr[1] + offset <= 100):
                errors.append(f'{where}: mob_level_range must be [min, max] within 1..100 (offset included)')
            tm = fo.get('tier_multipliers')
            if tm is not None and not isinstance(tm, bool):
                errors.append(f'{where}: tier_multipliers must be true or false (false = this floor '
                              f'ignores the tier hp_multiplier / atk_multiplier)')
            st = fo.get('stars')
            if st is not None and not (isinstance(st, int) and 0 <= st <= 5):
                errors.append(f'{where}: stars must be an integer 0..5')
            members = {m for g in fl.get('monster_groups', []) for m in g.get('members', [])}
            for field in ('hp_multipliers', 'atk_multipliers'):
                for mob, mult in (fo.get(field) or {}).items():
                    if mob.startswith('_'):
                        continue
                    if mob not in members:
                        errors.append(f'{where}: {field} names {mob}, absent from floor {key}')
                    if not isinstance(mult, (int, float)) or not 0.1 <= mult <= 50:
                        errors.append(f'{where}: {field}.{mob} = {mult!r} outside [0.1, 50] '
                                      f'(the combat server clamps there)')
            # group_members (26/11, option A): this tier's composition of a group of this floor.
            # A tier only REMOVES members (multiset subset of the authored group) and keeps the
            # leader (members[0], boss.id on the boss floor). Read by presence.
            gm = fo.get('group_members')
            if gm is not None:
                authored = {g.get('id'): g.get('members', []) for g in fl.get('monster_groups', [])}
                if not isinstance(gm, dict):
                    errors.append(f'{where}: group_members must be an object group id -> member list')
                    gm = {}
                for gid, members in gm.items():
                    if gid.startswith('_'):
                        continue
                    if gid not in authored:
                        errors.append(f'{where}: group_members names {gid}, not a group of floor {key}')
                        continue
                    if not (isinstance(members, list) and members and all(isinstance(m, str) for m in members)):
                        errors.append(f'{where}: group_members.{gid} must be a non-empty list of monster ids')
                        continue
                    if members[0] != authored[gid][0]:
                        errors.append(f'{where}: group_members.{gid} must keep the leader {authored[gid][0]}')
                    left = list(authored[gid])
                    for m in members:
                        if m in left:
                            left.remove(m)
                        else:
                            errors.append(f'{where}: group_members.{gid} adds {m}: a tier may only remove '
                                          f'members of the authored group')
            # Multipliers vs the EFFECTIVE groups (26/11): presence applies hp_multipliers /
            # atk_multipliers to the monsters it actually spawns, i.e. group_members.<gid> when this
            # tier recomposes the group, the authored members otherwise. A key naming a monster that
            # group_members removed would be ignored IN SILENCE (e.g. a multiplier left on a guard
            # cut from the boss room). Monsters absent from the authored floor are reported above.
            gm_ok = gm if isinstance(gm, dict) else {}
            authored_floor = {m for g in fl.get('monster_groups', []) for m in g.get('members', [])}
            effective = set()
            for g in fl.get('monster_groups', []):
                comp = gm_ok.get(g.get('id'))
                if not (isinstance(comp, list) and comp and all(isinstance(m, str) for m in comp)):
                    comp = g.get('members', [])
                effective.update(comp)
            for field in ('hp_multipliers', 'atk_multipliers'):
                for mob in (fo.get(field) or {}):
                    if mob.startswith('_') or mob not in authored_floor or mob in effective:
                        continue
                    errors.append(f'{where}: {field} names {mob}, which group_members removes from every '
                                  f'group of floor {key} in this tier: the multiplier would be ignored')
    return errors


# Boss mechanics catalogue (entities/boss_mechanics.json, 2026-11-17). Same contract as the
# combat server's strict loader (server-combat/src/content/boss_mechanic_catalog.cpp): a gap
# here would only surface as a combat service that refuses to start.
MECHANIC_KEYS = {'type', 'name_fr', 'name_en', 'boss_of_origin', 'skill_id', 'params'}
# Keys a brick adds on top of MECHANIC_KEYS (powder_bombs: the name of the kick action, 2026-12-01).
MECHANIC_EXTRA_KEYS = {'powder_bombs': {'kick_skill_id', 'stun_guaranteed'},
                       # Sevik's puppeteer (Tour d'Asher, 2026-12-01): names and monster lists, no scale.
                       'puppeteer': {'wave_skill_id', 'confusion_skill_id', 'confusion_status', 'teleport_skill_id',
                                     'scramble_exempt_monster_ids', 'bond_monster_ids'},
                       # Caldeira de Braise (le Taureau, 2026-12-09) : cases de lave au sol + pluie de feu.
                       'lava_ground': {'status_id', 'rain_skill_id', 'boss_starts_front_row', 'pushed_lock_status',
                                       'shove_skill_id'},
                       # Coeur du Marais de la Faille (la Gueule, 2026-12-10) : bulles, grand saut, coup sur le
                       # plus proche, bouclier a coups (et son eclat de bave).
                       'bubbles': {'status_id', 'struggle_skill_id'},
                       'great_leap': {'status_id', 'summon_monster_id'},
                       'nearest_strike': set(),
                       'hit_shield': {'status_id', 'burst_skill_id', 'burst_status_id'},
                       # Charge de braise du Taureau (10/12) : statuts et cles d animation, sans echelle.
                       'line_charge': {'stun_status', 'lock_status', 'step_animation', 'push_animation',
                                       'impact_animation'}}
PUPPETEER_BOND_MODES = ('none', 'fury', 'revive_then_fury')
MECHANIC_PARAMS = {
    'telegraphed_zones': ('first_delay_seconds', 'interval_seconds', 'warning_seconds', 'zones_min',
                          'zones_max', 'hit_hp_fraction', 'shapes',
                          'enrage_after_seconds',
                          'enrage_interval_multiplier'),
    # Gaspard's bombs (Relais des Coupe-Routes, decisions Charleston 2026-11-30).
    'powder_bombs': ('first_delay_seconds', 'interval_seconds', 'warning_seconds', 'bombs_per_throw',
                     'fuse_seconds', 'blast_shape', 'hit_hp_fraction', 'stun_seconds', 'kick_cooldown_seconds'),
    # Sevik, the puppeteer (Tour d'Asher, prompt du 01/12) : coin et teleportation, Melange, Onde,
    # Confusion, duo lie des faucons. Same contract as the combat server's loader.
    'puppeteer': ('first_delay_seconds', 'scramble_interval_seconds', 'scramble_cast_seconds',
                  'wave_cooldown_seconds', 'wave_push_cells', 'wave_stun_seconds', 'confusion_targets',
                  'confusion_seconds', 'confusion_interval_seconds', 'teleport_cooldown_seconds',
                  'teleport_trigger_adjacent', 'bond_mode', 'bond_revive_hp_ratio', 'bond_revive_delay_seconds'),
    # Caldeira de Braise (2026-12-09) : brique lava_ground. Same contract as the combat server.
    'lava_ground': ('start_front_row_lava', 'boss_lava_active', 'boss_heal_mag_ratio_per_second',
                    'boss_heal_max_hp_percent_per_second', 'boss_dot_heals',
                    'pushed_lock_seconds',
                    'player_hp_percent_per_second', 'player_stacks_per_second', 'status_seconds',
                    'rain_first_delay_seconds', 'rain_interval_seconds', 'rain_warning_seconds', 'rain_balls',
                    'rain_boss_ball_chance', 'rain_mag_ratio', 'rain_stacks', 'rain_puddle_seconds',
                    'rain_boss_heal_percent', 'rain_blast_shape',
                    # Readaptation (2026-12-20): lava that cools, crust, guaranteed window, burn fade, shove.
                    'start_lava_seconds', 'rain_boss_lava_seconds', 'crust_warning_seconds', 'boss_window_seconds',
                    'burn_fade_stacks_per_second', 'shove_cooldown_seconds', 'shove_cells'),
    # Coeur du Marais de la Faille (2026-12-10). Same contract as the combat server's loader.
    'bubbles': ('enabled', 'first_delay_seconds', 'interval_seconds', 'warning_seconds', 'targets', 'hits',
                'heal_on_full_percent', 'max_seconds', 'struggle_enabled', 'struggle_cooldown_seconds',
                'struggle_hits', 'big_hit_hp_fraction'),
    'great_leap': ('first_delay_seconds', 'interval_seconds', 'warning_seconds', 'flight_seconds', 'hit_hp_fraction',
                   'blast_shape', 'status_stacks', 'status_seconds', 'push_on_land', 'push_cells', 'summons_per_leap'),
    'nearest_strike': ('first_delay_seconds', 'interval_seconds'),
    'hit_shield': ('enabled', 'first_delay_seconds', 'hits', 'damage_max_hp_percent', 'vulnerable_seconds',
                   'burst_enabled', 'burst_shape',
                   'burst_cell_seconds', 'burst_stacks_per_second', 'burst_status_seconds'),
    # Charge de braise du Taureau (10/12) : brique line_charge. Same contract as the combat server.
    'line_charge': ('enabled', 'first_delay_seconds', 'interval_seconds', 'warning_seconds', 'hit_hp_fraction',
                    'stun_seconds', 'lava_seconds', 'lock_seconds', 'lava_on_arrival_cell'),
}


def validate_marais_brick(kind, v, w, patterns):
    """Per-scale values of the Marais bricks (bubbles, great_leap, nearest_strike, hit_shield), the
    same rules as server-combat content/boss_mechanic_catalog.cpp."""
    errors = []
    def num(p, lo=0.0, hi=None, strict=True):
        x = v[p]
        ok = _is_num(x) and (x > lo if strict else x >= lo) and (hi is None or x <= hi)
        if not ok:
            errors.append(f'{w}: {p} must be a number {">" if strict else ">="} {lo}' + (f' and <= {hi}' if hi is not None else ''))
        return ok
    def integer(p, lo, hi):
        x = v[p]
        ok = isinstance(x, int) and not isinstance(x, bool) and lo <= x <= hi
        if not ok:
            errors.append(f'{w}: {p} must be an integer {lo}..{hi}')
        return ok
    def flag(p):
        if not isinstance(v[p], bool):
            errors.append(f'{w}: {p} must be true or false')
            return False
        return True
    if kind in ('bubbles', 'hit_shield'):
        if not flag('enabled') or v['enabled'] is False:
            return errors      # off at this scale: nothing else is read (values may be null)
    if kind == 'bubbles':
        num('first_delay_seconds'); num('interval_seconds'); num('warning_seconds')
        integer('targets', 1, 5); integer('hits', 1, 100); num('heal_on_full_percent', 0, 100, strict=False)
        num('max_seconds', 0, 600); flag('struggle_enabled'); num('struggle_cooldown_seconds', 0, 60)
        integer('struggle_hits', 1, 10); num('big_hit_hp_fraction', 0, 10, strict=False)
    elif kind == 'great_leap':
        num('first_delay_seconds'); num('interval_seconds'); num('warning_seconds'); num('hit_hp_fraction', 0, 1)
        if num('flight_seconds') and _is_num(v['warning_seconds']) and v['flight_seconds'] > v['warning_seconds']:
            errors.append(f'{w}: flight_seconds must not exceed warning_seconds')
        if v['blast_shape'] not in patterns:
            errors.append(f'{w}: blast_shape {v["blast_shape"]!r} is not a combat/targeting.json pattern')
        if integer('status_stacks', 0, 10) and v['status_stacks'] > 0:
            num('status_seconds')
        flag('push_on_land'); integer('push_cells', 0, 5); integer('summons_per_leap', 0, 6)
    elif kind == 'nearest_strike':
        num('first_delay_seconds'); num('interval_seconds')
    elif kind == 'hit_shield':
        num('first_delay_seconds'); integer('hits', 1, 200); num('vulnerable_seconds')
        num('damage_max_hp_percent', 0, 100, strict=False)
        if flag('burst_enabled') and v['burst_enabled']:
            if v['burst_shape'] not in patterns:
                errors.append(f'{w}: burst_shape {v["burst_shape"]!r} is not a combat/targeting.json pattern')
            num('burst_cell_seconds'); integer('burst_stacks_per_second', 1, 10); num('burst_status_seconds')
    return errors


# Optional groups of the telegraphed_zones brick (the Lady of the Lake, 2026-12-01). A group is all
# or nothing: its mechanic keys AND its per-scale params, the same rule as the combat server
# (content/boss_mechanic_catalog.cpp). 'repair' needs 'boss_side'.
ZONE_GROUPS = {
    'hit_status': ({'hit_status_id'}, ('hit_status_seconds',)),
    'boss_side': ({'boss_fall_stun_status', 'boss_fall_vulnerable_status'},
                  ('boss_zones', 'boss_zone_max_distance', 'glide_step_seconds', 'boss_fall_stun_seconds',
                   'boss_fall_vulnerable_stacks', 'boss_fall_vulnerable_seconds')),
    'repair': ({'repair_skill_id', 'repairer_monster_ids'}, ('repair_cast_seconds',)),
    'phase': (set(), ('phase_hp_fraction', 'phase_interval_multiplier', 'phase_extra_zones')),
    # Kit definitif de la Dame (02/12) : glacons, Blizzard, pics, lien.
    'icicles': ({'icicle_skill_id', 'icicle_block_status'},
                ('icicle_first_delay_seconds', 'icicle_interval_seconds', 'icicle_warning_seconds', 'icicle_hits',
                 'icicle_block_seconds', 'icicle_max_planted')),
    'blizzard': ({'blizzard_skill_id'},
                 ('blizzard_first_delay_seconds', 'blizzard_interval_seconds', 'blizzard_warning_seconds',
                  'blizzard_duration_seconds', 'blizzard_tick_seconds', 'blizzard_hit_hp_fraction', 'blizzard_chill_stacks')),
    'spikes': ({'spike_skill_id'},
               ('spike_first_delay_seconds', 'spike_interval_seconds', 'spike_warning_seconds', 'spikes_on_players',
                'spikes_near_boss', 'spike_lifetime_seconds', 'spike_hits', 'spike_hit_hp_fraction',
                'spike_burst_hp_fraction', 'spike_chill_stacks')),
    'link': ({'link_skill_id'},
             ('link_first_delay_seconds', 'link_interval_seconds', 'link_count', 'link_hits', 'link_lifetime_seconds',
              'link_hit_hp_fraction')),
    # Caldeira de Braise (2026-12-09) : charges du statut, deuxieme vague, lave laissee, mecanique coupee a une echelle.
    'hit_stacks': (set(), ('hit_status_stacks',)),
    'second_wave': ({'second_wave_kind'}, ('second_wave_delay_seconds',)),
    'lava': (set(), ('lava_seconds',)),
    'enabled': (set(), ('enabled',)),
}
# Groups a FURTHER telegraphed_zones mechanic of the same boss may carry (server: kExtraZoneGroups).
EXTRA_ZONE_GROUPS = {'hit_status', 'hit_stacks', 'second_wave', 'lava', 'enabled'}
ZONE_GROUP_KEYS = set().union(*(k for k, _ in ZONE_GROUPS.values())) | {'statuses_guaranteed', 'object_status'}


def zone_groups(m, params):
    """(groups present, errors) for a telegraphed_zones mechanic."""
    present, errors = set(), []
    for g, (keys, ps) in ZONE_GROUPS.items():
        have_k = {k for k in keys if k in m}
        have_p = {x for x in ps if x in params}
        if not have_k and not have_p:
            continue
        if have_k != keys or have_p != set(ps):
            errors.append(f'group {g}: needs all of keys {sorted(keys)} and params {sorted(ps)}')
            continue
        present.add(g)
    if 'repair' in present and 'boss_side' not in present:
        errors.append('group repair needs group boss_side')
    if 'hit_stacks' in present and 'hit_status' not in present:
        errors.append('group hit_stacks needs group hit_status')
    if 'second_wave' in present and m.get('second_wave_kind') not in ('other_zone', 'complement'):
        errors.append('second_wave_kind must be other_zone or complement')
    needs_flag = bool(present & {'hit_status', 'boss_side'})
    if needs_flag != ('statuses_guaranteed' in m) or ('statuses_guaranteed' in m and not isinstance(m['statuses_guaranteed'], bool)):
        errors.append('statuses_guaranteed (true/false) is required exactly with hit_status or boss_side')
    if bool(present & {'icicles', 'spikes', 'link'}) != ('object_status' in m):
        errors.append('object_status is required exactly with icicles, spikes or link')
    return present, errors


def boss_mechanic_ids(boss):
    """boss.mechanic_id (one mechanic) or boss.mechanic_ids (several, one per type), never both."""
    if 'mechanic_ids' in boss:
        ids = boss['mechanic_ids']
        return ids if isinstance(ids, list) else [ids]
    return [boss['mechanic_id']] if 'mechanic_id' in boss else []


def _monster_skill_ids(root):
    return set(_walk_ids(load(root, 'skills/monster_skills.json'), {}))


# Type skill_rotation (boss de monde, etape E, 2026-12-01) : parametres SANS echelle, une rotation
# de briques (meme contrat que BossMechanicCatalog::load_from_json cote serveur).
ROTATION_PARAMS = {'first_delay_seconds', 'gap_seconds', 'steps', 'escalation'}
# Elites errants (Lion Fendu, 2026-12-03) : hp_phases facultatif (remplacement de sorts sous un
# seuil de PV), briques beam / leap / zone_on_target.
# damage_growth (boss de monde, Charleston 16/12) : facultatif, memes bornes que le serveur
# (server-combat/src/content/boss_mechanic_catalog.cpp). Absent = x1.
ROTATION_OPTIONAL_PARAMS = {'hp_phases', 'damage_growth'}
DAMAGE_GROWTH_KEYS = {'after_seconds', 'per_minute', 'max_multiplier'}
ROTATION_BRICKS = {
    'telegraphed_cells': {'brick', 'skill_id', 'cells', 'cells_max'},
    'summon': {'brick', 'skill_id'},
    'relocate_beams': {'brick', 'skill_id', 'flight_skill_id'},
    'cast_on_primary': {'brick', 'skill_id'},
    'beam': {'brick', 'skill_id'},
    'leap': {'brick', 'skill_id'},
    'zone_on_target': {'brick', 'skill_id'},
}
ESCALATION_KEYS = {'after_seconds', 'cooldown_multiplier', 'extra_cells', 'beams'}
# Cles facultatives par brique. relocate_beams.target_weights (02/12) : le score des cibles du
# Rayon de givre (meme contrat que le serveur) ; absent = chaque cible vaut 1.
ROTATION_OPTIONAL = {'relocate_beams': {'target_weights'}, 'beam': {'target_weights', 'axes'},
                     'leap': {'target_weights'}, 'zone_on_target': {'target_weights'}}
TARGET_WEIGHT_KEYS = {'per_target', 'low_hp_below_percent', 'low_hp_bonus', 'fragile_bonus', 'fragile_classes'}


def _monster_skills_by_id(root):
    out = {}

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get('id'), str) and node['id'].startswith('skill_'):
                out[node['id']] = node
            for k, v in node.items():
                if not k.startswith('_'):
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(load(root, 'skills/monster_skills.json'))
    return out


def validate_damage_growth(where, g):
    """Memes bornes que le serveur : after_seconds >= 0, per_minute dans ]0, 5],
    max_multiplier dans [1, 50], aucune autre cle."""
    if not isinstance(g, dict):
        return [f'{where}: must be an object']
    inconnues = {k for k in g if not k.startswith('_')} - DAMAGE_GROWTH_KEYS
    if inconnues:
        return [f'{where}: unknown key(s) {sorted(inconnues)}']
    errors = []
    if not (_is_num(g.get('after_seconds')) and g['after_seconds'] >= 0):
        errors.append(f'{where}.after_seconds must be a number >= 0')
    if not (_is_num(g.get('per_minute')) and 0 < g['per_minute'] <= 5):
        errors.append(f'{where}.per_minute must be in ]0, 5]')
    if not (_is_num(g.get('max_multiplier')) and 1 <= g['max_multiplier'] <= 50):
        errors.append(f'{where}.max_multiplier must be in [1, 50]')
    return errors


def validate_skill_rotation(root, where, params):
    errors = []
    skills = _monster_skills_by_id(root)
    got = {k for k in params if not k.startswith('_')}
    if not (ROTATION_PARAMS <= got <= ROTATION_PARAMS | ROTATION_OPTIONAL_PARAMS):
        return [f'{where}: params {sorted(got)} != {sorted(ROTATION_PARAMS)} (+ optional {sorted(ROTATION_OPTIONAL_PARAMS)})']
    if not (_is_num(params['first_delay_seconds']) and params['first_delay_seconds'] > 0):
        errors.append(f'{where}: first_delay_seconds must be > 0')
    if not (_is_num(params['gap_seconds']) and params['gap_seconds'] >= 0):
        errors.append(f'{where}: gap_seconds must be >= 0')
    if 'damage_growth' in params:
        errors += validate_damage_growth(f'{where}.damage_growth', params['damage_growth'])
    steps = params['steps']
    if not (isinstance(steps, list) and steps):
        return errors + [f'{where}: steps must be a non-empty list']
    for i, st in enumerate(steps):
        w = f'{where}.steps[{i}]'
        brick = st.get('brick') if isinstance(st, dict) else None
        keys = ROTATION_BRICKS.get(brick)
        if keys is None:
            errors.append(f'{w}: unknown brick {brick!r} (known: {sorted(ROTATION_BRICKS)})')
            continue
        have = {k for k in st if not k.startswith('_')}
        if not (keys <= have <= keys | ROTATION_OPTIONAL.get(brick, set())):
            errors.append(f'{w}: keys {sorted(have)} != {sorted(keys)}')
            continue
        if 'target_weights' in st:
            tw = st['target_weights']
            twk = {k for k in tw if not k.startswith('_')} if isinstance(tw, dict) else set()
            if twk != TARGET_WEIGHT_KEYS:
                errors.append(f'{w}.target_weights: keys {sorted(twk)} != {sorted(TARGET_WEIGHT_KEYS)}')
            elif not (_is_num(tw['per_target']) and tw['per_target'] > 0
                      and _is_num(tw['low_hp_bonus']) and tw['low_hp_bonus'] >= 0
                      and _is_num(tw['fragile_bonus']) and tw['fragile_bonus'] >= 0
                      and _is_num(tw['low_hp_below_percent']) and 0 <= tw['low_hp_below_percent'] <= 100
                      and isinstance(tw['fragile_classes'], list)
                      and all(isinstance(c, str) and c for c in tw['fragile_classes'])):
                errors.append(f'{w}.target_weights: per_target > 0, bonuses >= 0, '
                              f'low_hp_below_percent in [0, 100], fragile_classes a list of class ids')
        for k in ('skill_id', 'flight_skill_id'):
            if k in st and st[k] not in skills:
                errors.append(f'{w}: {k} {st[k]!r} is not in skills/monster_skills.json')
        sk = skills.get(st['skill_id'], {})
        if brick == 'summon' and not sk.get('summon_template_id'):
            errors.append(f'{w}: a summon step needs a skill with summon_template_id')
        if 'axes' in st and st['axes'] not in ('column', 'any'):
            errors.append(f'{w}: axes must be column or any')
        if brick == 'telegraphed_cells':
            c, cm = st['cells'], st['cells_max']
            if not (isinstance(c, int) and isinstance(cm, int) and 1 <= c <= cm <= 16):
                errors.append(f'{w}: need integers 1 <= cells <= cells_max <= 16')
    step_skills = {st.get('skill_id') for st in steps if isinstance(st, dict)}
    last_pct = 100
    for i, ph in enumerate(params.get('hp_phases', [])):
        w = f'{where}.hp_phases[{i}]'
        pct = ph.get('below_hp_percent') if isinstance(ph, dict) else None
        if not (_is_num(pct) and 0 < pct < last_pct):
            errors.append(f'{w}: below_hp_percent in ]0, 100[ and strictly decreasing')
        else:
            last_pct = pct
        rep = ph.get('replace') if isinstance(ph, dict) else None
        if not (isinstance(rep, dict) and rep):
            errors.append(f'{w}: replace must be a non-empty object')
            continue
        for frm, to in rep.items():
            if frm.startswith('_'):
                continue
            if frm not in step_skills:
                errors.append(f'{w}.replace: {frm!r} is not a step skill')
            if to not in skills:
                errors.append(f'{w}.replace: {to!r} is not in skills/monster_skills.json')
    esc = params['escalation']
    if not (isinstance(esc, list) and esc):
        return errors + [f'{where}: escalation must be a non-empty list']
    last = None
    for i, e in enumerate(esc):
        w = f'{where}.escalation[{i}]'
        have = {k for k in e if not k.startswith('_')} if isinstance(e, dict) else set()
        if have != ESCALATION_KEYS:
            errors.append(f'{w}: keys {sorted(have)} != {sorted(ESCALATION_KEYS)}')
            continue
        a = e['after_seconds']
        if not _is_num(a) or a < 0 or (i == 0 and a != 0) or (last is not None and a <= last):
            errors.append(f'{w}: after_seconds must start at 0 and strictly increase')
        last = a if _is_num(a) else last
        if not (_is_num(e['cooldown_multiplier']) and 0 < e['cooldown_multiplier'] <= 1):
            errors.append(f'{w}: cooldown_multiplier must be in ]0, 1]')
        if not (isinstance(e['extra_cells'], int) and e['extra_cells'] >= 0):
            errors.append(f'{w}: extra_cells must be an integer >= 0')
        if e['beams'] not in (1, 3):
            errors.append(f'{w}: beams must be 1 or 3')
    return errors


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_boss_mechanics(root, dungeons):
    errors = []
    cat = load(root, 'entities/boss_mechanics.json')
    unknown = {k for k in cat if not k.startswith('_')} - {'scales', 'hit_reference', 'mechanics', 'player_count'}
    if unknown:
        errors.append(f'boss_mechanics.json: unknown top-level key(s) {sorted(unknown)}')
    # Readaptation (2026-12-20): how a mechanic counts the players present (companions count for a share).
    pc = cat.get('player_count')
    if not isinstance(pc, dict) or {k for k in pc if not k.startswith('_')} != {'companion_weight'} \
            or not _is_num(pc.get('companion_weight')) or not 0 <= pc['companion_weight'] <= 1:
        errors.append('boss_mechanics.json: player_count must be {"companion_weight": <number in [0, 1]>}')
    scales = cat.get('scales')
    if not (isinstance(scales, list) and scales and all(isinstance(s, str) and s for s in scales)
            and len(set(scales)) == len(scales)):
        errors.append('boss_mechanics.json: scales must be a non-empty list of distinct names')
        scales = []
    ref = cat.get('hit_reference', {})
    try:
        node = load(root, ref['source_file'])
        for key in ref['source_path']:
            node = node[key]
        if not (isinstance(node, dict) and node and all(k.isdigit() and _is_num(v) and v > 0
                                                        for k, v in node.items())):
            raise ValueError('not a {level: hp} curve')
    except (KeyError, TypeError, ValueError, FileNotFoundError) as e:
        errors.append(f'boss_mechanics.json hit_reference: {ref!r} does not resolve to a {{level: hp}} curve ({e})')
    patterns = set(load(root, 'combat/targeting.json').get('patterns', {}))
    skills = _monster_skill_ids(root)
    mechanics = cat.get('mechanics', {})
    for mid, m in mechanics.items():
        if mid.startswith('_'):
            continue
        where = f'boss_mechanics.json {mid}'
        extra = ({k for k in m if not k.startswith('_')} - MECHANIC_KEYS - MECHANIC_EXTRA_KEYS.get(m.get('type'), set())
                 - (ZONE_GROUP_KEYS if m.get('type') == 'telegraphed_zones' else set()))
        if extra:
            errors.append(f'{where}: unknown key(s) {sorted(extra)}')
        if m.get('type') == 'skill_rotation':
            if 'skill_id' in m:
                errors.append(f'{where}: skill_rotation names its skills per step, no top-level skill_id')
            errors += validate_skill_rotation(root, where, m.get('params', {}))
            continue
        names = MECHANIC_PARAMS.get(m.get('type'))
        if names is None:
            errors.append(f'{where}: unknown type {m.get("type")!r} (known: {sorted(MECHANIC_PARAMS) + ["skill_rotation"]})')
            continue
        if m.get('skill_id') not in skills:
            errors.append(f'{where}: skill_id {m.get("skill_id")!r} is not in skills/monster_skills.json')
        if m.get('type') == 'powder_bombs' and not isinstance(m.get('stun_guaranteed'), bool):
            errors.append(f'{where}: stun_guaranteed must be true or false')
        for k in sorted(MECHANIC_EXTRA_KEYS.get(m.get('type'), ())):
            if k.endswith('skill_id') and m.get(k) not in skills:
                errors.append(f'{where}: {k} {m.get(k)!r} is not in skills/monster_skills.json')
        if m.get('type') == 'puppeteer':
            known = {x['id'] for x in load(root, 'entities/monsters.json')['monsters']}
            for k in ('scramble_exempt_monster_ids', 'bond_monster_ids'):
                ids = m.get(k)
                if not (isinstance(ids, list) and all(isinstance(x, str) and x in known for x in ids)):
                    errors.append(f'{where}: {k} must be a list of entities/monsters.json ids')
            if not (isinstance(m.get('bond_monster_ids'), list) and len(m['bond_monster_ids']) in (0, 2)):
                errors.append(f'{where}: bond_monster_ids names 0 or 2 monsters')
            if not isinstance(m.get('confusion_status'), str) or not m.get('confusion_status'):
                errors.append(f'{where}: confusion_status must be a status id')
        params = m.get('params', {})
        got = {k for k in params if not k.startswith('_')}
        groups = set()
        if m.get('type') == 'telegraphed_zones':
            groups, gerr = zone_groups(m, params)
            errors.extend(f'{where}: {e}' for e in gerr)
            names = tuple(names) + tuple(x for g in sorted(groups) for x in ZONE_GROUPS[g][1])
            if 'repair' in groups:
                if m['repair_skill_id'] not in skills:
                    errors.append(f'{where}: repair_skill_id {m["repair_skill_id"]!r} is not in skills/monster_skills.json')
                monsters = {x['id'] for x in load(root, 'entities/monsters.json')['monsters']}
                rep_ids = m['repairer_monster_ids']
                if not (isinstance(rep_ids, list) and rep_ids and all(x in monsters for x in rep_ids)):
                    errors.append(f'{where}: repairer_monster_ids must be a non-empty list of entities/monsters.json ids')
            statuses = set()
            for cat in load(root, 'stats/status_effects.json').get('effects', {}).values():
                if isinstance(cat, dict):
                    statuses.update(cat)
            for k in ('icicle_skill_id', 'blizzard_skill_id', 'spike_skill_id', 'link_skill_id'):
                if k in m and m[k] not in skills:
                    errors.append(f'{where}: {k} {m[k]!r} is not in skills/monster_skills.json')
            for k in ('hit_status_id', 'boss_fall_stun_status', 'boss_fall_vulnerable_status', 'icicle_block_status', 'object_status'):
                if k in m and m[k] not in statuses:
                    errors.append(f'{where}: {k} {m[k]!r} is not in stats/status_effects.json')
        if got != set(names):
            errors.append(f'{where}: params {sorted(got)} != {sorted(names)}')
            continue
        for p in names:
            vals = params[p]
            have = {k for k in vals if not k.startswith('_')}
            if have != set(scales):
                errors.append(f'{where}.{p}: scales {sorted(have)} != {sorted(scales)}')
        if m.get('type') == 'lava_ground':
            for k in ('status_id', 'pushed_lock_status'):
                st_ids = set()
                for cat_ in load(root, 'stats/status_effects.json').get('effects', {}).values():
                    if isinstance(cat_, dict):
                        st_ids.update(cat_)
                if m.get(k) not in st_ids:
                    errors.append(f'{where}: {k} {m.get(k)!r} is not in stats/status_effects.json')
            if not isinstance(m.get('boss_starts_front_row'), bool):
                errors.append(f'{where}: boss_starts_front_row must be true or false')
            if m.get('shove_skill_id') not in skills:
                errors.append(f'{where}: shove_skill_id {m.get("shove_skill_id")!r} is not in skills/monster_skills.json')
        if m.get('type') == 'bubbles' and m.get('struggle_skill_id') not in skills:
            errors.append(f'{where}: struggle_skill_id {m.get("struggle_skill_id")!r} is not in skills/monster_skills.json')
        if m.get('type') in ('bubbles', 'great_leap', 'hit_shield', 'line_charge'):
            st_ids = set()
            for cat_ in load(root, 'stats/status_effects.json').get('effects', {}).values():
                if isinstance(cat_, dict):
                    st_ids.update(cat_)
            if m.get('type') in ('bubbles', 'great_leap', 'hit_shield'):
                for k in ('status_id', 'burst_status_id'):
                    if k in MECHANIC_EXTRA_KEYS[m['type']] and m.get(k) not in st_ids:
                        errors.append(f'{where}: {k} {m.get(k)!r} is not in stats/status_effects.json')
                if m.get('type') == 'great_leap' and m.get('summon_monster_id') not in {
                        x['id'] for x in load(root, 'entities/monsters.json')['monsters']}:
                    errors.append(f'{where}: summon_monster_id {m.get("summon_monster_id")!r} is not in entities/monsters.json')
            if m.get('type') == 'line_charge':
                for k in ('stun_status', 'lock_status'):
                    if m.get(k) not in st_ids:
                        errors.append(f'{where}: {k} {m.get(k)!r} is not in stats/status_effects.json')
                for k in ('step_animation', 'push_animation', 'impact_animation'):
                    if not isinstance(m.get(k), str) or not m.get(k):
                        errors.append(f'{where}: {k} must be a non-empty animation key')
        for s in scales:
            v = {p: params[p].get(s) for p in names}
            w = f'{where} [{s}]'
            if m.get('type') in ('bubbles', 'great_leap', 'nearest_strike', 'hit_shield'):
                errors += validate_marais_brick(m['type'], v, w, patterns)
                continue
            if m.get('type') == 'lava_ground':
                for p in ('start_front_row_lava', 'boss_lava_active', 'boss_dot_heals'):
                    if not isinstance(v[p], bool):
                        errors.append(f'{w}: {p} must be true or false')
                for p, hi in (('boss_heal_mag_ratio_per_second', 20), ('boss_heal_max_hp_percent_per_second', 100), ('player_hp_percent_per_second', 100), ('pushed_lock_seconds', 60),
                              ('status_seconds', 600), ('rain_first_delay_seconds', 600), ('rain_interval_seconds', 600),
                              ('rain_warning_seconds', 60), ('rain_boss_ball_chance', 1), ('rain_mag_ratio', 20),
                              ('rain_puddle_seconds', 600), ('rain_boss_heal_percent', 100),
                              ('start_lava_seconds', 600), ('rain_boss_lava_seconds', 600), ('crust_warning_seconds', 60),
                              ('boss_window_seconds', 120), ('shove_cooldown_seconds', 60)):
                    if not (_is_num(v[p]) and 0 <= v[p] <= hi):
                        errors.append(f'{w}: {p} must be a number in [0, {hi}]')
                for p, hi in (('player_stacks_per_second', 10), ('rain_balls', 8), ('rain_stacks', 10),
                              ('burn_fade_stacks_per_second', 10), ('shove_cells', 3)):
                    if not (isinstance(v[p], int) and not isinstance(v[p], bool) and 0 <= v[p] <= hi):
                        errors.append(f'{w}: {p} must be an integer 0..{hi}')
                if v['rain_blast_shape'] not in patterns:
                    errors.append(f'{w}: rain_blast_shape {v["rain_blast_shape"]!r} is not a combat/targeting.json pattern')
                if (_is_num(v['boss_heal_mag_ratio_per_second']) and v['boss_heal_mag_ratio_per_second'] > 0 or v['boss_dot_heals'] is True) and v['boss_lava_active'] is not True:
                    errors.append(f'{w}: boss_heal_mag_ratio_per_second / boss_dot_heals need boss_lava_active')
                continue
            if m.get('type') == 'line_charge':
                if not isinstance(v['enabled'], bool):
                    errors.append(f'{w}: enabled must be true or false')
                    continue
                if v['enabled'] is False:
                    continue   # off at this scale (Story, Normal): the other values may be null
                for p, hi in (('first_delay_seconds', 600), ('interval_seconds', 600), ('warning_seconds', 60),
                              ('hit_hp_fraction', 5), ('stun_seconds', 10)):
                    if not (_is_num(v[p]) and 0 < v[p] <= hi):
                        errors.append(f'{w}: {p} must be a number in ]0, {hi}]')
                for p, hi in (('lava_seconds', 600), ('lock_seconds', 60)):
                    if not (_is_num(v[p]) and 0 <= v[p] <= hi):
                        errors.append(f'{w}: {p} must be a number in [0, {hi}]')
                if not isinstance(v['lava_on_arrival_cell'], bool):
                    errors.append(f'{w}: lava_on_arrival_cell must be true or false')
                continue
            if 'enabled' in groups:
                if not isinstance(v['enabled'], bool):
                    errors.append(f'{w}: enabled must be true or false')
                    continue
                if v['enabled'] is False:
                    continue   # off at this scale: nothing else is read (values may be null)
            if 'hit_stacks' in groups and not (isinstance(v['hit_status_stacks'], int) and not isinstance(v['hit_status_stacks'], bool) and 1 <= v['hit_status_stacks'] <= 10):
                errors.append(f'{w}: hit_status_stacks must be an integer 1..10')
            for p in ('second_wave_delay_seconds', 'lava_seconds'):
                if p in names and not (_is_num(v[p]) and v[p] >= 0):
                    errors.append(f'{w}: {p} must be a number >= 0')
            if m.get('type') == 'puppeteer':
                for p in ('first_delay_seconds', 'scramble_interval_seconds', 'scramble_cast_seconds',
                          'wave_cooldown_seconds', 'confusion_seconds', 'confusion_interval_seconds',
                          'teleport_cooldown_seconds'):
                    if not (_is_num(v[p]) and v[p] > 0):
                        errors.append(f'{w}: {p} must be > 0')
                if not (_is_num(v['wave_stun_seconds']) and v['wave_stun_seconds'] >= 0):
                    errors.append(f'{w}: wave_stun_seconds must be >= 0 (0 = no stun)')
                for p, lo, hi in (('wave_push_cells', 1, 11), ('confusion_targets', 0, 5), ('teleport_trigger_adjacent', 1, 4)):
                    if not (isinstance(v[p], int) and not isinstance(v[p], bool) and lo <= v[p] <= hi):
                        errors.append(f'{w}: {p} must be an integer {lo}..{hi}')
                if v['bond_mode'] not in PUPPETEER_BOND_MODES:
                    errors.append(f'{w}: bond_mode must be one of {PUPPETEER_BOND_MODES}')
                if not (_is_num(v['bond_revive_hp_ratio']) and 0 < v['bond_revive_hp_ratio'] <= 1):
                    errors.append(f'{w}: bond_revive_hp_ratio must be in ]0, 1]')
                if not (_is_num(v['bond_revive_delay_seconds']) and v['bond_revive_delay_seconds'] >= 0):
                    errors.append(f'{w}: bond_revive_delay_seconds must be >= 0')
                continue
            if m.get('type') == 'powder_bombs':
                for p in ('first_delay_seconds', 'interval_seconds', 'warning_seconds', 'fuse_seconds',
                          'stun_seconds', 'kick_cooldown_seconds'):
                    if not (_is_num(v[p]) and v[p] > 0):
                        errors.append(f'{w}: {p} must be > 0')
                if not (isinstance(v['bombs_per_throw'], int) and 1 <= v['bombs_per_throw'] <= 6):
                    errors.append(f'{w}: bombs_per_throw must be an integer 1..6')
                if not (_is_num(v['hit_hp_fraction']) and 0 < v['hit_hp_fraction'] <= 1):
                    errors.append(f'{w}: hit_hp_fraction must be in ]0, 1]')
                if v['blast_shape'] not in patterns:
                    errors.append(f'{w}: blast_shape {v["blast_shape"]!r} is not a combat/targeting.json pattern')
                continue
            for p in ('first_delay_seconds', 'interval_seconds', 'warning_seconds'):
                if not (_is_num(v[p]) and v[p] > 0):
                    errors.append(f'{w}: {p} must be > 0')
            if not (isinstance(v['zones_min'], int) and isinstance(v['zones_max'], int)
                    and 1 <= v['zones_min'] <= v['zones_max'] <= 6):
                errors.append(f'{w}: zones_min / zones_max must be integers, 1 <= min <= max <= 6')
            if not (_is_num(v['hit_hp_fraction']) and 0 < v['hit_hp_fraction'] <= 1):
                errors.append(f'{w}: hit_hp_fraction must be in ]0, 1]')
            sh = v['shapes']
            if not (isinstance(sh, list) and sh and all(x in patterns for x in sh)):
                errors.append(f'{w}: shapes must be a non-empty list of combat/targeting.json patterns, got {sh!r}')
            if 'hit_status' in groups and not (_is_num(v['hit_status_seconds']) and v['hit_status_seconds'] > 0):
                errors.append(f'{w}: hit_status_seconds must be > 0')
            if 'boss_side' in groups:
                for p in ('glide_step_seconds', 'boss_fall_stun_seconds', 'boss_fall_vulnerable_seconds'):
                    if not (_is_num(v[p]) and v[p] > 0):
                        errors.append(f'{w}: {p} must be > 0')
                for p, lo, hi in (('boss_zones', 1, 6), ('boss_zone_max_distance', 1, 5), ('boss_fall_vulnerable_stacks', 1, 10)):
                    if not (isinstance(v[p], int) and not isinstance(v[p], bool) and lo <= v[p] <= hi):
                        errors.append(f'{w}: {p} must be an integer {lo}..{hi}')
            if 'repair' in groups and not (_is_num(v['repair_cast_seconds']) and 0 < v['repair_cast_seconds']
                                           and _is_num(v['warning_seconds']) and v['repair_cast_seconds'] < v['warning_seconds']):
                errors.append(f'{w}: repair_cast_seconds must be > 0 and < warning_seconds')
            if 'phase' in groups:
                if not (_is_num(v['phase_hp_fraction']) and 0 < v['phase_hp_fraction'] < 1):
                    errors.append(f'{w}: phase_hp_fraction must be in ]0, 1[')
                if not (_is_num(v['phase_interval_multiplier']) and 0 < v['phase_interval_multiplier'] <= 1):
                    errors.append(f'{w}: phase_interval_multiplier must be in ]0, 1]')
                pe = v['phase_extra_zones']
                if not (isinstance(pe, int) and not isinstance(pe, bool) and 0 <= pe
                        and isinstance(v['zones_max'], int) and v['zones_max'] + pe <= 6):
                    errors.append(f'{w}: phase_extra_zones must be an integer >= 0 with zones_max + extra <= 6')
            def pos(*ps):
                for p in ps:
                    if not (_is_num(v[p]) and v[p] > 0):
                        errors.append(f'{w}: {p} must be > 0')
            def integer(p, lo, hi):
                if not (isinstance(v[p], int) and not isinstance(v[p], bool) and lo <= v[p] <= hi):
                    errors.append(f'{w}: {p} must be an integer {lo}..{hi}')
            def frac(p):
                if not (_is_num(v[p]) and 0 < v[p] <= 1):
                    errors.append(f'{w}: {p} must be in ]0, 1]')
            if 'icicles' in groups:
                pos('icicle_first_delay_seconds', 'icicle_interval_seconds', 'icicle_warning_seconds', 'icicle_block_seconds')
                integer('icicle_hits', 1, 20); integer('icicle_max_planted', 1, 30)
            if 'blizzard' in groups:
                pos('blizzard_first_delay_seconds', 'blizzard_interval_seconds', 'blizzard_warning_seconds',
                    'blizzard_duration_seconds', 'blizzard_tick_seconds')
                frac('blizzard_hit_hp_fraction'); integer('blizzard_chill_stacks', 0, 5)
            if 'spikes' in groups:
                pos('spike_first_delay_seconds', 'spike_interval_seconds', 'spike_warning_seconds', 'spike_lifetime_seconds')
                integer('spikes_on_players', 0, 6); integer('spikes_near_boss', 0, 4); integer('spike_hits', 1, 20)
                integer('spike_chill_stacks', 0, 5); frac('spike_hit_hp_fraction'); frac('spike_burst_hp_fraction')
                if isinstance(v['spikes_on_players'], int) and isinstance(v['spikes_near_boss'], int) and v['spikes_on_players'] + v['spikes_near_boss'] < 1:
                    errors.append(f'{w}: at least one spike per wave')
            if 'link' in groups:
                pos('link_first_delay_seconds', 'link_interval_seconds', 'link_lifetime_seconds')
                integer('link_count', 0, 3); integer('link_hits', 1, 20); frac('link_hit_hp_fraction')
            ea, em = v['enrage_after_seconds'], v['enrage_interval_multiplier']
            if ea is None:
                if em is not None:
                    errors.append(f'{w}: enrage_interval_multiplier must be null without enrage')
            elif not (_is_num(ea) and ea > 0 and _is_num(em) and 0 < em <= 1):
                errors.append(f'{w}: enrage needs enrage_after_seconds > 0 and a multiplier in ]0, 1]')
    for d in dungeons:
        did = d['id']
        boss = d.get('boss', {})
        mechs = boss_mechanic_ids(boss)
        tiers = d.get('difficulties', {})
        if 'mechanic_id' in boss and 'mechanic_ids' in boss:
            errors.append(f'{did}: boss.mechanic_id and boss.mechanic_ids are exclusive')
        if not mechs:
            for tier, spec in tiers.items():
                if isinstance(spec, dict) and 'mechanic_scale' in spec:
                    errors.append(f'{did} {tier}: mechanic_scale without boss.mechanic_id')
            continue
        types = []
        for mech in mechs:
            if not isinstance(mech, str) or mech not in mechanics or mech.startswith('_'):
                errors.append(f'{did}: boss mechanic {mech!r} is not in entities/boss_mechanics.json')
                continue
            if mechanics[mech].get('type') == 'skill_rotation':
                errors.append(f'{did}: boss mechanic {mech!r} is a skill_rotation (no scale): world bosses only')
            types.append(mechanics[mech].get('type'))
        # Caldeira (2026-12-09): several telegraphed_zones on one boss; the first is the main one, the next
        # ones carry only EXTRA_ZONE_GROUPS. Any other type at most once.
        dup = [t for t in set(types) if types.count(t) > 1 and t != 'telegraphed_zones']
        if dup:
            errors.append(f'{did}: boss.mechanic_ids carries two mechanics of the same type {types}')
        zone_ids = [x for x in mechs if isinstance(x, str) and mechanics.get(x, {}).get('type') == 'telegraphed_zones']
        for extra_id in zone_ids[1:]:
            present, _ = zone_groups(mechanics[extra_id], mechanics[extra_id].get('params', {}))
            if present - EXTRA_ZONE_GROUPS:
                errors.append(f'{did}: further telegraphed_zones {extra_id} cannot carry {sorted(present - EXTRA_ZONE_GROUPS)}')
        leaves_lava = any(_is_num(val) and val > 0 for x in zone_ids
                          for sc, val in mechanics[x].get('params', {}).get('lava_seconds', {}).items()
                          if not sc.startswith('_'))
        leaves_lava = leaves_lava or any(
            _is_num(val) and val > 0 for x in mechs if isinstance(x, str) and mechanics.get(x, {}).get('type') == 'line_charge'
            for sc, val in mechanics[x].get('params', {}).get('lava_seconds', {}).items() if not sc.startswith('_'))
        if leaves_lava and 'lava_ground' not in types:
            errors.append(f'{did}: a zone mechanic leaves lava but the boss carries no lava_ground')
        for tier, spec in tiers.items():
            if not isinstance(spec, dict):
                continue
            if spec.get('mechanic_scale') not in scales:
                errors.append(f'{did} {tier}: mechanic_scale {spec.get("mechanic_scale")!r} must be one of {scales}')
    # Boss de monde (etape E, 2026-12-01) : instance.mechanic_id facultatif, un skill_rotation.
    wb = load(root, 'world/world_bosses.json') if (root / 'world/world_bosses.json').exists() else {}
    for b in wb.get('bosses', []):
        mid = b.get('instance', {}).get('mechanic_id')
        if mid is None:
            continue
        if mid not in mechanics or mid.startswith('_') or mechanics[mid].get('type') != 'skill_rotation':
            errors.append(f"world_bosses.json {b.get('id')}: instance.mechanic_id {mid!r} must be a "
                          f"skill_rotation of entities/boss_mechanics.json")
    return errors


def validate(root, dungeon, front=None):
    errors = (validate_tiers(root, dungeon) + validate_tier_content(root, dungeon)
              + validate_floor_overrides(root, dungeon))
    zones = {z['id']: z for z in load(root, 'world/zones.json')['zones']}
    monsters = {m['id'] for m in load(root, 'entities/monsters.json')['monsters']}
    did = dungeon['id']
    structure = dungeon['structure']
    floors = dungeon.get('floors', [])
    count = structure.get('floor_count')

    if [f.get('floor') for f in floors] != list(range(1, (count or 0) + 1)):
        errors.append(f'{did}: floors must be numbered 1..floor_count ({count})')
    if structure.get('boss_floor_index') != (count or 0) - 1:
        errors.append(f'{did}: boss_floor_index must be floor_count - 1 (the last floor)')
    if structure.get('groups_needed_to_advance') != 1:
        errors.append(f'{did}: groups_needed_to_advance must be 1 (one victory clears a floor)')
    if dungeon.get('exit_zone') not in zones:
        errors.append(f'{did}: exit_zone {dungeon.get("exit_zone")!r} is not a zone')
    ex = dungeon.get('exit_position')
    if not (isinstance(ex, list) and len(ex) == 2 and all(isinstance(c, (int, float)) for c in ex)):
        errors.append(f'{did}: exit_position [x, y] in exit_zone required (arrival after exit or boss)')
    if not dungeon.get('difficulties'):
        errors.append(f'{did}: no difficulty declared')

    boss_id = dungeon.get('boss', {}).get('id')
    if boss_id not in monsters:
        errors.append(f'{did}: boss.id {boss_id!r} is not in entities/monsters.json')
    if 'adds' in dungeon.get('boss', {}):
        errors.append(f'{did}: boss.adds is a second monster list, put the adds in the boss group')

    group_ids = set()
    for floor in floors:
        n = floor.get('floor')
        groups = floor.get('monster_groups', [])
        where = f'{did} floor {n}'
        if not 1 <= len(groups) <= MAX_GROUPS_PER_FLOOR:
            errors.append(f'{where}: {len(groups)} groups, expected 1..{MAX_GROUPS_PER_FLOOR}')
        lr = floor.get('mob_level_range')
        if not (isinstance(lr, list) and len(lr) == 2 and 1 <= lr[0] <= lr[1] <= 100):
            errors.append(f'{where}: mob_level_range must be [min, max] within 1..100')
        is_last = n == count
        boss_groups = [g for g in groups if g.get('is_boss')]
        if is_last:
            if len(boss_groups) != 1:
                errors.append(f'{where}: the last floor needs exactly one is_boss group')
            elif boss_groups[0].get('members', [None])[0] != boss_id:
                errors.append(f'{where}: the boss group leader (members[0]) must be boss.id {boss_id}')
        elif boss_groups:
            errors.append(f'{where}: is_boss group outside the last floor')
        for g in groups:
            gid = g.get('id')
            if not gid or gid in group_ids:
                errors.append(f'{where}: missing or duplicate group id {gid!r}')
            group_ids.add(gid)
            members = g.get('members', [])
            if not 1 <= len(members) <= MAX_MEMBERS_PER_GROUP:
                errors.append(f'{where} {gid}: {len(members)} members, expected 1..{MAX_MEMBERS_PER_GROUP}')
            for m in members:
                if m not in monsters:
                    errors.append(f'{where} {gid}: unknown monster {m}')
            # Star: fixed ("stars") or rolled by presence at every (re)spawn from
            # star_weights (the group's, else structure.star_weights). Keys are stars 0..5.
            if 'stars' in g:
                if not isinstance(g['stars'], int) or not 0 <= g['stars'] <= 5:
                    errors.append(f'{where} {gid}: stars must be an integer 0..5')
            else:
                weights = g.get('star_weights', dungeon.get('structure', {}).get('star_weights'))
                if not isinstance(weights, dict) or not weights:
                    errors.append(f'{where} {gid}: no stars and no star_weights (group or structure)')
                else:
                    for k, v in weights.items():
                        if not (str(k).isdigit() and 0 <= int(k) <= 5) or not isinstance(v, (int, float)) or v < 0:
                            errors.append(f'{where} {gid}: star_weights {k}:{v} invalid (star 0..5, weight >= 0)')
                    if sum(v for v in weights.values() if isinstance(v, (int, float))) <= 0:
                        errors.append(f'{where} {gid}: star_weights sum to 0')
            if not (isinstance(g.get('position'), list) and len(g['position']) == 2):
                errors.append(f'{where} {gid}: position [x, y] required')

        for difficulty in dungeon.get('difficulties', {}):
            zid = zone_id_for(dungeon, n, difficulty)
            zone = zones.get(zid)
            if zone is None:
                errors.append(f'{zid}: missing zone')
                continue
            if zone.get('dungeon_id') != did or zone.get('floor') != n:
                errors.append(f'{zid}: dungeon_id/floor must be {did}/{n}')
            if zone.get('type') != 'dungeon_open':
                errors.append(f'{zid}: type must be dungeon_open')
            if zone.get('level_range', [None])[0] != dungeon.get('min_level'):
                errors.append(f'{zid}: level_range[0] is the player gate and must equal '
                              f'min_level {dungeon.get("min_level")}')
            for key in ('spawn_areas', 'mobs', 'scripted_spawns'):
                if zone.get(key):
                    errors.append(f'{zid}: declares {key}; monsters come from dungeons.json only')
            if not zone.get('combat_backdrop'):
                errors.append(f'{zid}: combat_backdrop required')
            poly = zone.get('area_limit') or []
            margin = load(root, 'config/monster_walkability.json').get('spawn', {}).get('dungeon_floor_margin_px', 0)
            if len(poly) < 3:
                errors.append(f'{zid}: area_limit (floor outline) required')
            else:
                ep = floor.get('entry_position')
                if not (isinstance(ep, list) and len(ep) == 2) or not point_in_polygon(ep[0], ep[1], poly):
                    errors.append(f'{zid}: entry_position {ep} is outside area_limit')
                for g in groups:
                    p = g.get('position')
                    if isinstance(p, list) and len(p) == 2 and not point_in_polygon(p[0], p[1], poly):
                        errors.append(f'{zid}: group {g.get("id")} position {p} is outside area_limit')
                    elif isinstance(p, list) and len(p) == 2 and edge_distance(p[0], p[1], poly) < margin + 1:
                        errors.append(f'{zid}: group {g.get("id")} position {p} is {edge_distance(p[0], p[1], poly):.0f} px '
                                      f'from the room outline, under the monster margin {margin} + 1 px '
                                      f'(config/monster_walkability.json spawn.dungeon_floor_margin_px): '
                                      f'its monsters would wander onto the black background')
            if front is not None:
                scene = front / zone.get('map_path', '').removeprefix('res://')
                if not scene.is_file():
                    errors.append(f'{zid}: scene {zone.get("map_path")} not found in {front}')
    return errors


def quote(value):
    return 'NULL' if value is None else "'" + str(value).replace("'", "''") + "'"


COLUMNS = ['id', 'name', 'difficulty', 'min_level', 'max_players', 'room_count',
           'boss_room_index', 'lockout_type', 'key_required_item_id']


def template_sql(dungeon):
    out = []
    for difficulty, settings in dungeon['difficulties'].items():
        values = [quote(dungeon['id'] + '_' + difficulty),
                  quote(dungeon.get('name_en', dungeon.get('name'))),
                  quote(difficulty),
                  str(dungeon['min_level']),
                  str(max(dungeon['recommended_party_size'])),
                  str(dungeon['structure']['floor_count']),
                  str(dungeon['structure']['boss_floor_index']),
                  quote(dungeon.get('lockout_type', '')),
                  quote(settings.get('key_required'))]
        out.append('INSERT INTO dungeon_templates (' + ', '.join(COLUMNS) + ')\nVALUES ('
                   + ', '.join(values) + ')\nON CONFLICT (id) DO UPDATE SET '
                   + ', '.join(c + ' = EXCLUDED.' + c for c in COLUMNS[1:]) + ';')
    return '\n\n'.join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', type=Path, default=ROOT)
    parser.add_argument('--dungeon', help='limit to one dungeon id')
    parser.add_argument('--front', type=Path, help='kanarion_front root, to check the scenes exist')
    parser.add_argument('--sql', type=Path, help='write the dungeon_templates upserts here')
    parser.add_argument('--check-sql', type=Path, help='fail unless this file contains the upserts verbatim')
    args = parser.parse_args()

    content = load(args.data, 'world/dungeons.json')
    dungeons = open_dungeons(content)
    for d in content['dungeons']:
        if d.get('type') == 'open_instance' and d not in dungeons and args.dungeon in (None, d['id']):
            print(f'WARNING: {d["id"]} is open_instance but not on the fixed_groups contract; '
                  f'NOT validated, its floors run on the legacy spawn_areas path')
    if args.dungeon:
        dungeons = [d for d in dungeons if d['id'] == args.dungeon]
        if not dungeons:
            print(f'ERROR: {args.dungeon} is not an open fixed_groups dungeon')
            return 1
    errors = []
    for d in dungeons:
        errors += validate(args.data, d, args.front)
    errors += validate_key_drops(args.data, open_dungeons(content))
    errors += validate_boss_mechanics(args.data, open_dungeons(content))
    sql = '\n\n'.join(template_sql(d) for d in dungeons) + '\n'
    if args.check_sql:
        text = args.check_sql.read_text(encoding='utf-8').replace('\r\n', '\n')
        for d in dungeons:
            if template_sql(d) not in text:
                errors.append(f'{args.check_sql.name}: template rows for {d["id"]} differ from the data; '
                              f'regenerate with --sql and add a new migration')
    for e in errors:
        print('ERROR:', e)
    if errors:
        return 1
    if args.sql:
        args.sql.write_text(sql, encoding='utf-8')
    print(f'OK: {len(dungeons)} open dungeon(s) valid: ' + ', '.join(d['id'] for d in dungeons))
    return 0


if __name__ == '__main__':
    sys.exit(main())
