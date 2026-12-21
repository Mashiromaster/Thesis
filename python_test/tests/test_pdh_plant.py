"""Physical and closed-loop acceptance checks for the PDH modelling study."""

import json
from pathlib import Path
import sys
import unittest

import numpy as np
from scipy.special import jv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pdh_plant import (
    Cavity, Detector, PRESETS, DEFAULTS, STEP_S, TAIL_START_S, characterize_optics, linear_metrics,
    simulate, summarize, detector_readings, loop_gain,
)
from pdh_closed_loop import REPORT, verify_archive


class PdhPlantTests(unittest.TestCase):
    def test_cavity_width_parity_and_slope_have_physical_sign(self):
        cavity = Cavity()
        center, side, dc, error = [], [], [], []
        for x in (-cavity.hwhm_hz, 0, cavity.hwhm_hz):
            a = cavity.reflected_tones(x)
            center.append(abs(a[1]/jv(0, cavity.modulation_index))**2)
            p, e = detector_readings(a, cavity.incident_watts, np.pi/2)
            dc.append(p)
            error.append(e)
            side.append(abs(a[2]/jv(1, cavity.modulation_index))**2)
        self.assertAlmostEqual(center[1], 0)
        self.assertAlmostEqual(center[0], .5, places=8)
        self.assertAlmostEqual(dc[0], dc[-1], places=13)
        self.assertAlmostEqual(error[0], -error[-1], places=13)
        self.assertGreater(error[0], 0)
        self.assertGreater(side[1], .98)

    def test_complex_beat_matches_explicit_rf_mixing_and_roundtrip(self):
        optics = characterize_optics(DEFAULTS)
        self.assertLess(optics["max_rf_demodulation_difference_w"], 1e-14)
        self.assertLess(optics["max_field_difference_local_vs_roundtrip"], 5e-4)
        self.assertLess(optics["discriminator_code_per_hz"], 0)
        self.assertLess(abs(optics["three_tone_slope_error_percent"]), 3)

    def test_detector_retains_state_and_settles_to_static_response(self):
        cavity = Cavity()
        detector = Detector(cavity, 0)
        detector.advance(50000, 1e-8)
        target = detector_readings(cavity.reflected_tones(50000, local=True),
                                   cavity.incident_watts, np.pi/2)[1]
        self.assertGreater(abs(target-detector.read(np.pi/2)[1]), 1e-5)
        detector.advance(50000, 1e-4)
        self.assertAlmostEqual(target, detector.read(np.pi/2)[1], places=12)

    def test_capture_is_not_the_lock_criterion(self):
        nominal = summarize(simulate(PRESETS["nominal"]))
        opened = summarize(simulate(PRESETS["open_loop"]))
        self.assertEqual(opened["first_enable_s"], nominal["first_enable_s"])
        self.assertTrue(nominal["qualified_at_end"])
        self.assertFalse(opened["qualified_at_end"])
        self.assertGreater(opened["tail_rms_hz"], 4*nominal["tail_rms_hz"])

    def test_initial_clipping_changes_capture_without_moving_the_actuator(self):
        startup = simulate(PRESETS["range_limit"])
        self.assertEqual(startup["scan_code"][0], -6000)
        self.assertEqual(startup["detuning_hz"][0], -9500)
        self.assertLess(startup["power_code"][0], DEFAULTS.power_code(DEFAULTS.capture_watts))
        self.assertTrue(np.all(startup["dac_clipped"]))
        np.testing.assert_array_equal(startup["dac_code"], -550)
        np.testing.assert_allclose(startup["detuning_hz"], startup["free_hz"]-27500, rtol=0, atol=1e-6)
        self.assertAlmostEqual(summarize(startup)["first_enable_s"]*1e6, 15.2)

    def test_post_capture_limit_isolates_the_total_dac_range(self):
        normal = simulate(PRESETS["nominal"])
        limited = simulate(PRESETS["range_limit_after_capture"])
        t = limited["time_s"]
        pre = t < STEP_S
        for field in normal:
            np.testing.assert_array_equal(limited[field][pre], normal[field][pre], err_msg=field)
        first = np.flatnonzero(limited["dac_clipped"])[0]
        self.assertAlmostEqual((t[first]-STEP_S)*1e6, 1.6)
        self.assertEqual((limited["scan_code"][first], limited["pi_code"][first]), (-1814, 694))
        self.assertTrue(np.all(limited["controller_enable"][first:]))
        np.testing.assert_array_equal(limited["dac_code"][first:], -550)
        tail = t >= TAIL_START_S
        free = limited["free_hz"][tail]
        residual = limited["detuning_hz"][tail]
        np.testing.assert_allclose(residual, free-27500, rtol=0, atol=1e-6)
        self.assertGreater(residual.min(), DEFAULTS.true_lock_hz)
        self.assertAlmostEqual(residual.mean(), 13372.19, places=2)
        self.assertAlmostEqual(residual.std(), 3247.86, places=2)
        self.assertEqual(np.count_nonzero(limited["pi_code"][tail] == -DEFAULTS.pi_limit_code), 2126)

    def test_ram_shifts_true_lock_point_and_polarity_matters(self):
        d = summarize(simulate(PRESETS["ram_bias"]))
        wrong = summarize(simulate(PRESETS["wrong_phase"]))
        self.assertGreater(abs(d["tail_mean_hz"]), 10000)
        nominal = summarize(simulate(PRESETS["nominal"]))
        self.assertLess(abs(d["tail_mean_err_code"]-nominal["tail_mean_err_code"]), 2)
        self.assertTrue(d["final_enable"])
        self.assertFalse(d["qualified_at_end"])
        self.assertFalse(wrong["qualified_at_end"])

    def test_delay_check_and_numerical_refinement(self):
        normal = linear_metrics(PRESETS["nominal"])
        late = linear_metrics(PRESETS["long_delay"])
        self.assertGreater(normal["phase_margin_deg"], 35)
        self.assertLess(late["phase_margin_deg"], 0)
        self.assertAlmostEqual(normal["crossover_hz"], late["crossover_hz"], places=5)
        self.assertFalse(summarize(simulate(PRESETS["long_delay"]))["qualified_at_end"])
        coarse = summarize(simulate(PRESETS["nominal"]))
        fine = summarize(simulate(PRESETS["nominal"], dt=DEFAULTS.dt/2))
        self.assertLess(abs(coarse["tail_rms_hz"]-fine["tail_rms_hz"]), 80)
        self.assertLess(abs(coarse["first_enable_s"]-fine["first_enable_s"]), 4e-6)

    def test_reversed_demodulation_changes_correction_after_the_same_handoff(self):
        normal = simulate(PRESETS["nominal"])
        reversed_phase = simulate(PRESETS["wrong_phase"])
        active = np.flatnonzero(reversed_phase["controller_enable"])
        start, stop = active[0], active[-1]+1
        self.assertEqual(start, np.flatnonzero(normal["controller_enable"])[0])
        np.testing.assert_allclose(reversed_phase["detuning_hz"][:start+1],
                                   normal["detuning_hz"][:start+1])
        above_loss = reversed_phase["power_code"] > DEFAULTS.power_code(DEFAULTS.loss_watts)
        onset = np.flatnonzero(~above_loss[:stop])[-1]+1
        self.assertAlmostEqual(reversed_phase["time_s"][onset]*1e6, 504.8)
        self.assertAlmostEqual((stop-onset)*DEFAULTS.dt*1e6, 60.)
        self.assertAlmostEqual(reversed_phase["time_s"][stop]*1e6, 564.8)
        self.assertAlmostEqual(len(active)*DEFAULTS.dt*1e6, 215.6)
        self.assertAlmostEqual(reversed_phase["detuning_hz"][start]/1000, -32.39, places=2)
        self.assertAlmostEqual(reversed_phase["detuning_hz"][stop]/1000, -143.20, places=2)
        self.assertLess(abs(normal["detuning_hz"][stop]), DEFAULTS.true_lock_hz)

    def test_phase_plot_uses_a_common_unity_gain_crossing(self):
        f = np.geomspace(120., 6500., 500)
        gain = np.abs(loop_gain(f, PRESETS["nominal"]))
        np.testing.assert_allclose(gain, np.abs(loop_gain(f, PRESETS["long_delay"])), rtol=1e-10)
        self.assertTrue(np.all(np.diff(gain) < 0))
        np.testing.assert_allclose(20*np.log10(gain[[0, -1]]), [23.29, -7.00], atol=.005)
        for name in ("nominal", "long_delay"):
            self.assertAlmostEqual(linear_metrics(PRESETS[name])["crossover_hz"]/1000, 2.032, places=3)

    def test_generated_waveforms_and_rtl_replay_have_same_evidence(self):
        stored = json.loads(REPORT.read_text())
        result = verify_archive()
        self.assertEqual(stored, result)
        self.assertEqual(result["rtl_replay"]["mismatch_samples"], 0)
        self.assertEqual(result["rtl_replay"]["first_below_to_release_cycles"], DEFAULTS.enter_cycles+1)
        self.assertEqual(result["evidence_type"], "numerical_plant_and_separate_rtl_replay")


if __name__ == "__main__":
    unittest.main()
