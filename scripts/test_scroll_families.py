"""IV/V families and tactical scroll contracts; run with python -B."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOC = json.loads((ROOT / 'items/profession_recipes.json').read_text(encoding='utf-8'))
ITEMS = {x['id']: x for x in DOC['new_items']}
RECIPES = {x['output_item']: x for x in DOC['recipes']}
BUFFS = json.loads((ROOT / 'stats/world_buffs.json').read_text(encoding='utf-8'))['world_buffs']

class ScrollFamilies(unittest.TestCase):
    def test_reviewed_texts_and_quality_templates(self):
        ids = [f'elix_{f}_r5' for f in ['vigueur','rage','rempart','clarte']]
        ids += [f'pet_treat_{f}_r5' for f in ['vigueur','crocs','ecaille']]
        ids += ['pet_harness_r4']
        ids += [f'scroll_{f}_r{r}' for f in ['invisibility','detection'] for r in [4,5]]
        ids += ['scroll_trouvaille_'+r for r in ['t1','r2','t2','t3','r5']]
        for id in ids:
            item = ITEMS[id]
            definitions = [item]
            if item['effect']['type'] == 'buff':
                definitions.append(BUFFS[item['effect']['status_id']])
            for definition in definitions:
                for locale in ['fr','en']:
                    for field in ['name','description']:
                        value = definition[field+'_'+locale]
                        self.assertTrue(value.strip())
                        self.assertNotIn('ITEM_',value)
                        self.assertNotIn('{value}',value)
                        self.assertNotIn('mana',value.lower())
                    if item['quality_scales_buff']:
                        template = definition['description_'+locale+'_template']
                        self.assertIn('{value}',template)
                        self.assertIn('47',template.replace('{value}','47'))
            if len(definitions) == 2:
                for locale in ['fr','en']:
                    self.assertEqual(definitions[0]['description_'+locale],definitions[1]['description_'+locale])
        self.assertIn('souffle',ITEMS['elix_clarte_r5']['description_fr'])
        self.assertIn('Breath',ITEMS['elix_clarte_r5']['description_en'])

    def test_loot_points_and_quality(self):
        for item, points in [('scroll_trouvaille_t1',1),('scroll_trouvaille_r2',2),
                             ('scroll_trouvaille_t2',3),('scroll_trouvaille_t3',5),('scroll_trouvaille_r5',10)]:
            self.assertFalse(ITEMS[item]['quality_scales_buff'])
            buff = BUFFS[ITEMS[item]['effect']['status_id']]
            self.assertEqual(buff['stats'], [{'stat':'item_find_percent','mode':'flat','value':points}])
            self.assertEqual(buff['source'], 'scroll')
            self.assertEqual(buff['duration_seconds'], 1800)

    def test_four_elixir_families_reach_v(self):
        for family in ['vigueur','rage','rempart','clarte']:
            old, new = ITEMS[f'elix_{family}_t3'], ITEMS[f'elix_{family}_r5']
            a, b = BUFFS[old['effect']['status_id']], BUFFS[new['effect']['status_id']]
            self.assertEqual((a['source'],a['duration_seconds']),(b['source'],b['duration_seconds']))
            self.assertGreater(b['stats'][0]['value'],a['stats'][0]['value'])
            self.assertEqual(new['world_buff']['stats'],b['stats'])
            self.assertEqual(RECIPES[new['id']]['rank'],5)

    def test_familiar_families_reach_iv_and_v(self):
        for family in ['vigueur','crocs','ecaille']:
            a,b=ITEMS[f'pet_treat_{family}_t3']['effect'],ITEMS[f'pet_treat_{family}_r5']['effect']
            self.assertEqual(a['type'],b['type']);self.assertEqual(a['duration'],b['duration'])
            self.assertGreater(b['stats'][0]['value'],a['stats'][0]['value'])
        harness=[ITEMS[i]['effect']['stats'][0]['value'] for i in ['pet_harness_t2','pet_harness_r4','pet_harness_t3']]
        self.assertEqual(harness,sorted(set(harness)))

    def test_war_scrolls_use_ranked_inputs_fixed_power_and_shared_cooldown(self):
        for kind in ['invisibility','detection']:
            durations=[]
            for rank in [4,5]:
                id=f'scroll_{kind}_r{rank}';item=ITEMS[id];r=RECIPES[id]
                self.assertEqual((r['profession'],r['station']),('scribe','workshop_scribe'))
                self.assertEqual(r['profession_level'],(rank-1)*20)
                self.assertEqual(r['quality_cap'],'C');self.assertFalse(item['quality_scales_buff'])
                self.assertTrue(all(m['id'].endswith(f'_r{rank}') for m in r['materials']))
                self.assertEqual(item['effect']['cooldown_seconds'],60)
                durations.append(item['effect']['duration_seconds'])
            self.assertGreater(durations[1],durations[0])

    def test_new_recipe_costs_quantities_and_xp(self):
        ids=[f'elix_{f}_r5' for f in ['vigueur','rage','rempart','clarte']]
        ids += [f'pet_treat_{f}_r5' for f in ['vigueur','crocs','ecaille']]
        ids += [f'scroll_{f}_r{r}' for f in ['invisibility','detection'] for r in [4,5]]
        for id in ids:
            r=RECIPES[id]
            self.assertEqual(r['output_qty'],10)
            self.assertEqual(r['xp'],3510 if r['rank']==4 else 8790)
            self.assertTrue(all(m['qty']>0 for m in r['materials']))
            self.assertEqual(len({m['id'] for m in r['materials']}),len(r['materials']))
        self.assertEqual(RECIPES['pet_harness_r4']['xp'],780)

if __name__ == '__main__':
    unittest.main()
