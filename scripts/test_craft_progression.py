"""Progression regressions on the real catalog; no server or network required."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class CraftProgression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recipes = load("items/profession_recipes.json")["recipes"]
        cls.by_output = {}
        for r in cls.recipes:
            cls.by_output.setdefault(r["output_item"], []).append(r)

    def leaves(self, item, visiting=()):
        self.assertNotIn(item, visiting)
        recipes = self.by_output.get(item, [])
        if not recipes:
            return {item}
        return set().union(*(self.leaves(m["id"], visiting + (item,))
                             for r in recipes for m in r["materials"]))

    def test_leather_tiers_do_not_require_boar(self):
        for rank in range(2, 6):
            with self.subTest(rank=rank):
                self.assertNotIn("mat_boar_hide", self.leaves(f"mat_leather_r{rank}"))

    def test_all_45_higher_tools_do_not_require_boar(self):
        tools = [r for r in self.recipes if r["output_item"].startswith("tool_") and r["rank"] >= 3]
        self.assertEqual(len(tools), 45)
        for r in tools:
            with self.subTest(recipe=r["id"]):
                self.assertNotIn("mat_boar_hide", self.leaves(r["output_item"]))

    def test_tools_can_be_built_with_previous_rank_gathering(self):
        gather_rank = {}
        for node in load("world/gather_nodes.json")["node_types"].values():
            if not isinstance(node, dict):
                continue
            for rank, resources in node.get("resources_by_rank", {}).items():
                ids = [resources["main"]] + [s["id"] for s in resources.get("secondary", [])]
                for item in ids:
                    gather_rank[item] = min(gather_rank.get(item, 99), int(rank))
        def accessible(item, tool_rank, visiting=()):
            if item in visiting:
                return False
            if item in gather_rank:
                return gather_rank[item] < tool_rank
            producers = self.by_output.get(item, [])
            if not producers:
                return True  # combat, vendor or other non-node material
            return any(all(accessible(m["id"], tool_rank, visiting + (item,))
                           for m in recipe["materials"]) for recipe in producers)

        for r in self.recipes:
            if not r["output_item"].startswith("tool_") or r["rank"] < 3:
                continue
            with self.subTest(recipe=r["id"]):
                self.assertTrue(accessible(r["output_item"], r["rank"]))

    def test_current_hides_have_existing_drops_in_the_progression_zones(self):
        loot = load("items/loot_tables.json")["monster_loot_tables"]
        village = next(z for z in load("world/zones.json")["zones"] if z["id"] == "village")
        areas = {a["id"]: a for a in village["spawn_areas"]}
        for material, mob, area in [
            ("mat_reinforced_leather", "mob_crossbowman", "mz_route_de_rochebourg_40_50"),
            ("mat_cursed_pelt", "mob_spectral_wolf", "mz_terres_de_givre_60_66"),
            ("mat_void_hide", "mob_void_spawn", "mz_chaussee_brisee_78_88"),
        ]:
            with self.subTest(material=material):
                self.assertIn(mob, [m["id"] for m in areas[area]["mobs"]])
                self.assertTrue(any(e.get("item_id") == material and e.get("chance", 0) > 0
                                    for e in loot[mob.removeprefix("mob_")]))

    def test_low_tool_and_leather_entry_still_use_existing_materials(self):
        self.assertIn("mat_boar_hide", self.leaves("mat_leather_r1"))
        self.assertIn("mat_boar_hide", self.leaves("tool_pickaxe_r2"))


if __name__ == "__main__":
    unittest.main()
