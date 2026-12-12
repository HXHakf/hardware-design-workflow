"""Synthetic end-of-life voltage examples. All event currents are incremental."""
import json
from pathlib import Path
import unittest

from power_budget import compute, render

HERE = Path(__file__).parent


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((HERE / "power-overlap-example.json").read_bytes())
        self.a, self.b = self.cfg["events"]

    def test_overlap_changes_voltage_verdict_but_not_average(self):
        result = compute(self.cfg)
        p = result["peak"]
        self.assertEqual(p["load_peak_mA"], 400)
        self.assertEqual(p["window_ms"], [25, 30])
        self.assertAlmostEqual(p["voltage_at_peak_V"], 2.9)
        self.assertIs(p["ok"], False)
        self.assertIn("屏幕刷新", p["event"])
        self.b["starts_ms"] = [30]
        other = compute(self.cfg)
        self.assertAlmostEqual(other["avg_current_uA"], result["avg_current_uA"])
        self.assertIs(other["peak"]["ok"], True)
        self.assertEqual(other["peak"]["load_peak_mA"], 240)

    def test_wrap_and_repeat(self):
        self.a["starts_ms"] = [500, 995]
        self.b["starts_ms"] = [1]
        res = compute(self.cfg)
        self.assertEqual(res["peak"]["window_ms"], [1, 5])
        self.assertAlmostEqual(res["avg_current_uA"], 6400)
        self.b["starts_ms"] = [5]
        self.assertEqual(compute(self.cfg)["peak"]["load_peak_mA"], 240)

    def test_unscheduled_and_fractional_remain_estimates(self):
        self.b.pop("starts_ms")
        self.b["count_per_period"] = 0.1
        res = compute(self.cfg)
        self.assertAlmostEqual(res["avg_current_uA"], 2560)
        self.assertEqual(res["peak"]["load_peak_mA"], 400)
        self.assertIsNone(res["peak"]["ok"])
        self.assertIsNone(res["peak"]["window_ms"])
        self.assertIn("待核实", render(self.cfg, res))

    def test_no_double_charge_and_no_zero_count_peak(self):
        self.b.update(starts_ms=[], count_per_period=0)
        self.a.update(peak_mA=350)
        self.cfg["always_on"] = [{"current_uA": 500, "name":"RTC"}]
        res = compute(self.cfg)
        self.assertAlmostEqual(res["avg_current_uA"], 2900)
        self.assertAlmostEqual(res["peak"]["battery_peak_mA"], 350.5)

    def test_missing_limits_cannot_pass(self):
        for obj, key in [(self.cfg["system"], "min_input_V"), (self.cfg["battery"], "eol_internal_resistance_ohm")]:
            val = obj.pop(key)
            self.assertIsNone(compute(self.cfg)["peak"]["ok"])
            obj[key] = val

    def test_invalid_windows_and_currents(self):
        for override in ({"starts_ms":[990, 995]}, {"starts_ms":[0, 995]}, {"starts_ms":[1000]},
                         {"count_per_period":2}, {"starts_ms":[False]}, {"current_mA":-1},
                         {"peak_mA":10}, {"duration_ms":0}, {"duration_ms":1001}, {"duration_ms":float('nan')}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                compute(dict(self.cfg, events=[dict(self.a, **override)]))

    def test_partial_schedule_does_not_stack_nonconcurrent_known_events(self):
        self.b["starts_ms"] = [30]
        self.cfg["events"].append({"name":"ADC", "current_mA":30, "duration_ms":2})
        p = compute(self.cfg)["peak"]
        self.assertEqual(p["load_peak_mA"], 270)
        self.assertIsNone(p["ok"])

    def test_old_example_shape(self):
        self.a.pop("starts_ms")
        self.b.pop("starts_ms")
        p = compute(self.cfg)["peak"]
        self.assertIsNone(p["ok"])
        self.assertEqual(p["load_peak_mA"], 400)

    def test_empty_budget_is_valid_json_without_positive_verdict(self):
        self.cfg["events"] = []
        result = compute(self.cfg)
        self.assertIsNone(result["life_hours"])
        self.assertIsNone(result["peak"]["ok"])
        json.dumps(result, allow_nan=False)
        self.assertIn("待核实", render(self.cfg, result))

    def test_direct_battery_baseline_and_converter_are_distinct(self):
        self.cfg["regulator"] = {"type":"switcher", "vout_V":3.3, "iq_uA":5,
                                 "efficiency_sleep":0.5, "efficiency_active":0.8}
        self.cfg["always_on"] = [{"name":"RTC", "current_uA":100},
                                 {"name":"漏电", "current_uA":10, "at_battery":True}]
        self.assertAlmostEqual(compute(self.cfg)["peak"]["battery_peak_mA"], 500.215)
