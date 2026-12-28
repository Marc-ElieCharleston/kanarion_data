import unittest
from craft_entry_audit import catalog, entry_missing, leaves, load

class ProfessionEntry(unittest.TestCase):
    def test_all_141_rank_one_recipes_use_early_sources(self):
        self.assertEqual(sum(r['rank']==1 for r in catalog()[0]),141)
        self.assertEqual(entry_missing(),{})

    def test_explicit_exemptions_are_real_crafting_materials(self):
        doc=load('items/profession_recipes.json')
        used={m['id'] for r in doc['recipes']+doc['rule_recipes'] for m in r['materials']}
        known={i['id'] for k,v in load('items/materials.json').items() if isinstance(v,list) for i in v if 'id' in i}
        known.update(i['id'] for i in doc['new_items'])
        ids=load('config/rewards.json')['level_difference']['craft_material_exemptions']
        self.assertEqual(len(ids),len(set(ids)))
        for item in ids:
            with self.subTest(item=item):
                self.assertIn(item,known)
                self.assertIn(item,used)
        self.assertNotIn('mat_blacksmith_apron',ids)

    def test_all_combat_craft_material_base_chances_follow_rank(self):
        doc=load('items/profession_recipes.json')
        used={m['id'] for r in doc['recipes']+doc['rule_recipes'] for m in r['materials'] if m['id'].startswith('mat_')}
        loot=load('items/loot_tables.json')
        exempt=set(load('config/rewards.json')['level_difference']['craft_material_exemptions'])
        count=0
        rates=[.10,.09,.08,.07,.05]
        tables=list(loot['monster_loot_tables'].values())
        for entries in tables:
            if not isinstance(entries,list):continue
            for entry in entries:
                if entry['item_id'] not in used:continue
                with self.subTest(item=entry['item_id']):
                    self.assertFalse(entry.get('guaranteed',False))
                    self.assertEqual(entry['chance'],rates[min(4,(entry['min_level']-1)//20)])
                    if entry['min_level']<=80:
                        self.assertLessEqual(entry['max_level'],((entry['min_level']-1)//20+1)*20)
                    self.assertIn(entry['item_id'],exempt)
                    count+=1
        self.assertGreater(count,694)
        for rank,entries in loot['rift_drops']['by_rank'].items():
            for e in entries:self.assertEqual(e['chance'],rates[int(rank)-1])
        for e in loot['base_drops']['universal_material']['by_rank']:
            self.assertEqual(e['chance'],rates[e['rank']-1])

    def test_bonus_pool_has_no_extra_craft_roll_and_keeps_other_base_probabilities(self):
        bonus=load('items/loot_tables.json')['bonus_roll']
        expected={'gem_minor':.009,'cons_hp_potion_t1':.0075,'cons_mp_potion_t1':.0075,'gem_major':.003}
        self.assertEqual({e['item_id'] for e in bonus['items']},set(expected))
        total=sum(e['weight'] for e in bonus['items'])
        for entry in bonus['items']:
            self.assertAlmostEqual(bonus['base_chance_per_monster']*entry['weight']/total,expected[entry['item_id']])

    def test_materials_relocated_to_their_monster_tier(self):
        rs,_,sources=catalog()
        by_id={r['id']:r for r in rs}
        pairs={
            'recipe_leather_r2':'mat_otter_fur',
            'recipe_bone_wpn_bow_b3':'mat_arrow_bundle',
            'recipe_rune_cherev_r3':'mat_rusty_blade',
            'recipe_rune_magen_r4':'mat_zealot_shield',
            'recipe_rune_koach_r4':'mat_stone_fragment',
            'recipe_tan_head_light_b3':'mat_roughspun_cloth',
        }
        for rid,item in pairs.items():
            with self.subTest(recipe=rid):
                r=by_id[rid];self.assertIn(item,[m['id'] for m in r['materials']])
                low=(r['rank']-1)*20+1;high=r['rank']*20
                self.assertTrue(any(s['low']<=high and s['high']>=low for s in sources[item]))

    def test_rank_one_gathering_tools_have_a_shop_bootstrap(self):
        from pathlib import Path
        import validate_cross_references as v
        root=Path(__file__).resolve().parents[1]
        self.assertEqual(v.validate_tool_sellers(root),[])

    def test_all_sixty_tools_ii_to_v_have_no_future_zone_requirement(self):
        rs,outputs,sources=catalog()
        tools=[r for r in rs if r['output_item'].startswith('tool_') and r['rank']>=2]
        self.assertEqual(len(tools),60)
        for r in tools:
            for item in leaves(r['output_item'],outputs):
                with self.subTest(recipe=r['id'],item=item):
                    self.assertTrue(any(s['low']<=r['rank']*20 for s in sources[item]))

    def test_needles_do_not_reintroduce_the_entry_bones_at_each_tier(self):
        _,outputs,sources=catalog()
        for rank,raw in [(2,'mat_beast_fang'),(3,'mat_bone_charm'),(4,'mat_cursed_bone'),(5,'mat_demon_horn')]:
            with self.subTest(rank=rank):
                mats=leaves(f'mat_needle_r{rank}',outputs)
                self.assertNotIn('mat_bone',mats)
                self.assertIn(raw,mats)
                self.assertTrue(any(s['low']<=rank*20 and s['high']>(rank-1)*20 for s in sources[raw]))

    def test_six_gathering_professions_and_fourteen_producers_are_covered(self):
        professions=load('systems/professions.json')['professions']
        rs,_,_=catalog()
        self.assertEqual(len(professions),15)
        gather=[p for p in professions if p['kind']=='gathering']
        self.assertEqual(len(gather),6)
        producers={r['profession'] for r in rs}
        self.assertEqual(len(producers),14)
        for p in professions:
            if p['id'] in producers:
                self.assertTrue(any(r['profession']==p['id'] and r['profession_level']==0 for r in rs),p['id'])

if __name__=='__main__':unittest.main()
