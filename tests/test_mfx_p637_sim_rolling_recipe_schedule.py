"""Reusable rolling schedule regressions, based on actual offline archive fixtures."""
from dataclasses import replace
from datetime import timedelta
import unittest

from mfx_research.p637_sim_rolling_recipe_schedule import translate_recipe_clock
from test_mfx_p627_sim_m5_archive_replay import archive_fixture


class SimRollingRecipeScheduleTests(unittest.TestCase):
    def test_p637_translate_exact_clock_plan_preserves_counts_and_rejects_future_or_off_grid(self):
        archive,cases,profile=archive_fixture()
        anchor=cases[0].window.decision
        for recipe in cases[0].recipes:
            shifted=translate_recipe_clock(recipe.plan,anchor,anchor+timedelta(hours=4))
            self.assertEqual(shifted,replace(recipe.plan,cutoff=recipe.plan.cutoff+timedelta(hours=4),
                              trigger_end=recipe.plan.trigger_end+timedelta(hours=4)))
        with self.assertRaises(ValueError):
            translate_recipe_clock(cases[0].recipes[0].plan,anchor,anchor+timedelta(minutes=15))
        with self.assertRaisesRegex(ValueError,"P637_CAUSAL"):
            translate_recipe_clock(cases[0].recipes[0].plan,anchor,anchor-timedelta(hours=1))
        with self.assertRaisesRegex(ValueError,"P637_CAUSAL"):
            translate_recipe_clock(replace(cases[0].recipes[0].plan,trigger_end=anchor+timedelta(hours=1)),anchor,anchor)
        with self.assertRaises(TypeError):
            translate_recipe_clock(object(),anchor,anchor)
